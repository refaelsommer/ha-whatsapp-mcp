package mcpserver

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"reflect"
	"sort"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudArchivePagingAndSearchIsolation(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx := context.Background()
			st := storetest.New(t)
			aliasPath := aliasRegistry(t, alice)
			rows := []store.Message{
				{ChatJID: alice, MessageID: "m1", Timestamp: 100, Text: "sharedfixture old 👨‍👩‍👧‍👦"},
				{ChatJID: alice, MessageID: "m2a", Timestamp: 200, Text: "sharedfixture original"},
				{ChatJID: alice, MessageID: "m2b", Timestamp: 200, Text: "sharedfixture same second"},
				{ChatJID: alice, MessageID: "m3", Timestamp: 300, Text: "sharedfixture latest"},
				{ChatJID: alice, MessageID: "gone", Timestamp: 400, Text: "sharedfixture PRIVATE_DELETED"},
				{ChatJID: stranger, MessageID: "m2b", Timestamp: 200, Text: "sharedfixture PRIVATE_FOREIGN"},
				{ChatJID: stranger, MessageID: "ForeignOnly", Timestamp: 500, Text: "sharedfixture PRIVATE_FOREIGN"},
			}
			if err := st.Save(ctx, []store.Chat{{JID: alice, Name: "approved"}, {JID: stranger, Name: "PRIVATE_FOREIGN"}}, rows); err != nil {
				t.Fatal(err)
			}
			if _, err := st.MarkDeleted(ctx, alice, "gone"); err != nil {
				t.Fatal(err)
			}
			edited := "sharedfixture תיקון 👍🏽"
			if _, err := st.ApplyEdit(ctx, alice, "m2a", edited, "", nil, 250); err != nil {
				t.Fatal(err)
			}
			values := func(items ...any) []json.RawMessage {
				out := []json.RawMessage{}
				for _, item := range items {
					raw, _ := json.Marshal(item)
					out = append(out, raw)
				}
				return out
			}
			start := time.Now().UTC().Truncate(time.Second)
			var clock atomic.Int64
			clock.Store(start.Unix())
			grants := []CloudGrant{
				{Tool: "list_messages", StartsAt: start.Add(-time.Minute), ExpiresAt: start.Add(time.Minute), Arguments: map[string][]json.RawMessage{
					"chat_jid": values(alice), "limit": values(2), "before": values(""), "before_id": values("", "m2b", "m1", "ForeignOnly"),
				}},
				{Tool: "search_messages", StartsAt: start.Add(-time.Minute), ExpiresAt: start.Add(time.Minute), Arguments: map[string][]json.RawMessage{
					"chat_jid": values(alice), "limit": values(10), "query": values("sharedfixture"),
				}},
			}
			token := strings.Repeat("r", 32)
			handler, err := NewCloudEndpoint(account, &fakeWA{}, st, Options{ReadOnly: true}, token, strings.Repeat("l", 32), grants, func() time.Time { return time.Unix(clock.Load(), 0) })
			if err != nil {
				t.Fatal(err)
			}
			server := httptest.NewTLSServer(handler)
			defer server.Close()
			transport := server.Client()
			transport.Transport = downloadBearerTransport{transport.Transport, token}
			client, err := mcp.NewClient(&mcp.Implementation{Name: account}, nil).Connect(ctx, &mcp.StreamableClientTransport{Endpoint: server.URL, HTTPClient: transport, MaxRetries: -1, DisableStandaloneSSE: true}, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			check := func(tool string, args map[string]any, want []string) {
				t.Helper()
				var output MessagesOut
				result := call(t, client, tool, args, &output)
				if result.IsError {
					t.Fatal("approved archive request failed")
				}
				ids := []string{}
				for _, message := range output.Messages {
					if message.ChatJID != alice {
						t.Fatal("foreign chat exposed")
					}
					if message.ID == "m2a" && message.Text != edited {
						t.Fatal("edit or Unicode lost")
					}
					ids = append(ids, message.ID)
				}
				// Full-text search may rank matches before timestamp; only paging
				// promises the cursor order checked above.
				if tool == "search_messages" {
					sort.Strings(ids)
					sort.Strings(want)
				}
				if !reflect.DeepEqual(ids, want) {
					t.Fatalf("wrong result IDs: %v, expected %v", ids, want)
				}
				raw, _ := json.Marshal(result)
				if strings.Contains(string(raw), "PRIVATE_") {
					t.Fatal("deleted or foreign content leaked")
				}
			}
			page := map[string]any{"chat_jid": testAlias, "limit": 2, "before": "", "before_id": ""}
			check("list_messages", page, []string{"m3", "m2b"})
			page["before_id"] = "m2b"
			check("list_messages", page, []string{"m2a", "m1"})
			page["before_id"] = "m1"
			check("list_messages", page, []string{})
			page["before_id"] = "ForeignOnly"
			if !call(t, client, "list_messages", page, nil).IsError {
				t.Fatal("foreign-only cursor accepted")
			}
			search := map[string]any{"chat_jid": testAlias, "limit": 10, "query": "sharedfixture"}
			check("search_messages", search, []string{"m3", "m2b", "m2a", "m1"})
			for _, tool := range []string{"list_messages", "search_messages"} {
				args := page
				if tool == "search_messages" {
					args = search
				}
				for field := range args {
					missing := map[string]any{}
					for key, value := range args {
						if key != field {
							missing[key] = value
						}
					}
					if !call(t, client, tool, missing, nil).IsError {
						t.Fatal("missing constraint accepted", tool, field)
					}
				}
				for key, value := range map[string]any{"chat_jid": stranger, "Chat_JID": stranger, "limit": 500} {
					changed := map[string]any{}
					for k, v := range args {
						changed[k] = v
					}
					changed[key] = value
					if !call(t, client, tool, changed, nil).IsError {
						t.Fatal("archive scope bypass", tool, key)
					}
				}
			}
			writeAlias(t, aliasPath, stranger)
			if !call(t, client, "search_messages", search, nil).IsError {
				t.Fatal("remapped alias exposed foreign results")
			}
			writeAlias(t, aliasPath, alice)
			clock.Store(start.Add(time.Minute).Unix())
			if !call(t, client, "search_messages", search, nil).IsError {
				t.Fatal("expired search accepted")
			}
			listed, err := client.ListTools(ctx, nil)
			if err != nil || len(listed.Tools) != 0 {
				t.Fatal("expired archive tools remained visible")
			}
		})
	}
}
