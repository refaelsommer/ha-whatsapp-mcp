package mcpserver

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudGroupAdministrationRetainsBackendPolicy(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, tool := range groupAdminTools {
			for _, mode := range []string{"allowed", "read-only", "flag-off", "recipient-denied", "invite-disabled", "partial-info"} {
				if mode == "invite-disabled" && tool != "group_invite_link" {
					continue
				}
				if mode == "partial-info" && tool != "set_group_info" {
					continue
				}
				t.Run(account+"/"+tool+"/"+mode, func(t *testing.T) {
					ctx := context.Background()
					fake := &fakeWA{}
					opts := Options{GroupAdmin: mode != "flag-off", ReadOnly: mode == "read-only", InviteLinks: mode != "invite-disabled", AllowRecipients: []string{gaListed, alice}}
					if mode == "recipient-denied" {
						opts.AllowRecipients = []string{stranger}
					}
					if mode == "partial-info" {
						fake.descriptionErr = errors.New("fixture description failure")
					}
					args := map[string]any{"chat_jid": gaListed}
					switch tool {
					case "create_group":
						args = map[string]any{"name": "Fixture 👨‍👩‍👧‍👦", "participants": []string{alice}}
					case "update_group_members":
						args["action"] = "add"
						args["members"] = []string{alice}
					case "set_group_info":
						args["name"] = "Fixture 👍🏽"
						args["description"] = "בדיקה"
					case "group_invite_link":
						args["reset"] = false
					}
					constraints := map[string][]json.RawMessage{}
					for field, value := range args {
						raw, _ := json.Marshal(value)
						constraints[field] = []json.RawMessage{raw}
					}
					// A cloud-approved participant still has to pass the upstream allowlist.
					memberField := ""
					if tool == "create_group" {
						memberField = "participants"
					}
					if tool == "update_group_members" {
						memberField = "members"
					}
					if memberField != "" {
						raw, _ := json.Marshal([]string{stranger})
						constraints[memberField] = append(constraints[memberField], raw)
					}
					now := time.Now()
					expires := now.Add(time.Minute)
					scope, err := CloudScope([]CloudGrant{{Tool: tool, StartsAt: now.Add(-time.Minute), ExpiresAt: expires, Arguments: constraints}}, func() time.Time { return now })
					if err != nil {
						t.Fatal(err)
					}
					server, err := New(account, fake, storetest.New(t), opts)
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
					hidden := mode == "read-only" || mode == "flag-off"
					if hidden && len(listed.Tools) != 0 {
						t.Fatal("write/capability flag overridden")
					}
					if !hidden && (len(listed.Tools) != 1 || listed.Tools[0].Name != tool) {
						t.Fatal("original group tool missing")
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
						before := len(fake.sent)
						result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: input})
						if err == nil && (result == nil || !result.IsError) {
							t.Fatal("group operation unexpectedly accepted")
						}
						if len(fake.sent) != before {
							t.Fatal("denied group operation reached provider")
						}
					}
					for field := range args {
						input := clone()
						delete(input, field)
						denied(input)
					}
					if tool != "create_group" {
						input := clone()
						input["chat_jid"] = gaUnlisted
						denied(input)
					}
					if tool == "group_invite_link" {
						input := clone()
						input["reset"] = true
						denied(input)
					}
					if tool == "update_group_members" {
						input := clone()
						input["action"] = "promote"
						denied(input)
					}
					if hidden || mode == "recipient-denied" || mode == "invite-disabled" {
						denied(args)
						return
					}
					if memberField != "" {
						input := clone()
						input[memberField] = []string{stranger}
						denied(input)
					}
					var out map[string]any
					result := call(t, client, tool, args, &out)
					if mode == "partial-info" {
						if !result.IsError || len(fake.sent) != 1 || !strings.HasPrefix(fake.sent[0], "name ") {
							t.Fatal("partial group change lost or repeated")
						}
					} else {
						wantCalls := 1
						if tool == "set_group_info" {
							wantCalls = 2
						}
						if result.IsError || len(fake.sent) != wantCalls {
							t.Fatal("approved group operation failed/repeated")
						}
						if tool == "create_group" {
							if out["jid"] != "120363000000000077@g.us" || out["name"] != args["name"] {
								t.Fatal("group creation output changed")
							}
						} else if out["jid"] != gaListed {
							t.Fatal("wrong result group")
						}
						if tool == "group_invite_link" && out["reset"] != false {
							t.Fatal("link reset changed")
						}
						if tool == "leave_group" && out["left"] != true {
							t.Fatal("leave result changed")
						}
					}
					now = expires
					denied(args)
					listed, err = client.ListTools(ctx, nil)
					if err != nil || len(listed.Tools) != 0 {
						t.Fatal("expired group tool still exposed")
					}
				})
			}
		}
	}
}
