package mcpserver

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
)

func TestMediaAdmissionProviderScope(t *testing.T) {
	now := time.Now().Truncate(time.Second)
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			policy := MediaAdmissionPolicy{Account: account, Approval: "approved", Recipients: []string{alice}, Starts: now.Unix() - 1,
				Expires: now.Unix() + 600, MaxFileBytes: 1000, MaxActiveJobs: 2, JobSeconds: 300, CaptionPrefix: "🤖"}
			fingerprint, err := policy.fingerprint()
			if err != nil {
				t.Fatal(err)
			}
			fake := &streamProviderFake{}
			handler, err := NewMediaAdmissionProviderHandler(fake, Options{AllowRecipients: []string{alice}}, policy, func() time.Time { return now })
			if err != nil {
				t.Fatal(err)
			}
			data := "fixture"
			fields := map[string]any{"account": account, "approval": "intent", "recipient": alice, "filename": "fixture.txt", "mime_type": "text/plain",
				"caption": "🤖 fixture", "size": len(data), "sha256": fmt.Sprintf("%x", sha256.Sum256([]byte(data))), "starts": now.Unix(), "expires": now.Unix() + 300}
			request := func(path string, fields map[string]any, token string, body string) int {
				raw, _ := json.Marshal(fields)
				grant, err := parseAdmissionGrant(raw)
				if err != nil {
					t.Fatal(err)
				}
				req := httptest.NewRequest("POST", path, strings.NewReader(body))
				req.Header.Set("Content-Type", "application/octet-stream")
				req.Header.Set("X-Media-Declaration", base64.StdEncoding.EncodeToString(raw))
				req.Header.Set("X-Media-Policy", token)
				req.Header.Set("X-Media-Grant", grant.Fingerprint)
				dispatchID, _ := mediaPlannedMessageID(grant.Fingerprint)
				req.Header.Set("X-Media-Dispatch-ID", dispatchID)
				res := httptest.NewRecorder()
				handler.ServeHTTP(res, req)
				return res.Code
			}
			if request("/v2/preflight", fields, fingerprint, "") != 200 || request("/v2/send", fields, fingerprint, data) != 200 || fake.delivered != 1 {
				t.Fatal("valid request")
			}
			// Missing, duplicate or changed reserved IDs must fail before sending.
			raw, _ := json.Marshal(fields)
			grant, _ := parseAdmissionGrant(raw)
			dispatchID, _ := mediaPlannedMessageID(grant.Fingerprint)
			for _, ids := range [][]string{nil, {"wrong"}, {dispatchID, dispatchID}} {
				req := httptest.NewRequest("POST", "/v2/send", strings.NewReader(data))
				req.Header.Set("Content-Type", "application/octet-stream")
				req.Header.Set("X-Media-Declaration", base64.StdEncoding.EncodeToString(raw))
				req.Header.Set("X-Media-Policy", fingerprint)
				req.Header.Set("X-Media-Grant", grant.Fingerprint)
				for _, id := range ids {
					req.Header.Add("X-Media-Dispatch-ID", id)
				}
				res := httptest.NewRecorder()
				handler.ServeHTTP(res, req)
				if res.Code != 403 || fake.delivered != 1 {
					t.Fatal("dispatch identity bypass")
				}
			}
			for _, change := range []struct {
				key   string
				value any
			}{
				{"account", "person-c"}, {"recipient", "31600000099@s.whatsapp.net"}, {"size", 1001}, {"caption", "missing prefix"},
				{"starts", now.Unix() + 1}, {"expires", now.Unix() + 301},
			} {
				copy := map[string]any{}
				for key, value := range fields {
					copy[key] = value
				}
				copy[change.key] = change.value
				if request("/v2/send", copy, fingerprint, data) != 403 {
					t.Fatalf("accepted %s", change.key)
				}
			}
			if request("/send", fields, fingerprint, data) != 403 || request("/v2/send", fields, "wrong", data) != 403 || fake.delivered != 1 {
				t.Fatal("boundary bypass")
			}
			// Configured admission cannot override the original backend allowlist.
			fake.wrongID = true
			if request("/v2/send", fields, fingerprint, data) != 502 || fake.delivered != 2 {
				t.Fatal("mismatched message ID accepted")
			}
			fake.wrongID = false
			handler, err = NewMediaAdmissionProviderHandler(fake, Options{AllowRecipients: []string{"31600000099@s.whatsapp.net"}}, policy, func() time.Time { return now })
			if err != nil {
				t.Fatal(err)
			}
			if request("/v2/send", fields, fingerprint, data) != 403 || fake.delivered != 2 {
				t.Fatal("backend permission bypass")
			}
		})
	}
}

func TestMediaAdmissionExtendedDeadline(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			start := time.Now().Truncate(time.Second)
			now := start.Add(2 * time.Hour)
			policy := MediaAdmissionPolicy{Account: account, Approval: "extended", Recipients: []string{alice},
				Starts: start.Unix(), Expires: start.Add(48 * time.Hour).Unix(), MaxFileBytes: 1000, MaxActiveJobs: 1, JobSeconds: 86400}
			fingerprint, err := policy.fingerprint()
			if err != nil {
				t.Fatal(err)
			}
			fake := &streamProviderFake{}
			handler, err := NewMediaAdmissionProviderHandler(fake, Options{AllowRecipients: []string{alice}}, policy, func() time.Time { return now })
			if err != nil {
				t.Fatal(err)
			}
			fields := map[string]any{"account": account, "approval": "intent", "recipient": alice, "filename": "fixture.txt", "mime_type": "text/plain",
				"caption": "", "size": 7, "sha256": fmt.Sprintf("%x", sha256.Sum256([]byte("fixture"))), "starts": start.Unix(), "expires": start.Add(24 * time.Hour).Unix()}
			request := func(path string, body string) int {
				raw, _ := json.Marshal(fields)
				grant, err := parseAdmissionGrant(raw)
				if err != nil {
					t.Fatal(err)
				}
				if _, err := NewMediaProviderHandler(fake, Options{AllowRecipients: []string{alice}}, grant, func() time.Time { return now }); err == nil {
					t.Fatal("v1 accepted extended grant")
				}
				req := httptest.NewRequest("POST", path, strings.NewReader(body))
				req.Header.Set("Content-Type", "application/octet-stream")
				req.Header.Set("X-Media-Declaration", base64.StdEncoding.EncodeToString(raw))
				req.Header.Set("X-Media-Policy", fingerprint)
				req.Header.Set("X-Media-Grant", grant.Fingerprint)
				dispatchID, _ := mediaPlannedMessageID(grant.Fingerprint)
				req.Header.Set("X-Media-Dispatch-ID", dispatchID)
				result := httptest.NewRecorder()
				handler.ServeHTTP(result, req)
				return result.Code
			}
			if request("/v2/preflight", "") != 200 || request("/v2/send", "fixture") != 200 || fake.delivered != 1 {
				t.Fatal("extended v2 failed")
			}
			if !fake.deadline.Equal(now.Add(time.Hour)) {
				t.Fatal("provider request exceeds one hour")
			}
			fields["expires"] = start.Add(24*time.Hour).Unix() + 1
			if request("/v2/send", "fixture") != 403 {
				t.Fatal("deadline extension accepted")
			}
			fields["expires"] = start.Add(24 * time.Hour).Unix()
			now = start.Add(24 * time.Hour)
			if request("/v2/send", "fixture") != 403 || fake.delivered != 1 {
				t.Fatal("expired dispatch accepted")
			}
			policy.JobSeconds = 86401
			if _, err := policy.fingerprint(); err == nil {
				t.Fatal("unbounded policy accepted")
			}
		})
	}
}

type blockingAdmissionProvider struct {
	streamProviderFake
	entered chan struct{}
	release chan struct{}
}

func (f *blockingAdmissionProvider) SendMedia(ctx context.Context, recipient string, media wa.OutgoingMedia) (store.Message, error) {
	close(f.entered)
	select {
	case <-f.release:
		return f.streamProviderFake.SendMedia(ctx, recipient, media)
	case <-ctx.Done():
		return store.Message{}, ctx.Err()
	}
}

func TestMediaAdmissionProviderSerializesDifferentGrants(t *testing.T) {
	now := time.Now().Truncate(time.Second)
	policy := MediaAdmissionPolicy{Account: "person-a", Approval: "approved", Recipients: []string{alice}, Starts: now.Unix() - 1,
		Expires: now.Unix() + 600, MaxFileBytes: 1000, MaxActiveJobs: 2, JobSeconds: 300}
	fake := &blockingAdmissionProvider{entered: make(chan struct{}), release: make(chan struct{})}
	handler, err := NewMediaAdmissionProviderHandler(fake, Options{AllowRecipients: []string{alice}}, policy, nil)
	if err != nil {
		t.Fatal(err)
	}
	fingerprint, _ := policy.fingerprint()
	request := func(approval string) *http.Request {
		fields := mediaGrantJSON{Account: "person-a", Approval: approval, Recipient: alice, Filename: "fixture.txt", MIMEType: "text/plain",
			Size: 1, SHA256: fmt.Sprintf("%x", sha256.Sum256([]byte("x"))), Starts: now.Unix(), Expires: now.Unix() + 300}
		raw, _ := json.Marshal(fields)
		grant, _ := parseAdmissionGrant(raw)
		req := httptest.NewRequest("POST", "/v2/send", strings.NewReader("x"))
		req.Header.Set("Content-Type", "application/octet-stream")
		req.Header.Set("X-Media-Policy", fingerprint)
		req.Header.Set("X-Media-Declaration", base64.StdEncoding.EncodeToString(raw))
		req.Header.Set("X-Media-Grant", grant.Fingerprint)
		dispatchID, _ := mediaPlannedMessageID(grant.Fingerprint)
		req.Header.Set("X-Media-Dispatch-ID", dispatchID)
		return req
	}
	done := make(chan int, 1)
	go func() { res := httptest.NewRecorder(); handler.ServeHTTP(res, request("first")); done <- res.Code }()
	var releaseOnce sync.Once
	release := func() { releaseOnce.Do(func() { close(fake.release) }) }
	defer release()
	select {
	case <-fake.entered:
	case <-time.After(2 * time.Second):
		t.Fatal("provider did not start")
	}
	res := httptest.NewRecorder()
	handler.ServeHTTP(res, request("second"))
	if res.Code != 409 {
		t.Fatal("parallel provider dispatch allowed")
	}
	// The deferred release unblocks the first request on all failure paths.
	release()
	select {
	case code := <-done:
		if code != 200 || fake.delivered != 1 {
			t.Fatal("first send failed")
		}
	case <-time.After(2 * time.Second):
		t.Fatal("provider did not finish")
	}
}

func TestMediaAdmissionProviderRejectsMalformedDeclaration(t *testing.T) {
	now := time.Now().Unix()
	policy := MediaAdmissionPolicy{Account: "person-a", Approval: "approved", Recipients: []string{alice}, Starts: now - 1, Expires: now + 600,
		MaxFileBytes: 1000, MaxActiveJobs: 2, JobSeconds: 300}
	fake := &streamProviderFake{}
	handler, err := NewMediaAdmissionProviderHandler(fake, Options{AllowRecipients: []string{alice}}, policy, nil)
	if err != nil {
		t.Fatal(err)
	}
	fingerprint, _ := policy.fingerprint()
	for _, raw := range []string{`{}`, `{"account":"person-a","account":"person-b"}`, `null`, strings.Repeat("x", 16385)} {
		req := httptest.NewRequest("POST", "/v2/preflight", nil)
		req.Header.Set("X-Media-Policy", fingerprint)
		req.Header.Set("X-Media-Declaration", base64.StdEncoding.EncodeToString([]byte(raw)))
		res := httptest.NewRecorder()
		handler.ServeHTTP(res, req)
		if res.Code != 403 {
			t.Fatal("malformed declaration accepted")
		}
	}
	if fake.delivered != 0 {
		t.Fatal("unexpected send")
	}
}

func TestMediaAdmissionProviderPythonIntegration(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			root, err := os.MkdirTemp("/tmp", "adm-")
			if err != nil {
				t.Fatal(err)
			}
			defer os.RemoveAll(root)
			socket := filepath.Join(root, "provider.sock")
			now := time.Now().Unix()
			policy := MediaAdmissionPolicy{Account: account, Approval: "approved", Recipients: []string{alice}, Starts: now - 1, Expires: now + 600,
				MaxFileBytes: 1000000, MaxActiveJobs: 2, JobSeconds: 300, CaptionPrefix: "🤖"}
			t.Setenv("HA_STANDING_MEDIA_KEY", strings.Repeat("42", 32))
			t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", account)
			fake := &streamProviderFake{}
			provider, err := StartMediaAdmissionProvider(socket, fake, Options{AllowRecipients: []string{alice}}, policy, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer provider.server.Close()
			ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
			defer cancel()
			cmd := exec.CommandContext(ctx, "python3", filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "tests/integration/media_admission_provider_fixture.py"), socket)
			raw, _ := json.Marshal(policy)
			cmd.Stdin = bytes.NewReader(raw)
			if output, err := cmd.CombinedOutput(); err != nil {
				t.Fatalf("Python v2 integration: %v %s", err, output)
			}
			if err := provider.Shutdown(ctx); err != nil {
				t.Fatal(err)
			}
			if fake.delivered != 4 || string(fake.uploaded) != "standing service fixture" {
				t.Fatal("wrong send count or payload size")
			}
		})
	}
}

func TestStandingDocumentProvider(t *testing.T) {
	now := time.Now().Truncate(time.Second)
	clock := func() time.Time { return now }
	data := strings.Repeat("p", 679774)
	key := bytes.Repeat([]byte{0x42}, 32)
	for _, account := range []string{"person-a", "person-b", "person-c"} {
		t.Run(account, func(t *testing.T) {
			p := MediaAdmissionPolicy{Account: account, Approval: "fixture", Recipients: []string{alice},
				Starts: now.Unix() - 1, Expires: now.Unix() + 600, MaxFileBytes: 1000000, MaxActiveJobs: 1, JobSeconds: 300}
			if account == "person-c" {
				p.Approval, p.Recipients = "standing_documents_v1", []string{}
			}
			fp, err := p.fingerprint()
			if err != nil {
				t.Fatal(err)
			}
			backend := &streamProviderFake{}
			opts := Options{AllowRecipients: []string{alice}}
			t.Setenv("HA_STANDING_MEDIA_KEY", fmt.Sprintf("%x", key))
			t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-d")
			if _, err := NewMediaAdmissionProviderHandler(backend, opts, p, clock); err == nil {
				t.Fatal("accepted foreign account")
			}
			t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", account)
			if _, err := NewMediaAdmissionProviderHandler(backend, Options{ReadOnly: true}, p, clock); err == nil {
				t.Fatal("accepted read-only worker")
			}
			handler, err := NewMediaAdmissionProviderHandler(backend, opts, p, clock)
			if err != nil {
				t.Fatal(err)
			}
			fields := map[string]any{"account": account, "approval": "intent", "recipient": "31600000092@s.whatsapp.net",
				"filename": "sample.pdf", "mime_type": "application/pdf", "caption": "", "size": len(data),
				"sha256": fmt.Sprintf("%x", sha256.Sum256([]byte(data))), "starts": now.Unix(), "expires": now.Unix() + 300}
			request := func(path string, proof ...string) int {
				raw, _ := json.Marshal(fields)
				grant, err := parseAdmissionGrant(raw)
				if err != nil {
					t.Fatal(err)
				}
				body := ""
				if path == "/v2/send" {
					body = data
				}
				req := httptest.NewRequest("POST", path, strings.NewReader(body))
				req.Header.Set("Content-Type", "application/octet-stream")
				req.Header.Set("X-Media-Declaration", base64.StdEncoding.EncodeToString(raw))
				req.Header.Set("X-Media-Policy", fp)
				req.Header.Set("X-Media-Grant", grant.Fingerprint)
				dispatchID, _ := mediaPlannedMessageID(grant.Fingerprint)
				req.Header.Set("X-Media-Dispatch-ID", dispatchID)
				for _, sig := range proof {
					req.Header.Add("X-Media-Standing", sig)
				}
				res := httptest.NewRecorder()
				handler.ServeHTTP(res, req)
				return res.Code
			}
			raw, _ := json.Marshal(fields)
			grant, _ := parseAdmissionGrant(raw)
			mac := hmac.New(sha256.New, key)
			io.WriteString(mac, "standing-document-v1\n"+fp+"\n"+grant.Fingerprint)
			sig := fmt.Sprintf("%x", mac.Sum(nil))
			for _, path := range []string{"/v2/preflight", "/v2/send"} {
				if request(path) != 403 || request(path, "bad") != 403 || request(path, sig, sig) != 403 {
					t.Fatal("bad standing proof accepted")
				}
				if request(path, sig) != 200 {
					t.Fatal("authorized standing request failed")
				}
			}
			fields["recipient"] = "31600000093@s.whatsapp.net"
			if request("/v2/send", sig) != 403 || backend.delivered != 1 || !bytes.Equal(backend.uploaded, []byte(data)) {
				t.Fatal("standing receipt or isolation mismatch")
			}
		})
	}
}
