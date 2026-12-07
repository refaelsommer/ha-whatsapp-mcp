// SPDX-License-Identifier: MPL-2.0
package wa

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"go.mau.fi/whatsmeow/proto/waCommon"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/proto/waHistorySync"
	"go.mau.fi/whatsmeow/proto/waWeb"
	"go.mau.fi/whatsmeow/types"
	"google.golang.org/protobuf/proto"
	"testing"
	"time"
)

func reactionPayload(target, emoji string, at int64) *waE2E.Message {
	return &waE2E.Message{ReactionMessage: &waE2E.ReactionMessage{Key: &waCommon.MessageKey{ID: proto.String(target)}, Text: proto.String(emoji), SenderTimestampMS: proto.Int64(at)}}
}

func TestReactionLiveIngestion(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	ctx := context.Background()
	c.onMessage(liveMessage(alicePN, alicePN, "target", false, "", text("hello")))
	device := types.JID{User: aliceLID.User, Server: types.HiddenUserServer, Device: 3}
	e := liveMessage(aliceLID, device, "reaction", false, "", reactionPayload("target", "👍🏽", 100000))
	c.onMessage(e)
	c.onMessage(e)
	rows, err := c.store.MessageReactions(ctx, alicePN.String(), "target")
	if err != nil || len(rows) != 1 || rows[0].Emoji != "👍🏽" || rows[0].ReactorJID != alicePN.String() {
		t.Fatalf("reaction not canonicalized: %v", err)
	}
	c.onMessage(liveMessage(alicePN, alicePN, "remove", false, "", reactionPayload("target", "", 200000)))
	c.onMessage(e)
	rows, err = c.store.MessageReactions(ctx, alicePN.String(), "target")
	if err != nil || len(rows) != 0 {
		t.Fatal("replayed reaction resurrected")
	}
}

func TestReactionCrossChatAndUnknownTimeRejected(t *testing.T) {
	e := liveMessage(alicePN, alicePN, "event", false, "", reactionPayload("target", "👍", 100000))
	e.Message.ReactionMessage.Key.RemoteJID = proto.String(testGroup.String())
	if _, ok := reactionEvent(e, types.JID.ToNonAD); ok {
		t.Fatal("cross-chat reference accepted")
	}
	e.Message.ReactionMessage.Key.RemoteJID = nil
	e.Message.ReactionMessage.SenderTimestampMS = nil
	if _, ok := reactionEvent(e, types.JID.ToNonAD); ok {
		t.Fatal("unknown timestamp synthesized")
	}
}

func TestReactionHistoryBeforeTargetInSameBatch(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	c.onHistorySync(historySync(waHistorySync.HistorySync_ON_DEMAND,
		&waHistorySync.Conversation{ID: proto.String(alicePN.String()), Messages: []*waHistorySync.HistorySyncMsg{
			webMsg("reaction", false, 101, "", reactionPayload("target", "❤️", 101000)),
			webMsg("target", false, 100, "", text("original")),
		}}))
	rows, err := c.store.MessageReactions(context.Background(), alicePN.String(), "target")
	if err != nil || len(rows) != 1 || rows[0].Emoji != "❤️" {
		t.Fatalf("history reaction missing: %v", err)
	}
}

func TestEmbeddedHistoryReactionsPreserveLiveRemoval(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	target := webMsg("target", false, 100, "", text("original"))
	target.Message.Reactions = []*waWeb.Reaction{{Key: &waCommon.MessageKey{ID: proto.String("snapshot"), RemoteJID: proto.String(aliceLID.String())}, Text: proto.String("👨‍👩‍👧‍👦"), SenderTimestampMS: proto.Int64(101000)}}
	sync := historySync(waHistorySync.HistorySync_ON_DEMAND, &waHistorySync.Conversation{ID: proto.String(aliceLID.String()), Messages: []*waHistorySync.HistorySyncMsg{target}})
	c.onHistorySync(sync)
	rows, err := c.store.MessageReactions(context.Background(), alicePN.String(), "target")
	if err != nil || len(rows) != 1 || rows[0].Emoji != "👨‍👩‍👧‍👦" || rows[0].ReactorJID != alicePN.String() {
		t.Fatalf("embedded reaction missing: %v", err)
	}
	c.onMessage(liveMessage(alicePN, alicePN, "remove", false, "", reactionPayload("target", "", 102000)))
	c.onHistorySync(sync)
	rows, err = c.store.MessageReactions(context.Background(), alicePN.String(), "target")
	if err != nil || len(rows) != 0 {
		t.Fatal("older snapshot resurrected removal")
	}
}

func TestEmbeddedHistoryReactionIdentityValidation(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	makeMessage := func(key *waCommon.MessageKey, at int64) *waWeb.WebMessageInfo {
		return &waWeb.WebMessageInfo{Key: &waCommon.MessageKey{ID: proto.String("target")}, Reactions: []*waWeb.Reaction{{Key: key, Text: proto.String("👍"), SenderTimestampMS: proto.Int64(at)}}}
	}
	canon := func(j types.JID) types.JID { return c.Canonical(context.Background(), j) }
	for _, tc := range []struct {
		name string
		key  *waCommon.MessageKey
		at   int64
	}{
		{"missing participant", &waCommon.MessageKey{ID: proto.String("event")}, 1000},
		{"missing timestamp", &waCommon.MessageKey{ID: proto.String("event"), Participant: proto.String(alicePN.String())}, 0},
		{"foreign chat", &waCommon.MessageKey{ID: proto.String("event"), Participant: proto.String(alicePN.String()), RemoteJID: proto.String(alicePN.String())}, 1000},
		{"missing event ID", &waCommon.MessageKey{Participant: proto.String(alicePN.String())}, 1000},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if len(c.historyReactions(testGroup, testGroup.String(), makeMessage(tc.key, tc.at), canon)) != 0 {
				t.Fatal("ambiguous history reaction accepted")
			}
		})
	}
	key := &waCommon.MessageKey{ID: proto.String("event"), Participant: proto.String(aliceLID.String()), RemoteJID: proto.String(testGroup.String())}
	rows := c.historyReactions(testGroup, testGroup.String(), makeMessage(key, 1000), canon)
	if len(rows) != 1 || rows[0].ReactorJID != alicePN.String() {
		t.Fatal("group reactor not canonicalized")
	}
	// An incomplete later snapshot does not delete a previously observed reaction.
	if len(c.historyReactions(testGroup, testGroup.String(), &waWeb.WebMessageInfo{Key: &waCommon.MessageKey{ID: proto.String("target")}}, canon)) != 0 {
		t.Fatal("invented snapshot removal")
	}
}

func TestEmbeddedHistoryRejectsForeignParent(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	message := &waWeb.WebMessageInfo{Key: &waCommon.MessageKey{ID: proto.String("collision"), RemoteJID: proto.String(alicePN.String())}, Reactions: []*waWeb.Reaction{{Key: &waCommon.MessageKey{ID: proto.String("event"), Participant: proto.String(alicePN.String()), RemoteJID: proto.String(testGroup.String())}, Text: proto.String("👍"), SenderTimestampMS: proto.Int64(1000)}}}
	if len(c.historyReactions(testGroup, testGroup.String(), message, types.JID.ToNonAD)) != 0 {
		t.Fatal("reaction attached from another parent conversation")
	}
}

func TestSingleAppShoppingReactionScope(t *testing.T) {
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-b")
	t.Setenv("HA_DOT_REACTION_CHATS", "")
	c, _, _, _ := newTestClient(t)
	ctx := context.Background()
	chat := alicePN.String()
	c.onMessage(liveMessage(alicePN, alicePN, "item", false, "", text("shopping item")))
	for i, tc := range []struct{ scope, emoji, want string }{
		{"", "👍🏻", ""},
		{testGroup.String(), "😢", ""},
		{chat, "👍🏻", "👍🏻"},
		{chat, "😢", "😢"},
		{chat, "", ""},
	} {
		t.Setenv("HA_DOT_REACTION_CHATS", tc.scope)
		id := fmt.Sprintf("action-%d", i)
		c.onMessage(liveMessage(alicePN, alicePN, id, false, "", reactionPayload("item", tc.emoji, int64(100000+i))))
		rows, err := c.store.MessageReactions(ctx, chat, "item")
		if err != nil || (tc.want == "" && len(rows) != 0) || (tc.want != "" && (len(rows) != 1 || rows[0].Emoji != tc.want)) {
			t.Fatalf("unexpected reaction at step %d", i)
		}
	}
}

func TestReactionFixtureIngestionBoundaries(t *testing.T) {
	begin := time.Unix(100, 0).UTC()
	end := begin.Add(time.Hour)
	startText, endText := begin.Format(time.RFC3339), end.Format(time.RFC3339)
	for _, tc := range []struct {
		name, id   string
		now, event time.Time
		start, end string
		want       bool
	}{
		{"active", "target", begin, begin, startText, endText, true},
		{"wrong message", "other", begin, begin, startText, endText, false},
		{"expired", "target", end, begin, startText, endText, false},
		{"historical replay", "target", begin, begin.Add(-time.Second), startText, endText, false},
		{"future event", "target", begin, end, startText, endText, false},
		{"missing deadline", "target", begin, begin, startText, "", false},
		{"ongoing scope", "", begin, begin, "", "", true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := store.Reaction{MessageID: "target", EventAt: tc.event.UnixMilli()}
			if got := withinReactionFixture(r, tc.now, tc.id, tc.start, tc.end); got != tc.want {
				t.Fatalf("allowed=%v, want %v", got, tc.want)
			}
		})
	}
}

func TestReactionAcceptedSendArchivedWithoutEcho(t *testing.T) {
	c, fake, _, _ := newTestClient(t)
	ctx := context.Background()
	target := incoming(alicePN, alicePN, "target", 100, "hello")
	archive(t, c, target)
	if err := c.React(ctx, alicePN, target, "🎧"); err != nil {
		t.Fatal(err)
	}
	fake.sendErr = fmt.Errorf("offline")
	if err := c.React(ctx, alicePN, target, ""); err == nil {
		t.Fatal("failed removal reported success")
	}
	rows, err := c.store.MessageReactions(ctx, alicePN.String(), "target")
	if err != nil || len(rows) != 1 || rows[0].Emoji != "🎧" || rows[0].EventID != "OUT1" || rows[0].ReactorJID != ownJID.ToNonAD().String() {
		t.Fatalf("accepted reaction missing or changed after failed removal: %v %v", rows, err)
	}
}

func TestReactionStandingScope(t *testing.T) {
    path := filepath.Join(t.TempDir(), "scope.json")
    t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
    t.Setenv("HA_CHAT_REACTION_SCOPE", path)
    t.Setenv("HA_DOT_REACTION_CHATS", "")
    t.Setenv("HA_DOT_REACTION_FIXTURE_MESSAGE_ID", "other")
    c, _, _, _ := newTestClient(t)
    c.onMessage(liveMessage(alicePN, alicePN, "target", false, "", text("item")))
    now := time.Now().Unix()
    for i, tc := range []struct{cfg string; accept bool}{
        {fmt.Sprintf(`{"expires":%d,"chats":{"other@g.us":true}}`, now+60), false},
        {fmt.Sprintf(`{"expires":%d,"chats":{%q:true}}`, now+60, alicePN.String()), true},
        {fmt.Sprintf(`{"expires":%d,"all":true}`, now-1), false},
        {fmt.Sprintf(`{"expires":%d,"all":true}`, now+60), true},
        {`{`, false},
    } {
        if err := os.WriteFile(path, []byte(tc.cfg), 0600); err != nil {t.Fatal(err)}
        id := fmt.Sprintf("item%d",i)
        c.onMessage(liveMessage(alicePN, alicePN, id, false, "", text("item")))
        c.onMessage(liveMessage(alicePN, alicePN, fmt.Sprintf("r%d",i), false, "", reactionPayload(id, "✅", 100000)))
        rows, err := c.store.MessageReactions(context.Background(),alicePN.String(),id)
        if err != nil || (len(rows)==1)!=tc.accept { t.Fatalf("configuration %d: observed %d, err %v", i,len(rows),err) }
    }
}
