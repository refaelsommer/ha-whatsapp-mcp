// SPDX-License-Identifier: MPL-2.0
package wa

import (
	"context"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

// reactionEvent accepts only same-chat references with explicit sender time.
// Missing time is unknown; ingestion time must not reorder old history events.
func reactionEvent(e *events.Message, canon func(types.JID) types.JID) (store.Reaction, bool) {
	var empty store.Reaction
	if e == nil || e.Message == nil {
		return empty, false
	}
	r := e.Message.GetReactionMessage()
	if r == nil || r.GetKey().GetID() == "" || r.GetSenderTimestampMS() <= 0 || e.Info.ID == "" {
		return empty, false
	}
	chat, sender := canon(e.Info.Chat), canon(e.Info.Sender)
	if chat.IsEmpty() || sender.IsEmpty() {
		return empty, false
	}
	if remote := r.GetKey().GetRemoteJID(); remote != "" {
		jid, err := types.ParseJID(remote)
		if err != nil || canon(jid) != chat {
			return empty, false
		}
	}
	return store.Reaction{ChatJID: chat.String(), MessageID: r.GetKey().GetID(), ReactorJID: sender.String(), Emoji: r.GetText(), EventAt: r.GetSenderTimestampMS(), EventID: e.Info.ID}, true
}

func (c *Client) recordReaction(ctx context.Context, r store.Reaction) {
	if _, err := c.store.RecordReaction(ctx, r); err != nil {
		// Do not log message text, participant identifiers or event payloads.
		c.log.Warn("could not archive reaction event")
	}
}
