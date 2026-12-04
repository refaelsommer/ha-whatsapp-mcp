// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"encoding/pem"
	"errors"
	"log/slog"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
)

// Only this synthetic provider delivers bytes into the opposite fixture archive.
// The client still traverses the actual TLS/MCP/preflight/query handlers.
type probeFixtureWA struct {
	*fakeWA
	destination     *store.Store
	self, recipient string
	lost            bool
	sends           atomic.Int32
}

func (f *probeFixtureWA) SendText(ctx context.Context, recipient, text string, quoted *store.Message) (store.Message, error) {
	if recipient != f.recipient || quoted == nil || quoted.MessageID != "probe-quote" {
		return store.Message{}, errors.New("unexpected fixture dispatch")
	}
	f.sends.Add(1)
	message := store.Message{ChatJID: f.self, SenderJID: f.self, MessageID: "probe-receipt", Timestamp: time.Now().Unix(), Text: text, FromMe: false}
	if err := f.destination.Save(ctx, nil, []store.Message{message}); err != nil {
		return store.Message{}, err
	}
	if f.lost {
		return store.Message{}, errors.New("fixture lost confirmation")
	}
	message.ChatJID = recipient
	message.FromMe = true
	return message, nil
}

func TestDirectDeliveryProbeCLIOverPairedTLS(t *testing.T) {
	repo := os.Getenv("CLOUD_READ_TEST_REPO")
	if repo == "" {
		t.Fatal("CLOUD_READ_TEST_REPO required")
	}
	t.Setenv("HA_DOT_CLOUD_WRITE_PREFLIGHT", "true")
	t.Setenv("HA_DOT_CLOUD_READ_IDENTITY", "true")
	aliasRegistry(t, alice)
	for _, direction := range []string{"person-a", "person-b"} {
		for _, mode := range []string{"success", "lost_confirmation", "receiver_auth"} {
			lost := mode == "lost_confirmation"
			label := direction + "/" + mode
			t.Run(label, func(t *testing.T) {
				senderID, receiverID := alice, "31600000002@s.whatsapp.net"
				receiverAccount := "person-b"
				if direction == "person-b" {
					senderID, receiverID = receiverID, senderID
					receiverAccount = "person-a"
				}
				source, destination := storetest.New(t), storetest.New(t)
				now := time.Now().UTC().Truncate(time.Second)
				if err := source.Save(context.Background(), []store.Chat{{JID: receiverID, Name: "Receiver fixture"}}, []store.Message{
					{ChatJID: receiverID, SenderJID: receiverID, MessageID: "probe-quote", Timestamp: now.Add(-time.Minute).Unix(), Text: "Approved fixture quote"},
				}); err != nil {
					t.Fatal(err)
				}
				if err := destination.Save(context.Background(), []store.Chat{{JID: senderID, Name: "Sender fixture"}}, nil); err != nil {
					t.Fatal(err)
				}
				sender := &probeFixtureWA{fakeWA: &fakeWA{}, destination: destination, self: senderID, recipient: receiverID, lost: lost}
				connections := map[string]any{}
				for _, side := range []string{"sender", "receiver"} {
					var wa WhatsApp = sender
					st := source
					opts := Options{AllowRecipients: []string{receiverID}, Logger: slog.New(slog.DiscardHandler)}
					if side == "receiver" {
						wa = &fakeWA{}
						st = destination
						opts = Options{ReadOnly: true, Logger: slog.New(slog.DiscardHandler)}
					}
					server, err := New("direct-probe-fixture", wa, st, opts)
					if err != nil {
						t.Fatal(err)
					}
					token := strings.Repeat(side, 8)
					endpoint := httptest.NewTLSServer(httpx.RequireBearer(token, Handler(server, HandlerOptions{})))
					t.Cleanup(endpoint.Close)
					cert := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: endpoint.Certificate().Raw})
					connections[side] = map[string]string{"url": endpoint.URL + "/mcp", "token": token, "ca_pem": string(cert)}
				}
				start, end := now.Add(-time.Second).Format(time.RFC3339), now.Add(time.Minute).Format(time.RFC3339)
				config := map[string]any{
					"write_grant":     map[string]any{"account_id": direction, "approval_id": "probe-approved", "chat_ref": receiverID, "canonical_jid": receiverID, "text": "🤖 Cloud direct probe " + strings.Repeat("a", 32), "reply_to": "probe-quote", "starts_at": start, "expires_at": end, "enabled": true},
					"read_scope":      map[string]any{"account_id": receiverAccount, "chat_ref": senderID, "canonical_jid": senderID, "since": start, "until": end, "expires_at": end, "enabled": true},
					"sender_self_jid": senderID, "receiver_self_jid": receiverID, "sender_connection": connections["sender"], "receiver_connection": connections["receiver"], "request_key": "same-request",
				}
				ledger := filepath.Join(t.TempDir(), "ledger")
				var first map[string]any
				for attempt := 0; attempt < 2; attempt++ {
					connection := connections["receiver"].(map[string]string)
					connection["token"] = strings.Repeat("receiver", 8)
					if mode == "receiver_auth" && attempt == 0 {
						connection["token"] = strings.Repeat("x", 32)
					}
					encoded, err := json.Marshal(config)
					if err != nil {
						t.Fatal(err)
					}
					ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
					cmd := exec.CommandContext(ctx, "python3", filepath.Join(repo, "scripts/direct_delivery_probe.py"), "--ledger-directory", ledger)
					cmd.Stdin = strings.NewReader(string(encoded))
					output, runErr := cmd.CombinedOutput()
					cancel()
					var report map[string]any
					if json.Unmarshal(output, &report) != nil {
						t.Fatal("probe did not return a JSON report")
					}
					if lost {
						var exit *exec.ExitError
						if !errors.As(runErr, &exit) || exit.ExitCode() != 2 || report["result"] != "unknown_outcome" {
							t.Fatalf("uncertain probe not retained: %s", output)
						}
					} else if mode == "receiver_auth" && attempt == 0 {
						var exit *exec.ExitError
						if !errors.As(runErr, &exit) || exit.ExitCode() != 2 || report["result"] != "observation_unavailable" || report["direct_delivery_observed"] != false {
							t.Fatal("receiver auth failure did not stop observation")
						}
					} else if runErr != nil || report["result"] != "direct_delivery_observed" || report["direct_delivery_observed"] != true {
						t.Fatalf("probe failed: %s", output)
					}
					for _, field := range []string{"owner_invocation_verified", "slack_wake_verified", "dot_cloud_execution_verified", "reply_verified"} {
						if report[field] != false {
							t.Fatal("direct probe fabricated independent evidence")
						}
					}
					if attempt == 0 {
						first = report
					} else if report["send_job"] != first["send_job"] || report["receipt"] != first["receipt"] {
						t.Fatal("retry changed send identity")
					}
				}
				if sender.sends.Load() != 1 {
					t.Fatal("CLI retry dispatched another message")
				}
			})
		}
	}
}
