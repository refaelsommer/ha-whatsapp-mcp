package mcpserver

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"go.mau.fi/whatsmeow/types"
)

type cloudChatActionFake struct {
	fakeWA
	lose                      bool
	contactName, contactPhone string
}

func (f *cloudChatActionFake) outcome(err error) error {
	if err == nil && f.lose {
		return errors.New("fixture confirmation lost")
	}
	return err
}
func (f *cloudChatActionFake) SendLocation(ctx context.Context, to string, lat, lon float64, name, address string) (store.Message, error) {
	m, e := f.fakeWA.SendLocation(ctx, to, lat, lon, name, address)
	return m, f.outcome(e)
}
func (f *cloudChatActionFake) SendContact(ctx context.Context, to, name, phone string) (store.Message, error) {
	f.contactName, f.contactPhone = name, phone
	m, e := f.fakeWA.SendContact(ctx, to, name, phone)
	return m, f.outcome(e)
}
func (f *cloudChatActionFake) SetChatState(ctx context.Context, chat types.JID, flags store.ChatFlags) error {
	return f.outcome(f.fakeWA.SetChatState(ctx, chat, flags))
}
func (f *cloudChatActionFake) SetDisappearingTimer(ctx context.Context, chat types.JID, timer time.Duration) error {
	return f.outcome(f.fakeWA.SetDisappearingTimer(ctx, chat, timer))
}
func (f *cloudChatActionFake) SetTyping(_ context.Context, chat types.JID, on bool) error {
	f.sent = append(f.sent, fmt.Sprintf("typing %s %v", chat, on))
	return f.outcome(nil)
}

func TestCloudChatActionsRetainRecipientAndWriteScope(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, tool := range []string{"send_location", "send_contact", "set_chat_state", "set_disappearing_timer", "typing"} {
			for _, mode := range []string{"allowed", "read-only", "recipient-denied", "lost-confirmation", "unconfigured-typing"} {
				if mode == "unconfigured-typing" && tool != "typing" {
					continue
				}
				t.Run(account+"/"+tool+"/"+mode, func(t *testing.T) {
					ctx := context.Background()
					fake := &cloudChatActionFake{lose: mode == "lost-confirmation"}
					opts := Options{ReadOnly: mode == "read-only", AllowRecipients: []string{alice}}
					if mode == "recipient-denied" {
						opts.AllowRecipients = []string{stranger}
					}
					if mode == "unconfigured-typing" {
						opts.AllowRecipients = nil
					}
					args := map[string]any{"chat_jid": alice}
					field := "chat_jid"
					switch tool {
					case "send_location":
						field = "recipient"
						args = map[string]any{"recipient": alice, "latitude": 12.125, "longitude": -34.5, "name": "Fixture 🧭", "address": "Synthetic location"}
					case "send_contact":
						field = "recipient"
						args = map[string]any{"recipient": alice, "name": "Fixture 👩🏽‍💻", "phone": "+31600000003"}
					case "set_chat_state":
						args["archived"] = true
						args["pinned"] = true
						args["mute"] = "forever"
					case "set_disappearing_timer":
						args["timer"] = "24h"
					case "typing":
						args["on"] = true
					}
					constraints := map[string][]json.RawMessage{}
					for k, v := range args {
						raw, _ := json.Marshal(v)
						constraints[k] = []json.RawMessage{raw}
					}
					now := time.Now()
					end := now.Add(time.Minute)
					scope, err := CloudScope([]CloudGrant{{Tool: tool, StartsAt: now.Add(-time.Minute), ExpiresAt: end, Arguments: constraints}}, func() time.Time { return now })
					if err != nil {
						t.Fatal(err)
					}
					server, err := New(account, fake, interactStore(t), opts)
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
							t.Fatal("read-only tool exposed")
						}
					} else if len(listed.Tools) != 1 || listed.Tools[0].Name != tool {
						t.Fatal("tool missing")
					}
					clone := func() map[string]any {
						out := map[string]any{}
						for k, v := range args {
							out[k] = v
						}
						return out
					}
					denied := func(input map[string]any) {
						t.Helper()
						count := len(fake.sent)
						result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: input})
						if err == nil && (result == nil || !result.IsError) {
							t.Fatal("unapproved action accepted")
						}
						if len(fake.sent) != count {
							t.Fatal("denied action dispatched")
						}
					}
					for key := range args {
						input := clone()
						delete(input, key)
						denied(input)
					}
					for key, value := range map[string]any{field: stranger, strings.ToUpper(field): stranger} {
						input := clone()
						input[key] = value
						denied(input)
					}
					if tool == "typing" {
						input := clone()
						input["on"] = false
						denied(input)
						input["on"] = "true"
						denied(input)
					}
					if tool == "send_location" {
						input := clone()
						input["latitude"] = 12.126
						denied(input)
					}
					if mode == "read-only" || mode == "recipient-denied" || mode == "unconfigured-typing" {
						denied(args)
						return
					}
					var out map[string]any
					result := call(t, client, tool, args, &out)
					if len(fake.sent) != 1 {
						t.Fatal("action repeated or skipped")
					}
					if mode == "lost-confirmation" {
						if !result.IsError {
							t.Fatal("uncertain action reported success")
						}
					} else {
						if result.IsError {
							t.Fatal("approved action failed")
						}
						switch tool {
						case "send_location":
							if out["chat_jid"] != alice || out["id"] != "LOC1" || !strings.Contains(fake.sent[0], "12.125,-34.5") {
								t.Fatal("location changed")
							}
						case "send_contact":
							if out["chat_jid"] != alice || out["id"] != "CARD1" || fake.contactName != args["name"] || fake.contactPhone != args["phone"] {
								t.Fatal("contact changed")
							}
						case "set_chat_state":
							if out["jid"] != alice || out["archived"] != true || out["pinned"] == true || out["muted_until"] != "forever" {
								t.Fatal("archive/unpin/mute outcome changed")
							}
						case "set_disappearing_timer":
							if out["jid"] != alice || out["disappearing_timer"] != "24h" {
								t.Fatal("timer outcome changed")
							}
						case "typing":
							if out["chat_jid"] != alice || out["on"] != true {
								t.Fatal("typing outcome changed")
							}
						}
					}
					now = end
					denied(args)
					listed, err = client.ListTools(ctx, nil)
					if err != nil || len(listed.Tools) != 0 {
						t.Fatal("expired action exposed")
					}
				})
			}
		}
	}
}
