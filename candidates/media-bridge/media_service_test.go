package mcpserver

import (
	"bufio"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
)

func TestMediaFullCoordinatorFlow(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, protocol := range []string{"v1", "v2"} {
			for _, outcome := range []string{"succeeded", "unknown_outcome"} {
				t.Run(account+"/"+protocol+"/"+outcome, func(t *testing.T) {
					t.Setenv("HA_DOT_MEDIA_PROTOCOL", protocol)
					root, err := os.MkdirTemp("/tmp", "mediafull-")
					if err != nil {
						t.Fatal(err)
					}
					defer os.RemoveAll(root)
					data := make([]byte, 524288)
					for i := range data {
						data[i] = byte(i % 256)
					}
					now := time.Now().Unix()
					sum := fmt.Sprintf("%x", sha256.Sum256(data))
					config := map[string]any{"account": account, "approval": "fixture", "recipient": alice, "filename": "fixture.bin", "mime_type": "application/octet-stream", "caption": "🤖 fixture", "size": len(data), "sha256": sum, "starts": now - 1, "expires": now + 300}
					raw, _ := json.Marshal(map[string]any{"version": 1, "grant": config, "quota": 1000000, "reserve": 64 * 1024 * 1024})
					if protocol == "v2" {
						policy := MediaAdmissionPolicy{Account: account, Approval: "fixture", Recipients: []string{alice}, Starts: now - 1, Expires: now + 300, MaxFileBytes: 1000000, MaxActiveJobs: 2, JobSeconds: 300, CaptionPrefix: "🤖"}
						raw, _ = json.Marshal(map[string]any{"version": 2, "policy": policy, "quota": 1000000, "reserve": 64 * 1024 * 1024})
					}
					if err := os.WriteFile(filepath.Join(root, "media.json"), raw, 0600); err != nil {
						t.Fatal(err)
					}
					grant := MediaProviderGrant{Account: account, Approval: "fixture", Recipient: alice, Filename: "fixture.bin", MIMEType: "application/octet-stream", Caption: "🤖 fixture", Size: int64(len(data)), SHA256: sum, StartsAt: time.Unix(now-1, 0), ExpiresAt: time.Unix(now+300, 0)}
					grant.Fingerprint, err = mediaGrantFingerprint(grant)
					if err != nil {
						t.Fatal(err)
					}
					if protocol == "v1" {
						loaded, err := LoadMediaConfiguration(root, account)
						if err != nil || loaded.Grant.Fingerprint != grant.Fingerprint {
							t.Fatal("loaded grant mismatch", err)
						}
					} else if _, err := LoadMediaAdmissionConfiguration(root, account); err != nil {
						t.Fatal(err)
					}
					fake := &streamProviderFake{loseResponse: outcome == "unknown_outcome"}
					ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
					defer cancel()
					type startupResult struct {
						provider *MediaProviderListener
						socket   string
						err      error
					}
					startup := make(chan startupResult, 1)
					go func() {
						p, s, e := StartConfiguredMedia(ctx, root, account, fake, Options{AllowRecipients: []string{alice}})
						startup <- startupResult{p, s, e}
					}()
					cmd := exec.CommandContext(ctx, "python3", filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "tests/integration/media_service_fixture.py"), root)
					input, _ := cmd.StdinPipe()
					output, _ := cmd.StdoutPipe()
					cmd.Stderr = os.Stderr
					if err := cmd.Start(); err != nil {
						t.Fatal(err)
					}
					stopped := false
					defer func() {
						if !stopped {
							input.Close()
							cmd.Wait()
						}
					}()
					identity, _ := json.Marshal(map[string]string{"account": account})
					input.Write(append(identity, '\n'))
					ready := bufio.NewScanner(output)
					if !ready.Scan() || ready.Text() != "ready" {
						t.Fatal("coordinator not ready")
					}
					result := <-startup
					if result.err != nil {
						t.Fatal(result.err)
					}
					provider := result.provider
					defer provider.Shutdown(context.Background())
					if result.socket != filepath.Join(root, "rpc.sock") {
						t.Fatal("wrong coordinator route")
					}
					if _, err := StartMediaProvider(filepath.Join(root, "provider.sock"), fake, Options{}, grant, nil); err == nil {
						t.Fatal("replaced live listener")
					}
					server := mcp.NewServer(&mcp.Implementation{Name: "fixture", Version: "test"}, nil)
					if err := RegisterConfiguredMediaJobTools(server, filepath.Join(root, "rpc.sock"), account); err != nil {
						t.Fatal(err)
					}
					a, b := mcp.NewInMemoryTransports()
					ss, err := server.Connect(ctx, a, nil)
					if err != nil {
						t.Fatal(err)
					}
					defer ss.Close()
					client, err := mcp.NewClient(&mcp.Implementation{Name: "test"}, nil).Connect(ctx, b, nil)
					if err != nil {
						t.Fatal(err)
					}
					defer client.Close()
					invoke := func(name string, args map[string]any) map[string]any {
						t.Helper()
						r, err := client.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: args})
						if err != nil || r.IsError {
							t.Fatalf("%s failed: %v %v", name, r, err)
						}
						raw, _ := json.Marshal(r.StructuredContent)
						var out map[string]any
						if json.Unmarshal(raw, &out) != nil {
							t.Fatal("invalid structured result")
						}
						return out
					}
					begin := map[string]any{"request_key": "request"}
					if protocol == "v2" {
						for _, key := range []string{"recipient", "filename", "mime_type", "caption", "size", "sha256"} {
							begin[key] = config[key]
						}
					}
					job := invoke("media_begin", begin)["job"]
					for offset := 0; offset < len(data); offset += 262144 {
						chunk := data[offset : offset+262144]
						args := map[string]any{"job": job, "offset": offset, "data_base64": base64.StdEncoding.EncodeToString(chunk), "sha256": fmt.Sprintf("%x", sha256.Sum256(chunk))}
						for i := 0; i < 2; i++ {
							if invoke("media_upload_chunk", args)["received"] != float64(offset+len(chunk)) {
								t.Fatal("duplicate upload grew payload")
							}
						}
					}
					invoke("media_commit", map[string]any{"job": job})
					for {
						status := invoke("media_status", map[string]any{"job": job})
						if status["state"] == outcome {
							if outcome == "unknown_outcome" && status["receipt"] != nil {
								t.Fatal("invented receipt")
							}
							if outcome == "succeeded" && ((protocol == "v1" && status["receipt"] != "fixture_receipt") || (protocol == "v2" && (len(fmt.Sprint(status["receipt"])) != 22 || fmt.Sprint(status["receipt"])[:4] != "3EB0"))) {
								t.Fatal("wrong receipt")
							}
							break
						}
						if status["state"] != "verified" && status["state"] != "dispatching" {
							t.Fatal("unexpected outcome", status["state"])
						}
						select {
						case <-ctx.Done():
							t.Fatal("worker did not finish")
						case <-time.After(10 * time.Millisecond):
						}
					}
					if invoke("media_begin", begin)["job"] != job {
						t.Fatal("begin retry duplicated job")
					}
					if invoke("media_commit", map[string]any{"job": job})["state"] != outcome {
						t.Fatal("commit retry lost result")
					}
					repeated, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "media_begin", Arguments: map[string]any{"request_key": "different_key"}})
					if err == nil && !repeated.IsError {
						t.Fatal("new request key reused single-use approval")
					}
					if protocol == "v2" {
						begin["request_key"] = "second_intent"
						if outcome == "unknown_outcome" {
							denied, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "media_begin", Arguments: begin})
							if err == nil && !denied.IsError {
								t.Fatal("uncertain file replayed with new key")
							}
							begin["sha256"] = fmt.Sprintf("%x", sha256.Sum256([]byte("different intent")))
						}
						second := invoke("media_begin", begin)["job"]
						if second == job {
							t.Fatal("new intent reused old job")
						}
						invoke("media_cancel", map[string]any{"job": second})
						begin["recipient"] = "31600000099@s.whatsapp.net"
						denied, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "media_begin", Arguments: begin})
						if err == nil && !denied.IsError {
							t.Fatal("unapproved recipient admitted")
						}
					}
					input.Close()
					if err := cmd.Wait(); err != nil {
						t.Fatal(err)
					}
					stopped = true
					if err := provider.Shutdown(ctx); err != nil {
						t.Fatal(err)
					}
					if fake.delivered != 1 || !bytes.Equal(fake.uploaded, data) {
						t.Fatal("wrong bytes or duplicate send")
					}
					if err := os.Remove(filepath.Join(root, "media.json")); err != nil {
						t.Fatal(err)
					}
					entries, err := os.ReadDir(root)
					if err != nil {
						t.Fatal(err)
					}
					if len(entries) != 1 || entries[0].Name() != "ledger" {
						t.Fatal("payload or socket remained after shutdown")
					}
				})
			}
		}
	}
}
