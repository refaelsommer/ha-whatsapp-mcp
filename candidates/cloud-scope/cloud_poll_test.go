package mcpserver

import (
	"context"
	"encoding/json"
	"fmt"
	"reflect"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

func TestCloudPollExactArgumentsAndResultScope(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx := context.Background()
			fake := &fakeWA{}
			st := interactStore(t)
			question := "בדיקת סקר 🗳️"
			options := []string{"כן 👍🏽", "לא 👨‍👩‍👧‍👦"}
			ref, err := proto.Marshal(&waE2E.PollCreationMessage{Name: proto.String(question), Options: []*waE2E.PollCreationMessage_Option{{OptionName: proto.String(options[0])}, {OptionName: proto.String(options[1])}}, SelectableOptionsCount: proto.Uint32(1)})
			if err != nil {
				t.Fatal(err)
			}
			if err = st.Save(ctx, nil, []store.Message{{ChatJID: alice, MessageID: "approved-poll", Timestamp: 1, MediaType: store.MediaPoll, MediaRef: ref}}); err != nil {
				t.Fatal(err)
			}
			normal := connect(t, fake, st, Options{AllowRecipients: []string{alice}})
			baseline, err := normal.ListTools(ctx, nil)
			if err != nil {
				t.Fatal(err)
			}
			now := time.Now()
			end := now.Add(time.Minute)
			allowed := func(value any) []json.RawMessage { raw, _ := json.Marshal(value); return []json.RawMessage{raw} }
			grants := []CloudGrant{
				{Tool: "send_poll", StartsAt: now.Add(-time.Second), ExpiresAt: end, Arguments: map[string][]json.RawMessage{"recipient": allowed(alice), "question": allowed(question), "options": allowed(options), "multiple": allowed(false)}},
				{Tool: "poll_results", StartsAt: now.Add(-time.Second), ExpiresAt: end, Arguments: map[string][]json.RawMessage{"chat_jid": allowed(alice), "message_id": allowed("approved-poll")}},
			}
			scope, err := CloudScope(grants, func() time.Time { return now })
			if err != nil {
				t.Fatal(err)
			}
			server, err := New(account, fake, st, Options{AllowRecipients: []string{alice}})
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
			catalog, err := client.ListTools(ctx, nil)
			if err != nil || len(catalog.Tools) != 2 {
				t.Fatal("poll tools missing", err)
			}
			for _, tool := range catalog.Tools {
				same := false
				for _, original := range baseline.Tools {
					if tool.Name == original.Name {
						same = reflect.DeepEqual(tool, original)
					}
				}
				if !same {
					t.Fatal("poll schema/description changed by relay")
				}
			}
			args := map[string]any{"recipient": alice, "question": question, "options": options, "multiple": false}
			for _, change := range []map[string]any{
				{"recipient": "31600000099@s.whatsapp.net"}, {"question": "different"}, {"options": []string{options[1], options[0]}}, {"options": []string{options[0]}}, {"multiple": true},
				{"Recipient": "31600000099@s.whatsapp.net"}, {"Question": "different"},
				{"Options": []string{"unapproved", "alternatives"}}, {"Multiple": true},
			} {
				mutated := map[string]any{}
				for k, v := range args {
					mutated[k] = v
				}
				for k, v := range change {
					mutated[k] = v
				}
				if !call(t, client, "send_poll", mutated, nil).IsError {
					t.Fatal("changed poll accepted")
				}
			}
			omitted := map[string]any{"recipient": alice, "question": question, "options": options}
			if !call(t, client, "send_poll", omitted, nil).IsError {
				t.Fatal("omitted constrained multiple accepted")
			}
			if len(fake.sent) != 0 {
				t.Fatal("denied poll reached backend")
			}
			if call(t, client, "send_poll", args, nil).IsError {
				t.Fatal("approved poll denied")
			}
			if len(fake.sent) != 1 || fake.sent[0] != fmt.Sprintf("poll %s %q %q multiple=false", alice, question, options) {
				t.Fatal("poll Unicode/options changed")
			}
			var result PollResultsOut
			if call(t, client, "poll_results", map[string]any{"chat_jid": alice, "message_id": "approved-poll"}, &result).IsError || result.Question != question || len(result.Options) != 2 || result.Options[0].Name != options[0] {
				t.Fatal("approved poll result mismatch")
			}
			for _, bad := range []map[string]any{{"chat_jid": alice, "message_id": "other"}, {"chat_jid": "31600000099@s.whatsapp.net", "message_id": "approved-poll"}, {"chat_jid": alice}} {
				if !call(t, client, "poll_results", bad, nil).IsError {
					t.Fatal("unapproved poll result exposed")
				}
			}
			now = end
			if !call(t, client, "send_poll", args, nil).IsError || len(fake.sent) != 1 {
				t.Fatal("expired poll dispatched")
			}
		})
	}
}
