package mcpserver

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
)

type streamProviderFake struct {
	filename string
	fakeWA
	deadline     time.Time
	uploaded     []byte
	delivered    int
	wrongReceipt bool
	wrongID      bool
	loseResponse bool
}

func (f *streamProviderFake) SendMedia(ctx context.Context, recipient string, media wa.OutgoingMedia) (store.Message, error) {
	f.deadline, _ = ctx.Deadline()
	data, err := io.ReadAll(media.Reader)
	if err != nil {
		return store.Message{}, err
	}
	f.filename = media.FileName
	f.uploaded = data
	f.delivered++
	if f.loseResponse {
		return store.Message{}, errors.New("fixture: accepted send lost receipt")
	}
	if f.wrongReceipt {
		return store.Message{MessageID: "wrong", ChatJID: "other", FromMe: true}, nil
	}
	receipt := "fixture_receipt"
	if media.DispatchID != "" {
		receipt = media.DispatchID
	}
	if f.wrongID {
		receipt = "different_receipt"
	}
	return store.Message{MessageID: receipt, ChatJID: recipient, FromMe: true}, nil
}

func TestMediaProviderPolicyIntegrityAndReceipt(t *testing.T) {
	data := "harmless provider fixture"
	now := time.Now().Truncate(time.Second)
	grant := MediaProviderGrant{Account: "person-a", Approval: "fixture", Recipient: alice, Filename: "Meeting notes (final).pdf", MIMEType: "application/pdf", Size: int64(len(data)), SHA256: fmt.Sprintf("%x", sha256.Sum256([]byte(data))), StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute)}
	grant.Fingerprint, _ = mediaGrantFingerprint(grant)
	fake := &streamProviderFake{}
	handler, err := NewMediaProviderHandler(fake, Options{AllowRecipients: []string{alice}}, grant, func() time.Time { return now })
	if err != nil {
		t.Fatal(err)
	}
	request := func(route, body, token string) int {
		t.Helper()
		req := httptest.NewRequest(http.MethodPost, route, strings.NewReader(body))
		req.Header.Set("X-Media-Grant", token)
		req.Header.Set("Content-Type", "application/octet-stream")
		res := httptest.NewRecorder()
		handler.ServeHTTP(res, req)
		if res.Header().Get("Cache-Control") != "no-store" {
			t.Fatal("missing no-store")
		}
		return res.Code
	}
	if request("/preflight", "", grant.Fingerprint) != 200 || fake.delivered != 0 {
		t.Fatal("preflight")
	}
	if request("/send", data, "wrong") != 403 {
		t.Fatal("wrong grant")
	}
	if request("/send", data+"x", grant.Fingerprint) != 400 {
		t.Fatal("oversize")
	}
	if request("/send", strings.Repeat("x", len(data)), grant.Fingerprint) != 502 || fake.delivered != 0 {
		t.Fatal("corrupt source delivered")
	}
	if request("/send", data, grant.Fingerprint) != 200 || string(fake.uploaded) != data || fake.filename != grant.Filename || fake.delivered != 1 {
		t.Fatal("send")
	}
	fake.wrongReceipt = true
	if request("/send", data, grant.Fingerprint) != 502 {
		t.Fatal("wrong receipt accepted")
	}
	now = grant.ExpiresAt
	if request("/preflight", "", grant.Fingerprint) != 403 || request("/send", data, grant.Fingerprint) != 403 {
		t.Fatal("expired grant")
	}
	changed := grant
	changed.Recipient = "31600000099@s.whatsapp.net"
	if _, err := NewMediaProviderHandler(fake, Options{}, changed, nil); err == nil {
		t.Fatal("mismatched grant fingerprint accepted")
	}
	if _, err := NewMediaProviderHandler(fake, Options{ReadOnly: true}, grant, nil); err == nil {
		t.Fatal("readonly")
	}
	denied, err := NewMediaProviderHandler(fake, Options{AllowRecipients: []string{"31600000099@s.whatsapp.net"}}, grant, func() time.Time { return grant.StartsAt.Add(time.Second) })
	if err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest("POST", "/preflight", nil)
	req.Header.Set("X-Media-Grant", grant.Fingerprint)
	res := httptest.NewRecorder()
	denied.ServeHTTP(res, req)
	if res.Code != 403 {
		t.Fatal("recipient policy bypass")
	}
}

func TestVerifiedMediaReaderRejectsShortSource(t *testing.T) {
	data := []byte("fixture")
	r := &verifiedMediaReader{source: strings.NewReader("fix"), remaining: int64(len(data)), digest: sha256.New(), expected: fmt.Sprintf("%x", sha256.Sum256(data))}
	if _, err := io.ReadAll(r); err == nil || r.verified {
		t.Fatal("short source accepted")
	}
}

func TestMediaProviderPythonStreamIntegration(t *testing.T) {
	root, err := os.MkdirTemp("/tmp", "provider-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(root)
	socket := filepath.Join(root, "provider.sock")
	listener, err := net.Listen("unix", socket)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(socket, 0600); err != nil {
		t.Fatal(err)
	}
	data := make([]byte, 524288)
	for i := range data {
		data[i] = byte(i % 256)
	}
	now := time.Now().Unix()
	sum := fmt.Sprintf("%x", sha256.Sum256(data))
	config := map[string]any{"account": "person-a", "approval": "fixture", "recipient": alice, "filename": "fixture.bin", "mime_type": "application/octet-stream", "caption": "🤖 שלום <>&\u2028", "size": len(data), "sha256": sum, "starts": now - 1, "expires": now + 300}
	raw, _ := json.Marshal(config)
	grant := MediaProviderGrant{Account: "person-a", Approval: "fixture", Caption: "🤖 שלום <>&\u2028", Recipient: alice, Filename: "fixture.bin", MIMEType: "application/octet-stream", Size: int64(len(data)), SHA256: sum, StartsAt: time.Unix(now-1, 0), ExpiresAt: time.Unix(now+300, 0)}
	grant.Fingerprint, err = mediaGrantFingerprint(grant)
	if err != nil {
		t.Fatal(err)
	}
	fake := &streamProviderFake{}
	handler, err := NewMediaProviderHandler(fake, Options{AllowRecipients: []string{alice}}, grant, nil)
	if err != nil {
		t.Fatal(err)
	}
	server := &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second}
	defer server.Close()
	done := make(chan error, 1)
	go func() { done <- server.Serve(listener) }()
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "python3", filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "tests/integration/media_provider_fixture.py"), socket)
	cmd.Stdin = bytes.NewReader(raw)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("provider fixture: %v %s", err, out)
	}
	server.Close()
	<-done
	if fake.delivered != 1 || !bytes.Equal(fake.uploaded, data) {
		t.Fatal("provider transfer mismatch")
	}
}
