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
		if err := RegisterConfiguredMediaJobTools(server, media, "person-a"); err != nil {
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
	policy := MediaAdmissionPolicy{Account: "person-a", Approval: "multi", Recipients: []string{alice}, Starts: now.Unix() - 1,
		Expires: now.Unix() + 3600, MaxFileBytes: 1000, MaxActiveJobs: 2, JobSeconds: 300}
	raw, _ := json.Marshal(map[string]any{"version": 2, "policy": policy, "quota": 1000, "reserve": 64 * 1024 * 1024})
	if err := os.WriteFile(filepath.Join(root, "media.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("HA_DOT_MEDIA_PROTOCOL", "v2")
	withAdmission := digest(socket)
	if withAdmission == withMedia {
		t.Fatal("v2 did not change catalog binding")
	}
	if construct(withMedia, false) == nil {
		t.Fatal("v1 catalog approved v2 schema")
	}
	if err := construct(withAdmission, false); err != nil {
		t.Fatal(err)
	}
	if construct(withAdmission, true) == nil {
		t.Fatal("read-only backend accepted v2")
	}
	foreign := mcp.NewServer(&mcp.Implementation{Name: "foreign", Version: "fixture"}, nil)
	if RegisterConfiguredMediaJobTools(foreign, socket, "person-b") == nil {
		t.Fatal("foreign account policy accepted")
	}
	if digest("") != baseline {
		t.Fatal("legacy/default catalog changed")
	}
}
