package mcpserver

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMediaConfigRejectsUnsafeAndAmbiguousInput(t *testing.T) {
	fixture := func() map[string]any {
		return map[string]any{"version": 1, "quota": 1000, "reserve": 64 * 1024 * 1024, "grant": map[string]any{"account": "person-a", "approval": "fixture", "recipient": alice, "filename": "fixture.pdf", "mime_type": "application/pdf", "caption": "🤖 fixture", "size": 7, "sha256": strings.Repeat("a", 64), "starts": 1000, "expires": 1300}}
	}
	value := fixture()
	raw, _ := json.Marshal(value)
	if _, err := ParseMediaConfiguration(raw, "person-a"); err != nil {
		t.Fatal(err)
	}
	if _, err := ParseMediaConfiguration(raw, "person-b"); err == nil {
		t.Fatal("cross-account config")
	}
	duplicate := strings.Replace(string(raw), `"version":1`, `"version":1,"version":1`, 1)
	if _, err := ParseMediaConfiguration([]byte(duplicate), "person-a"); err == nil {
		t.Fatal("duplicate config")
	}
	mutations := []func(map[string]any){
		func(v map[string]any) { v["extra"] = true }, func(v map[string]any) { v["version"] = true },
		func(v map[string]any) { v["reserve"] = 0 }, func(v map[string]any) { v["quota"] = 1 },
		func(v map[string]any) { v["grant"].(map[string]any)["caption"] = nil },
		func(v map[string]any) { delete(v["grant"].(map[string]any), "caption") },
		func(v map[string]any) { v["grant"].(map[string]any)["recipient"] = "invalid" },
	}
	for _, mutate := range mutations {
		v := fixture()
		mutate(v)
		raw, _ := json.Marshal(v)
		if _, err := ParseMediaConfiguration(raw, "person-a"); err == nil {
			t.Fatal("invalid config accepted")
		}
	}
	root := t.TempDir()
	os.Chmod(root, 0700)
	file := filepath.Join(root, "media.json")
	if err := os.WriteFile(file, raw, 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadMediaConfiguration(root, "person-a"); err != nil {
		t.Fatal(err)
	}
	os.Chmod(file, 0644)
	if _, err := LoadMediaConfiguration(root, "person-a"); err == nil {
		t.Fatal("unsafe file mode")
	}
	// The target must otherwise be valid: 0644 would hide a symlink-follow bug.
	os.Chmod(file, 0600)
	os.Rename(file, filepath.Join(root, "actual"))
	os.Symlink(filepath.Join(root, "actual"), file)
	if _, err := LoadMediaConfiguration(root, "person-a"); err == nil {
		t.Fatal("symlink accepted")
	}
}
