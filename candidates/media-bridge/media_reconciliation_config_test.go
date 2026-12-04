package mcpserver

import (
	"bytes"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestArchiveConfigurationPythonParityAndProtectedFile(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		raw := `{"version":1,"job":"media_aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","approval":"fresh_read","grant":{"account":"` + account + `","approval":"original","recipient":"31600000001@s.whatsapp.net","filename":"fixture.txt","mime_type":"text/plain","caption":"🤖","size":7,"sha256":"` + strings.Repeat("a", 64) + `","starts":1000,"expires":1300},"read_starts":2000,"read_expires":2300}`
		cases := []string{raw, strings.Replace(raw, `"expires":1300`, `"expires":87400`, 1), strings.Replace(raw, `"expires":1300`, `"expires":87401`, 1), strings.Replace(raw, `"version":1`, `"version":true`, 1), strings.Replace(raw, `"version":1`, `"version":1,"version":1`, 1),
			strings.Replace(raw, `"read_expires":2300`, `"read_expires":null`, 1), strings.Replace(raw, `"read_expires":2300`, `"read_expires":6000`, 1),
			strings.Replace(raw, `"read_starts":2000`, `"read_starts":-1`, 1), strings.Replace(raw, `"account":"`+account+`"`, `"account":"foreign"`, 1),
			strings.Replace(raw, `"caption":"🤖"`, `"caption":"\ud800"`, 1), raw + "{}", "null", strings.Replace(raw, `"version":1`, `"version":1,"extra":1`, 1)}
		script := `import json,sys;sys.path.insert(0,sys.argv[1]);from media_reconciliation_config import parse_archive_config
out=[]
for raw in json.load(sys.stdin):
 try:
  c=parse_archive_config(raw.encode(),sys.argv[2]);out.append(c.grant.fingerprint())
 except ValueError:out.append(None)
print(json.dumps(out))`
		cmd := exec.Command("python3", "-c", script, filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "candidates"), account)
		input, _ := json.Marshal(cases)
		cmd.Stdin = bytes.NewReader(input)
		output, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("config parity: %v %s", err, output)
		}
		var expected []*string
		if json.Unmarshal(output, &expected) != nil || len(expected) != len(cases) {
			t.Fatal("invalid fixture")
		}
		for i, input := range cases {
			actual, err := ParseArchiveConfiguration([]byte(input), account)
			if expected[i] == nil {
				if err == nil {
					t.Fatalf("invalid case %d accepted", i)
				}
			} else if err != nil || actual.Grant.Original.Fingerprint != *expected[i] {
				t.Fatalf("parity case %d", i)
			}
		}
		root := t.TempDir()
		os.Chmod(root, 0700)
		path := filepath.Join(root, "archive.json")
		if err := os.WriteFile(path, []byte(raw), 0600); err != nil {
			t.Fatal(err)
		}
		if _, err := LoadArchiveConfiguration(root, account); err != nil {
			t.Fatal(err)
		}
		if listener, err := StartConfiguredArchiveRead("/missing-private-fixture", account, nil, false); err != nil || listener != nil {
			t.Fatal("disabled lifecycle touched config")
		}
		if _, err := StartConfiguredArchiveRead(root, account, nil, true); err == nil {
			t.Fatal("expired scope started listener")
		}
		if _, err := os.Lstat(filepath.Join(root, "archive.sock")); !os.IsNotExist(err) {
			t.Fatal("expired scope created socket")
		}
		os.Chmod(path, 0644)
		if _, err := LoadArchiveConfiguration(root, account); err == nil {
			t.Fatal("public config accepted")
		}
		os.Chmod(path, 0600)
		os.Rename(path, filepath.Join(root, "original.json"))
		os.Symlink("original.json", path)
		if _, err := LoadArchiveConfiguration(root, account); err == nil {
			t.Fatal("symlink accepted")
		}
	}
}
