package mcpserver

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestMaintenanceLegacyPreservesAuthorizationOverTLS(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, mode := range []string{"allowed", "recipient_denied", "read_only", "closed", "lost_finish"} {
			t.Run(account+"/"+mode, func(t *testing.T) {
				var admitted, finished atomic.Int32
				_, path := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
					if r.Header.Get("Authorization") != "Bearer "+strings.Repeat("m", 32) {
						w.WriteHeader(401)
						return
					}
					var value map[string]any
					if json.NewDecoder(r.Body).Decode(&value) != nil {
						w.WriteHeader(400)
						return
					}
					switch value["operation"] {
					case "admit":
						admitted.Add(1)
						if mode == "closed" {
							w.WriteHeader(503)
							return
						}
						maintenanceReply(w, `{"result":{"admitted":true}}`)
					case "finish":
						finished.Add(1)
						if mode == "lost_finish" {
							w.WriteHeader(503)
							return
						}
						maintenanceReply(w, `{"result":{"outcome_recorded":true}}`)
					default:
						w.WriteHeader(400)
					}
				})
				directory := filepath.Dir(path)
				if err := os.Rename(path, filepath.Join(directory, "controller.sock")); err != nil {
					t.Fatal(err)
				}
				config, _ := json.Marshal(map[string]any{"version": 1, "account": account, "participants": map[string]string{"original": strings.Repeat("m", 32)}})
				if err := os.WriteFile(filepath.Join(directory, "participants.json"), config, 0600); err != nil {
					t.Fatal(err)
				}
				backend := &fakeWA{}
				st := interactStore(t)
				opts := Options{AllowRecipients: []string{alice}, ReadOnly: mode == "read_only"}
				if mode == "recipient_denied" {
					opts.AllowRecipients = []string{stranger}
				}
				server, err := NewMaintainedLegacyServer("fixture", backend, st, opts, directory, account)
				if err != nil {
					t.Fatal(err)
				}
				token := strings.Repeat("l", 32)
				httpServer := httptest.NewTLSServer(httpx.RequireBearer(token, Handler(server, HandlerOptions{})))
				defer httpServer.Close()
				hc := httpServer.Client()
				hc.Transport = downloadBearerTransport{hc.Transport, token}
				ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
				defer cancel()
				client, err := mcp.NewClient(&mcp.Implementation{Name: "legacy-fixture"}, nil).Connect(ctx,
					&mcp.StreamableClientTransport{Endpoint: httpServer.URL, HTTPClient: hc, MaxRetries: -1, DisableStandaloneSSE: true}, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer client.Close()
				catalog, err := client.ListTools(ctx, nil)
				if err != nil {
					t.Fatal(err)
				}
				baseline, err := connect(t, &fakeWA{}, st, opts).ListTools(ctx, nil)
				if err != nil {
					t.Fatal(err)
				}
				actualHash, _ := CloudCatalogDigest(catalog.Tools)
				baselineHash, _ := CloudCatalogDigest(baseline.Tools)
				if actualHash != baselineHash || admitted.Load() != 0 {
					t.Fatal("legacy discovery changed")
				}
				result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "mark_read", Arguments: map[string]any{"chat_jid": alice}})
				permitted := mode == "allowed" || mode == "lost_finish"
				if permitted {
					if err != nil || result == nil || result.IsError || len(backend.sent) != 1 || admitted.Load() != 1 || finished.Load() != 1 {
						t.Fatal("authorized operation lost or repeated", err)
					}
				} else {
					if err == nil && (result == nil || !result.IsError) {
						t.Fatal("denied operation accepted")
					}
					if len(backend.sent) != 0 {
						t.Fatal("authorization bypass")
					}
					if mode == "closed" && finished.Load() != 0 {
						t.Fatal("unconfirmed admission cleared")
					}
				}
			})
		}
	}
}
func TestMaintenanceLegacyMissingConfigurationDoesNotFallback(t *testing.T) {
	if server, err := NewMaintainedLegacyServer("fixture", nil, nil, Options{}, filepath.Join(t.TempDir(), "missing"), "person-a"); err == nil || server != nil {
		t.Fatal("invalid configured legacy route constructed")
	}
	st := interactStore(t)
	server, err := NewMaintainedLegacyServer("fixture", &fakeWA{}, st, Options{}, "", "")
	if err != nil || server == nil {
		t.Fatal("default legacy construction changed")
	}
}
