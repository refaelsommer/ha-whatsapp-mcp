package mcpserver

import (
	"context"
	"encoding/json"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestCloudMediaCatalogBindingAndLegacyIsolation(t *testing.T) {
	ctx := context.Background()
	root, err := os.MkdirTemp("/tmp", "cloudmedia-")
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
	st := interactStore(t)
	backend := &fakeWA{}
	opts := Options{AllowRecipients: []string{alice}}
	digest := func(media string) string {
		t.Helper()
		server, err := New("fixture", backend, st, opts)
		if err != nil {
			t.Fatal(err)
		}
		if err := RegisterMediaJobTools(server, media); err != nil {
			t.Fatal(err)
		}
		a, b := mcp.NewInMemoryTransports()
		ss, err := server.Connect(ctx, a, nil)
		if err != nil {
			t.Fatal(err)
		}
		defer ss.Close()
		client, err := mcp.NewClient(&mcp.Implementation{Name: "catalog"}, nil).Connect(ctx, b, nil)
		if err != nil {
			t.Fatal(err)
		}
		defer client.Close()
		page, err := client.ListTools(ctx, nil)
		if err != nil {
			t.Fatal(err)
		}
		count := 0
		for _, tool := range page.Tools {
			if strings.HasPrefix(tool.Name, "media_") {
				count++
			}
		}
		if (media == "" && count != 0) || (media != "" && count != 5) {
			t.Fatal("wrong media registration", count)
		}
		result, err := CloudCatalogDigest(page.Tools)
		if err != nil {
			t.Fatal(err)
		}
		return result
	}
	baseline := digest("")
	withMedia := digest(socket)
	if baseline == withMedia {
		t.Fatal("catalog did not change")
	}
	now := time.Now()
	manifest := CloudManifest{Version: 1, Account: "person-a", ApprovalID: "fixture", BackendRevision: strings.Repeat("a", 40), CatalogSHA256: baseline,
		Grants: []CloudManifestGrant{{Tool: "media_status", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), ArgumentScope: "all_arguments"}}}
	construct := func(d string, readonly bool) error {
		manifest.CatalogSHA256 = d
		raw, _ := json.Marshal(manifest)
		options := opts
		options.ReadOnly = readonly
		_, err := NewApprovedCloudEndpointWithMedia("fixture", backend, st, options, strings.Repeat("c", 32), strings.Repeat("l", 32), "person-a", manifest.BackendRevision, raw, func() time.Time { return now }, socket)
		return err
	}
	if construct(baseline, false) == nil {
		t.Fatal("old catalog accepted media extension")
	}
	if err := construct(withMedia, false); err != nil {
		t.Fatal(err)
	}
	if construct(withMedia, true) == nil {
		t.Fatal("read-only backend accepted media jobs")
	}
	if digest("") != baseline {
		t.Fatal("legacy/default catalog changed")
	}
}
