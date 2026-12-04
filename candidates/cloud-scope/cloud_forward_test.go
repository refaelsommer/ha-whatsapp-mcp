package mcpserver

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudForwardSourceAndDestinationScope(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, backendAllowed := range []bool{true, false} {
			label := account + "/backend-denied"
			if backendAllowed {
				label = account + "/backend-allowed"
			}
			t.Run(label, func(t *testing.T) {
				ctx := context.Background()
				const destination = "31600000002@s.whatsapp.net"
				const other = "31600000003@s.whatsapp.net"
				st := interactStore(t)
				if err := st.Save(ctx, nil, []store.Message{
					{ChatJID: alice, MessageID: "approved", SenderJID: alice, Timestamp: 1, Text: "מקור 👍🏽"},
					{ChatJID: other, MessageID: "approved", SenderJID: other, Timestamp: 1, Text: "unapproved source"},
					{ChatJID: alice, MessageID: "other-message", SenderJID: alice, Timestamp: 1, Text: "unapproved message"},
				}); err != nil {
					t.Fatal(err)
				}
				now := time.Now()
				end := now.Add(time.Minute)
				allowed := func(value string) []json.RawMessage { raw, _ := json.Marshal(value); return []json.RawMessage{raw} }
				scope, err := CloudScope([]CloudGrant{{Tool: "forward_message", StartsAt: now.Add(-time.Second), ExpiresAt: end,
					Arguments: map[string][]json.RawMessage{"from_chat_jid": allowed(alice), "message_id": allowed("approved"), "recipient": allowed(destination)}}}, func() time.Time { return now })
				if err != nil {
					t.Fatal(err)
				}
				fake := &fakeWA{}
				recipients := []string{other}
				if backendAllowed {
					recipients = []string{destination}
				}
				server, err := New(account, fake, st, Options{AllowRecipients: recipients})
				if err != nil {
					t.Fatal(err)
				}
				server.AddReceivingMiddleware(scope)
				a, b := mcp.NewInMemoryTransports()
				ss, err := server.Connect(ctx, a, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer ss.Close()
				client, err := mcp.NewClient(&mcp.Implementation{Name: account}, nil).Connect(ctx, b, nil)
				if err != nil {
					t.Fatal(err)
				}
				defer client.Close()
				for _, args := range []map[string]any{
					{"from_chat_jid": other, "message_id": "approved", "recipient": destination},
					{"from_chat_jid": alice, "message_id": "other-message", "recipient": destination},
					{"from_chat_jid": alice, "message_id": "approved", "recipient": other},
					{"message_id": "approved", "recipient": destination},
					{"from_chat_jid": alice, "recipient": destination},
					{"from_chat_jid": alice, "message_id": "approved"},
				} {
					if !call(t, client, "forward_message", args, nil).IsError {
						t.Fatal("unapproved forward accepted")
					}
				}
				if len(fake.sent) != 0 {
					t.Fatal("denied forward reached provider")
				}
				args := map[string]any{"from_chat_jid": alice, "message_id": "approved", "recipient": destination}
				var out Message
				result := call(t, client, "forward_message", args, &out)
				if backendAllowed {
					if result.IsError || len(fake.sent) != 1 || out.ChatJID != destination || out.Text != "מקור 👍🏽" {
						t.Fatal("approved forward failed or changed content")
					}
				} else if !result.IsError || len(fake.sent) != 0 {
					t.Fatal("cloud grant bypassed backend recipient permission")
				}
				sent := len(fake.sent)
				now = end
				if !call(t, client, "forward_message", args, nil).IsError || len(fake.sent) != sent {
					t.Fatal("expired forward dispatched")
				}
			})
		}
	}
}
