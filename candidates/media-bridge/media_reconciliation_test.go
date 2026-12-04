package mcpserver

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

func TestArchiveSendEvidenceExactScope(t *testing.T) {
	now := time.Now().Truncate(time.Second)
	digest := sha256.Sum256([]byte("fixture"))
	for _, account := range []string{"person-a", "person-b"} {
		for _, scenario := range []string{"match", "missing", "incoming", "other-chat", "other-id", "old", "late", "deleted", "edited", "expired", "kind", "bad-ref", "hash", "size", "caption", "filename", "mime", "read-expired", "read-future"} {
			t.Run(account+"/"+scenario, func(t *testing.T) {
				st := interactStore(t)
				original := MediaProviderGrant{Account: account, Approval: "original", Recipient: alice, Filename: "fixture.txt", MIMEType: "text/plain", Caption: "🤖 fixture", Size: 7, SHA256: hex.EncodeToString(digest[:]), StartsAt: now.Add(-2 * time.Hour), ExpiresAt: now.Add(-time.Hour)}
				original.Fingerprint, _ = mediaGrantFingerprint(original)
				grant := ArchiveSendGrant{account, "fresh_read", original, now.Add(-time.Minute), now.Add(time.Minute)}
				verifier, err := newApprovedArchiveSend(account, grant, st, func() time.Time { return now })
				if err != nil {
					t.Fatal(err)
				}
				if _, err := newApprovedArchiveSend("other-account", grant, st, nil); err == nil {
					t.Fatal("account mismatch accepted")
				}
				document := &waE2E.DocumentMessage{FileLength: proto.Uint64(7), FileSHA256: digest[:], FileName: proto.String("fixture.txt"), Mimetype: proto.String("text/plain"), Caption: proto.String("🤖 fixture"), MediaKey: []byte("private-fixture-key")}
				message := store.Message{ChatJID: alice, MessageID: verifier.messageID, FromMe: true, Timestamp: original.StartsAt.Add(time.Minute).Unix(), MediaType: store.MediaDocument}
				switch scenario {
				case "incoming":
					message.FromMe = false
				case "other-chat":
					message.ChatJID = "31600000099@s.whatsapp.net"
				case "other-id":
					message.MessageID = "other_id"
				case "old":
					message.Timestamp = original.StartsAt.Unix() - 1
				case "late":
					message.Timestamp = original.ExpiresAt.Unix() + 1
				case "deleted":
					message.Deleted = true
				case "edited":
					message.EditedAt = now.Unix() - 1
				case "expired":
					message.ExpiresAt = now.Unix()
				case "kind":
					message.MediaType = store.MediaImage
				case "hash":
					document.FileSHA256 = []byte("wrong")
				case "size":
					document.FileLength = proto.Uint64(8)
				case "caption":
					document.Caption = proto.String("changed")
				case "filename":
					document.FileName = proto.String("changed.txt")
				case "mime":
					document.Mimetype = proto.String("application/pdf")
				case "read-expired":
					verifier.clock = func() time.Time { return grant.ReadExpiresAt }
				case "read-future":
					verifier.clock = func() time.Time { return grant.ReadStartsAt.Add(-time.Second) }
				}
				message.MediaRef, err = proto.Marshal(document)
				if err != nil {
					t.Fatal(err)
				}
				if scenario == "bad-ref" {
					message.MediaRef = []byte("invalid")
				}
				if scenario != "missing" {
					if err := st.Save(context.Background(), nil, []store.Message{message}); err != nil {
						t.Fatal(err)
					}
				}
				evidence, err := verifier.Verify(context.Background())
				if scenario != "match" {
					if err == nil || evidence != (ArchiveSendEvidence{}) {
						t.Fatal("unverified archive evidence returned")
					}
					return
				}
				if err != nil || evidence.MessageID != message.MessageID || evidence.Account != account || evidence.GrantFingerprint != original.Fingerprint || evidence.SentAt != message.Timestamp || evidence.ObservedAt != now.Unix() {
					t.Fatal("missing exact evidence", err)
				}
				raw, _ := json.Marshal(evidence)
				if strings.Contains(string(raw), alice) || strings.Contains(string(raw), "private-fixture-key") || strings.Contains(string(raw), "fixture.txt") {
					t.Fatal("private metadata leaked")
				}
				cancelled, cancel := context.WithCancel(context.Background())
				cancel()
				if _, err := verifier.Verify(cancelled); err == nil {
					t.Fatal("cancelled read accepted")
				}
			})
		}
	}
}
