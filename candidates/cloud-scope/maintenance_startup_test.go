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

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestMaintenanceManagedCloudStartup(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			var admissions, finishes atomic.Int32
			var closed atomic.Bool
			_, socketPath := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
				var value map[string]any
				if json.NewDecoder(r.Body).Decode(&value) != nil {
					t.Error("invalid IPC body")
					w.WriteHeader(400)
					return
				}
				switch value["operation"] {
				case "admit":
					admissions.Add(1)
					if closed.Load() {
						w.WriteHeader(503)
						return
					}
					if value["kind"] != "original_call" {
						t.Error("wrong maintenance kind")
					}
					maintenanceReply(w, `{"result":{"admitted":true}}`)
				case "finish":
					finishes.Add(1)
					maintenanceReply(w, `{"result":{"outcome_recorded":true}}`)
				default:
					w.WriteHeader(400)
				}
			})
			maintenanceRoot := filepath.Dir(socketPath)
			if err := os.Rename(socketPath, filepath.Join(maintenanceRoot, "controller.sock")); err != nil {
				t.Fatal(err)
			}
			config, _ := json.Marshal(map[string]any{"version": 1, "account": account, "participants": map[string]string{"original": strings.Repeat("m", 32)}})
			if err := os.WriteFile(filepath.Join(maintenanceRoot, "participants.json"), config, 0600); err != nil {
				t.Fatal(err)
			}
			directory := t.TempDir()
			os.Chmod(directory, 0700)
			st := storetest.New(t)
			opts := Options{ReadOnly: true}
			catalog, err := connect(t, &fakeWA{}, st, opts).ListTools(context.Background(), nil)
			if err != nil {
				t.Fatal(err)
			}
			digest, err := CloudCatalogDigest(catalog.Tools)
			if err != nil {
				t.Fatal(err)
			}
			revision := strings.Repeat("a", 40)
			now := time.Now()
			manifest := CloudManifest{Version: 1, Account: account, ApprovalID: "maintenance_fixture", BackendRevision: revision, CatalogSHA256: digest,
				Grants: []CloudManifestGrant{{Tool: "connection_status", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), ArgumentScope: "all_arguments"}}}
			raw, _ := json.Marshal(manifest)
			token := strings.Repeat("c", 32)
			if err := os.WriteFile(filepath.Join(directory, "policy.json"), raw, 0600); err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(directory, "token"), []byte(token), 0600); err != nil {
				t.Fatal(err)
			}
			cfg := CloudStartup{Enabled: true, Directory: directory, Account: account, BuildRevision: revision, MaintenanceDirectory: maintenanceRoot}
			mux := http.NewServeMux()
			jobs, err := MountManagedCloudEndpoint(mux, cfg, "fixture", &fakeWA{}, st, opts, strings.Repeat("l", 32))
			if err != nil || jobs != nil {
				t.Fatal("managed startup failed", err)
			}
			server := httptest.NewTLSServer(mux)
			defer server.Close()
			hc := server.Client()
			hc.Transport = downloadBearerTransport{hc.Transport, token}
			ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
			defer cancel()
			transport := &mcp.StreamableClientTransport{Endpoint: server.URL + "/cloud/mcp", HTTPClient: hc, MaxRetries: -1, DisableStandaloneSSE: true}
			client, err := mcp.NewClient(&mcp.Implementation{Name: "fixture"}, nil).Connect(ctx, transport, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			if _, err := client.ListTools(ctx, nil); err != nil {
				t.Fatal(err)
			}
			if admissions.Load() != 0 {
				t.Fatal("discovery enrolled work")
			}
			result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "connection_status", Arguments: map[string]any{}})
			if err != nil || result.IsError || admissions.Load() != 1 || finishes.Load() != 1 {
				t.Fatal("configured call not accounted", err)
			}
			result, err = client.CallTool(ctx, &mcp.CallToolParams{Name: "list_chats", Arguments: map[string]any{}})
			if err != nil || !result.IsError || admissions.Load() != 1 {
				t.Fatal("scope ordering lost")
			}
			closed.Store(true)
			result, err = client.CallTool(ctx, &mcp.CallToolParams{Name: "connection_status", Arguments: map[string]any{}})
			if err != nil || !result.IsError || admissions.Load() != 2 || finishes.Load() != 1 {
				t.Fatal("unavailable admission not denied")
			}
			cfg.MaintenanceDirectory = filepath.Join(maintenanceRoot, "missing")
			invalid := http.NewServeMux()
			if _, err := MountManagedCloudEndpoint(invalid, cfg, "fixture", nil, nil, opts, strings.Repeat("l", 32)); err == nil {
				t.Fatal("missing requested config accepted")
			}
			recorder := httptest.NewRecorder()
			invalid.ServeHTTP(recorder, httptest.NewRequest("GET", "http://fixture/cloud/mcp", nil))
			if recorder.Code != 404 {
				t.Fatal("failed startup mounted route")
			}
		})
	}
}
