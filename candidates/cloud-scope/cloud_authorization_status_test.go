package mcpserver

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudAuthorizationStatusPrivateValuesAndExpiry(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			now := time.Now().UTC()
			start := now
			grants := []CloudGrant{
				{Tool: "cloud_authorization_status", StartsAt: start.Add(-time.Second), ExpiresAt: start.Add(time.Minute)},
				{Tool: "send_message", StartsAt: start.Add(-time.Second), ExpiresAt: start.Add(time.Second), Arguments: map[string][]json.RawMessage{"recipient": {json.RawMessage(`"private-recipient"`)}, "text": {json.RawMessage(`"private-content"`)}}},
			}
			server, err := New("status-test", &fakeWA{}, interactStore(t), Options{})
			if err != nil {
				t.Fatal(err)
			}
			if err = RegisterCloudAuthorizationStatus(server, account, strings.Repeat("a", 64), grants, func() time.Time { return now }); err != nil {
				t.Fatal(err)
			}
			scope, err := CloudScope(grants, func() time.Time { return now })
			if err != nil {
				t.Fatal(err)
			}
			server.AddReceivingMiddleware(scope)
			grants[1].Arguments["injected"] = []json.RawMessage{json.RawMessage(`"later-change"`)}
			a, b := mcp.NewInMemoryTransports()
			ss, err := server.Connect(context.Background(), a, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer ss.Close()
			client, err := mcp.NewClient(&mcp.Implementation{Name: "status-test"}, nil).Connect(context.Background(), b, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			var out CloudAuthorizationStatus
			if call(t, client, "cloud_authorization_status", map[string]any{}, &out).IsError {
				t.Fatal("status failed")
			}
			raw, _ := json.Marshal(out)
			for _, secret := range []string{"private-recipient", "private-content", "injected", "later-change"} {
				if strings.Contains(string(raw), secret) {
					t.Fatal("private/mutable values disclosed")
				}
			}
			if out.Account != account || out.UpstreamPermissionsChecked || out.WhatsAppAccessAttempted || len(out.Tools) != 2 || out.Tools[1].State != "active" {
				t.Fatal("incorrect scope status")
			}
			now = start.Add(time.Second)
			call(t, client, "cloud_authorization_status", map[string]any{}, &out)
			if out.Tools[1].State != "expired" {
				t.Fatal("expiry boundary stale")
			}
			now = start.Add(time.Minute)
			if !call(t, client, "cloud_authorization_status", map[string]any{}, nil).IsError {
				t.Fatal("status bypassed own grant expiry")
			}
		})
	}
}

func TestCloudAuthorizationStatusAbsentByDefault(t *testing.T) {
	client := connect(t, &fakeWA{}, interactStore(t), Options{})
	catalog, err := client.ListTools(context.Background(), nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, tool := range catalog.Tools {
		if tool.Name == "cloud_authorization_status" {
			t.Fatal("candidate registered implicitly")
		}
	}
}

func TestCloudAuthorizationStatusApprovedEndpoint(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, allowStatus := range []bool{false, true} {
			t.Run(fmt.Sprintf("%s/%t", account, allowStatus), func(t *testing.T) {
				t.Setenv("HA_DOT_AUTHORIZATION_STATUS", "true")
				st := interactStore(t)
				now := time.Now()
				opts := Options{ReadOnly: true}
				server, err := New("fixture", &fakeWA{}, st, opts)
				if err != nil {
					t.Fatal(err)
				}
				if err = RegisterCloudAuthorizationStatus(server, account, strings.Repeat("a", 64), nil, nil); err != nil {
					t.Fatal(err)
				}
				a, b := mcp.NewInMemoryTransports()
				ctx := context.Background()
				ss, err := server.Connect(ctx, a, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer ss.Close()
				catalogClient, err := mcp.NewClient(&mcp.Implementation{Name: "status-catalog"}, nil).Connect(ctx, b, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer catalogClient.Close()
				catalog, err := catalogClient.ListTools(ctx, nil)
				if err != nil {
					t.Fatal(err)
				}
				digest, err := CloudCatalogDigest(catalog.Tools)
				if err != nil {
					t.Fatal(err)
				}
				name := "connection_status"
				if allowStatus {
					name = "cloud_authorization_status"
				}
				manifest := CloudManifest{Version: 1, Account: account, ApprovalID: "status-fixture", BackendRevision: strings.Repeat("a", 40), CatalogSHA256: digest, Grants: []CloudManifestGrant{{Tool: name, StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), ArgumentScope: "all_arguments"}}}
				raw, _ := json.Marshal(manifest)
				token := strings.Repeat("c", 32)
				legacy := strings.Repeat("l", 32)
				create := func(data []byte) (http.Handler, error) {
					return NewApprovedCloudEndpoint("fixture", &fakeWA{}, st, opts, token, legacy, account, manifest.BackendRevision, data, nil)
				}
				if h, err := create([]byte(strings.Replace(string(raw), `"account":`, `"account":"wrong","account":`, 1))); err == nil || h != nil {
					t.Fatal("status preview bypassed strict manifest validation")
				}
				handler, err := create(raw)
				if err != nil {
					t.Fatal(err)
				}
				tls := httptest.NewTLSServer(handler)
				defer tls.Close()
				httpClient := tls.Client()
				httpClient.Transport = downloadBearerTransport{httpClient.Transport, token}
				client, err := mcp.NewClient(&mcp.Implementation{Name: "status-client"}, nil).Connect(ctx, &mcp.StreamableClientTransport{Endpoint: tls.URL, HTTPClient: httpClient, MaxRetries: -1, DisableStandaloneSSE: true}, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer client.Close()
				visible, err := client.ListTools(ctx, nil)
				if err != nil || len(visible.Tools) != 1 || visible.Tools[0].Name != name {
					t.Fatal("unexpected approved catalog", err)
				}
				var out CloudAuthorizationStatus
				result := call(t, client, "cloud_authorization_status", map[string]any{}, &out)
				if !allowStatus {
					if !result.IsError {
						t.Fatal("status implicitly granted")
					}
					return
				}
				expected := sha256.Sum256(raw)
				if result.IsError || out.Account != account || out.PolicySHA256 != hex.EncodeToString(expected[:]) {
					t.Fatal("wrong effective policy status")
				}
				t.Setenv("HA_DOT_AUTHORIZATION_STATUS", "false")
				if h, err := create(raw); err == nil || h != nil {
					t.Fatal("feature toggle bypassed catalog binding")
				}
			})
		}
	}
}
