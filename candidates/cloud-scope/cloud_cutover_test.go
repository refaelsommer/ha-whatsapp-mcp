// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudScopeDoesNotRoundNumericApprovalValues(t *testing.T) {
	now := time.Now()
	scope, err := CloudScope([]CloudGrant{{Tool: "fixture_operation", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour),
		Arguments: map[string][]json.RawMessage{"value": {json.RawMessage(`9007199254740992`)}}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	calls := 0
	handler := scope(func(context.Context, string, mcp.Request) (mcp.Result, error) {
		calls++
		return &mcp.CallToolResult{}, nil
	})
	for _, test := range []struct {
		raw    string
		denied bool
	}{
		{`{"value":9007199254740993}`, true},
		{`{"value":9007199254740992}`, false},
	} {
		result, err := handler(context.Background(), "tools/call", &mcp.CallToolRequest{Params: &mcp.CallToolParamsRaw{Name: "fixture_operation", Arguments: json.RawMessage(test.raw)}})
		if err != nil || result.(*mcp.CallToolResult).IsError != test.denied {
			t.Fatal("numeric constraint lost exactness")
		}
	}
	if calls != 1 {
		t.Fatal("unauthorized numeric value reached handler")
	}
}

func TestCloudCutoverOriginalReadSchemasAndExactWindow(t *testing.T) {
	t.Setenv("HA_DOT_CLOUD_READ_IDENTITY", "true")
	aliasPath := aliasRegistry(t, alice)
	ctx := context.Background()
	since := "2026-12-04T10:46:00Z"
	until := "2026-12-04T10:47:00Z"
	start, err := time.Parse(time.RFC3339, since)
	if err != nil {
		t.Fatal(err)
	}
	st := storetest.New(t)
	other := "31600000099@s.whatsapp.net"
	if err := st.Save(ctx, []store.Chat{{JID: alice, Name: "Self fixture"}, {JID: other, Name: "Unapproved fixture"}}, []store.Message{
		{ChatJID: alice, MessageID: "at-start", SenderJID: alice, Timestamp: start.Unix(), Text: "start fixture", FromMe: true},
		{ChatJID: alice, MessageID: "text-fixture", SenderJID: alice, Timestamp: start.Unix() + 9, Text: "synthetic approved text", FromMe: true},
		{ChatJID: alice, MessageID: "before", SenderJID: alice, Timestamp: start.Unix() - 1, Text: "outside lower boundary"},
		{ChatJID: alice, MessageID: "at-end", SenderJID: alice, Timestamp: start.Unix() + 60, Text: "outside upper boundary"},
		{ChatJID: other, MessageID: "unrelated", SenderJID: other, Timestamp: start.Unix() + 10, Text: "other chat"},
	}); err != nil {
		t.Fatal(err)
	}
	values := func(value any) []json.RawMessage {
		raw, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		return []json.RawMessage{raw}
	}
	now := start.Add(time.Hour)
	grants := []CloudGrant{
		{Tool: "connection_status", StartsAt: now, ExpiresAt: now.Add(time.Hour)},
		{Tool: "resolve_chat_reference", StartsAt: now, ExpiresAt: now.Add(time.Hour), Arguments: map[string][]json.RawMessage{"chat_ref": values(alice)}},
		{Tool: "recent_messages", StartsAt: now, ExpiresAt: now.Add(time.Hour), Arguments: map[string][]json.RawMessage{
			"chat_jid": values(alice), "since": values(since), "until": values(until), "include_from_me": values(true), "limit": values(20)}},
	}
	scope, err := CloudScope(grants, func() time.Time { return now })
	if err != nil {
		t.Fatal(err)
	}
	server, err := New("cutover-fixture", &fakeWA{}, st, Options{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	server.AddReceivingMiddleware(scope)
	serverT, clientT := mcp.NewInMemoryTransports()
	ss, err := server.Connect(ctx, serverT, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { ss.Close() })
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "cutover-test"}, nil).Connect(ctx, clientT, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { cs.Close() })
	catalog, err := cs.ListTools(ctx, nil)
	if err != nil || len(catalog.Tools) != 3 {
		t.Fatal("wrong cutover tool inventory")
	}
	for _, tool := range catalog.Tools {
		raw, err := json.Marshal(tool.InputSchema)
		if err != nil {
			t.Fatal(err)
		}
		var schema struct {
			Properties map[string]any `json:"properties"`
		}
		if err := json.Unmarshal(raw, &schema); err != nil {
			t.Fatal(err)
		}
		fields := map[string][]string{"recent_messages": {"chat_jid", "since", "until", "limit", "include_from_me"}, "resolve_chat_reference": {"chat_ref"}}
		for _, field := range fields[tool.Name] {
			if _, ok := schema.Properties[field]; !ok {
				t.Fatalf("required input field absent: %s.%s", tool.Name, field)
			}
		}
	}
	identity := ResolveChatReferenceOut{}
	if call(t, cs, "resolve_chat_reference", map[string]any{"chat_ref": testAlias}, &identity).IsError || identity.JID != alice {
		t.Fatal("approved identity alias failed")
	}
	args := map[string]any{"chat_jid": testAlias, "since": since, "until": until, "limit": 20, "include_from_me": true}
	result := RecentMessagesOut{}
	if call(t, cs, "recent_messages", args, &result).IsError || result.Total != 2 || result.Truncated || len(result.Chats) != 1 || result.Chats[0].JID != alice {
		t.Fatal("bounded read leaked or omitted fixtures")
	}
	if result.Chats[0].Messages[0].ID != "at-start" || result.Chats[0].Messages[1].ID != "text-fixture" {
		t.Fatal("wrong time boundary behavior")
	}
	for _, field := range []string{"chat_jid", "since", "until", "limit", "include_from_me"} {
		copy := map[string]any{}
		for key, value := range args {
			if key != field {
				copy[key] = value
			}
		}
		if !call(t, cs, "recent_messages", copy, nil).IsError {
			t.Fatalf("omitted scope constraint accepted: %s", field)
		}
	}
	for key, value := range map[string]any{"chat_jid": other, "since": "2026-12-04T00:00:00Z", "until": "2026-12-05T00:00:00Z", "limit": 500, "include_from_me": false} {
		copy := map[string]any{}
		for k, v := range args {
			copy[k] = v
		}
		copy[key] = value
		if !call(t, cs, "recent_messages", copy, nil).IsError {
			t.Fatalf("changed scope constraint accepted: %s", key)
		}
	}
	writeAlias(t, aliasPath, other)
	if !call(t, cs, "resolve_chat_reference", map[string]any{"chat_ref": testAlias}, nil).IsError {
		t.Fatal("identity alias remapping bypassed scope")
	}
	if !call(t, cs, "recent_messages", args, nil).IsError {
		t.Fatal("read alias remapping bypassed scope")
	}
}

// The real Go JSON decoder accepts case-insensitive struct-field spellings.
// Prove the policy prevents an argument accepted here from changing downstream.
func TestCloudScopeRejectsAmbiguousArgumentSpellings(t *testing.T) {
	var control struct {
		Recipient string `json:"recipient"`
	}
	if err := json.Unmarshal([]byte(`{"recipient":"approved","Recipient":"other"}`), &control); err != nil || control.Recipient != "other" {
		t.Fatal("fixture no longer reproduces the downstream case-insensitive override")
	}
	now := time.Now()
	scope, err := CloudScope([]CloudGrant{{Tool: "fixture_operation", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour),
		Arguments: map[string][]json.RawMessage{"recipient": {json.RawMessage(`"approved"`)}}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	calls := 0
	handler := scope(func(_ context.Context, _ string, req mcp.Request) (mcp.Result, error) {
		var decoded struct {
			Recipient string `json:"recipient"`
		}
		if err := json.Unmarshal(req.(*mcp.CallToolRequest).Params.Arguments, &decoded); err != nil {
			t.Fatal(err)
		}
		if decoded.Recipient != "approved" {
			t.Fatal("scope changed during downstream decoding")
		}
		calls++
		return &mcp.CallToolResult{}, nil
	})
	for _, raw := range []string{
		`{"recipient":"approved","Recipient":"other"}`,
		`{"Recipient":"other","recipient":"approved"}`,
		`{"recipient":"approved","RECIPIENT":"other"}`,
		`{"recipient":"other","recipient":"approved"}`,
		`{"recipient":"approved","recipient":"other"}`,
		`{"recipient":"approved","metadata":{"key":1,"key":2}}`,
	} {
		result, err := handler(context.Background(), "tools/call", &mcp.CallToolRequest{Params: &mcp.CallToolParamsRaw{Name: "fixture_operation", Arguments: json.RawMessage(raw)}})
		if err != nil || !result.(*mcp.CallToolResult).IsError {
			t.Fatal("ambiguous arguments not denied")
		}
	}
	if calls != 0 {
		t.Fatal("ambiguous request reached backend")
	}
	result, err := handler(context.Background(), "tools/call", &mcp.CallToolRequest{Params: &mcp.CallToolParamsRaw{Name: "fixture_operation", Arguments: json.RawMessage(`{"recipient":"approved","metadata":{"Upper":"kept","lower":"kept"}}`)}})
	if err != nil || result.(*mcp.CallToolResult).IsError || calls != 1 {
		t.Fatal("unambiguous request rejected")
	}
}
