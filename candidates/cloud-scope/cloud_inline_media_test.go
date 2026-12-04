package mcpserver

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type cloudInlineMediaFake struct {
	*fakeWA
	target string
	media  wa.OutgoingMedia
	lost   bool
}

func (f *cloudInlineMediaFake) SendMedia(ctx context.Context, target string, media wa.OutgoingMedia) (store.Message, error) {
	f.target, f.media = target, media
	result, err := f.fakeWA.SendMedia(ctx, target, media)
	if err == nil && f.lost {
		return store.Message{}, errors.New("synthetic confirmation lost")
	}
	return result, err
}

func TestCloudOriginalInlineMediaAuthorizationAndUncertainOutcome(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, mode := range []string{"allowed", "recipient_denied", "read_only", "lost_confirmation"} {
			t.Run(account+"/"+mode, func(t *testing.T) {
				ctx := context.Background()
				t.Setenv("HA_DOT_INVOCATION_SEND", "false")
				aliasPath := aliasRegistry(t, alice)
				data := []byte("Synthetic document — " + account + " 🤖\n")
				encoded := base64.StdEncoding.EncodeToString(data)
				caption := "Fixture 👩🏽‍💻 שלום"
				args := map[string]any{"recipient": testAlias, "kind": "document", "data": encoded, "path": "", "source_url": "", "caption": caption, "file_name": "fixture.txt", "mime_type": "text/plain"}
				constraints := map[string][]json.RawMessage{}
				for key, value := range args {
					if key == "recipient" {
						value = alice
					}
					raw, _ := json.Marshal(value)
					constraints[key] = []json.RawMessage{raw}
				}
				// Deliberately grant malformed bytes to exercise upstream decoding as well
				// as cloud argument constraints. No source URL or local path is granted.
				constraints["data"] = append(constraints["data"], json.RawMessage(`"!invalid-base64!"`))
				fake := &cloudInlineMediaFake{fakeWA: &fakeWA{}, lost: mode == "lost_confirmation"}
				opts := Options{ReadOnly: mode == "read_only", AllowRecipients: []string{alice}}
				if mode == "recipient_denied" {
					opts.AllowRecipients = []string{stranger}
				}
				now := time.Now().UTC().Truncate(time.Second)
				expiry := now.Add(time.Minute)
				var clock atomic.Int64
				clock.Store(now.Unix())
				token := strings.Repeat("i", 32)
				handler, err := NewCloudEndpoint(account, fake, storetest.New(t), opts, token, strings.Repeat("l", 32), []CloudGrant{{Tool: "send_media", StartsAt: now.Add(-time.Minute), ExpiresAt: expiry, Arguments: constraints}}, func() time.Time { return time.Unix(clock.Load(), 0) })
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
					count := len(fake.sent)
					res, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "send_media", Arguments: input})
					if err == nil && (res == nil || !res.IsError) {
						t.Fatal("unapproved media accepted")
					}
					if len(fake.sent) != count {
						t.Fatal("denied media dispatched")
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
				for key, value := range map[string]any{"recipient": stranger, "kind": "image", "path": "private.txt", "source_url": "https://example.invalid/private", "data": base64.StdEncoding.EncodeToString([]byte("other")), "caption": "other", "file_name": "other.txt", "mime_type": "application/pdf"} {
					input := clone()
					input[key] = value
					denied(input)
				}
				invalid := clone()
				invalid["data"] = "!invalid-base64!"
				denied(invalid)
				if mode == "read_only" || mode == "recipient_denied" {
					denied(args)
					return
				}
				var out Message
				res := call(t, client, "send_media", args, &out)
				if mode == "lost_confirmation" {
					if !res.IsError {
						t.Fatal("lost confirmation reported success")
					}
				} else if res.IsError || out.ID != "MEDIA1" || out.ChatJID != alice || !out.FromMe || out.Text != caption || out.MediaType != "document" {
					t.Fatal("media receipt changed")
				}
				if len(fake.sent) != 1 || fake.target != alice || !bytes.Equal(fake.media.Data, data) || fake.media.Kind != store.MediaDocument || fake.media.Caption != caption || fake.media.FileName != "fixture.txt" || fake.media.MIMEType != "text/plain" || fake.media.Reader != nil {
					t.Fatal("media payload changed or dispatch repeated")
				}
				writeAlias(t, aliasPath, stranger)
				denied(args)
				writeAlias(t, aliasPath, alice)
				clock.Store(expiry.Unix())
				denied(args)
				// The original tool has no durable job/idempotency input. This test never
				// retries a permitted uncertain send and does not claim duplicate safety.
				if len(fake.sent) != 1 {
					t.Fatal("uncertain send retried")
				}
			})
		}
	}
}
