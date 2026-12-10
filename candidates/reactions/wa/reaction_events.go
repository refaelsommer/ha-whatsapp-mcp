// SPDX-License-Identifier: MPL-2.0
package wa

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"sync"
	"time"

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

// Each worker process serves one account. The approval-notice socket can verify
// a live reaction even when ordinary reaction history is unavailable for the chat.
type triggerIdentity struct {
	chat, message string
	stamp         int64
}

var ownerTriggers = struct {
	sync.Mutex
	times map[triggerIdentity]int64
}{times: make(map[triggerIdentity]int64)}

func (c *Client) HasOwnerInvocationReaction(chat, message string, stamp int64) bool {
	ownerTriggers.Lock()
	defer ownerTriggers.Unlock()
	return ownerTriggers.times[triggerIdentity{chat, message, stamp}] > time.Now().Unix()
}

// Only live events enter here (history synchronization and local API writes use recordReaction).
func (c *Client) signalOwnerReaction(e *events.Message, r store.Reaction) {
	if os.Getenv("HA_DOT_SOURCE_EVENTS") != "true" || r.Emoji == "" {
		return
	}
	path := os.Getenv("HA_INVOCATION_REACTIONS_FILE")
	if path == "" {
		return
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return
	}
	var enabled map[string]int64
	if json.Unmarshal(raw, &enabled) != nil {
		return
	}
	since, ok := enabled[r.Emoji]
	if !ok || r.EventAt < since || len(r.MessageID) > 128 || strings.ContainsAny(r.MessageID, " \t\r\n") {
		return
	}
	now := time.Now().Unix()
	stamp := time.UnixMilli(r.EventAt).Unix()
	if stamp > now || now-stamp >= store.InvocationWindowSeconds {
		return
	}
	// Member events go to the account-local grant checker. Never insert a
	// member reaction into the owner attestation cache.
	if !e.Info.IsFromMe {
		signalChatActivity("SOURCE2 reaction " + time.UnixMilli(r.EventAt).UTC().Format(time.RFC3339Nano) + " " + r.MessageID + " " + r.ChatJID + " " + r.ReactorJID)
		return
	}
	ownerTriggers.Lock()
	for key, until := range ownerTriggers.times {
		if until <= now {
			delete(ownerTriggers.times, key)
		}
	}
	ownerTriggers.times[triggerIdentity{r.ChatJID, r.MessageID, stamp}] = stamp + store.InvocationWindowSeconds
	ownerTriggers.Unlock()
	signalChatActivity("SOURCE1 reaction " + time.UnixMilli(r.EventAt).UTC().Format(time.RFC3339Nano) + " " + r.MessageID + " " + r.ChatJID)
}

// An active fixture limits both live and history ingestion to the approved
// message and window. Missing pieces of a configured fixture fail closed.
func withinReactionFixture(r store.Reaction, now time.Time, id, start, end string) bool {
	if id == "" && start == "" && end == "" {
		return true
	}
	begin, errStart := time.Parse(time.RFC3339Nano, start)
	finish, errEnd := time.Parse(time.RFC3339Nano, end)
	event := time.UnixMilli(r.EventAt)
	return id != "" && r.MessageID == id && errStart == nil && errEnd == nil &&
		!now.Before(begin) && now.Before(finish) && !event.Before(begin) && event.Before(finish)
}

// The supervisor publishes current dashboard scope under a root-owned directory.
func dashboardObservesReaction(chat string) bool {
	path := os.Getenv("HA_CHAT_REACTION_SCOPE")
	if path == "" {
		return false
	}
	jid, err := types.ParseJID(chat)
	if err != nil || jid.User == "" || (jid.Server != types.GroupServer && jid.Server != types.DefaultUserServer && jid.Server != types.HiddenUserServer) {
		return false
	}
	raw, err := os.ReadFile(path)
	var scope struct {
		All     bool            `json:"all"`
		Chats   map[string]bool `json:"chats"`
		Expires int64           `json:"expires"`
	}
	if err != nil || json.Unmarshal(raw, &scope) != nil || time.Now().Unix() >= scope.Expires {
		return false
	}
	return scope.All || scope.Chats[chat]
}

func (c *Client) recordReaction(ctx context.Context, r store.Reaction) {
	if os.Getenv("HA_DOT_SINGLE_APP_ACCOUNT") != "" && !dashboardObservesReaction(r.ChatJID) {
		allowed := false
		for _, chat := range strings.Split(os.Getenv("HA_DOT_REACTION_CHATS"), ",") {
			if chat != "" && chat == r.ChatJID {
				allowed = true
				break
			}
		}
		if !allowed || !withinReactionFixture(r, time.Now(), os.Getenv("HA_DOT_REACTION_FIXTURE_MESSAGE_ID"),
			os.Getenv("HA_DOT_REACTION_FIXTURE_STARTS_AT"), os.Getenv("HA_DOT_REACTION_FIXTURE_EXPIRES_AT")) {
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
