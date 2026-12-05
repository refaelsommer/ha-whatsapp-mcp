// SPDX-License-Identifier: MPL-2.0
package wa

import (
	"context"
	"os"
	"strings"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"go.mau.fi/whatsmeow/proto/waWeb"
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
	if os.Getenv("HA_DOT_SINGLE_APP_ACCOUNT") != "" {
		allowed := false
		for _, chat := range strings.Split(os.Getenv("HA_DOT_REACTION_CHATS"), ",") {
			if chat != "" && chat == r.ChatJID {
				allowed = true
				break
			}
		}
		if !allowed {
			return
		}
	}
	if _, err := c.store.RecordReaction(ctx, r); err != nil {
		// Do not log message text, participant identifiers or event payloads.
		c.log.Warn("could not archive reaction event")
	}
}

// historyReactions reads explicit entries embedded on a historical message.
// An omitted entry is not a removal: snapshots may have incomplete coverage.
func (c *Client) historyReactions(chat types.JID, archiveChat string, message *waWeb.WebMessageInfo, canon func(types.JID) types.JID) []store.Reaction {
	var out []store.Reaction
	if message.GetKey().GetID() == "" {
		return out
	}
	if remote := message.GetKey().GetRemoteJID(); remote != "" {
		jid, err := types.ParseJID(remote)
		if err != nil || canon(jid) != canon(chat) {
			return out
		}
	}
	for _, r := range message.GetReactions() {
		key := r.GetKey()
		if key.GetID() == "" || r.GetSenderTimestampMS() <= 0 {
			continue
		}
		if remote := key.GetRemoteJID(); remote != "" {
			jid, err := types.ParseJID(remote)
			if err != nil || canon(jid) != canon(chat) {
				continue
			}
		}
		sender := chat
		switch {
		case key.GetFromMe():
			sender = c.device.GetJID()
		case key.GetParticipant() != "":
			parsed, err := types.ParseJID(key.GetParticipant())
			if err != nil {
				continue
			}
			sender = parsed
		case chat.Server == types.GroupServer:
			continue
		}
		sender = canon(sender)
		if sender.IsEmpty() || (sender.Server != types.DefaultUserServer && sender.Server != types.HiddenUserServer) {
			continue
		}
		out = append(out, store.Reaction{ChatJID: archiveChat, MessageID: message.GetKey().GetID(), ReactorJID: sender.String(), Emoji: r.GetText(), EventAt: r.GetSenderTimestampMS(), EventID: key.GetID()})
	}
	return out
}
