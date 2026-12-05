// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudScopeReusesToolsAndRestrictsSources(t *testing.T) {
	ctx := context.Background()
	fake := &fakeWA{}
	st := interactStore(t)
	aliasPath := aliasRegistry(t, alice)
	normal := connect(t, fake, st, Options{AllowRecipients: []string{alice}})
	baseline, err := normal.ListTools(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Date(2026, 12, 4, 12, 0, 0, 0, time.UTC)
	constraint := func(value string) []json.RawMessage { raw, _ := json.Marshal(value); return []json.RawMessage{raw} }
	grants := []CloudGrant{
		{Tool: "list_messages", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour), Arguments: map[string][]json.RawMessage{"chat_jid": constraint(alice)}},
		{Tool: "search_messages", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour), Arguments: map[string][]json.RawMessage{"chat_jid": constraint(alice)}},
		{Tool: "send_message", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour), Arguments: map[string][]json.RawMessage{"recipient": constraint(alice)}},
	}
	// Even a cloud grant must not override the backend recipient policy.
	grants[2].Arguments["recipient"] = append(grants[2].Arguments["recipient"], constraint("31600000099@s.whatsapp.net")...)
	middleware, err := CloudScope(grants, func() time.Time { return now })
	if err != nil {
		t.Fatal(err)
	}
	// Caller mutation must not widen the compiled scope.
	grants[0].Arguments["chat_jid"] = constraint("31600000099@s.whatsapp.net")
	// Enabling upstream capability flags is not an implicit cloud grant.
	srv, err := New("cloud-scope-fixture", fake, st, Options{AllowRecipients: []string{alice}, GroupAdmin: true, InviteLinks: true, AllowStatus: true})
	if err != nil {
		t.Fatal(err)
	}
	srv.AddReceivingMiddleware(middleware)
	serverT, clientT := mcp.NewInMemoryTransports()
	ss, err := srv.Connect(ctx, serverT, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { ss.Close() })
	cloud, err := mcp.NewClient(&mcp.Implementation{Name: "scope-test"}, nil).Connect(ctx, clientT, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { cloud.Close() })
	catalog, err := cloud.ListTools(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	if len(catalog.Tools) != 3 {
		t.Fatal("wrong filtered catalog")
	}
	for _, tool := range catalog.Tools {
		matched := false
		for _, original := range baseline.Tools {
			if tool.Name == original.Name {
				matched = reflect.DeepEqual(tool, original)
			}
		}
		if !matched {
			t.Fatal("changed upstream tool schema")
		}
	}
	if call(t, cloud, "list_messages", map[string]any{"chat_jid": testAlias}, nil).IsError {
		t.Fatal("approved alias rejected")
	}
	for _, test := range []struct {
		name string
		args map[string]any
	}{
		{"list_messages", map[string]any{"chat_jid": "31600000099@s.whatsapp.net"}},
		{"search_messages", map[string]any{"query": "dinner"}},
		{"send_message", map[string]any{"recipient": "31600000099@s.whatsapp.net", "text": "blocked"}},
		{"list_chats", map[string]any{}},
		{"send_poll", map[string]any{}},
		{"post_status", map[string]any{"text": "unapproved status"}},
		{"create_group", map[string]any{"name": "unapproved group", "participants": []string{alice}}},
		{"group_invite_link", map[string]any{"jid": "123@g.us"}},
	} {
		result := call(t, cloud, test.name, test.args, nil)
		if !result.IsError {
			t.Fatalf("scope bypass: %s", test.name)
		}
		if test.name == "post_status" || test.name == "create_group" || test.name == "group_invite_link" {
			if !strings.Contains(resultText(result), "outside the approved cloud scope") {
				t.Fatalf("expected cloud scope denial before schema/provider for %s: %v", test.name, result.Content)
			}
		}
	}
	if call(t, cloud, "send_message", map[string]any{"recipient": testAlias, "text": "synthetic scoped send"}, nil).IsError {
		t.Fatal("approved existing send rejected")
	}
	writeAlias(t, aliasPath, "31600000099@s.whatsapp.net")
	if !call(t, cloud, "list_messages", map[string]any{"chat_jid": testAlias}, nil).IsError {
		t.Fatal("remapped alias escaped source scope")
	}
	now = now.Add(time.Hour)
	catalog, err = cloud.ListTools(ctx, nil)
	if err != nil || len(catalog.Tools) != 0 {
		t.Fatal("expired discovery exposed tools")
	}
	if !call(t, cloud, "send_message", map[string]any{"recipient": alice, "text": "expired"}, nil).IsError {
		t.Fatal("expired call accepted")
	}
	if len(fake.sent) != 1 {
		t.Fatal("unexpected write dispatch")
	}
	unchanged, err := normal.ListTools(ctx, nil)
	if err != nil || !reflect.DeepEqual(baseline, unchanged) {
		t.Fatal("existing integration catalog changed")
	}
}

func TestPersonBCloudReplyContract(t *testing.T) {
	for _, tc := range []struct {
		tool string
		args map[string]any
		want bool
	}{
		{"send_message", map[string]any{"recipient": "r", "text": "🤖 hi", "reply_to": "id"}, true},
		{"send_message", map[string]any{"recipient": "r", "text": "hi", "reply_to": "id"}, false},
		{"send_message", map[string]any{"recipient": "r", "text": "🤖 hi", "reply_to": " "}, false},
		{"send_message", map[string]any{"recipient": "r", "text": "🤖 hi", "reply_to": "id", "TEXT": "override"}, false},
		{"typing", map[string]any{"chat_jid": "r", "on": false}, true},
		{"typing", map[string]any{"chat_jid": "r", "on": "false"}, false},
		{"edit_message", map[string]any{}, false},
	} {
		if validPersonBCloudWrite(tc.tool, tc.args) != tc.want {
			t.Fatalf("unexpected result for %s %v", tc.tool, tc.args)
		}
	}
}
