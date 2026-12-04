// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"testing"
)

func TestMessageReactionsTool(t *testing.T) {
	t.Setenv("HA_DOT_REACTION_READ", "true")
	ctx := context.Background()
	st := contextStore(t)
	for _, r := range []store.Reaction{
		{ChatJID: ctxChat, MessageID: "m01", ReactorJID: "one", Emoji: "👍🏽", EventAt: 100000, EventID: "one"},
		{ChatJID: ctxChat, MessageID: "m01", ReactorJID: "two", Emoji: "👨‍👩‍👧‍👦", EventAt: 200000, EventID: "two"},
	} {
		if _, err := st.RecordReaction(ctx, r); err != nil {
			t.Fatal(err)
		}
	}
	cs := connectReactionCandidate(t, st)
	var out MessageReactionsOut
	res := call(t, cs, "message_reactions", map[string]any{"chat_jid": ctxChat, "message_id": "m01", "limit": 1}, &out)
	if res.IsError || !out.Truncated || out.Coverage != "observed_only" || len(out.Reactions) != 1 || out.Reactions[0].Emoji != "👍🏽" {
		t.Fatal("reaction output incorrect")
	}
	call(t, cs, "message_reactions", map[string]any{"chat_jid": ctxChat, "message_id": "m02"}, &out)
	if out.Coverage != "observed_only" || len(out.Reactions) != 0 || out.Truncated {
		t.Fatal("empty coverage misrepresented")
	}
	if _, err := st.MarkDeleted(ctx, ctxChat, "m01"); err != nil {
		t.Fatal(err)
	}
	if res := call(t, cs, "message_reactions", map[string]any{"chat_jid": ctxChat, "message_id": "m01"}, nil); !res.IsError {
		t.Fatal("deleted target exposed")
	}
}

func TestMessageReactionsHiddenByDefault(t *testing.T) {
	t.Setenv("HA_DOT_REACTION_READ", "")
	cs := connectReactionCandidate(t, contextStore(t))
	list, err := cs.ListTools(context.Background(), &mcp.ListToolsParams{})
	if err != nil {
		t.Fatal(err)
	}
	for _, tool := range list.Tools {
		if tool.Name == "message_reactions" {
			t.Fatal("reaction tool enabled by default")
		}
	}
}

func connectReactionCandidate(t *testing.T, st *store.Store) *mcp.ClientSession {
	t.Helper()
	server, err := New("reaction-candidate", &fakeWA{}, st, Options{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	RegisterCloudReactionTools(server, &fakeWA{}, st)
	a, b := mcp.NewInMemoryTransports()
	ss, err := server.Connect(context.Background(), a, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { ss.Close() })
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "reaction-candidate", Version: "test"}, nil).Connect(context.Background(), b, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { cs.Close() })
	return cs
}

func TestReactionFlagDoesNotExposeLegacyTool(t *testing.T) {
	t.Setenv("HA_DOT_REACTION_READ", "true")
	cs := connect(t, &fakeWA{}, contextStore(t), Options{})
	list, err := cs.ListTools(context.Background(), nil)
	if err != nil {
		t.Fatal(err)
	}
	for _, tool := range list.Tools {
		if tool.Name == "message_reactions" {
			t.Fatal("cloud flag changed legacy catalog")
		}
	}
}
