package mcpserver

import (
	"context"
	"encoding/json"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestReactionCloudExactMessageScope(t *testing.T) {
	t.Setenv("HA_DOT_REACTION_READ", "true")
	ctx := context.Background()
	st := contextStore(t)
	if _, err := st.RecordReaction(ctx, store.Reaction{ChatJID: ctxChat, MessageID: "m01", ReactorJID: ctxSender, Emoji: "👍🏽", EventAt: 100000, EventID: "event"}); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(ctxChat)
	now := time.Now()
	scope, err := CloudScope([]CloudGrant{{Tool: "message_reactions", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), Arguments: map[string][]json.RawMessage{"chat_jid": {raw}, "message_id": {json.RawMessage(`"m01"`)}, "limit": {json.RawMessage(`10`)}}}}, func() time.Time { return now })
	if err != nil {
		t.Fatal(err)
	}
	server, err := New("reaction-scope-test", &fakeWA{}, st, Options{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	RegisterCloudReactionTools(server, &fakeWA{}, st)
	server.AddReceivingMiddleware(scope)
	serverT, clientT := mcp.NewInMemoryTransports()
	ss, err := server.Connect(ctx, serverT, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer ss.Close()
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "reaction-scope-test"}, nil).Connect(ctx, clientT, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer cs.Close()
	catalog, err := cs.ListTools(ctx, nil)
	if err != nil || len(catalog.Tools) != 1 || catalog.Tools[0].Name != "message_reactions" {
		t.Fatal("unexpected catalog")
	}
	allowed := map[string]any{"chat_jid": ctxChat, "message_id": "m01", "limit": 10}
	var out MessageReactionsOut
	if call(t, cs, "message_reactions", allowed, &out).IsError || len(out.Reactions) != 1 || out.Reactions[0].Emoji != "👍🏽" {
		t.Fatal("approved reaction missing")
	}
	// A conflicting payload cannot become a seemingly authoritative cloud emoji.
	if _, err := st.RecordReaction(ctx, store.Reaction{ChatJID: ctxChat, MessageID: "m01", ReactorJID: ctxSender, Emoji: "❤️", EventAt: 100000, EventID: "event"}); err != nil {
		t.Fatal(err)
	}
	if call(t, cs, "message_reactions", allowed, &out).IsError || len(out.Reactions) != 0 || out.Coverage != "observed_only" {
		t.Fatal("conflicting reaction exposed")
	}
	if _, err := st.RecordReaction(ctx, store.Reaction{ChatJID: ctxChat, MessageID: "m01", ReactorJID: ctxSender, Emoji: "👨‍👩‍👧‍👦", EventAt: 100001, EventID: "newer"}); err != nil {
		t.Fatal(err)
	}
	if call(t, cs, "message_reactions", allowed, &out).IsError || len(out.Reactions) != 1 || out.Reactions[0].Emoji != "👨‍👩‍👧‍👦" {
		t.Fatal("newer Unicode reaction not preserved")
	}
	for _, args := range []map[string]any{
		{"chat_jid": ctxChat, "message_id": "m02", "limit": 10},
		{"chat_jid": ctxSender, "message_id": "m01", "limit": 10},
		{"chat_jid": ctxChat, "message_id": "m01"},
	} {
		if !call(t, cs, "message_reactions", args, nil).IsError {
			t.Fatal("out-of-scope reaction query accepted")
		}
	}
	now = now.Add(2 * time.Minute)
	if !call(t, cs, "message_reactions", allowed, nil).IsError {
		t.Fatal("expired reaction grant accepted")
	}
}

// A chat-scoped grant supports new shopping items without amending the manifest
// for each ID. It still constrains the destination and result limit on every call.
func TestReactionRollingShoppingMessages(t *testing.T) {
	t.Setenv("HA_DOT_REACTION_READ", "true")
	ctx := context.Background()
	st := contextStore(t)
	now := time.Now()
	chat, _ := json.Marshal(ctxChat)
	scope, err := CloudScope([]CloudGrant{{Tool: "message_reactions", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), Arguments: map[string][]json.RawMessage{"chat_jid": {chat}, "limit": {json.RawMessage("10")}}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	server, err := New("rolling-reactions", &fakeWA{}, st, Options{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	RegisterCloudReactionTools(server, &fakeWA{}, st)
	server.AddReceivingMiddleware(scope)
	a, b := mcp.NewInMemoryTransports()
	ss, err := server.Connect(ctx, a, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer ss.Close()
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "shopping-test"}, nil).Connect(ctx, b, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer cs.Close()
	for id, emoji := range map[string]string{"m01": "👍🏻", "m02": "😢"} {
		if _, err := st.RecordReaction(ctx, store.Reaction{ChatJID: ctxChat, MessageID: id, ReactorJID: ctxSender, Emoji: emoji, EventAt: 100000, EventID: "fixture-" + id}); err != nil {
			t.Fatal(err)
		}
		var result MessageReactionsOut
		if call(t, cs, "message_reactions", map[string]any{"chat_jid": ctxChat, "message_id": id, "limit": 10}, &result).IsError || result.MessageID != id || len(result.Reactions) != 1 || result.Reactions[0].Emoji != emoji {
			t.Fatal("chat-scoped reaction mismatch")
		}
	}
	for _, args := range []map[string]any{
		{"chat_jid": ctxSender, "message_id": "m02", "limit": 10},
		{"chat_jid": ctxChat, "message_id": "", "limit": 10},
		{"chat_jid": ctxChat, "message_id": "m02", "limit": 500},
	} {
		if !call(t, cs, "message_reactions", args, nil).IsError {
			t.Fatal("unexpected reaction scope")
		}
	}
}

func TestReactionApprovedEndpointRegistration(t *testing.T) {
	t.Setenv("HA_DOT_REACTION_READ", "true")
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx := context.Background()
			st := contextStore(t)
			candidate := connectReactionCandidate(t, st)
			catalog, err := candidate.ListTools(ctx, nil)
			if err != nil {
				t.Fatal(err)
			}
			digest, err := CloudCatalogDigest(catalog.Tools)
			if err != nil {
				t.Fatal(err)
			}
			now := time.Now()
			chat, _ := json.Marshal(ctxChat)
			manifest := CloudManifest{Version: 1, Account: account, ApprovalID: "reaction-fixture", BackendRevision: strings.Repeat("a", 40), CatalogSHA256: digest,
				Grants: []CloudManifestGrant{{Tool: "message_reactions", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), ArgumentScope: "constrained", Arguments: map[string][]json.RawMessage{"chat_jid": {chat}, "message_id": {json.RawMessage(`"m01"`)}, "limit": {json.RawMessage(`10`)}}}}}
			raw, err := json.Marshal(manifest)
			if err != nil {
				t.Fatal(err)
			}
			token := strings.Repeat("c", 32)
			handler, err := NewApprovedCloudEndpoint("fixture", &fakeWA{}, st, Options{ReadOnly: true}, token, strings.Repeat("l", 32), account, manifest.BackendRevision, raw, nil)
			if err != nil {
				t.Fatal(err)
			}
			server := httptest.NewTLSServer(handler)
			defer server.Close()
			httpClient := server.Client()
			httpClient.Transport = downloadBearerTransport{httpClient.Transport, token}
			client, err := mcp.NewClient(&mcp.Implementation{Name: "reaction-fixture"}, nil).Connect(ctx, &mcp.StreamableClientTransport{Endpoint: server.URL, HTTPClient: httpClient, MaxRetries: -1, DisableStandaloneSSE: true}, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			visible, err := client.ListTools(ctx, nil)
			if err != nil || len(visible.Tools) != 1 || visible.Tools[0].Name != "message_reactions" {
				t.Fatal("approved registration missing", err)
			}
			if call(t, client, "message_reactions", map[string]any{"chat_jid": ctxChat, "message_id": "m01", "limit": 10}, nil).IsError {
				t.Fatal("approved query failed")
			}
		})
	}
}
