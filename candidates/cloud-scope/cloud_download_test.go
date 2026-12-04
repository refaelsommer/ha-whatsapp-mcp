package mcpserver

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type downloadBearerTransport struct {
	base  http.RoundTripper
	token string
}

func (t downloadBearerTransport) RoundTrip(request *http.Request) (*http.Response, error) {
	copy := request.Clone(request.Context())
	copy.Header.Set("Authorization", "Bearer "+t.token)
	return t.base.RoundTrip(copy)
}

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

			// Configured factory attaches the separate download participant
			// before exposing a handler. An unavailable controller must prevent
			// a job from fetching, even though catalog construction succeeds.
			originalParticipant, _ := newMaintenanceClient(filepath.Join(t.TempDir(), "controller.sock"), strings.Repeat("o", 32))
			downloadParticipant, _ := newMaintenanceClient(filepath.Join(t.TempDir(), "controller.sock"), strings.Repeat("d", 32))
			protectedRaw, _ := json.Marshal(manifest)
			_, tracked, err := newApprovedCloudEndpointWithMaintenance("fixture", backend, st, opts, cloudToken, legacyToken,
				account, manifest.BackendRevision, protectedRaw, nil, "", &grant,
				map[string]*maintenanceClient{"original": originalParticipant, "download": downloadParticipant})
			if err != nil || tracked == nil || tracked.maintenance != downloadParticipant {
				t.Fatal("download participant not attached", err)
			}
			if _, err := tracked.Begin(account, "maintenance_fixture"); err == nil {
				t.Fatal("download dispatched without controller")
			}
			if tracked.state != "interrupted" || backend.download.calls != 0 {
				t.Fatal("unconfirmed download admission was not retained")
			}
			tracked.Shutdown(ctx)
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
			// Exercise the authorized endpoint using the real SDK over TLS.
			fixture := bytes.Repeat([]byte("download fixture"), 22000)
			backend.download.data = fixture
			grant.MaxBytes = 1000000
			if err := st.Save(ctx, nil, []store.Message{{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("fixture-reference")}}); err != nil {
				t.Fatal(err)
			}
			manifest.Grants = nil
			for _, name := range []string{"media_download_begin", "media_download_status", "media_download_chunk", "media_download_release"} {
				manifest.Grants = append(manifest.Grants, CloudManifestGrant{Tool: name, StartsAt: grant.StartsAt, ExpiresAt: grant.ExpiresAt, ArgumentScope: "all_arguments"})
			}
			// Start through protected files, not just the endpoint constructor.
			cloudDir, downloadDir := t.TempDir(), t.TempDir()
			for _, directory := range []string{cloudDir, downloadDir} {
				if err := os.Chmod(directory, 0700); err != nil {
					t.Fatal(err)
				}
			}
			manifest.CatalogSHA256 = extended
			policyRaw, _ := json.Marshal(manifest)
			downloadRaw, _ := json.Marshal(map[string]any{"version": 1, "grant": grant})
			for path, data := range map[string][]byte{filepath.Join(cloudDir, "token"): []byte(cloudToken), filepath.Join(cloudDir, "policy.json"): policyRaw, filepath.Join(downloadDir, "download.json"): downloadRaw} {
				if err := os.WriteFile(path, data, 0600); err != nil {
					t.Fatal(err)
				}
			}
			cfg := CloudStartup{Enabled: true, Directory: cloudDir, Account: account, BuildRevision: manifest.BackendRevision, DownloadDirectory: downloadDir}
			if err := MountCloudEndpoint(http.NewServeMux(), cfg, "fixture", backend, st, opts, legacyToken); err == nil {
				t.Fatal("unmanaged download ownership accepted")
			}
			invalid := cfg
			invalid.DownloadDirectory = filepath.Join(downloadDir, "missing")
			invalidMux := http.NewServeMux()
			invalidMux.HandleFunc("/legacy", func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("unchanged")) })
			if _, err := MountManagedCloudEndpoint(invalidMux, invalid, "fixture", backend, st, opts, legacyToken); err == nil {
				t.Fatal("missing download config accepted")
			}
			recorder := httptest.NewRecorder()
			invalidMux.ServeHTTP(recorder, httptest.NewRequest("GET", "/cloud/mcp", nil))
			if recorder.Code != 404 {
				t.Fatal("failed startup exposed cloud route")
			}
			recorder = httptest.NewRecorder()
			invalidMux.ServeHTTP(recorder, httptest.NewRequest("GET", "/legacy", nil))
			if recorder.Body.String() != "unchanged" {
				t.Fatal("failed startup changed legacy")
			}
			disabled := invalid
			disabled.Enabled = false
			if manager, err := MountManagedCloudEndpoint(http.NewServeMux(), disabled, "fixture", nil, nil, Options{}, ""); err != nil || manager != nil {
				t.Fatal("disabled startup performed work")
			}
			fullHandler := http.NewServeMux()
			fullJobs, err := MountManagedCloudEndpoint(fullHandler, cfg, "fixture", backend, st, opts, legacyToken)
			if err != nil || fullJobs == nil {
				t.Fatal("managed startup failed", err)
			}
			defer fullJobs.Shutdown(ctx)
			fullServer := httptest.NewTLSServer(fullHandler)
			defer fullServer.Close()
			httpClient := fullServer.Client()
			httpClient.Transport = downloadBearerTransport{httpClient.Transport, cloudToken}
			transport := &mcp.StreamableClientTransport{Endpoint: fullServer.URL + "/cloud/mcp", HTTPClient: httpClient, MaxRetries: -1, DisableStandaloneSSE: true}
			callCtx, cancel := context.WithTimeout(ctx, 10*time.Second)
			defer cancel()
			client, err := mcp.NewClient(&mcp.Implementation{Name: "download-https-fixture"}, nil).Connect(callCtx, transport, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			catalog, err := client.ListTools(callCtx, nil)
			if err != nil || len(catalog.Tools) != 4 {
				t.Fatal("HTTPS discovery failed")
			}
			invoke := func(name string, args map[string]any) map[string]any {
				t.Helper()
				result, err := client.CallTool(callCtx, &mcp.CallToolParams{Name: name, Arguments: args})
				if err != nil || result.IsError {
					t.Fatalf("HTTPS %s failed: %v", name, err)
				}
				encoded, _ := json.Marshal(result.StructuredContent)
				var out map[string]any
				if json.Unmarshal(encoded, &out) != nil {
					t.Fatal("bad structured result")
				}
				return out
			}
			job := invoke("media_download_begin", map[string]any{"request_key": "https_fixture"})["job"].(string)
			var ready map[string]any
			for {
				ready = invoke("media_download_status", map[string]any{"job": job})
				if ready["state"] != "queued" {
					break
				}
				select {
				case <-callCtx.Done():
					t.Fatal("HTTPS download timed out")
				case <-time.After(time.Millisecond):
				}
			}
			if ready["state"] != "ready" {
				t.Fatal("HTTPS job failed")
			}
			if invoke("media_download_begin", map[string]any{"request_key": "https_fixture"})["job"] != job {
				t.Fatal("HTTPS begin retry duplicated job")
			}
			var output []byte
			for offset := 0; ; {
				args := map[string]any{"job": job, "offset": offset, "limit": 262144}
				chunk := invoke("media_download_chunk", args)
				retry := invoke("media_download_chunk", args)
				if chunk["data_base64"] != retry["data_base64"] {
					t.Fatal("HTTPS chunk retry mismatch")
				}
				data, err := base64.StdEncoding.DecodeString(chunk["data_base64"].(string))
				if err != nil || chunk["sha256"] != fmt.Sprintf("%x", sha256.Sum256(data)) {
					t.Fatal("HTTPS chunk integrity")
				}
				output = append(output, data...)
				offset = int(chunk["next_offset"].(float64))
				if chunk["eof"] == true {
					break
				}
			}
			metadata := ready["metadata"].(map[string]any)
			if !bytes.Equal(output, fixture) || metadata["size"] != float64(len(output)) || metadata["sha256"] != fmt.Sprintf("%x", sha256.Sum256(output)) {
				t.Fatal("HTTPS full-file integrity")
			}
			for i := 0; i < 2; i++ {
				if invoke("media_download_release", map[string]any{"job": job})["state"] != "released" {
					t.Fatal("HTTPS release failed")
				}
			}
			if _, err := backend.download.file.Stat(); err == nil {
				t.Fatal("HTTPS release retained descriptor")
			}
			if backend.download.calls != 1 {
				t.Fatal("HTTPS retry fetched twice")
			}
			if digest(nil) != baseline {
				t.Fatal("legacy/default catalog changed")
			}
		})
	}
}
