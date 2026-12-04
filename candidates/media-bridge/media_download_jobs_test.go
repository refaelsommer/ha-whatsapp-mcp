package mcpserver

import (
	"bytes"
	"context"
	"crypto/sha256"
	"fmt"
	"os"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
)

func waitDownload(t *testing.T, jobs *DownloadJobs, account, id string) DownloadJobStatus {
	t.Helper()
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		status, err := jobs.Status(account, id)
		if err != nil {
			t.Fatal(err)
		}
		if status.State != "queued" {
			return status
		}
		time.Sleep(time.Millisecond)
	}
	t.Fatal("download worker did not finish")
	return DownloadJobStatus{}
}

func TestDownloadJobsRoundTripAndRevocation(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			st := interactStore(t)
			now := time.Now()
			message := store.Message{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("ref")}
			if err := st.Save(context.Background(), nil, []store.Message{message}); err != nil {
				t.Fatal(err)
			}
			data := bytes.Repeat([]byte("fixture"), 50000)
			fake := &downloadFake{data: data, directory: t.TempDir()}
			grant := DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 1000000, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
			source, err := NewApprovedMediaDownload(account, grant, fake, st, nil)
			if err != nil {
				t.Fatal(err)
			}
			jobs, _ := NewDownloadJobs(source)
			defer jobs.Shutdown(context.Background())
			if _, err := jobs.Begin("other", "request"); err == nil {
				t.Fatal("cross account begin accepted")
			}
			initial, err := jobs.Begin(account, "request")
			if err != nil || initial.State != "queued" {
				t.Fatal("begin did not return queued")
			}
			ready := waitDownload(t, jobs, account, initial.Job)
			if ready.State != "ready" || ready.Metadata.Size != int64(len(data)) || ready.Metadata.SHA256 != fmt.Sprintf("%x", sha256.Sum256(data)) {
				t.Fatal("incorrect ready metadata")
			}
			retry, _ := jobs.Begin(account, "request")
			if retry.Job != initial.Job || fake.calls != 1 {
				t.Fatal("duplicate download")
			}
			if _, err := jobs.Begin(account, "different"); err == nil {
				t.Fatal("approval reused")
			}
			if _, err := jobs.Status("other", initial.Job); err == nil {
				t.Fatal("cross account status exposed")
			}
			if _, err := jobs.Read(context.Background(), "other", initial.Job, 0, 1); err == nil {
				t.Fatal("cross account bytes exposed")
			}
			if _, err := jobs.Release("other", initial.Job); err == nil {
				t.Fatal("cross account release accepted")
			}
			var result []byte
			for offset := int64(0); ; {
				chunk, err := jobs.Read(context.Background(), account, initial.Job, offset, 256*1024)
				if err != nil {
					t.Fatal(err)
				}
				duplicate, err := jobs.Read(context.Background(), account, initial.Job, offset, 256*1024)
				if err != nil || !bytes.Equal(chunk.Data, duplicate.Data) || chunk.SHA256 != fmt.Sprintf("%x", sha256.Sum256(chunk.Data)) {
					t.Fatal("chunk retry/hash mismatch")
				}
				result = append(result, chunk.Data...)
				offset = chunk.NextOffset
				if chunk.EOF {
					break
				}
			}
			if !bytes.Equal(result, data) {
				t.Fatal("round trip mismatch")
			}
			if _, err := st.MarkDeleted(context.Background(), alice, message.MessageID); err != nil {
				t.Fatal(err)
			}
			if _, err := jobs.Read(context.Background(), account, initial.Job, 0, 1); err == nil {
				t.Fatal("deleted message disclosed")
			}
			status, _ := jobs.Status(account, initial.Job)
			if status.State != "revoked" {
				t.Fatal("revocation not recorded")
			}
			if _, err := fake.file.Stat(); err == nil {
				t.Fatal("descriptor retained")
			}
			for i := 0; i < 2; i++ {
				if _, err := jobs.Release(account, initial.Job); err != nil {
					t.Fatal(err)
				}
			}
			entries, _ := os.ReadDir(fake.directory)
			if len(entries) != 0 {
				t.Fatal("payload path retained")
			}
		})
	}
}

type blockedDownload struct {
	downloadFake
	entered chan struct{}
}

func (b *blockedDownload) OpenMedia(ctx context.Context, m store.Message, limit int64) (wa.Media, *os.File, error) {
	close(b.entered)
	<-ctx.Done()
	return wa.Media{}, nil, ctx.Err()
}

func TestDownloadJobsReleaseCancelsPendingWorker(t *testing.T) {
	st := interactStore(t)
	now := time.Now()
	if err := st.Save(context.Background(), nil, []store.Message{{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("ref")}}); err != nil {
		t.Fatal(err)
	}
	backend := &blockedDownload{entered: make(chan struct{})}
	source, err := NewApprovedMediaDownload("person-a", DownloadGrant{Account: "person-a", Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}, backend, st, nil)
	if err != nil {
		t.Fatal(err)
	}
	jobs, _ := NewDownloadJobs(source)
	defer jobs.Shutdown(context.Background())
	job, err := jobs.Begin("person-a", "request")
	if err != nil {
		t.Fatal(err)
	}
	select {
	case <-backend.entered:
	case <-time.After(3 * time.Second):
		t.Fatal("worker not entered")
	}
	released, err := jobs.Release("person-a", job.Job)
	if err != nil || released.State != "released" {
		t.Fatal("release failed")
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Second)
	defer cancel()
	if err := jobs.Shutdown(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := jobs.Begin("person-a", "request"); err == nil {
		t.Fatal("closed admission")
	}
}

func TestDownloadJobsReadyCleanup(t *testing.T) {
	for _, mode := range []string{"release", "expiry"} {
		t.Run(mode, func(t *testing.T) {
			st := interactStore(t)
			now := time.Now()
			if err := st.Save(context.Background(), nil, []store.Message{{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("ref")}}); err != nil {
				t.Fatal(err)
			}
			backend := &downloadFake{data: []byte("fixture"), directory: t.TempDir()}
			expiry := now.Add(time.Minute)
			if mode == "expiry" {
				expiry = now.Add(500 * time.Millisecond)
			}
			source, err := NewApprovedMediaDownload("person-a", DownloadGrant{Account: "person-a", Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: expiry}, backend, st, nil)
			if err != nil {
				t.Fatal(err)
			}
			jobs, _ := NewDownloadJobs(source)
			defer jobs.Shutdown(context.Background())
			job, err := jobs.Begin("person-a", "request")
			if err != nil {
				t.Fatal(err)
			}
			if waitDownload(t, jobs, "person-a", job.Job).State != "ready" {
				t.Fatal("not ready")
			}
			expected := "released"
			if mode == "release" {
				for i := 0; i < 2; i++ {
					if _, err := jobs.Release("person-a", job.Job); err != nil {
						t.Fatal(err)
					}
				}
			} else {
				expected = "expired"
				// Inspect the worker state without invoking Status's lazy expiry path.
				deadline := time.Now().Add(3 * time.Second)
				for {
					jobs.mu.Lock()
					state := jobs.state
					jobs.mu.Unlock()
					if state == "expired" {
						break
					}
					if time.Now().After(deadline) {
						t.Fatal("automatic expiry did not clean payload")
					}
					time.Sleep(time.Millisecond)
				}
			}
			status, err := jobs.Status("person-a", job.Job)
			if err != nil || status.State != expected || status.Metadata != nil {
				t.Fatal("terminal metadata not cleared")
			}
			if _, err := backend.file.Stat(); err == nil {
				t.Fatal("descriptor remained open")
			}
			if _, err := jobs.Read(context.Background(), "person-a", job.Job, 0, 1); err == nil {
				t.Fatal("terminal bytes exposed")
			}
			retry, err := jobs.Begin("person-a", "request")
			if err != nil || retry.State != expected || backend.calls != 1 {
				t.Fatal("terminal retry fetched again")
			}
		})
	}
}

func TestDownloadJobsEditRevokesFetchedVersion(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			st := interactStore(t)
			now := time.Now()
			message := store.Message{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("original-reference")}
			if err := st.Save(context.Background(), nil, []store.Message{message}); err != nil {
				t.Fatal(err)
			}
			backend := &downloadFake{data: []byte("original bytes"), directory: t.TempDir()}
			source, err := NewApprovedMediaDownload(account, DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}, backend, st, nil)
			if err != nil {
				t.Fatal(err)
			}
			jobs, _ := NewDownloadJobs(source)
			defer jobs.Shutdown(context.Background())
			job, err := jobs.Begin(account, "request")
			if err != nil {
				t.Fatal(err)
			}
			ready := waitDownload(t, jobs, account, job.Job)
			if ready.State != "ready" {
				t.Fatal("not ready")
			}
			if _, err := jobs.Read(context.Background(), account, job.Job, 0, 3); err != nil {
				t.Fatal(err)
			}
			applied, err := st.ApplyEdit(context.Background(), alice, message.MessageID, "new caption", store.MediaDocument, []byte("edited-reference"), now.Unix()+1)
			if err != nil || !applied {
				t.Fatal("fixture edit was not applied")
			}
			if _, err := jobs.Read(context.Background(), account, job.Job, 3, 3); err == nil {
				t.Fatal("stale bytes disclosed after edit")
			}
			status, err := jobs.Status(account, job.Job)
			if err != nil || status.State != "revoked" || status.Metadata != nil {
				t.Fatal("edited job not revoked")
			}
			if _, err := backend.file.Stat(); err == nil {
				t.Fatal("stale descriptor retained")
			}
			retry, err := jobs.Begin(account, "request")
			if err != nil || retry.State != "revoked" || backend.calls != 1 {
				t.Fatal("edit silently fetched replacement")
			}
		})
	}
}
