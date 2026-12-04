package mcpserver

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

func TestArchiveReconciliationPythonPrivateRoundTrip(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, missing := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s/missing=%t", account, missing), func(t *testing.T) {
				now := time.Now().Truncate(time.Second)
				accepted := now.Unix() - 600
				policy := MediaAdmissionPolicy{Account: account, Approval: "send_scope", Recipients: []string{alice}, Starts: accepted - 1, Expires: now.Unix() + 600, MaxFileBytes: 1000, MaxActiveJobs: 2, JobSeconds: 300}
				policyFP, _ := policy.fingerprint()
				approval := sha256.Sum256([]byte(policyFP + "\nrequest"))
				digest := sha256.Sum256([]byte("fixture"))
				original := MediaProviderGrant{Account: account, Approval: hex.EncodeToString(approval[:]), Recipient: alice, Filename: "fixture.txt", MIMEType: "text/plain", Caption: "", Size: 7, SHA256: hex.EncodeToString(digest[:]), StartsAt: time.Unix(accepted, 0), ExpiresAt: time.Unix(accepted+300, 0)}
				original.Fingerprint, _ = mediaGrantFingerprint(original)
				grant := ArchiveSendGrant{account, "fresh_read", original, now.Add(-time.Second), now.Add(time.Minute)}
				st := interactStore(t)
				verifier, err := newApprovedArchiveSend(account, grant, st, nil)
				if err != nil {
					t.Fatal(err)
				}
				if !missing {
					ref, _ := proto.Marshal(&waE2E.DocumentMessage{FileLength: proto.Uint64(7), FileSHA256: digest[:], FileName: proto.String("fixture.txt"), Mimetype: proto.String("text/plain"), Caption: proto.String("")})
					message := store.Message{ChatJID: alice, MessageID: verifier.messageID, FromMe: true, Timestamp: accepted + 1, MediaType: store.MediaDocument, MediaRef: ref}
					if err := st.Save(context.Background(), nil, []store.Message{message}); err != nil {
						t.Fatal(err)
					}
				}
				root, err := os.MkdirTemp("/tmp", "rec-")
				if err != nil {
					t.Fatal(err)
				}
				defer os.RemoveAll(root)
				socket := filepath.Join(root, "archive.sock")
				originalJSON := mediaGrantJSON{Account: original.Account, Approval: original.Approval, Recipient: original.Recipient, Filename: original.Filename, MIMEType: original.MIMEType, Caption: original.Caption, Size: original.Size, SHA256: original.SHA256, Starts: original.StartsAt.Unix(), Expires: original.ExpiresAt.Unix()}
				protected, _ := json.Marshal(map[string]any{"version": 1, "job": "media_" + strings.Repeat("a", 32), "approval": grant.Approval, "grant": originalJSON, "read_starts": grant.ReadStartsAt.Unix(), "read_expires": grant.ReadExpiresAt.Unix()})
				if err := os.WriteFile(filepath.Join(root, "archive.json"), protected, 0600); err != nil {
					t.Fatal(err)
				}
				listener, err := StartConfiguredArchiveRead(root, account, st, true)
				if err != nil {
					t.Fatal(err)
				}
				defer listener.server.Close()
				config := map[string]any{"policy": policy, "accepted_at": accepted, "grant_fingerprint": original.Fingerprint, "read_starts": grant.ReadStartsAt.Unix(), "read_expires": grant.ReadExpiresAt.Unix(), "missing": missing,
					"declaration": map[string]any{"request_key": "request", "recipient": alice, "filename": "fixture.txt", "mime_type": "text/plain", "caption": "", "size": 7, "sha256": original.SHA256}}
				raw, _ := json.Marshal(config)
				ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
				defer cancel()
				cmd := exec.CommandContext(ctx, "python3", filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "tests/integration/media_reconciliation_fixture.py"), socket)
				cmd.Stdin = bytes.NewReader(raw)
				if output, err := cmd.CombinedOutput(); err != nil {
					t.Fatalf("private reconciliation: %v %s", err, output)
				}
				if err := listener.Shutdown(ctx); err != nil {
					t.Fatal(err)
				}
			})
		}
	}
}

func TestArchiveReconciliationRequestBoundary(t *testing.T) {
	fingerprint := strings.Repeat("a", 64)
	// No archive is attached: malformed requests must be rejected before lookup.
	verifier := &approvedArchiveSend{grant: ArchiveSendGrant{Approval: "approved", Original: MediaProviderGrant{Fingerprint: fingerprint}}}
	handler := archiveSendHandler(verifier)
	for _, scenario := range []string{"method", "path", "query", "body", "missing-approval", "duplicate-approval", "wrong-grant", "duplicate-grant"} {
		t.Run(scenario, func(t *testing.T) {
			req := httptest.NewRequest("POST", "/archive-send", nil)
			req.Header.Set("X-Archive-Approval", "approved")
			req.Header.Set("X-Media-Grant", fingerprint)
			switch scenario {
			case "method":
				req.Method = "GET"
			case "path":
				req.URL.Path = "/send"
			case "query":
				req.URL.RawQuery = "message_id=other"
			case "body":
				req.ContentLength = 1
			case "missing-approval":
				req.Header.Del("X-Archive-Approval")
			case "duplicate-approval":
				req.Header.Add("X-Archive-Approval", "approved")
			case "wrong-grant":
				req.Header.Set("X-Media-Grant", strings.Repeat("b", 64))
			case "duplicate-grant":
				req.Header.Add("X-Media-Grant", fingerprint)
			}
			res := httptest.NewRecorder()
			handler.ServeHTTP(res, req)
			if res.Code != 403 || !strings.Contains(res.Body.String(), "outcome remains unknown") {
				t.Fatal("boundary bypass")
			}
		})
	}
}
