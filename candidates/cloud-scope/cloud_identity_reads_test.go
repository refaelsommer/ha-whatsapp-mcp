package mcpserver

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudIdentityReadsBindExactSources(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, tool := range []string{"contact_info", "get_profile_picture", "group_info", "check_number"} {
			for _, mode := range []string{"listed", "unlisted"} {
				t.Run(account+"/"+tool+"/"+mode, func(t *testing.T) {
					ctx := context.Background()
					t.Setenv("HA_DOT_INVOCATION_SEND", "false")
					target := alice
					field := "jid"
					if tool == "group_info" {
						target = gaListed
						field = "chat_jid"
					}
					aliasPath := aliasRegistry(t, target)
					picture := []byte{0xff, 0xd8, 0xff, 0xe0, 1, 2, 3}
					fake := &fakeWA{contacts: map[string]wa.ContactInfo{alice: {JID: alice, Name: "Fixture 👩🏽‍💻"}}, groups: map[string]wa.Group{gaListed: {JID: gaListed, Name: "Fixture group", Members: []wa.GroupMember{{JID: alice, Role: "member"}}}}, registered: map[string]string{"+31600000001": alice}, picture: wa.Media{Kind: "image", MIMEType: "image/jpeg", Data: picture}}
					opts := Options{ReadOnly: true, AllowRecipients: []string{target}}
					if mode == "unlisted" {
						opts.AllowRecipients = []string{stranger}
					}
					args := map[string]any{field: testAlias}
					canonical := map[string]any{field: target}
					if tool == "get_profile_picture" {
						args["preview"] = true
						canonical["preview"] = true
					}
					if tool == "check_number" {
						field = "phones"
						args = map[string]any{field: []string{"+31600000001"}}
						canonical = args
					}
					constraints := map[string][]json.RawMessage{}
					for k, v := range canonical {
						raw, _ := json.Marshal(v)
						constraints[k] = []json.RawMessage{raw}
					}
					now := time.Now().UTC().Truncate(time.Second)
					var clock atomic.Int64
					clock.Store(now.Unix())
					expiry := now.Add(time.Minute)
					token := strings.Repeat("p", 32)
					handler, err := NewCloudEndpoint(account, fake, storetest.New(t), opts, token, strings.Repeat("l", 32), []CloudGrant{{Tool: tool, StartsAt: now.Add(-time.Minute), ExpiresAt: expiry, Arguments: constraints}}, func() time.Time { return time.Unix(clock.Load(), 0) })
					if err != nil {
						t.Fatal(err)
					}
					server := httptest.NewTLSServer(handler)
					defer server.Close()
					httpClient := server.Client()
					httpClient.Transport = downloadBearerTransport{httpClient.Transport, token}
					client, err := mcp.NewClient(&mcp.Implementation{Name: account}, nil).Connect(ctx, &mcp.StreamableClientTransport{Endpoint: server.URL, HTTPClient: httpClient, MaxRetries: -1, DisableStandaloneSSE: true}, nil)
					if err != nil {
						t.Fatal(err)
					}
					defer client.Close()
					count := func() int {
						return len(fake.contactCalls) + len(fake.pictureCalls) + len(fake.groupCalls) + len(fake.checkCalls)
					}
					clone := func() map[string]any {
						out := map[string]any{}
						for k, v := range args {
							out[k] = v
						}
						return out
					}
					denied := func(name string, input map[string]any) {
						t.Helper()
						before := count()
						res, err := client.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: input})
						if err == nil && (res == nil || !res.IsError) {
							t.Fatal("unapproved metadata request accepted")
						}
						if count() != before {
							t.Fatal("denied metadata lookup reached provider")
						}
					}
					for key := range args {
						input := clone()
						delete(input, key)
						denied(tool, input)
					}
					foreign := any(stranger)
					if tool == "check_number" {
						foreign = []string{"+31600000009"}
					}
					for _, key := range []string{field, strings.ToUpper(field)} {
						input := clone()
						input[key] = foreign
						denied(tool, input)
					}
					denied("search_contacts", map[string]any{"query": "fixture"})
					denied("list_chats", map[string]any{"query": "fixture"})
					if tool == "get_profile_picture" {
						input := clone()
						input["preview"] = false
						denied(tool, input)
					}
					// Group info intentionally has no upstream send-recipient gate: its
					// approved cloud source must therefore be enforced independently.
					if mode == "unlisted" && tool != "group_info" {
						denied(tool, args)
						return
					}
					switch tool {
					case "contact_info":
						var out ContactInfoOut
						if call(t, client, tool, args, &out).IsError || out.Contact.JID != alice || out.Contact.Name != "Fixture 👩🏽‍💻" {
							t.Fatal("contact identity changed")
						}
					case "group_info":
						var out GroupInfoOut
						if call(t, client, tool, args, &out).IsError || out.Group.JID != gaListed || len(out.Group.Members) != 1 || out.Group.Members[0].JID != alice {
							t.Fatal("group identity/members changed")
						}
					case "check_number":
						var out CheckNumberOut
						if call(t, client, tool, args, &out).IsError || len(out.Numbers) != 1 || out.Numbers[0].JID != alice || !out.Numbers[0].OnWhatsApp {
							t.Fatal("number result changed")
						}
					case "get_profile_picture":
						res := call(t, client, tool, args, nil)
						if res.IsError || len(res.Content) != 2 {
							t.Fatal("picture result unavailable")
						}
						img, ok := res.Content[1].(*mcp.ImageContent)
						if !ok || img.MIMEType != "image/jpeg" || !bytes.Equal(img.Data, picture) {
							t.Fatal("picture content changed")
						}
						if fake.pictureCalls[0] != alice+" preview=true" {
							t.Fatal("picture target/preview changed")
						}
					}
					if count() != 1 || len(fake.sent) != 0 {
						t.Fatal("metadata lookup repeated or dispatched write")
					}
					if tool != "check_number" {
						writeAlias(t, aliasPath, stranger)
						denied(tool, args)
						writeAlias(t, aliasPath, target)
					}
					clock.Store(expiry.Unix())
					denied(tool, args)
					listed, err := client.ListTools(ctx, nil)
					if err != nil || len(listed.Tools) != 0 {
						t.Fatal("expired metadata tools exposed")
					}
				})
			}
		}
	}
}
