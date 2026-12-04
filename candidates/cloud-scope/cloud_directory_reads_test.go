package mcpserver

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type cloudDirectoryFake struct {
	*fakeWA
	queries []string
	label   string
}

func (f *cloudDirectoryFake) Contacts(_ context.Context, query string) ([]wa.Contact, error) {
	f.queries = append(f.queries, query)
	return []wa.Contact{{JID: alice, Name: f.label + " 👩🏽‍💻"}, {JID: stranger, Name: f.label + " second match"}}, nil
}

// These tools deliberately preserve upstream listing scope. A query is not an
// immutable source identity, and send-recipient permissions do not filter reads.
func TestCloudDirectoryReadsPreserveExplicitListingScope(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, tool := range []string{"list_chats", "search_contacts", "list_calls", "list_status_updates"} {
			t.Run(account+"/"+tool, func(t *testing.T) {
				ctx := context.Background()
				st := callStore(t)
				label := account + " fixture"
				if err := st.Save(ctx, []store.Chat{{JID: alice, Name: label}, {JID: stranger, Name: label + " second match"}}, []store.Message{
					{ChatJID: store.StatusChat, MessageID: "approved-status", SenderJID: alice, Timestamp: 300, Text: label + " 🤖"},
					{ChatJID: store.StatusChat, MessageID: "other-status", SenderJID: stranger, Timestamp: 301, Text: "UNAPPROVED_AUTHOR"},
					{ChatJID: store.StatusChat, MessageID: "old-status", SenderJID: alice, Timestamp: 100, Text: "BEFORE_BOUNDARY"},
				}); err != nil {
					t.Fatal(err)
				}
				fake := &cloudDirectoryFake{fakeWA: &fakeWA{names: map[string]string{alice: label}}, label: label}
				args := map[string]any{}
				switch tool {
				case "list_chats":
					args = map[string]any{"query": label, "archived": "include", "limit": 10}
				case "search_contacts":
					args = map[string]any{"query": label}
				case "list_calls":
					args = map[string]any{"since": time.Unix(75, 0).UTC().Format(time.RFC3339), "limit": 10}
				case "list_status_updates":
					args = map[string]any{"since": time.Unix(150, 0).UTC().Format(time.RFC3339), "from": alice, "limit": 10}
				}
				constraints := map[string][]json.RawMessage{}
				for k, v := range args {
					raw, _ := json.Marshal(v)
					constraints[k] = []json.RawMessage{raw}
				}
				now := time.Now().UTC().Truncate(time.Second)
				var clock atomic.Int64
				clock.Store(now.Unix())
				expiry := now.Add(time.Minute)
				token := strings.Repeat("d", 32)
				handler, err := NewCloudEndpoint(account, fake, st, Options{ReadOnly: true, AllowRecipients: []string{alice}}, token, strings.Repeat("l", 32), []CloudGrant{{Tool: tool, StartsAt: now.Add(-time.Minute), ExpiresAt: expiry, Arguments: constraints}}, func() time.Time { return time.Unix(clock.Load(), 0) })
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
				clone := func() map[string]any {
					out := map[string]any{}
					for k, v := range args {
						out[k] = v
					}
					return out
				}
				denied := func(input map[string]any) {
					t.Helper()
					n := len(fake.queries)
					names := fake.namesCalls
					res, err := client.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: input})
					if err == nil && (res == nil || !res.IsError) {
						t.Fatal("broader listing accepted")
					}
					if len(fake.queries) != n || fake.namesCalls != names {
						t.Fatal("denied listing reached provider")
					}
				}
				for key := range args {
					input := clone()
					delete(input, key)
					denied(input)
					input = clone()
					input[strings.ToUpper(key)] = input[key]
					denied(input)
				}
				if _, ok := args["query"]; ok {
					input := clone()
					input["query"] = ""
					denied(input)
				}
				if _, ok := args["since"]; ok {
					input := clone()
					input["since"] = time.Unix(0, 0).UTC().Format(time.RFC3339)
					denied(input)
				}
				if _, ok := args["limit"]; ok {
					input := clone()
					input["limit"] = 500
					denied(input)
				}
				if tool == "list_chats" {
					input := clone()
					input["archived"] = "only"
					denied(input)
				}
				if tool == "list_status_updates" {
					input := clone()
					input["from"] = stranger
					denied(input)
				}
				switch tool {
				case "list_chats":
					var out ListChatsOut
					if call(t, client, tool, args, &out).IsError || len(out.Chats) != 2 {
						t.Fatal("chat query result changed")
					}
					seen := map[string]bool{}
					for _, c := range out.Chats {
						seen[c.JID] = true
						if !strings.HasPrefix(c.Name, label) {
							t.Fatal("foreign account label")
						}
					}
					if !seen[alice] || !seen[stranger] {
						t.Fatal("send allowlist incorrectly substituted for read scope")
					}
				case "search_contacts":
					var out SearchContactsOut
					if call(t, client, tool, args, &out).IsError || len(out.Contacts) != 2 || out.Contacts[0].Name != label+" 👩🏽‍💻" || out.Contacts[1].JID != stranger {
						t.Fatal("contact results changed")
					}
					if len(fake.queries) != 1 || fake.queries[0] != label {
						t.Fatal("contact query changed or repeated")
					}
				case "list_calls":
					var out ListCallsOut
					if call(t, client, tool, args, &out).IsError || len(out.Calls) != 3 {
						t.Fatal("call boundary changed")
					}
					if out.Calls[0].CallID != "RING" || out.Calls[1].CallID != "GROUP" || out.Calls[2].CallID != "OLD" || out.Calls[2].Caller != stranger || out.Calls[2].Status != store.CallMissed {
						t.Fatal("call ordering/status/scope changed")
					}
					if !out.Calls[1].Video || !out.Calls[1].Group || out.Calls[1].ChatName != "Family" {
						t.Fatal("group call metadata changed")
					}
				case "list_status_updates":
					var out ListStatusUpdatesOut
					res := call(t, client, tool, args, &out)
					if res.IsError || len(out.Authors) != 1 || out.Authors[0].JID != alice || len(out.Authors[0].Updates) != 1 || out.Authors[0].Updates[0].ID != "approved-status" || out.Authors[0].Updates[0].Text != label+" 🤖" {
						t.Fatal("status author/time/content changed")
					}
					raw, _ := json.Marshal(res)
					if strings.Contains(string(raw), "UNAPPROVED_AUTHOR") || strings.Contains(string(raw), "BEFORE_BOUNDARY") {
						t.Fatal("status exclusion failed")
					}
				}
				if len(fake.sent) != 0 {
					t.Fatal("listing caused write")
				}
				clock.Store(expiry.Unix())
				denied(args)
				listed, err := client.ListTools(ctx, nil)
				if err != nil || len(listed.Tools) != 0 {
					t.Fatal("expired listing exposed")
				}
			})
		}
	}
}
