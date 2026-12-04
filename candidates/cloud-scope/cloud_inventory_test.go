package mcpserver

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// This is an upgrade gate, not an authorization list. Every addition/removal
// requires an explicit capability review, including tools disabled in production.
func TestPinnedFullCapabilityInventory(t *testing.T) {
	t.Setenv("HA_DOT_CLOUD_READ_IDENTITY", "true")
	t.Setenv("HA_DOT_CLOUD_WRITE_PREFLIGHT", "true")
	t.Setenv("HA_DOT_REACTION_READ", "false")
	raw, err := os.ReadFile(filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "tests", "fixtures", "pinned-cloud-tools.txt"))
	if err != nil {
		t.Fatal(err)
	}
	expected := strings.Fields(string(raw))
	if !slices.IsSorted(expected) {
		t.Fatal("reviewed inventory must be sorted")
	}
	for i, name := range expected {
		if i > 0 && name == expected[i-1] {
			t.Fatal("duplicate inventory entry", name)
		}
	}
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			// Both images use identical verified patches. No real account or network is used.
			server, err := New("inventory", &fakeWA{}, interactStore(t), Options{GroupAdmin: true, InviteLinks: true, AllowStatus: true, AllowRecipients: []string{alice}})
			if err != nil {
				t.Fatal(err)
			}
			ctx := context.Background()
			a, b := mcp.NewInMemoryTransports()
			ss, err := server.Connect(ctx, a, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer ss.Close()
			client, err := mcp.NewClient(&mcp.Implementation{Name: account, Version: "inventory"}, nil).Connect(ctx, b, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			result, err := client.ListTools(ctx, nil)
			if err != nil {
				t.Fatal(err)
			}
			actual := make([]string, 0, len(result.Tools))
			for _, tool := range result.Tools {
				actual = append(actual, tool.Name)
			}
			slices.Sort(actual)
			if !slices.Equal(actual, expected) {
				missing, added := []string{}, []string{}
				for _, name := range expected {
					if !slices.Contains(actual, name) {
						missing = append(missing, name)
					}
				}
				for _, name := range actual {
					if !slices.Contains(expected, name) {
						added = append(added, name)
					}
				}
				t.Fatalf("review upstream capability changes: missing=%v added=%v", missing, added)
			}
			if output := os.Getenv("CLOUD_TEST_CATALOG_OUTPUT"); output != "" {
				slices.SortFunc(result.Tools, func(a, b *mcp.Tool) int { return strings.Compare(a.Name, b.Name) })
				raw, err := json.MarshalIndent(result.Tools, "", "  ")
				if err != nil {
					t.Fatal(err)
				}
				if account == "person-a" {
					if err := os.WriteFile(output, append(raw, '\n'), 0600); err != nil {
						t.Fatal(err)
					}
				} else {
					previous, err := os.ReadFile(output)
					if err != nil || string(previous) != string(raw)+"\n" {
						t.Fatal("account tool schemas differ")
					}
				}
			}
		})
	}
}
