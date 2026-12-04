package mcpserver

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func downloadConfigFixture(t *testing.T, account string) []byte {
	t.Helper()
	now := time.Now().UTC().Truncate(time.Second)
	grant := DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 1024, StartsAt: now, ExpiresAt: now.Add(time.Minute)}
	raw, err := json.Marshal(map[string]any{"version": 1, "grant": grant})
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func TestDownloadConfigurationExactContract(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		raw := downloadConfigFixture(t, account)
		grant, err := ParseDownloadConfiguration(raw, account)
		if err != nil || grant.Account != account || grant.MaxBytes != 1024 {
			t.Fatal("valid grant rejected")
		}
		if _, err := ParseDownloadConfiguration(raw, "other"); err == nil {
			t.Fatal("account mismatch accepted")
		}
		for _, field := range []string{"account", "approval", "chat_jid", "message_id", "max_bytes", "expected_sha256", "starts_at", "expires_at"} {
			for _, mode := range []string{"missing", "null"} {
				var input map[string]any
				json.Unmarshal(raw, &input)
				g := input["grant"].(map[string]any)
				if mode == "missing" {
					delete(g, field)
				} else {
					g[field] = nil
				}
				invalid, _ := json.Marshal(input)
				if _, err := ParseDownloadConfiguration(invalid, account); err == nil {
					t.Fatalf("accepted %s %s", mode, field)
				}
			}
		}
		invalids := []string{
			strings.Replace(string(raw), `"version":1`, `"version":1,"version":1`, 1),
			strings.Replace(string(raw), `"version":1`, `"version":1,"extra":true`, 1),
			strings.Replace(string(raw), `"max_bytes":1024`, `"max_bytes":2000000000`, 1),
			strings.Replace(string(raw), `"max_bytes":1024`, `"max_bytes":0`, 1),
			strings.Replace(string(raw), `"max_bytes":1024`, `"max_bytes":1.5`, 1),
			strings.Replace(string(raw), `"expected_sha256":""`, `"expected_sha256":"invalid"`, 1),
			string(raw) + ` {}`,
		}
		for _, invalid := range invalids {
			if _, err := ParseDownloadConfiguration([]byte(invalid), account); err == nil {
				t.Fatal("invalid configuration accepted")
			}
		}
	}
}

func TestDownloadConfigurationPrivateFile(t *testing.T) {
	root := t.TempDir()
	if err := os.Chmod(root, 0700); err != nil {
		t.Fatal(err)
	}
	name := filepath.Join(root, "download.json")
	raw := downloadConfigFixture(t, "person-a")
	write := func() {
		t.Helper()
		if err := os.WriteFile(name, raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write()
	if _, err := LoadDownloadConfiguration(root, "person-a"); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(name, 0644); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadDownloadConfiguration(root, "person-a"); err == nil {
		t.Fatal("public file accepted")
	}
	os.Chmod(name, 0600)
	os.Chmod(root, 0755)
	if _, err := LoadDownloadConfiguration(root, "person-a"); err == nil {
		t.Fatal("public directory accepted")
	}
	os.Chmod(root, 0700)
	target := filepath.Join(root, "target")
	if err := os.Rename(name, target); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(target, name); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadDownloadConfiguration(root, "person-a"); err == nil {
		t.Fatal("symlink accepted")
	}
	os.Remove(name)
	if err := os.Symlink("target", name); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadDownloadConfiguration(root, "person-a"); err == nil {
		t.Fatal("relative symlink accepted")
	}
	os.Remove(name)
	if err := os.Mkdir(name, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadDownloadConfiguration(root, "person-a"); err == nil {
		t.Fatal("nonregular file accepted")
	}
	os.Remove(name)
	if err := os.WriteFile(name, []byte(strings.Repeat("x", 16385)), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadDownloadConfiguration(root, "person-a"); err == nil {
		t.Fatal("oversized configuration accepted")
	}
}
