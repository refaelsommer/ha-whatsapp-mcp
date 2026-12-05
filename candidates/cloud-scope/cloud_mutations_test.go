package mcpserver

import (
	"context"
	"encoding/json"
	"errors"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"go.mau.fi/whatsmeow/types"
)

type cloudMutationFake struct {
	fakeWA
	attempts    int
	loseReceipt bool
}

func (f *cloudMutationFake) outcome(err error) error {
	if err == nil && f.loseReceipt {
		return errors.New("fixture: provider confirmation lost")
	}
	return err
}
func (f *cloudMutationFake) React(ctx context.Context, chat types.JID, target store.Message, emoji string) error {
	f.attempts++
	return f.outcome(f.fakeWA.React(ctx, chat, target, emoji))
}
func (f *cloudMutationFake) EditMessage(ctx context.Context, chat types.JID, target store.Message, text string) (store.Message, error) {
	f.attempts++
	result, err := f.fakeWA.EditMessage(ctx, chat, target, text)
	return result, f.outcome(err)
}
func (f *cloudMutationFake) DeleteMessage(ctx context.Context, chat types.JID, target store.Message) error {
	f.attempts++
	return f.outcome(f.fakeWA.DeleteMessage(ctx, chat, target))
}
func (f *cloudMutationFake) MarkChatRead(ctx context.Context, chat types.JID) error {
	f.attempts++
	return f.outcome(f.fakeWA.MarkChatRead(ctx, chat))
}

func TestCloudMessageMutationsRetainUpstreamAuthorization(t *testing.T) {
	const edited = "תיקון 👨‍👩‍👧‍👦 👍🏽"
	for _, account := range []string{"person-a", "person-b"} {
		for _, tool := range []string{"react", "edit_message", "delete_message", "mark_read"} {
			for _, mode := range []string{"allowed", "recipient-denied", "read-only", "lost-confirmation"} {
				t.Run(account+"/"+tool+"/"+mode, func(t *testing.T) {
					ctx := context.Background()
					st := interactStore(t)
					fake := &cloudMutationFake{loseReceipt: mode == "lost-confirmation"}
					opts := Options{AllowRecipients: []string{alice}, ReadOnly: mode == "read-only"}
					if mode == "recipient-denied" {
						opts.AllowRecipients = []string{stranger}
					}
					args := map[string]any{"chat_jid": alice}
					if tool != "mark_read" {
						args["message_id"] = "MINE"
					}
					if tool == "react" {
						args["emoji"] = "👍🏽"
					}
					if tool == "edit_message" {
						args["text"] = edited
					}
					constraints := map[string][]json.RawMessage{}
					for key, value := range args {
						raw, _ := json.Marshal(value)
						constraints[key] = []json.RawMessage{raw}
					}
					// These targets are cloud-approved deliberately: upstream must still
					// reject deleted/missing messages and enforce own-message edit/delete.
					if tool != "mark_read" {
						for _, id := range []string{"A1", "MINEGONE", "missing"} {
							raw, _ := json.Marshal(id)
							constraints["message_id"] = append(constraints["message_id"], raw)
						}
					}
					if tool == "react" {
						constraints["emoji"] = append(constraints["emoji"], json.RawMessage(`""`))
					}
					now := time.Now()
					end := now.Add(time.Minute)
					scope, err := CloudScope([]CloudGrant{{Tool: tool, StartsAt: now.Add(-time.Second), ExpiresAt: end, Arguments: constraints}}, func() time.Time { return now })
					if err != nil {
						t.Fatal(err)
					}
					baseline := connect(t, &fakeWA{}, interactStore(t), opts)
					original, err := baseline.ListTools(ctx, nil)
					if err != nil {
						t.Fatal(err)
					}
					server, err := New(account, fake, st, opts)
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
					listed, err := client.ListTools(ctx, nil)
					if err != nil {
						t.Fatal(err)
					}
					if mode == "read-only" {
						if len(listed.Tools) != 0 {
							t.Fatal("read-only grant exposed a write tool")
						}
					} else {
						if len(listed.Tools) != 1 || listed.Tools[0].Name != tool {
							t.Fatal("requested original tool missing")
						}
						same := false
						for _, entry := range original.Tools {
							if entry.Name == tool {
								same = reflect.DeepEqual(entry, listed.Tools[0])
							}
						}
						if !same {
							t.Fatal("cloud relay rewrote upstream schema or description")
						}
					}
					clone := func() map[string]any {
						out := map[string]any{}
						for key, value := range args {
							out[key] = value
						}
						return out
					}
					denied := func(input map[string]any) {
						t.Helper()
						before := fake.attempts
						result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: input})
						if err == nil && (result == nil || !result.IsError) {
							t.Fatal("unapproved mutation accepted")
						}
						if fake.attempts != before {
							t.Fatal("denied mutation reached provider")
						}
					}
					other := clone()
					other["chat_jid"] = stranger
					denied(other)
					alternate := clone()
					alternate["Chat_JID"] = stranger
					denied(alternate)
					for field := range args {
						missing := clone()
						delete(missing, field)
						denied(missing)
					}
					if tool == "edit_message" {
						changed := clone()
						changed["text"] = "unapproved edit"
						denied(changed)
					}
					if tool == "react" {
						changed := clone()
						changed["emoji"] = "👎"
						denied(changed)
					}
					if tool != "mark_read" {
						for _, id := range []string{"MINEGONE", "missing"} {
							missing := clone()
							missing["message_id"] = id
							denied(missing)
						}
						if tool != "react" {
							incoming := clone()
							incoming["message_id"] = "A1"
							denied(incoming)
						}
					}
					if mode == "read-only" || mode == "recipient-denied" {
						denied(args)
						return
					}
					var out map[string]any
					result := call(t, client, tool, args, &out)
					if fake.attempts != 1 || len(fake.sent) != 1 {
						t.Fatal("write was repeated or skipped")
					}
					if mode == "lost-confirmation" {
						if !result.IsError {
							t.Fatal("lost confirmation reported success")
						}
					} else {
						if result.IsError || out["chat_jid"] != alice {
							t.Fatal("approved operation failed or wrong chat")
						}
						switch tool {
						case "edit_message":
							if out["text"] != edited || out["id"] != "MINE" {
								t.Fatal("edited Unicode or target changed")
							}
						case "delete_message":
							if out["deleted"] != true || out["message_id"] != "MINE" {
								t.Fatal("delete receipt changed")
							}
						case "react":
							if out["removed"] != false || !strings.Contains(fake.sent[0], "👍🏽") {
								t.Fatal("reaction changed")
							}
							removal := clone()
							removal["emoji"] = ""
							removal["message_id"] = "A1"
							var removed ReactOut
							if call(t, client, tool, removal, &removed).IsError || !removed.Removed || removed.MessageID != "A1" || fake.attempts != 2 {
								t.Fatal("approved incoming reaction removal failed")
							}
						}
					}
					now = end
					denied(args)
					expired, err := client.ListTools(ctx, nil)
					if err != nil || len(expired.Tools) != 0 {
						t.Fatal("expired mutation remained discoverable")
					}
				})
			}
		}
	}
}

func TestScopedPlainTextEdits(t *testing.T) {
	ctx := context.Background()
	st := interactStore(t)
	if err := st.Save(ctx, nil, []store.Message{
		{ChatJID: alice, MessageID: "photo", FromMe: true, MediaType: store.MediaImage, Timestamp: time.Now().Unix()},
		{ChatJID: alice, MessageID: "forwarded", FromMe: true, Forwarded: true, Text: "fixture", Timestamp: time.Now().Unix()},
	}); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(alice)
	now := time.Now()
	scope, err := accountCloudScope("person-a", []CloudGrant{{TextEditOnly: true, Tool: "edit_message", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Hour), Arguments: map[string][]json.RawMessage{"chat_jid": {raw}}}}, nil, st)
	if err != nil {
		t.Fatal(err)
	}
	fake := &cloudMutationFake{}
	server, err := New("edit-fixture", fake, st, Options{AllowRecipients: []string{alice}})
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
	client, err := mcp.NewClient(&mcp.Implementation{Name: "fixture"}, nil).Connect(ctx, b, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	for _, id := range []string{"photo", "forwarded", "A1", "missing", "MINE"} {
		result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "edit_message", Arguments: map[string]any{"chat_jid": alice, "message_id": id, "text": "updated"}})
		if err != nil || result.IsError != (id != "MINE") {
			t.Fatalf("unexpected edit decision for fixture %s: %v", id, err)
		}
	}
	if fake.attempts != 1 {
		t.Fatal("unexpected provider call count")
	}
}
