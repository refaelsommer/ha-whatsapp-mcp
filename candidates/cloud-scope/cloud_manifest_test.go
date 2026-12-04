// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestCloudManifestBindsAccountRevisionCatalogAndExplicitScope(t *testing.T) {
	catalog := []*mcp.Tool{{Name: "list_messages", InputSchema: map[string]any{"type": "object"}}, {Name: "connection_status", InputSchema: map[string]any{"type": "object"}}}
	digest, err := CloudCatalogDigest(catalog)
	if err != nil {
		t.Fatal(err)
	}
	reverse, err := CloudCatalogDigest([]*mcp.Tool{catalog[1], catalog[0]})
	if err != nil || digest != reverse {
		t.Fatal("catalog order changed digest")
	}
	revision := strings.Repeat("a", 40)
	now := time.Now().UTC().Truncate(time.Second)
	manifest := CloudManifest{Version: 1, Account: "person-a", ApprovalID: "synthetic-fixture", BackendRevision: revision, CatalogSHA256: digest, Grants: []CloudManifestGrant{
		{Tool: "list_messages", StartsAt: now, ExpiresAt: now.Add(time.Hour), ArgumentScope: "constrained", Arguments: map[string][]json.RawMessage{"chat_jid": {json.RawMessage(`"fixture-chat"`)}}},
	}}
	encode := func(value CloudManifest) []byte {
		data, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		return data
	}
	data := encode(manifest)
	if grants, err := ParseCloudManifest(data, "person-a", revision, catalog); err != nil || len(grants) != 1 {
		t.Fatal("valid manifest rejected")
	}
	for _, test := range []struct {
		account, revision string
		catalog           []*mcp.Tool
	}{
		{"person-b", revision, catalog}, {"person-a", strings.Repeat("b", 40), catalog},
		{"person-a", revision, []*mcp.Tool{catalog[1]}},
		{"person-a", revision, []*mcp.Tool{{Name: "list_messages", Description: "changed scope", InputSchema: map[string]any{"type": "object"}}, catalog[1]}},
	} {
		if _, err := ParseCloudManifest(data, test.account, test.revision, test.catalog); err == nil {
			t.Fatal("manifest binding bypass")
		}
	}
	for _, bad := range [][]byte{
		[]byte(strings.Replace(string(data), `"version":1`, `"version":1,"version":1`, 1)),
		[]byte(strings.Replace(string(data), `"version":1`, `"version":1,"secret":"PRIVATE"`, 1)),
		append(append([]byte{}, data...), []byte(` {}`)...),
		[]byte(`null`), []byte(strings.Repeat(" ", 65537)),
	} {
		if _, err := ParseCloudManifest(bad, "person-a", revision, catalog); err == nil || strings.Contains(err.Error(), "PRIVATE") {
			t.Fatal("invalid/ambiguous manifest accepted or echoed")
		}
	}
	for _, scope := range []string{"", "constrained", "all_arguments"} {
		copy := manifest
		copy.Grants = append([]CloudManifestGrant(nil), manifest.Grants...)
		copy.Grants[0].ArgumentScope = scope
		if scope == "constrained" {
			copy.Grants[0].Arguments = nil
		}
		if _, err := ParseCloudManifest(encode(copy), "person-a", revision, catalog); err == nil {
			t.Fatal("implicit or conflicting scope accepted")
		}
	}
	manifest.Grants[0].ArgumentScope = "all_arguments"
	manifest.Grants[0].Arguments = nil
	if _, err := ParseCloudManifest(encode(manifest), "person-a", revision, catalog); err != nil {
		t.Fatal("explicit account-wide tool approval rejected")
	}
}
