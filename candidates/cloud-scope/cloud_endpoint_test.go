// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
)

func TestCloudEndpointOverRealTunnel(t *testing.T) {
	runDirectTunnelTransport(t, func(account, token string, wa WhatsApp, st *store.Store, opts Options) (http.Handler, error) {
		now := time.Now()
		destination, _ := json.Marshal(alice)
		grants := []CloudGrant{}
		for _, name := range []string{"send_message", "send_poll", "send_media", "forward_message", "list_messages"} {
			field := "recipient"
			if name == "list_messages" {
				field = "chat_jid"
			}
			arguments := map[string][]json.RawMessage{field: {destination}}
			if name == "forward_message" {
				arguments["from_chat_jid"] = []json.RawMessage{destination}
			}
			grants = append(grants, CloudGrant{Tool: name, StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour), Arguments: arguments})
		}
		return NewCloudEndpoint("scoped-tunnel-"+account, wa, st, opts, token, strings.Repeat("l", 32), grants, nil)
	})
}

func TestCloudEndpointCredentialAndSessionIsolation(t *testing.T) {
	ctx := context.Background()
	now := time.Now()
	grants := []CloudGrant{{Tool: "connection_status", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour)}}
	legacyToken := strings.Repeat("l", 32)
	tokens := map[string]string{"a": strings.Repeat("a", 32), "b": strings.Repeat("b", 32)}
	mux := http.NewServeMux()
	backend := &fakeWA{}
	st := storetest.New(t)
	opts := Options{ReadOnly: true, Logger: slog.New(slog.DiscardHandler)}
	legacy, err := New("legacy-fixture", backend, st, opts)
	if err != nil {
		t.Fatal(err)
	}
	mux.Handle("/legacy/mcp", httpx.RequireBearer(legacyToken, Handler(legacy, HandlerOptions{})))
	for account, token := range tokens {
		// Each endpoint captures its own backend, policy and MCP session store.
		accountStore := storetest.New(t)
		catalogSession := connect(t, &fakeWA{}, accountStore, opts)
		catalog, err := catalogSession.ListTools(ctx, nil)
		if err != nil {
			t.Fatal(err)
		}
		digest, err := CloudCatalogDigest(catalog.Tools)
		if err != nil {
			t.Fatal(err)
		}
		manifest := CloudManifest{Version: 1, Account: "person-" + account, ApprovalID: "synthetic-endpoint", BackendRevision: strings.Repeat("a", 40), CatalogSHA256: digest,
			Grants: []CloudManifestGrant{{Tool: grants[0].Tool, StartsAt: grants[0].StartsAt, ExpiresAt: grants[0].ExpiresAt, ArgumentScope: "all_arguments"}}}
		data, err := json.Marshal(manifest)
		if err != nil {
			t.Fatal(err)
		}
		handler, err := NewApprovedCloudEndpoint("cloud-"+account, &fakeWA{}, accountStore, opts, token, legacyToken, "person-"+account, manifest.BackendRevision, data, func() time.Time { return now })
		if err != nil {
			t.Fatal(err)
		}
		mux.Handle("/"+account+"/mcp", handler)
		if rejected, err := NewApprovedCloudEndpoint("fixture", &fakeWA{}, accountStore, opts, token, legacyToken, "person-wrong", manifest.BackendRevision, data, nil); err == nil || rejected != nil {
			t.Fatal("manifest from another account returned a handler")
		}
	}
	server := httptest.NewTLSServer(mux)
	t.Cleanup(server.Close)
	client := server.Client()
	client.Timeout = 5 * time.Second
	post := func(path, token, session, method string) (int, string, []byte) {
		t.Helper()
		params := map[string]any{}
		if method == "initialize" {
			params = map[string]any{"protocolVersion": "2025-03-26", "capabilities": map[string]any{}, "clientInfo": map[string]any{"name": "scope-isolation", "version": "1"}}
		}
		raw, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
		req, err := http.NewRequestWithContext(ctx, http.MethodPost, server.URL+path, strings.NewReader(string(raw)))
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Accept", "application/json, text/event-stream")
		if token != "" {
			req.Header.Set("Authorization", "Bearer "+token)
		}
		if session != "" {
			req.Header.Set("Mcp-Session-Id", session)
			req.Header.Set("MCP-Protocol-Version", "2025-03-26")
		}
		response, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer response.Body.Close()
		body, err := io.ReadAll(response.Body)
		if err != nil {
			t.Fatal(err)
		}
		return response.StatusCode, response.Header.Get("Mcp-Session-Id"), body
	}
	for path, wrongTokens := range map[string][]string{
		"/a/mcp":      {"", legacyToken, tokens["b"]},
		"/b/mcp":      {"", legacyToken, tokens["a"]},
		"/legacy/mcp": {tokens["a"], tokens["b"]},
	} {
		for _, token := range wrongTokens {
			status, _, _ := post(path, token, "", "initialize")
			if status != http.StatusUnauthorized {
				t.Fatalf("credential boundary failed for %s: %d", path, status)
			}
		}
	}
	sessions := map[string]string{}
	for account, token := range tokens {
		status, session, _ := post("/"+account+"/mcp", token, "", "initialize")
		if status != 200 || session == "" {
			t.Fatal("missing authenticated cloud session")
		}
		sessions[account] = session
		status, _, body := post("/"+account+"/mcp", token, session, "tools/list")
		if status != 200 || !strings.Contains(string(body), "connection_status") || strings.Contains(string(body), "list_messages") {
			t.Fatal("cloud discovery scope changed")
		}
	}
	for account, token := range tokens {
		other := "a"
		if account == "a" {
			other = "b"
		}
		status, _, _ := post("/"+account+"/mcp", token, sessions[other], "tools/list")
		if status != http.StatusNotFound {
			t.Fatalf("cross-account session was accepted: %d", status)
		}
		status, _, _ = post("/legacy/mcp", legacyToken, sessions[account], "tools/list")
		if status != http.StatusNotFound {
			t.Fatalf("cloud session entered legacy endpoint: %d", status)
		}
	}
	status, legacySession, _ := post("/legacy/mcp", legacyToken, "", "initialize")
	if status != 200 {
		t.Fatal("legacy initialization changed")
	}
	status, _, body := post("/legacy/mcp", legacyToken, legacySession, "tools/list")
	if status != 200 || !strings.Contains(string(body), "list_messages") {
		t.Fatal("legacy tool catalog changed")
	}
}

func TestCloudEndpointRejectsInvalidCredentials(t *testing.T) {
	legacy := strings.Repeat("l", 32)
	for _, token := range []string{"", legacy, "short", strings.Repeat("a", 32) + "\n"} {
		handler, err := NewCloudEndpoint("fixture", &fakeWA{}, storetest.New(t), Options{}, token, legacy, nil, nil)
		if err == nil || handler != nil {
			t.Fatal("invalid credentials accepted")
		}
		if strings.Contains(err.Error(), legacy) {
			t.Fatal("credential echoed in error")
		}
	}
}
