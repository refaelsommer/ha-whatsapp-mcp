// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"errors"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"os"
	"time"
)

type MessageReactionsIn struct {
	ChatJID   string `json:"chat_jid" jsonschema:"exact permitted chat JID or account-local alias"`
	MessageID string `json:"message_id" jsonschema:"exact archived message ID in that chat"`
	Limit     int    `json:"limit,omitempty" jsonschema:"maximum observed reactions, 1 to 500; default 100"`
}
type ObservedReaction struct {
	ReactorJID string `json:"reactor_jid"`
	Emoji      string `json:"emoji"`
	EventAt    string `json:"event_at" jsonschema:"sender event time in RFC 3339, not the original message time"`
}
type MessageReactionsOut struct {
	ChatJID   string             `json:"chat_jid"`
	MessageID string             `json:"message_id"`
	Reactions []ObservedReaction `json:"reactions"`
	Coverage  string             `json:"coverage" jsonschema:"observed_only: archive may lack historical or missed reaction events; empty does not prove no reactions"`
	Truncated bool               `json:"truncated"`
}

func (t *tools) messageReactions(ctx context.Context, _ *mcp.CallToolRequest, in MessageReactionsIn) (*mcp.CallToolResult, MessageReactionsOut, error) {
	var empty MessageReactionsOut
	if in.ChatJID == "" || in.MessageID == "" || len(in.ChatJID) > 128 || len(in.MessageID) > 128 || in.Limit < 0 || in.Limit > 500 {
		return nil, empty, errors.New("invalid reaction query")
	}
	limit := in.Limit
	if limit == 0 {
		limit = 100
	}
	chat := t.canonicalChat(ctx, in.ChatJID)
	rows, err := t.store.MessageReactions(ctx, chat, in.MessageID)
	if err != nil {
		return nil, empty, errors.New("reaction target unavailable")
	}
	out := MessageReactionsOut{ChatJID: chat, MessageID: in.MessageID, Coverage: "observed_only", Reactions: []ObservedReaction{}, Truncated: len(rows) > limit}
	if len(rows) > limit {
		rows = rows[:limit]
	}
	for _, r := range rows {
		out.Reactions = append(out.Reactions, ObservedReaction{ReactorJID: r.ReactorJID, Emoji: r.Emoji, EventAt: time.UnixMilli(r.EventAt).UTC().Format(time.RFC3339Nano)})
	}
	return nil, out, nil
}

// RegisterCloudReactionTools only extends the separate cloud server. The legacy
// server never calls this function, even when the runtime option is enabled.
// Register before catalog binding; the manifest still must explicitly grant it.
func RegisterCloudReactionTools(server *mcp.Server, backend WhatsApp, st *store.Store) {
	if os.Getenv("HA_DOT_REACTION_READ") != "true" {
		return
	}
	t := &tools{wa: backend, store: st}
	mcp.AddTool(server, &mcp.Tool{Name: "message_reactions", Description: "Read observed reactions for one archived, permitted message. Empty results do not establish complete history. No writes.", Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true, IdempotentHint: true}}, t.messageReactions)
}
