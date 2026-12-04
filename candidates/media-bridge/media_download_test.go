package mcpserver

import (
	"context"
	"crypto/sha256"
	"fmt"
	"io"
	"os"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"go.mau.fi/whatsmeow/types"
)

type downloadFake struct {
	data      []byte
	directory string
	named     bool
	calls     int
	file      *os.File
	after     func()
}

func (f *downloadFake) Canonical(_ context.Context, jid types.JID) types.JID { return jid }
func (f *downloadFake) OpenMedia(ctx context.Context, message store.Message, limit int64) (wa.Media, *os.File, error) {
	f.calls++
	file, err := os.CreateTemp(f.directory, "attachment-")
	if err != nil {
		return wa.Media{}, nil, err
	}
	f.file = file
	if !f.named {
		if err := os.Remove(file.Name()); err != nil {
			file.Close()
			return wa.Media{}, nil, err
		}
	}
	if _, err := file.Write(f.data); err != nil {
		file.Close()
		return wa.Media{}, nil, err
	}
	if f.after != nil {
		f.after()
	}
	return wa.Media{FileName: "../../fixture.bin", MIMEType: "application/octet-stream"}, file, nil
}

func TestApprovedDownloadSourceIntegrityAndCleanup(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			now := time.Now().Truncate(time.Second)
			st := interactStore(t)
			message := store.Message{ChatJID: alice, MessageID: "download_fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("synthetic-ref")}
			if err := st.Save(context.Background(), nil, []store.Message{message}); err != nil {
				t.Fatal(err)
			}
			fake := &downloadFake{data: []byte("fixture"), directory: t.TempDir()}
			grant := DownloadGrant{Account: account, Approval: "download_fixture", ChatJID: alice, MessageID: message.MessageID, MaxBytes: 1000, ExpectedSHA256: fmt.Sprintf("%x", sha256.Sum256(fake.data)), StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
			downloader, err := NewApprovedMediaDownload(account, grant, fake, st, func() time.Time { return now })
			if err != nil {
				t.Fatal(err)
			}
			file, metadata, err := downloader.Fetch(context.Background())
			if err != nil {
				t.Fatal(err)
			}
			data, err := io.ReadAll(file)
			file.Close()
			if err != nil || string(data) != "fixture" || metadata.Size != 7 || metadata.SHA256 != grant.ExpectedSHA256 || metadata.Filename != "fixture.bin" {
				t.Fatal("wrong verified download")
			}
			entries, _ := os.ReadDir(fake.directory)
			if len(entries) != 0 {
				t.Fatal("named payload remained")
			}
			if _, err := NewApprovedMediaDownload("other", grant, fake, st, nil); err == nil {
				t.Fatal("wrong account accepted")
			}
			for _, scenario := range []string{"hash", "size", "named", "deleted", "expired"} {
				t.Run(scenario, func(t *testing.T) {
					st := interactStore(t)
					fake := &downloadFake{data: []byte("fixture"), directory: t.TempDir()}
					now := grant.StartsAt.Add(time.Second)
					downloader, err := NewApprovedMediaDownload(account, grant, fake, st, func() time.Time { return now })
					if err != nil {
						t.Fatal(err)
					}
					if err := st.Save(context.Background(), nil, []store.Message{message}); err != nil {
						t.Fatal(err)
					}
					switch scenario {
					case "hash":
						fake.data = []byte("corrupt")
					case "size":
						fake.data = make([]byte, 1001)
					case "named":
						fake.named = true
					case "deleted":
						fake.after = func() {
							if _, err := st.MarkDeleted(context.Background(), alice, message.MessageID); err != nil {
								t.Fatal(err)
							}
						}
					case "expired":
						fake.after = func() { now = grant.ExpiresAt }
					}
					file, _, err := downloader.Fetch(context.Background())
					if err == nil || file != nil {
						t.Fatal("invalid source exposed")
					}
					if fake.calls != 1 || fake.file == nil {
						t.Fatal("scenario did not exercise download")
					}
					if fake.file != nil {
						if _, err := fake.file.Stat(); err == nil {
							t.Fatal("failed payload descriptor remained open")
						}
					}
					entries, _ := os.ReadDir(fake.directory)
					if len(entries) != 0 {
						t.Fatal("failed payload pathname remained")
					}
				})
			}
		})
	}
}

func TestApprovedDownloadRejectsMissingAndDisappearedSource(t *testing.T) {
	now := time.Now()
	st := interactStore(t)
	fake := &downloadFake{directory: t.TempDir()}
	grant := DownloadGrant{Account: "person-a", Approval: "fixture", ChatJID: alice, MessageID: "missing", MaxBytes: 1000, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
	downloader, err := NewApprovedMediaDownload("person-a", grant, fake, st, nil)
	if err != nil {
		t.Fatal(err)
	}
	if _, _, err := downloader.Fetch(context.Background()); err == nil || fake.calls != 0 {
		t.Fatal("missing source downloaded")
	}
	if err := st.Save(context.Background(), nil, []store.Message{{ChatJID: alice, MessageID: "missing", Timestamp: now.Unix(), ExpiresAt: now.Add(-time.Second).Unix(), MediaType: store.MediaDocument, MediaRef: []byte("ref")}}); err != nil {
		t.Fatal(err)
	}
	if _, _, err := downloader.Fetch(context.Background()); err == nil || fake.calls != 0 {
		t.Fatal("disappeared source downloaded")
	}
}
