package mcpserver

import (
	"strings"
	"testing"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
)

func TestWholeMCPReply(t *testing.T) {
	fake := &fakeWA{}
	cs := connect(t, fake, storetest.New(t), Options{})
	var sent Message
	text := "🤖 " + strings.Repeat("א", 8190)
	call(t, cs, "send_message", map[string]any{"recipient": "+31600000001", "text": text}, &sent)
	if sent.ID != "OUT1" || !sent.FromMe || len(fake.sent) != 1 || fake.sent[0] != "31600000001@s.whatsapp.net: "+text {
		t.Fatal("worker rejected or changed the complete reply")
	}
}
