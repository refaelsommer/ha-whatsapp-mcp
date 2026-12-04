package mcpserver

import (
	"bufio"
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

func TestMediaJobBridgeRealCoordinator(t *testing.T) {
	repo := os.Getenv("CLOUD_READ_TEST_REPO")
	if repo == "" {
		t.Fatal("fixture repo required")
	}
	root, err := os.MkdirTemp("/tmp", "mbridge-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(root)
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "python3", filepath.Join(repo, "tests/integration/media_rpc_fixture.py"), root)
	input, _ := cmd.StdinPipe()
	output, _ := cmd.StdoutPipe()
	cmd.Stderr = os.Stderr
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() {
		input.Close()
		if err := cmd.Wait(); err != nil {
			t.Error(err)
		}
	}()
	ready := bufio.NewScanner(output)
	if !ready.Scan() || ready.Text() != "ready" {
		t.Fatal("coordinator not ready")
	}
	server := mcp.NewServer(&mcp.Implementation{Name: "fixture", Version: "test"}, nil)
	if err := RegisterMediaJobTools(server, filepath.Join(root, "rpc.sock")); err != nil {
		t.Fatal(err)
	}
	st, ct := mcp.NewInMemoryTransports()
	ss, err := server.Connect(ctx, st, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer ss.Close()
	client, err := mcp.NewClient(&mcp.Implementation{Name: "test"}, nil).Connect(ctx, ct, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	catalog, err := client.ListTools(ctx, nil)
	if err != nil || len(catalog.Tools) != 5 {
		t.Fatal("missing media catalog", err)
	}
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
	job := invoke("media_begin", map[string]any{"request_key": "request"})["job"]
	data := []byte("bridge fixture")
	args := map[string]any{"job": job, "offset": 0, "data_base64": base64.StdEncoding.EncodeToString(data), "sha256": fmt.Sprintf("%x", sha256.Sum256(data))}
	for i := 0; i < 2; i++ {
		if invoke("media_upload_chunk", args)["received"] != float64(len(data)) {
			t.Fatal("retry count")
		}
	}
	if invoke("media_commit", map[string]any{"job": job})["state"] != "verified" {
		t.Fatal("commit")
	}
	if invoke("media_status", map[string]any{"job": job})["state"] != "verified" {
		t.Fatal("status")
	}
	if invoke("media_cancel", map[string]any{"job": job})["state"] != "cancelled" {
		t.Fatal("cancel")
	}
	for _, args := range []map[string]any{{"job": "unknown"}, {"job": job, "account": "person-b"}} {
		r, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "media_status", Arguments: args})
		if err == nil && !r.IsError {
			t.Fatal("invalid request accepted")
		}
	}
}

func TestMediaJobBridgeDisabledAndUnsafeSocket(t *testing.T) {
	server := mcp.NewServer(&mcp.Implementation{Name: "fixture", Version: "test"}, nil)
	if err := RegisterMediaJobTools(server, ""); err != nil {
		t.Fatal(err)
	}
	if err := RegisterMediaJobTools(server, "relative.sock"); err == nil {
		t.Fatal("relative path accepted")
	}
	dir := t.TempDir()
	path := filepath.Join(dir, "fake.sock")
	if err := os.WriteFile(path, []byte("not a socket"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := RegisterMediaJobTools(server, path); err == nil {
		t.Fatal("regular file accepted")
	}
	ctx := context.Background()
	st, ct := mcp.NewInMemoryTransports()
	ss, err := server.Connect(ctx, st, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer ss.Close()
	client, err := mcp.NewClient(&mcp.Implementation{Name: "test"}, nil).Connect(ctx, ct, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer client.Close()
	catalog, err := client.ListTools(ctx, nil)
	if err != nil || len(catalog.Tools) != 0 {
		t.Fatal("disabled bridge added tools")
	}
}
