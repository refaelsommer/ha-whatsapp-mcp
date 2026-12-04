// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
)

func TestCloudStartupDisabledAndInvalidPreserveLegacy(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/legacy", func(w http.ResponseWriter, r *http.Request) { w.Write([]byte("legacy fixture")) })
	if err := MountCloudEndpoint(mux, CloudStartup{}, "fixture", nil, nil, Options{}, ""); err != nil {
		t.Fatal("disabled startup touched backend")
	}
	if err := MountCloudEndpoint(mux, CloudStartup{Enabled: true, Directory: filepath.Join(t.TempDir(), "missing")}, "fixture", nil, nil, Options{}, ""); err == nil {
		t.Fatal("missing protected files accepted")
	}
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest("GET", "http://127.0.0.1/legacy", nil))
	if recorder.Code != 200 || recorder.Body.String() != "legacy fixture" {
		t.Fatal("legacy route changed")
	}
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, httptest.NewRequest("GET", "http://127.0.0.1/cloud/mcp", nil))
	if recorder.Code != 404 {
		t.Fatal("disabled/invalid cloud route exposed")
	}
}

func TestCloudStartupProtectedManifestAndCredentialFiles(t *testing.T) {
	directory := t.TempDir()
	if err := os.Chmod(directory, 0700); err != nil {
		t.Fatal(err)
	}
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
	manifest := CloudManifest{Version: 1, Account: "person-a", ApprovalID: "startup-fixture", BackendRevision: revision, CatalogSHA256: digest,
		Grants: []CloudManifestGrant{{Tool: "connection_status", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour), ArgumentScope: "all_arguments"}}}
	data, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	token := strings.Repeat("c", 32)
	legacy := strings.Repeat("l", 32)
	if err := os.WriteFile(filepath.Join(directory, "token"), []byte(token+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(directory, "policy.json"), data, 0600); err != nil {
		t.Fatal(err)
	}
	cfg := CloudStartup{Enabled: true, Directory: directory, Account: "person-a", BuildRevision: revision}
	mux := http.NewServeMux()
	if err := MountCloudEndpoint(mux, cfg, "fixture", &fakeWA{}, st, opts, legacy); err != nil {
		t.Fatal(err)
	}
	request := httptest.NewRequest("POST", "http://127.0.0.1/cloud/mcp", strings.NewReader(`{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"fixture","version":"1"}}}`))
	request.Header.Set("Authorization", "Bearer "+token)
	request.Header.Set("Accept", "application/json, text/event-stream")
	request.Header.Set("Content-Type", "application/json")
	response := httptest.NewRecorder()
	mux.ServeHTTP(response, request)
	if response.Code != 200 || !strings.Contains(response.Body.String(), "protocolVersion") {
		t.Fatal("approved startup did not expose MCP")
	}
	// Missing compiled build identity cannot activate even with valid files.
	invalid := cfg
	invalid.BuildRevision = ""
	if err := MountCloudEndpoint(http.NewServeMux(), invalid, "fixture", &fakeWA{}, st, opts, legacy); err == nil {
		t.Fatal("missing build identity accepted")
	}
	for _, path := range []string{filepath.Join(directory, "token"), filepath.Join(directory, "policy.json"), directory} {
		original := os.FileMode(0600)
		if path == directory {
			original = 0700
		}
		if err := os.Chmod(path, original|0040); err != nil {
			t.Fatal(err)
		}
		if err := MountCloudEndpoint(http.NewServeMux(), cfg, "fixture", &fakeWA{}, st, opts, legacy); err == nil {
			t.Fatal("group-readable protected configuration accepted")
		}
		if err := os.Chmod(path, original); err != nil {
			t.Fatal(err)
		}
	}
}
