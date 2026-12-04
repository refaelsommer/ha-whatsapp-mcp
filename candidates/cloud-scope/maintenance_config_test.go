package mcpserver

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

func maintenanceConfigFixture(t *testing.T, account string) (string, []byte) {
	t.Helper()
	root := t.TempDir()
	if err := os.Chmod(root, 0700); err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(map[string]any{"version": 1, "account": account, "participants": map[string]string{"original": strings.Repeat("o", 32), "download": strings.Repeat("d", 32)}})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "participants.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	return root, raw
}
func TestMaintenanceConfigAccountsAndFixedPaths(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			root, _ := maintenanceConfigFixture(t, account)
			clients, err := loadMaintenanceParticipants(root, account, []string{"original", "download"})
			if err != nil || len(clients) != 2 {
				t.Fatal("valid config rejected")
			}
			if clients["original"] == clients["download"] || clients["original"].socketPath != filepath.Join(root, "controller.sock") {
				t.Fatal("participant/path binding lost")
			}
			if _, err := loadMaintenanceParticipants(root, "other-account", []string{"original", "download"}); err == nil {
				t.Fatal("foreign account accepted")
			}
		})
	}
}
func TestMaintenanceConfigStrictSchema(t *testing.T) {
	root, raw := maintenanceConfigFixture(t, "person-a")
	text := string(raw)
	cases := []string{"", strings.Repeat("x", 8193), "NaN", "[]", text + " {}",
		strings.Replace(text, `"version":1`, `"version":true`, 1),
		strings.Replace(text, `"version":1`, `"version":1.0`, 1),
		strings.Replace(text, `"version":1`, `"version":1,"version":1`, 1),
		strings.Replace(text, `"account":`, `"Account":`, 1),
		strings.Replace(text, `"original":`, `"admin":`, 1),
		strings.Replace(text, strings.Repeat("o", 32), strings.Repeat("d", 32), 1),
		strings.Replace(text, strings.Repeat("o", 32), "short", 1),
		strings.Replace(text, `"version":1`, `"version":1,"socket":"/other"`, 1),
	}
	for _, value := range cases {
		if err := os.WriteFile(filepath.Join(root, "participants.json"), []byte(value), 0600); err != nil {
			t.Fatal(err)
		}
		if _, err := loadMaintenanceParticipants(root, "person-a", []string{"original", "download"}); err != maintenanceConfigDenied {
			t.Fatal("malformed config accepted or detailed error returned")
		}
	}
}
func TestMaintenanceConfigPrivateFiles(t *testing.T) {
	for _, mode := range []string{"file_mode", "directory_mode", "symlink", "hardlink", "fifo", "missing", "directory_symlink"} {
		t.Run(mode, func(t *testing.T) {
			root, _ := maintenanceConfigFixture(t, "person-a")
			path := filepath.Join(root, "participants.json")
			must := func(err error) {
				if err != nil {
					t.Fatal(err)
				}
			}
			switch mode {
			case "file_mode":
				must(os.Chmod(path, 0644))
			case "directory_mode":
				must(os.Chmod(root, 0755))
			case "symlink":
				must(os.Rename(path, path+".target"))
				must(os.Symlink(path+".target", path))
			case "hardlink":
				must(os.Link(path, path+".link"))
			case "fifo":
				must(os.Remove(path))
				must(syscall.Mkfifo(path, 0600))
			case "missing":
				must(os.Remove(path))
			case "directory_symlink":
				link := filepath.Join(t.TempDir(), "alias")
				must(os.Symlink(root, link))
				root = link
			}
			if _, err := loadMaintenanceParticipants(root, "person-a", []string{"original", "download"}); err != maintenanceConfigDenied {
				t.Fatal("unsafe file accepted")
			}
		})
	}
}
func TestMaintenanceConfigInvalidTrustedRoles(t *testing.T) {
	root, _ := maintenanceConfigFixture(t, "person-a")
	for _, roles := range [][]string{nil, {"original", "original"}, {"original"}, {"admin"}} {
		if _, err := loadMaintenanceParticipants(root, "person-a", roles); err == nil {
			t.Fatal("invalid roles accepted")
		}
	}
}
