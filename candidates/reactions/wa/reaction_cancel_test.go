// SPDX-License-Identifier: MPL-2.0
package wa

import (
	"context"
	"net"
	"os"
	"path/filepath"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

func cancellationSocket(t *testing.T) func(string) {
	t.Helper()
	dir := t.TempDir()
	socket := filepath.Join(dir, "c.sock")
	listener, err := net.ListenUnixgram("unixgram", &net.UnixAddr{Name: socket, Net: "unixgram"})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { listener.Close() })
	enabled := filepath.Join(dir, "reactions.json")
	if err := os.WriteFile(enabled, []byte(`{"🔔":0}`), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("HA_INVOCATION_REACTIONS_FILE", enabled)
	t.Setenv("HA_DOT_SOURCE_EVENTS", "true")
	t.Setenv("HA_DOT_EVENT_SOCKET", socket)
	return func(want string) {
		t.Helper()
		wait := time.Second
		if want == "" {
			wait = 40 * time.Millisecond
		}
		if err := listener.SetReadDeadline(time.Now().Add(wait)); err != nil {
			t.Fatal(err)
		}
		var buf [256]byte
		n, _, err := listener.ReadFromUnix(buf[:])
		if timeout, ok := err.(net.Error); ok && timeout.Timeout() && want == "" {
			return
		}
		if err != nil || string(buf[:n]) != want {
			t.Fatalf("got %q, %v, want %q", buf[:n], err, want)
		}
	}
}

func TestOwnerClear(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	read := cancellationSocket(t)
	const target = "owner-clear-target"
	chat := alicePN.String()
	device := ownJID
	device.Device = 4
	now := time.Now().UnixMilli() - 1000
	stamp := func(at int64) string { return time.UnixMilli(at).UTC().Format(time.RFC3339Nano) }
	send := func(emoji string, at int64) {
		c.onMessage(liveMessage(alicePN, device, "event", true, "", reactionPayload(target, emoji, at)))
	}
	send("", now-10) // No outstanding reaction.
	send("🔔", now)
	read("SOURCE1 reaction " + stamp(now) + " " + target + " " + chat)
	send("", now)
	send("", now-1)
	send("", now+3600000)
	c.onMessage(liveMessage(alicePN, alicePN, "member", false, "", reactionPayload(target, "", now+1)))
	c.onMessage(liveMessage(alicePN, device, "other", true, "", reactionPayload("other", "", now+1)))
	c.onMessage(liveMessage(testGroup, device, "group", true, "", reactionPayload(target, "", now+1)))
	missing := reactionPayload(target, "", now+1)
	missing.ReactionMessage.Text = nil
	c.onMessage(liveMessage(alicePN, device, "omitted", true, "", missing))
	send("", now+2)
	read("CANCEL1 " + stamp(now+2) + " " + target + " " + chat)
	send("", now+2)
	send("", now+3)
	noteLocalReaction(chat, target, "👀", now+4)
	send("👀", now+4)
	send("👀", now+5)
	noteLocalReaction(chat, target, "🤔", now+6)
	send("🤔", now+7)
	send("", now+6)
	send("", now+8)
	read("CANCEL1 " + stamp(now+8) + " " + target + " " + chat)
	noteLocalReaction(chat, target, "👀", now+9)
	noteLocalReaction(chat, target, "", now+10)
	send("", now+10)
	send("", now+11)
	noteLocalReaction(chat, target, "🤔", now+12)
	send("👍", now+13)
	send("", now+14)
	noteLocalReaction(chat, target, "✅", now+15)
	send("", now+16)
	read("")
}

func TestOwnerMarkerLocalSendWithoutEcho(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	t.Setenv("HA_DOT_SOURCE_EVENTS", "true")
	ctx := context.Background()
	target := incoming(alicePN, alicePN, "no-echo-target", 100, "hello")
	archive(t, c, target)
	if err := c.React(ctx, alicePN, target, "👀"); err != nil {
		t.Fatal(err)
	}
	ownerMarkers.Lock()
	marker := ownerMarkers.latest[reactionTarget{chat: alicePN.String(), message: target.MessageID}]
	ownerMarkers.Unlock()
	if !marker.armed {
		t.Fatal("local status did not register")
	}
	wire := c.cli.BuildReaction(alicePN, alicePN, target.MessageID, "")
	data, err := proto.Marshal(wire)
	if err != nil {
		t.Fatal(err)
	}
	var msg waE2E.Message
	if err := proto.Unmarshal(data, &msg); err != nil || msg.GetReactionMessage().Text == nil || msg.GetReactionMessage().GetText() != "" {
		t.Fatal("clear lost explicit empty text on the wire")
	}
}

func TestMemberReactionClear(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	read := cancellationSocket(t)
	const target = "member-clear-target"
	now := time.Now().UnixMilli() - 1000
	packet := func(header string, at int64) string {
		return header + " " + time.UnixMilli(at).UTC().Format(time.RFC3339Nano) + " " + target + " " + testGroup.String() + " " + alicePN.String()
	}
	send := func(emoji string, at int64) {
		c.onMessage(liveMessage(testGroup, aliceLID, "member-event", false, "", reactionPayload(target, emoji, at)))
	}
	send("👀", now-4)
	send("", now-3)
	read(packet("CANCEL2", now-3))
	send("🤔", now-2)
	send("", now-1)
	read(packet("CANCEL2", now-1))
	send("🔔", now)
	read(packet("SOURCE2 reaction", now))
	send("", now-1)
	send("", now)
	c.onMessage(liveMessage(testGroup, ownJID, "own", true, "", reactionPayload(target, "", now+1)))
	other := alicePN
	other.User = "44444444444"
	c.onMessage(liveMessage(testGroup, other, "wrong", false, "", reactionPayload(target, "", now+1)))
	c.onMessage(liveMessage(alicePN, alicePN, "other-chat", false, "", reactionPayload(target, "", now+1)))
	c.onMessage(liveMessage(testGroup, alicePN, "other-id", false, "", reactionPayload("other-id", "", now+1)))
	missing := reactionPayload(target, "", now+1)
	missing.ReactionMessage.Text = nil
	c.onMessage(liveMessage(testGroup, alicePN, "nil", false, "", missing))
	noteLocalReaction(testGroup.String(), target, "🤔", now+1)
	send("", now+2)
	read(packet("CANCEL2", now+2))
	send("", now+2)
	send("", now+3)
	send("🔔", now+4)
	read(packet("SOURCE2 reaction", now+4))
	send("👍", now+5)
	send("", now+6)
	read("")
	if c.HasOwnerInvocationReaction(testGroup.String(), target, time.UnixMilli(now).Unix()) {
		t.Fatal("member event created owner attestation")
	}
}

// Some senders omit the optional empty string on a clear. Exercise the
// serialized form, including the full target key, through the live receiver.
func TestPhoneOmittedReactionClear(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	read := cancellationSocket(t)
	chat := alicePN.String()
	for i, emoji := range []string{"👀", "🤔"} {
		target := "clear-on-request"
		now := time.Now().UnixMilli() - 2000 + int64(i)*500
		noteLocalReaction(chat, target, emoji, now)
		wire := c.cli.BuildReaction(alicePN, ownJID, target, "")
		wire.ReactionMessage.SenderTimestampMS = proto.Int64(now + 200)
		wire.ReactionMessage.Text = nil
		data, err := proto.Marshal(wire)
		if err != nil {
			t.Fatal(err)
		}
		var msg waE2E.Message
		if err := proto.Unmarshal(data, &msg); err != nil {
			t.Fatal(err)
		}
		event := liveMessage(alicePN, ownJID, "phone-clear", true, "", &msg)
		event.Info.Timestamp = time.UnixMilli(now + 200).Truncate(time.Second)
		c.onMessage(event)
		read("CANCEL1 " + time.UnixMilli(now+200).UTC().Format(time.RFC3339Nano) + " " + target + " " + chat)
		c.onMessage(event)
		read("")
	}
}

func TestOmittedClearRequiresExactProof(t *testing.T) {
	c, _, _, _ := newTestClient(t)
	read := cancellationSocket(t)
	now := time.Now().UnixMilli() - 1000
	target := "guarded-target"
	noteLocalReaction(alicePN.String(), target, "🤔", now)
	for _, invalid := range []string{"wrong-chat", "missing-author", "grouped", "old", "other-actor", "no-time", "valid"} {
		wire := c.cli.BuildReaction(alicePN, ownJID, target, "")
		body := wire.ReactionMessage
		body.Text = nil
		body.SenderTimestampMS = proto.Int64(now + 100)
		event := liveMessage(alicePN, ownJID, invalid, true, "", wire)
		event.Info.Timestamp = time.UnixMilli(now + 100)
		switch invalid {
		case "wrong-chat":
			body.Key.RemoteJID = proto.String(testGroup.String())
		case "missing-author":
			body.Key.FromMe = nil
		case "grouped":
			body.GroupingKey = proto.String("👍")
		case "old":
			event.Info.Timestamp = event.Info.Timestamp.Add(-time.Minute)
		case "other-actor":
			event.Info.IsFromMe = false
			event.Info.Sender = alicePN
		case "no-time":
			body.SenderTimestampMS = nil
		}
		c.onMessage(event)
		if invalid != "valid" {
			read("")
		}
	}
	read("CANCEL1 " + time.UnixMilli(now+100).UTC().Format(time.RFC3339Nano) + " " + target + " " + alicePN.String())
}
