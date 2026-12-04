package mcpserver

import (
	"context"
	"encoding/json"
	"net"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// Optional export is a developer artifact containing only public tool schemas.
// It never includes real account identities, policies, credentials or messages.
func TestMediaPilotCatalogProfiles(t *testing.T) {
	t.Setenv("HA_DOT_CLOUD_READ_IDENTITY", "true")
	t.Setenv("HA_DOT_CLOUD_WRITE_PREFLIGHT", "true")
	root, err := os.MkdirTemp("/tmp", "dcat-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(root)
	socket := filepath.Join(root, "rpc.sock")
	listener, err := net.Listen("unix", socket)
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	if err := os.Chmod(socket, 0600); err != nil {
		t.Fatal(err)
	}
	type profile struct {
		SHA256 string      `json:"sha256"`
		Tools  []*mcp.Tool `json:"tools"`
	}
	profiles := map[string]profile{}
	ctx := context.Background()
	for _, account := range []string{"person-a", "person-b"} {
		st := interactStore(t)
		backend := &cloudDownloadBackend{download: &downloadFake{directory: t.TempDir()}}
		now := time.Now()
		source, err := NewApprovedMediaDownload(account, DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 35, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}, backend, st, nil)
		if err != nil {
			t.Fatal(err)
		}
		jobs, _ := NewDownloadJobs(source)
		defer jobs.Shutdown(ctx)
		for _, name := range []string{"baseline", "upload", "download", "both"} {
			server, err := New("fixture", backend, st, Options{AllowRecipients: []string{alice}})
			if err != nil {
				t.Fatal(err)
			}
			if name == "upload" || name == "both" {
				if err := RegisterMediaJobTools(server, socket); err != nil {
					t.Fatal(err)
				}
			}
			if name == "download" || name == "both" {
				RegisterDownloadJobTools(server, jobs)
			}
			a, b := mcp.NewInMemoryTransports()
			ss, err := server.Connect(ctx, a, nil)
			if err != nil {
				t.Fatal(err)
			}
			client, err := mcp.NewClient(&mcp.Implementation{Name: "catalog"}, nil).Connect(ctx, b, nil)
			if err != nil {
				t.Fatal(err)
			}
			list, err := client.ListTools(ctx, nil)
			if err != nil {
				t.Fatal(err)
			}
			client.Close()
			ss.Close()
			hash, err := CloudCatalogDigest(list.Tools)
			if err != nil {
				t.Fatal(err)
			}
			if previous, ok := profiles[name]; ok && previous.SHA256 != hash {
				t.Fatal("account catalog mismatch")
			}
			profiles[name] = profile{hash, list.Tools}
		}
	}
	baseline := len(profiles["baseline"].Tools)
	for name, extra := range map[string]int{"upload": 5, "download": 4, "both": 9} {
		if len(profiles[name].Tools) != baseline+extra || profiles[name].SHA256 == profiles["baseline"].SHA256 {
			t.Fatal("incorrect profile extension")
		}
	}
	if path := os.Getenv("CLOUD_EXPORT_MEDIA_CATALOG"); path != "" {
		data, err := json.MarshalIndent(profiles, "", "  ")
		if err != nil {
			t.Fatal(err)
		}
		file, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := file.Write(data); err != nil {
			file.Close()
			t.Fatal(err)
		}
		if err := file.Close(); err != nil {
			t.Fatal(err)
		}
	}
	for name, p := range profiles {
		t.Logf("%s tools=%d sha256=%s", name, len(p.Tools), p.SHA256)
	}
}
