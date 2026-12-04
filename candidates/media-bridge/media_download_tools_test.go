package mcpserver

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestDownloadToolsSDKRoundTrip(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
			defer cancel()
			st := interactStore(t)
			now := time.Now()
			if err := st.Save(ctx, nil, []store.Message{{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("private-reference")}}); err != nil {
				t.Fatal(err)
			}
			data := bytes.Repeat([]byte("synthetic-download"), 20000)
			fake := &downloadFake{data: data, directory: t.TempDir()}
			source, err := NewApprovedMediaDownload(account, DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 1000000, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}, fake, st, nil)
			if err != nil {
				t.Fatal(err)
			}
			jobs, _ := NewDownloadJobs(source)
			defer jobs.Shutdown(context.Background())
			server := mcp.NewServer(&mcp.Implementation{Name: "fixture", Version: "test"}, nil)
			RegisterDownloadJobTools(server, nil)
			RegisterDownloadJobTools(server, jobs)
			transport, clientTransport := mcp.NewInMemoryTransports()
			ss, err := server.Connect(ctx, transport, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer ss.Close()
			client, err := mcp.NewClient(&mcp.Implementation{Name: "test"}, nil).Connect(ctx, clientTransport, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			catalog, err := client.ListTools(ctx, nil)
			if err != nil || len(catalog.Tools) != 4 {
				t.Fatal("download discovery failed")
			}
			invoke := func(name string, args any) map[string]any {
				t.Helper()
				result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: args})
				if err != nil || result.IsError {
					t.Fatalf("%s failed: %v", name, err)
				}
				raw, _ := json.Marshal(result.StructuredContent)
				if bytes.Contains(raw, []byte("private-reference")) || bytes.Contains(raw, []byte("sourceVersion")) {
					t.Fatal("private source version exposed")
				}
				var decoded map[string]any
				if json.Unmarshal(raw, &decoded) != nil {
					t.Fatal("invalid response")
				}
				return decoded
			}
			initial := invoke("media_download_begin", map[string]any{"request_key": "fixture"})
			job := initial["job"].(string)
			if initial["state"] != "queued" {
				t.Fatal("not async")
			}
			waitDownload(t, jobs, account, job)
			status := invoke("media_download_status", map[string]any{"job": job})
			meta := status["metadata"].(map[string]any)
			if meta["sha256"] != fmt.Sprintf("%x", sha256.Sum256(data)) || meta["size"] != float64(len(data)) {
				t.Fatal("metadata mismatch")
			}
			var received []byte
			for offset := 0; ; {
				chunk := invoke("media_download_chunk", map[string]any{"job": job, "offset": offset, "limit": 262144})
				payload, err := base64.StdEncoding.DecodeString(chunk["data_base64"].(string))
				if err != nil || len(payload) > 262144 {
					t.Fatal("invalid base64 chunk")
				}
				if chunk["sha256"] != fmt.Sprintf("%x", sha256.Sum256(payload)) {
					t.Fatal("chunk integrity")
				}
				received = append(received, payload...)
				offset = int(chunk["next_offset"].(float64))
				if chunk["eof"] == true {
					break
				}
			}
			if !bytes.Equal(received, data) {
				t.Fatal("round trip mismatch")
			}
			for _, args := range []any{
				map[string]any{"job": job, "account": "other"},
				map[string]any{"job": nil},
				json.RawMessage(fmt.Sprintf(`{"job":%q,"job":%q}`, job, job)),
			} {
				result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "media_download_status", Arguments: args})
				if err == nil && !result.IsError {
					t.Fatal("invalid arguments accepted")
				}
			}
			for i := 0; i < 2; i++ {
				if invoke("media_download_release", map[string]any{"job": job})["state"] != "released" {
					t.Fatal("release")
				}
			}
			result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "media_download_chunk", Arguments: map[string]any{"job": job, "offset": 0, "limit": 1}})
			if err == nil && !result.IsError {
				t.Fatal("released bytes exposed")
			}
		})
	}
}
