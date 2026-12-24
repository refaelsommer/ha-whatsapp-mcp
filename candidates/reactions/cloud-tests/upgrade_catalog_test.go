// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"encoding/json"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// Reconstruct the native archive/Drive catalog in memory. No real socket
// peer, account connection, credential or chat content is needed.
func TestReviewAccountCatalogUpgrade(t *testing.T) {
	type settings struct {
		Account         string
		Recipients      []string
		MaxBytes        int64
		Baseline        string
		BaselineProfile string
		Identity        bool
		Preflight       bool
	}
	cfg := settings{Account: "person-a", Recipients: []string{alice}, MaxBytes: 2000000000, Identity: true, Preflight: true}
	input := os.Getenv("WA_PRIVATE_CATALOG_INPUT")
	if input != "" {
		raw, err := os.ReadFile(input)
		if err != nil || json.Unmarshal(raw, &cfg) != nil || cfg.Baseline == "" {
			t.Fatal("invalid operator catalog input")
		}
	}
	flag := func(enabled bool) string {
		if enabled {
			return "true"
		}
		return "false"
	}
	t.Setenv("HA_DOT_CLOUD_READ_IDENTITY", flag(cfg.Identity))
	t.Setenv("HA_DOT_CLOUD_WRITE_PREFLIGHT", flag(cfg.Preflight))
	t.Setenv("HA_DOT_DRIVE_ENABLED", "true")
	root, err := os.MkdirTemp("/tmp", "wa-cat-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(root)
	sock := filepath.Join(root, "rpc")
	listener, err := net.Listen("unix", sock)
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	if err := os.Chmod(sock, 0600); err != nil {
		t.Fatal(err)
	}
	backend := &fakeWA{}
	archive := interactStore(t)
	opts := Options{AllowRecipients: cfg.Recipients}
	policy := MediaAdmissionPolicy{Account: cfg.Account, Approval: "review", Recipients: cfg.Recipients, Starts: 1, Expires: 10000, MaxFileBytes: cfg.MaxBytes, MaxActiveJobs: 1, JobSeconds: 60}
	hashes := map[string]string{}
	previousMatches := map[string]bool{}
	for _, profile := range []string{"baseline", "reactions", "notices", "both", "invocation", "signed_only"} {
		server, err := New("review", backend, archive, opts)
		if err != nil {
			t.Fatal("catalog initialization failed")
		}
		t.Setenv("HA_DOT_REACTION_READ", flag(profile == "reactions" || profile == "both" || profile == "invocation"))
		RegisterCloudReactionTools(server, backend, archive)
		key := ""
		if profile == "signed_only" || profile == "notices" || profile == "both" || profile == "invocation" {
			key = strings.Repeat("01", 32)
		}
		t.Setenv("HA_DOT_NOTICE_EDIT_KEY", key)
		t.Setenv("HA_DOT_INVOCATION_REACTIONS", flag(profile == "invocation" || profile == "signed_only"))
		if err := registerNoticeEdit(server, backend, archive, opts, cfg.Account); err != nil {
			t.Fatal(err)
		}
		if err := registerMediaJobTools(server, sock, &policy); err != nil {
			t.Fatal("media catalog unavailable")
		}
		ctx := context.Background()
		a, b := mcp.NewInMemoryTransports()
		session, err := server.Connect(ctx, a, nil)
		if err != nil {
			t.Fatal(err)
		}
		client, err := mcp.NewClient(&mcp.Implementation{Name: "review"}, nil).Connect(ctx, b, nil)
		if err != nil {
			t.Fatal(err)
		}
		result, err := client.ListTools(ctx, nil)
		client.Close()
		session.Close()
		if err != nil || result.NextCursor != "" {
			t.Fatal("incomplete catalog")
		}
		hasInvocationReaction := false
		for _, tool := range result.Tools {
			if tool.Name == "set_invocation_reaction" {
				hasInvocationReaction = true
			}
		}
		if hasInvocationReaction != (profile == "invocation" || profile == "signed_only") {
			t.Fatal("unexpected signed invocation reaction availability")
		}
		digest, err := CloudCatalogDigest(result.Tools)
		if err != nil {
			t.Fatal(err)
		}

		for _, previous := range hashes {
			if previous == digest {
				t.Fatal("missing catalog capability")
			}
		}
		hashes[profile] = digest
		previousMatches[profile] = input != "" && matchesPreviousDriveFilenameCatalog(result.Tools, cfg.Baseline)
	}
	if input != "" {
		baselineProfile := cfg.BaselineProfile
		if baselineProfile == "" {
			baselineProfile = "baseline"
		}
		if hashes[baselineProfile] != cfg.Baseline && !previousMatches[baselineProfile] {
			t.Fatal("selected installed profile differs from approved catalog; stop upgrade")
		}
		t.Logf("verified catalog digests: baseline=%s reactions=%s notices=%s both=%s invocation=%s signed_only=%s", hashes["baseline"], hashes["reactions"], hashes["notices"], hashes["both"], hashes["invocation"], hashes["signed_only"])
	}
}
