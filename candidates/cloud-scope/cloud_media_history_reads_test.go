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

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type cloudArchiveMediaFake struct {
	fakeWA
	mediaTargets []string
}

func (f *cloudArchiveMediaFake) Media(ctx context.Context, m store.Message) (wa.Media, error) {
	f.mediaTargets = append(f.mediaTargets, m.ChatJID+"/"+m.MessageID)
	return f.fakeWA.Media(ctx, m)
}

func TestCloudMediaReceiptsAndHistoryStaySourceBound(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx := context.Background()
			st := receiptStore(t)
			aliasPath := aliasRegistry(t, alice)
			payload := []byte("synthetic document\n")
			fake := &cloudArchiveMediaFake{fakeWA: fakeWA{media: wa.Media{MIMEType: "text/plain", FileName: "fixture.txt", Data: payload}}}
			if err := st.Save(ctx, nil, []store.Message{
				{ChatJID: alice, MessageID: "file", Timestamp: 20, MediaType: store.MediaDocument, MediaRef: []byte("PRIVATE_REF"), Text: "caption 👩🏽‍💻"},
				{ChatJID: alice, MessageID: "image", Timestamp: 21, MediaType: store.MediaImage},
				{ChatJID: alice, MessageID: "voice", Timestamp: 22, MediaType: store.MediaAudio},
				{ChatJID: stranger, MessageID: "file", Timestamp: 20, MediaType: store.MediaDocument, Text: "PRIVATE_FOREIGN"},
			}); err != nil {
				t.Fatal(err)
			}
			now := time.Now().UTC().Truncate(time.Second)
			end := now.Add(time.Minute)
			var clock atomic.Int64
			clock.Store(now.Unix())
			val := func(v any) []json.RawMessage { raw, _ := json.Marshal(v); return []json.RawMessage{raw} }
			grants := []CloudGrant{
				{Tool: "get_media", StartsAt: now.Add(-time.Minute), ExpiresAt: end, Arguments: map[string][]json.RawMessage{"chat_jid": val(alice), "message_id": {json.RawMessage(`"file"`), json.RawMessage(`"image"`), json.RawMessage(`"voice"`)}}},
				{Tool: "message_receipts", StartsAt: now.Add(-time.Minute), ExpiresAt: end, Arguments: map[string][]json.RawMessage{"chat_jid": val(alice), "message_id": {json.RawMessage(`"own"`), json.RawMessage(`"theirs"`), json.RawMessage(`"missing"`)}}},
				{Tool: "fetch_older_messages", StartsAt: now.Add(-time.Minute), ExpiresAt: end, Arguments: map[string][]json.RawMessage{"chat_jid": val(alice), "count": val(2), "wait_seconds": val(1)}},
			}
			token := strings.Repeat("h", 32)
			handler, err := NewCloudEndpoint(account, fake, st, Options{ReadOnly: true, AllowRecipients: []string{stranger}}, token, strings.Repeat("l", 32), grants, func() time.Time { return time.Unix(clock.Load(), 0) })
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
			mediaArgs := map[string]any{"chat_jid": testAlias, "message_id": "file"}
			receiptsArgs := map[string]any{"chat_jid": testAlias, "message_id": "own"}
			fetchArgs := map[string]any{"chat_jid": testAlias, "count": 2, "wait_seconds": 1}
			count := func() int { return len(fake.mediaTargets) + len(fake.fetchArgs) + fake.namesCalls }
			denied := func(tool string, args map[string]any) {
				t.Helper()
				before := count()
				res, err := client.CallTool(ctx, &mcp.CallToolParams{Name: tool, Arguments: args})
				if err == nil && (res == nil || !res.IsError) {
					t.Fatal("unapproved archive request accepted")
				}
				if count() != before {
					t.Fatal("denied request reached provider")
				}
			}
			requests := map[string]map[string]any{"get_media": mediaArgs, "message_receipts": receiptsArgs, "fetch_older_messages": fetchArgs}
			for tool, args := range requests {
				for field := range args {
					input := map[string]any{}
					for k, v := range args {
						if k != field {
							input[k] = v
						}
					}
					denied(tool, input)
				}
				for _, field := range []string{"chat_jid", "Chat_JID"} {
					input := map[string]any{}
					for k, v := range args {
						input[k] = v
					}
					input[field] = stranger
					denied(tool, input)
				}
			}
			denied("fetch_older_messages", map[string]any{"chat_jid": testAlias, "count": 50, "wait_seconds": 1})
			denied("fetch_older_messages", map[string]any{"chat_jid": testAlias, "count": 2, "wait_seconds": 60})
			denied("message_receipts", map[string]any{"chat_jid": testAlias, "message_id": "theirs"})
			denied("message_receipts", map[string]any{"chat_jid": testAlias, "message_id": "missing"})
			result := call(t, client, "get_media", mediaArgs, nil)
			if result.IsError || len(result.Content) != 2 {
				t.Fatal("document not returned")
			}
			resource, ok := result.Content[1].(*mcp.EmbeddedResource)
			if !ok || resource.Resource.MIMEType != "text/plain" || !bytes.Equal(resource.Resource.Blob, payload) {
				t.Fatal("document bytes/type changed")
			}
			if len(fake.mediaTargets) != 1 || fake.mediaTargets[0] != alice+"/file" {
				t.Fatal("wrong document requested")
			}
			raw, _ := json.Marshal(result)
			if strings.Contains(string(raw), "PRIVATE_") {
				t.Fatal("foreign or media-reference leak")
			}
			denied("get_media", map[string]any{"chat_jid": testAlias, "message_id": "other"})
			for _, tc := range []struct {
				id   string
				kind store.MediaKind
				mime string
			}{
				{"image", store.MediaImage, "image/png"}, {"voice", store.MediaAudio, "audio/ogg"},
			} {
				data := []byte{0, 1, 0xff, 0x80, 0, 5}
				fake.fakeWA.media = wa.Media{Kind: tc.kind, MIMEType: tc.mime, Data: data}
				received := call(t, client, "get_media", map[string]any{"chat_jid": testAlias, "message_id": tc.id}, nil)
				if received.IsError || len(received.Content) != 2 {
					t.Fatal("missing attachment")
				}
				var mime string
				var blob []byte
				switch content := received.Content[1].(type) {
				case *mcp.ImageContent:
					if tc.kind != store.MediaImage {
						t.Fatal("unexpected image")
					}
					mime, blob = content.MIMEType, content.Data
				case *mcp.AudioContent:
					if tc.kind != store.MediaAudio {
						t.Fatal("unexpected audio")
					}
					mime, blob = content.MIMEType, content.Data
				default:
					t.Fatal("unexpected attachment type")
				}
				if mime != tc.mime || !bytes.Equal(blob, data) {
					t.Fatal("changed attachment bytes")
				}
			}
			var receipts MessageReceiptsOut
			if call(t, client, "message_receipts", receiptsArgs, &receipts).IsError || receipts.Status != store.StatusRead || len(receipts.Receipts) != 1 || receipts.Receipts[0].JID != alice || receipts.Receipts[0].DeliveredAt != time.Unix(100, 0).UTC().Format(time.RFC3339) || receipts.Receipts[0].ReadAt != time.Unix(200, 0).UTC().Format(time.RFC3339) {
				t.Fatal("wrong receipt scope or timestamps")
			}
			for _, status := range []string{"pending", "no_older_messages", "fetched"} {
				fetched := int64(0)
				if status == "fetched" {
					fetched = 2
				}
				fake.fetch = wa.FetchResult{Status: status, Fetched: fetched, Oldest: time.Unix(10, 0)}
				var out FetchOlderOut
				if call(t, client, "fetch_older_messages", fetchArgs, &out).IsError || out.Status != status || out.Fetched != fetched || out.OldestTimestamp != time.Unix(10, 0).UTC().Format(time.RFC3339) {
					t.Fatal("history state was conflated")
				}
			}
			if len(fake.fetchArgs) != 3 {
				t.Fatal("history request repeated")
			}
			for _, args := range fake.fetchArgs {
				if args != alice+" count=2 wait=1s" {
					t.Fatal("history bounds changed")
				}
			}
			if len(fake.sent) != 0 {
				t.Fatal("archive reads sent a message")
			}
			writeAlias(t, aliasPath, stranger)
			for tool, args := range requests {
				denied(tool, args)
			}
			writeAlias(t, aliasPath, alice)
			clock.Store(end.Unix())
			for tool, args := range requests {
				denied(tool, args)
			}
			listed, err := client.ListTools(ctx, nil)
			if err != nil || len(listed.Tools) != 0 {
				t.Fatal("expired archive tools exposed")
			}
		})
	}
}
