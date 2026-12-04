package mcpserver

import (
	"context"
	"encoding/json"
	"errors"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type cloudBoundaryFake struct {
	fakeWA
	loseConfirmation bool
}

func (f *cloudBoundaryFake) PostStatus(ctx context.Context, text string) (store.Message, error) {
	result, err := f.fakeWA.PostStatus(ctx, text)
	if err == nil && f.loseConfirmation {
		err = errors.New("fixture lost confirmation")
	}
	return result, err
}
func (f *cloudBoundaryFake) RejectCall(ctx context.Context, id string) (store.Call, error) {
	result, err := f.fakeWA.RejectCall(ctx, id)
	if err == nil && f.loseConfirmation {
		err = errors.New("fixture lost confirmation")
	}
	return result, err
}

func TestCloudStatusAudienceAndCallIdentity(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, tool := range []string{"post_status", "reject_call"} {
			for _, mode := range []string{"allowed", "read-only", "permission-denied", "lost-confirmation"} {
				t.Run(account+"/"+tool+"/"+mode, func(t *testing.T) {
					ctx := context.Background()
					fake := &cloudBoundaryFake{loseConfirmation: mode == "lost-confirmation"}
					opts := Options{ReadOnly: mode == "read-only", AllowStatus: true, AllowRecipients: []string{alice}}
					if mode == "permission-denied" {
						if tool == "post_status" {
							opts.AllowStatus = false
						} else {
							opts.AllowRecipients = []string{stranger}
						}
					}
					args := map[string]any{"call_id": "RING"}
					if tool == "post_status" {
						args = map[string]any{"text": "Fixture שלום 👩🏽‍💻", "kind": "", "data": "", "path": "", "caption": "", "mime_type": ""}
					}
					constraints := map[string][]json.RawMessage{}
					for k, v := range args {
						raw, _ := json.Marshal(v)
						constraints[k] = []json.RawMessage{raw}
					}
					if tool == "reject_call" {
						constraints["call_id"] = append(constraints["call_id"], json.RawMessage(`"OLD"`), json.RawMessage(`"missing"`))
					}
					now := time.Now()
					expiry := now.Add(time.Minute)
					scope, err := CloudScope([]CloudGrant{{Tool: tool, StartsAt: now.Add(-time.Minute), ExpiresAt: expiry, Arguments: constraints}}, func() time.Time { return now })
					if err != nil {
						t.Fatal(err)
					}
					server, err := New(account, fake, callStore(t), opts)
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
							t.Fatal("read-only tool exposure")
						}
					} else if len(listed.Tools) != 1 || listed.Tools[0].Name != tool {
						t.Fatal("wrong catalog")
					}
					deny := func(name string, input map[string]any) {
						t.Helper()
						count := len(fake.sent)
						result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: input})
						if err == nil && (result == nil || !result.IsError) {
							t.Fatal("unapproved request accepted")
						}
						if len(fake.sent) != count {
							t.Fatal("unapproved effect dispatched")
						}
					}
					clone := func() map[string]any {
						out := map[string]any{}
						for k, v := range args {
							out[k] = v
						}
						return out
					}
					for field := range args {
						input := clone()
						delete(input, field)
						deny(tool, input)
					}
					deny("list_calls", map[string]any{"limit": 1})
					deny("list_status_updates", map[string]any{"limit": 1})
					input := clone()
					if tool == "post_status" {
						input["Text"] = "different"
					} else {
						input["Call_ID"] = "OLD"
					}
					deny(tool, input)
					if tool == "post_status" {
						for _, field := range []string{"text", "data", "path"} {
							input := clone()
							input[field] = "unapproved"
							deny(tool, input)
						}
					} else {
						deny(tool, map[string]any{"call_id": "missing"})
						if mode != "permission-denied" {
							deny(tool, map[string]any{"call_id": "OLD"})
						}
					}
					if mode == "read-only" || mode == "permission-denied" {
						deny(tool, args)
						return
					}
					var out map[string]any
					result := call(t, client, tool, args, &out)
					if len(fake.sent) != 1 {
						t.Fatal("effect repeated or skipped")
					}
					if mode == "lost-confirmation" {
						if !result.IsError {
							t.Fatal("unknown outcome reported as success")
						}
					} else {
						if result.IsError {
							t.Fatal("approved operation failed")
						}
						if tool == "post_status" && (out["text"] != args["text"] || out["chat_jid"] != store.StatusChat) {
							t.Fatal("status result changed")
						}
						if tool == "reject_call" && (out["call_id"] != "RING" || out["caller"] != alice || out["status"] != store.CallRejected) {
							t.Fatal("call identity/result changed")
						}
					}
					now = expiry
					deny(tool, args)
					listed, err = client.ListTools(ctx, nil)
					if err != nil || len(listed.Tools) != 0 {
						t.Fatal("expired tools exposed")
					}
				})
			}
		}
	}
}
