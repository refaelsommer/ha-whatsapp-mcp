package mcpserver

import (
	"context"
	"encoding/json"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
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
