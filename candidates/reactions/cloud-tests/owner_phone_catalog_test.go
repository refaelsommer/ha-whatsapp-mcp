package mcpserver

import (
	"context"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"os"
	"os/exec"
	"strings"
	"testing"
)

func TestOwnerPhoneCatalog(t *testing.T) {
	t.Setenv("HA_DOT_CLOUD_READ_IDENTITY", "false")
	t.Setenv("HA_DOT_CLOUD_WRITE_PREFLIGHT", "true")
	t.Setenv("HA_DOT_DRIVE_ENABLED", "false")
	t.Setenv("HA_DOT_REACTION_READ", "false")
	t.Setenv("HA_DOT_NOTICE_EDIT_KEY", strings.Repeat("01", 32))
	t.Setenv("HA_DOT_INVOCATION_REACTIONS", "true")
	t.Setenv("HA_DOT_SOURCE_EVENTS", "true")
	t.Setenv("HA_APPROVAL_NOTICES", "1")
	for _, account := range []string{"person-c", "person-d"} {
		backend := &fakeWA{}
		archive := interactStore(t)
		opts := Options{AllowRecipients: []string{alice}}
		server, err := New("review", backend, archive, opts)
		if err != nil {
			t.Fatal(err)
		}
		RegisterCloudReactionTools(server, backend, archive)
		if err := registerNoticeEdit(server, backend, archive, opts, account); err != nil {
			t.Fatal(err)
		}
		ctx := context.Background()
		a, b := mcp.NewInMemoryTransports()
		session, err := server.Connect(ctx, a, nil)
		if err != nil {
			t.Fatal(err)
		}
		defer session.Close()
		client, err := mcp.NewClient(&mcp.Implementation{Name: "review"}, nil).Connect(ctx, b, nil)
		if err != nil {
			t.Fatal(err)
		}
		defer client.Close()
		result, err := client.ListTools(ctx, nil)
		if err != nil || result.NextCursor != "" {
			t.Fatal("incomplete catalog")
		}
		digest, err := CloudCatalogDigest(result.Tools)
		if err != nil {
			t.Fatal(err)
		}
		const fixture = `
import json, sys
from owner_phone_policy import build, SELF_TOOLS
from worker_policy import native_policy
grants = [dict(tool=op,argument_scope='constrained',starts_at='2020-01-01T00:00:00Z',expires_at='2099-01-01T00:00:00Z') for op in (*SELF_TOOLS, 'send_media')]
source = dict(policy=json.dumps(dict(backend_revision='a'*40,version=1,catalog_sha256='b'*64,grants=grants)),token='a'*48,signal={})
print(native_policy(build(source,sys.argv[1],'100000002@s.whatsapp.net',('Botfather','test'),'f'*48,pairing=True)))
`
		cmd := exec.Command("python3", "-B", "-c", fixture, account)
		root := os.Getenv("CLOUD_READ_TEST_REPO")
		if root == "" {
			t.Fatal("run with tests/integration/run_cloud_read.py --cloud-scope --reactions")
		}
		cmd.Dir = root + "/whatsapp_mcp"
		raw, err := cmd.Output()
		if err != nil {
			t.Fatal(err)
		}
		grants, err := ParseCloudManifest(raw, account, strings.Repeat("a", 40), result.Tools)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := CloudScope(grants, nil); err != nil {
			t.Fatal(err)
		}
		t.Logf("%s digest: %s", account, digest)
	}
}
