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

func TestMediaAdmissionConfigPythonParity(t *testing.T) {
	type fixture struct {
		Raw     string `json:"raw"`
		Account string `json:"account"`
	}
	var cases []fixture
	var expected []bool
	base := `{"version":2,"quota":2000,"reserve":67108864,"policy":{"account":"person-a","approval":"approved","recipients":["31600000001@s.whatsapp.net"],"starts":1000,"expires":2000,"max_file_bytes":1000,"max_active_jobs":2,"job_seconds":300,"caption_prefix":"🤖 שלום"}}`
	add := func(raw, account string, valid bool) {
		cases = append(cases, fixture{raw, account})
		expected = append(expected, valid)
	}
	add(base, "person-a", true)
	add(strings.Replace(base, `"job_seconds":300`, `"job_seconds":86400`, 1), "person-a", true)
	add(strings.Replace(strings.ReplaceAll(base, "person-a", "person-b"), `"job_seconds":300`, `"job_seconds":86400`, 1), "person-b", true)
	add(strings.ReplaceAll(base, "person-a", "person-b"), "person-b", true)
	add(base, "person-b", false)
	add(strings.Replace(base, `"caption_prefix":"🤖 שלום"`, `"caption_prefix":"\ud83e\udd16"`, 1), "person-a", true)
	add(strings.Replace(base, `"caption_prefix":"🤖 שלום"`, `"caption_prefix":"\\ud800"`, 1), "person-a", true)
	for _, change := range [][2]string{
		{`"version":2`, `"version":1`}, {`"version":2`, `"version":true`}, {`"version":2`, `"version":2,"version":2`},
		{`"version":2`, `"Version":2`}, {`"version":2`, `"extra":0,"version":2`}, {`"quota":2000`, `"quota":999`},
		{`"reserve":67108864`, `"reserve":0`}, {`"max_active_jobs":2`, `"max_active_jobs":true`},
		{`"max_active_jobs":2`, `"max_active_jobs":2.0`}, {`"max_active_jobs":2`, `"max_active_jobs":65`},
		{`"job_seconds":300`, `"job_seconds":86401`}, {`"expires":2000`, `"expires":1000`},
		{`"caption_prefix":"🤖 שלום"`, `"caption_prefix":null`}, {`,"caption_prefix":"🤖 שלום"`, ``},
		{`"caption_prefix":"🤖 שלום"`, `"caption_prefix":"\ud800"`},
		{`"caption_prefix":"🤖 שלום"`, `"caption_prefix":"\udc00"`},
		{`"starts":1000`, `"starts":-9223372036854775808`},
		{`"recipients":["31600000001@s.whatsapp.net"]`, `"recipients":[]`},
		{`"recipients":["31600000001@s.whatsapp.net"]`, `"recipients":["invalid"]`},
	} {
		add(strings.Replace(base, change[0], change[1], 1), "person-a", false)
	}
	add(strings.Repeat(" ", 16385), "person-a", false)
	var verdicts []string
	for index, item := range cases {
		config, err := ParseMediaAdmissionConfiguration([]byte(item.Raw), item.Account)
		if (err == nil) != expected[index] {
			t.Fatalf("Go parser case %d expected valid=%v: %v", index, expected[index], err)
		}
		if err != nil {
			verdicts = append(verdicts, "denied")
		} else {
			fingerprint, err := config.Policy.fingerprint()
			if err != nil {
				t.Fatal(err)
			}
			verdicts = append(verdicts, fingerprint)
			if _, err := ParseMediaConfiguration([]byte(item.Raw), item.Account); err == nil {
				t.Fatal("v1 accepted v2")
			}
		}
	}
	raw, _ := json.Marshal(cases)
	cmd := exec.Command("python3", filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "tests/integration/media_admission_config_fixture.py"))
	cmd.Stdin = bytes.NewReader(raw)
	output, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("Python parser fixture: %v %s", err, output)
	}
	var python []string
	if json.Unmarshal(output, &python) != nil || len(python) != len(verdicts) {
		t.Fatal("invalid fixture output")
	}
	for i, value := range verdicts {
		if value != python[i] {
			t.Fatalf("cross-language parser mismatch at %d", i)
		}
	}
}
