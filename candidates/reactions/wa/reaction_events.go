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

// Keep the newest reaction per actor and target, even without archive
// access. One linked account per worker. This is ordering evidence only; the
// supervisor must still match an authorized active action before stopping anything.
type reactionTarget struct{ chat, message, actor string }
type reactionMarker struct {
	at    int64
	armed bool
}

const clearEnvelopeTolerance = 30 * time.Second
const maxReactionMarkers = 4096

type markerSet struct {
	sync.Mutex
	latest map[reactionTarget]reactionMarker
}

// Independent limits keep participant traffic out of the owner's marker budget.
var ownerMarkers = markerSet{latest: make(map[reactionTarget]reactionMarker)}
var memberMarkers = markerSet{latest: make(map[reactionTarget]reactionMarker)}

func (markers *markerSet) observe(target reactionTarget, at int64, armed bool) (fresh, wasArmed bool) {
	now := time.Now().UnixMilli()
	cutoff := now - store.InvocationWindowSeconds*1000
	if at <= cutoff || at > now {
		return false, false
	}
	markers.Lock()
	defer markers.Unlock()
	prior := markers.latest[target]
	if at <= prior.at || (target.actor != "" && !armed && prior.at == 0) {
		// Never retain unrelated participant identities or non-trigger activity.
		return false, false
	}
	if len(markers.latest) >= maxReactionMarkers {
		for k, marker := range markers.latest {
			if marker.at <= cutoff {
				delete(markers.latest, k)
			}
		}
		if len(markers.latest) >= maxReactionMarkers && prior.at == 0 {
			return false, false
		}
	}
	markers.latest[target] = reactionMarker{at, armed}
	return true, prior.at > cutoff && prior.armed
}

// Reserve before the wire call, including uncertain local clears. Even a
// reflected self event arriving before the send receipt must not cancel.
func noteLocalReaction(chat, message, emoji string, at int64) {
	if os.Getenv("HA_DOT_SOURCE_EVENTS") == "true" {
		ownerMarkers.observe(reactionTarget{chat: chat, message: message}, at, activeReaction(emoji))
	}
}

func activeReaction(emoji string) bool {
	return emoji == "👀" || emoji == "🤔"
}

// Only live events enter here (history synchronization and local API writes use recordReaction).
func (c *Client) signalOwnerReaction(e *events.Message, r store.Reaction) {
	if os.Getenv("HA_DOT_SOURCE_EVENTS") != "true" || len(r.MessageID) > 128 || strings.ContainsAny(r.MessageID, " \t\r\n") {
		return
	}
	target := reactionTarget{chat: r.ChatJID, message: r.MessageID}
	markers := &ownerMarkers
	if !e.Info.IsFromMe {
		if r.ReactorJID == "" {
			return
		}
		target.actor = r.ReactorJID
		markers = &memberMarkers
	}
	if r.Emoji == "" {
		// GetText maps both an explicit empty reaction and an omitted optional
		// string to "". Accept the latter only on a complete, fresh live key.
		// reactionEvent already verified the canonical chat, actor, ID and time.
		body := e.Message.GetReactionMessage()
		if body == nil || body.GetGroupingKey() != "" {
			return
		}
		if body.Text == nil {
			key := body.GetKey()
			if key.GetRemoteJID() == "" || key.FromMe == nil || len(body.ProtoReflect().GetUnknown()) != 0 ||
				e.Info.Timestamp.IsZero() || e.Info.Timestamp.Sub(time.UnixMilli(r.EventAt)).Abs() > clearEnvelopeTolerance {
				return
			}
		}
		if fresh, armed := markers.observe(target, r.EventAt, false); fresh && armed {
			event := time.UnixMilli(r.EventAt).UTC().Format(time.RFC3339Nano) + " " + r.MessageID + " " + r.ChatJID
			if e.Info.IsFromMe {
				signalChatActivity("CANCEL1 " + event)
			} else {
				signalChatActivity("CANCEL2 " + event + " " + target.actor)
			}
		}
		return
	}
	// A member cannot remove the bot's own status. They may add then
	// remove their own eyes/thinking marker. This never starts a run.
	if activeReaction(r.Emoji) {
		markers.observe(target, r.EventAt, true)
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
	trigger := ok && r.EventAt >= since
	if fresh, _ := markers.observe(target, r.EventAt, trigger); !fresh || !trigger {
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
