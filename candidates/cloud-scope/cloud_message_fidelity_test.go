package mcpserver

import (
	"context"
	"encoding/json"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudMessageFidelityOverTLSBothAccounts(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx := context.Background()
			st := storetest.New(t)
			now := time.Now().UTC().Truncate(time.Second)
			start := now.Add(-time.Hour)
			original := "old caption 🤖"
			edited := "שלום 👩🏽‍💻 ❤️ 🇮🇱\n" + account
			plain := "👨‍👩‍👧‍👦 👍🏽 e\u0301"
			quote := "quoted 🧑🏾‍🚀"
			caption := store.Message{ChatJID: alice, MessageID: "caption", SenderJID: alice, Timestamp: start.Unix() + 1, Text: original, MediaType: store.MediaDocument, MediaRef: []byte("private-media-reference"), ReplyTo: "quote", FromMe: true}
			if err := st.Save(ctx, []store.Chat{{JID: alice, Name: "fixture"}}, []store.Message{
				{ChatJID: alice, MessageID: "quote", SenderJID: alice, Timestamp: start.Unix() - 10, Text: quote},
				caption, {ChatJID: alice, MessageID: "plain", SenderJID: alice, Timestamp: start.Unix() + 2, Text: plain},
			}); err != nil {
				t.Fatal(err)
			}
			changed, err := st.ApplyEdit(ctx, alice, "caption", edited, store.MediaDocument, []byte("private-edited-reference"), start.Unix()+15)
			if err != nil || !changed {
				t.Fatal("fixture edit failed", err)
			}
			// Replayed older history must not erase the observed edit or reply identity.
			if err := st.Save(ctx, nil, []store.Message{caption}); err != nil {
				t.Fatal(err)
			}
			values := func(v any) []json.RawMessage { raw, _ := json.Marshal(v); return []json.RawMessage{raw} }
			recentArgs := map[string]any{"chat_jid": alice, "since": start.Format(time.RFC3339), "until": start.Add(time.Minute).Format(time.RFC3339), "limit": 20, "include_from_me": true}
			constraints := map[string][]json.RawMessage{}
			for k, v := range recentArgs {
				constraints[k] = values(v)
			}
			grants := []CloudGrant{
				{Tool: "recent_messages", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), Arguments: constraints},
				{Tool: "message_context", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), Arguments: map[string][]json.RawMessage{"chat_jid": values(alice), "message_id": values("quote"), "before": values(0), "after": values(0)}},
			}
			token := strings.Repeat("f", 32)
			handler, err := NewCloudEndpoint("fidelity-"+account, &fakeWA{}, st, Options{ReadOnly: true}, token, strings.Repeat("l", 32), grants, nil)
			if err != nil {
				t.Fatal(err)
			}
			server := httptest.NewTLSServer(handler)
			defer server.Close()
			httpClient := server.Client()
			httpClient.Transport = downloadBearerTransport{httpClient.Transport, token}
			client, err := mcp.NewClient(&mcp.Implementation{Name: "fidelity"}, nil).Connect(ctx, &mcp.StreamableClientTransport{Endpoint: server.URL, HTTPClient: httpClient, MaxRetries: -1, DisableStandaloneSSE: true}, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			var recent RecentMessagesOut
			result := call(t, client, "recent_messages", recentArgs, &recent)
			if result.IsError || recent.Total != 2 || recent.Truncated || len(recent.Chats) != 1 {
				t.Fatal("wrong bounded result")
			}
			messages := map[string]Message{}
			for _, message := range recent.Chats[0].Messages {
				messages[message.ID] = message
			}
			if messages["caption"].Text != edited || messages["caption"].ReplyTo != "quote" || messages["caption"].MediaType != "document" || messages["caption"].EditedAt != start.Add(15*time.Second).Format(time.RFC3339) || messages["plain"].Text != plain {
				t.Fatal("message fidelity changed")
			}
			raw, _ := json.Marshal(result)
			if strings.Contains(string(raw), "private-media") || strings.Contains(string(raw), "private-edited") {
				t.Fatal("media reference leaked")
			}
			quoteArgs := map[string]any{"chat_jid": alice, "message_id": "quote", "before": 0, "after": 0}
			var contextOut MessageContextOut
			if call(t, client, "message_context", quoteArgs, &contextOut).IsError || len(contextOut.Messages) != 1 || contextOut.Messages[0].Text != quote {
				t.Fatal("authorized quote changed")
			}
			for key, value := range map[string]any{"message_id": "caption", "chat_jid": "31600000099@s.whatsapp.net", "before": 1} {
				denied := map[string]any{}
				for k, v := range quoteArgs {
					denied[k] = v
				}
				denied[key] = value
				if !call(t, client, "message_context", denied, nil).IsError {
					t.Fatal("quote read escaped scope")
				}
			}
			if _, err := st.MarkDeleted(ctx, alice, "quote"); err != nil {
				t.Fatal(err)
			}
			if !call(t, client, "message_context", quoteArgs, nil).IsError {
				t.Fatal("deleted quoted content exposed")
			}
		})
	}
}
