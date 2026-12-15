package wa

import (
	"context"
	"strings"
	"testing"

	"go.mau.fi/whatsmeow/types"
)

// Exercise the actual linked-device client up to the fake network boundary.
func TestWholeNoteReply(t *testing.T) {
	c, fake, _, _ := newTestClient(t)
	fake.groups[testGroup] = &types.GroupInfo{JID: testGroup, AddressingMode: types.AddressingModeLID}
	quote := incoming(testGroup, alicePN, "Q1", 100, "original")
	archive(t, c, quote)
	text := "🤖 " + strings.Repeat("א", 8190)
	m, err := c.SendText(context.Background(), testGroup.String(), text, &quote)
	if err != nil || len(fake.sent) != 1 || m.Text != text || m.ChatJID != testGroup.String() {
		t.Fatal("single same-chat send failed")
	}
	ext := fake.sent[0].msg.GetExtendedTextMessage()
	if ext.GetText() != text || ext.GetContextInfo().GetStanzaID() != "Q1" {
		t.Fatal("truncated or misdirected reply")
	}
}
