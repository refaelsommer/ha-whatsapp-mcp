package mcpserver

import (
	"context"
	"encoding/json"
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
