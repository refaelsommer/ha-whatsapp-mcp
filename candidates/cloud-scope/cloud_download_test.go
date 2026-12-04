package mcpserver

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type cloudDownloadBackend struct {
	fakeWA
	download *downloadFake
}

func (b *cloudDownloadBackend) OpenMedia(ctx context.Context, m store.Message, limit int64) (wa.Media, *os.File, error) {
	return b.download.OpenMedia(ctx, m, limit)
}

func TestCloudDownloadAuthorizationAndCatalog(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx := context.Background()
			now := time.Now()
			st := interactStore(t)
			backend := &cloudDownloadBackend{download: &downloadFake{data: []byte("fixture"), directory: t.TempDir()}}
			opts := Options{ReadOnly: true}
			grant := DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
			source, err := NewApprovedMediaDownload(account, grant, backend, st, nil)
			if err != nil {
				t.Fatal(err)
			}
			jobs, _ := NewDownloadJobs(source)
			defer jobs.Shutdown(ctx)
			digest := func(downloads *DownloadJobs) string {
				t.Helper()
				server, err := New("fixture", backend, st, opts)
				if err != nil {
					t.Fatal(err)
				}
				RegisterDownloadJobTools(server, downloads)
				a, b := mcp.NewInMemoryTransports()
				ss, err := server.Connect(ctx, a, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer ss.Close()
				client, err := mcp.NewClient(&mcp.Implementation{Name: "fixture"}, nil).Connect(ctx, b, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer client.Close()
				catalog, err := client.ListTools(ctx, nil)
				if err != nil {
					t.Fatal(err)
				}
				hash, err := CloudCatalogDigest(catalog.Tools)
				if err != nil {
					t.Fatal(err)
				}
				return hash
			}
			baseline, extended := digest(nil), digest(jobs)
			if baseline == extended {
				t.Fatal("unchanged catalog")
			}
			manifest := CloudManifest{Version: 1, Account: account, ApprovalID: "fixture", BackendRevision: strings.Repeat("a", 40), CatalogSHA256: extended, Grants: []CloudManifestGrant{{Tool: "media_download_status", StartsAt: grant.StartsAt, ExpiresAt: grant.ExpiresAt, ArgumentScope: "all_arguments"}}}
			cloudToken, legacyToken := strings.Repeat("c", 32), strings.Repeat("l", 32)
			construct := func(hash string, g *DownloadGrant) (http.Handler, *DownloadJobs, error) {
				manifest.CatalogSHA256 = hash
				raw, _ := json.Marshal(manifest)
				return NewApprovedCloudEndpointWithDownloads("fixture", backend, st, opts, cloudToken, legacyToken, account, manifest.BackendRevision, raw, nil, "", g)
			}
			if handler, _, err := construct(baseline, &grant); err == nil || handler != nil {
				t.Fatal("stale catalog accepted")
			}
			wrong := grant
			wrong.Account = "other"
			if handler, _, err := construct(extended, &wrong); err == nil || handler != nil {
				t.Fatal("wrong account grant accepted")
			}
			handler, owned, err := construct(extended, &grant)
			if err != nil {
				t.Fatal(err)
			}
			defer owned.Shutdown(ctx)
			server := httptest.NewTLSServer(handler)
			defer server.Close()
			post := func(token, session, method string, params any) (int, string, string) {
				t.Helper()
				raw, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
				request, _ := http.NewRequest("POST", server.URL, strings.NewReader(string(raw)))
				request.Header.Set("Content-Type", "application/json")
				request.Header.Set("Accept", "application/json, text/event-stream")
				if token != "" {
					request.Header.Set("Authorization", "Bearer "+token)
				}
				if session != "" {
					request.Header.Set("Mcp-Session-Id", session)
					request.Header.Set("MCP-Protocol-Version", "2025-03-26")
				}
				response, err := server.Client().Do(request)
				if err != nil {
					t.Fatal(err)
				}
				defer response.Body.Close()
				body, _ := io.ReadAll(response.Body)
				return response.StatusCode, response.Header.Get("Mcp-Session-Id"), string(body)
			}
			init := map[string]any{"protocolVersion": "2025-03-26", "capabilities": map[string]any{}, "clientInfo": map[string]any{"name": "fixture", "version": "1"}}
			for _, token := range []string{"", legacyToken, strings.Repeat("x", 32)} {
				if status, _, _ := post(token, "", "initialize", init); status != 401 {
					t.Fatal("credential accepted")
				}
			}
			status, session, _ := post(cloudToken, "", "initialize", init)
			if status != 200 || session == "" {
				t.Fatal("initialization")
			}
			status, _, body := post(cloudToken, session, "tools/list", map[string]any{})
			if status != 200 || !strings.Contains(body, "media_download_status") || strings.Contains(body, "media_download_begin") || strings.Contains(body, "recent_messages") {
				t.Fatal("grant discovery escaped scope")
			}
			_, _, body = post(cloudToken, session, "tools/call", map[string]any{"name": "media_download_begin", "arguments": map[string]any{"request_key": "fixture"}})
			if !strings.Contains(body, "outside the approved cloud scope") {
				t.Fatal("ungranted begin was not denied")
			}
			if backend.download.calls != 0 {
				t.Fatal("unauthorized backend fetch")
			}
			if digest(nil) != baseline {
				t.Fatal("legacy/default catalog changed")
			}
		})
	}
}
