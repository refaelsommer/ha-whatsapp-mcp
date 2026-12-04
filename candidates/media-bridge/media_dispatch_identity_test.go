package mcpserver

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestMediaDispatchIdentityPythonParity(t *testing.T) {
	inputs := []string{strings.Repeat("a", 64), strings.Repeat("b", 64), strings.Repeat("0", 64)}
	cmd := exec.Command("python3", "-c", `import json,sys;sys.path.insert(0,sys.argv[1]);from media_dispatch_identity import planned_message_id;print(json.dumps([planned_message_id(v) for v in sys.argv[2:]]))`, filepath.Join(os.Getenv("CLOUD_READ_TEST_REPO"), "candidates"))
	cmd.Args = append(cmd.Args, inputs...)
	output, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("identity fixture: %v %s", err, output)
	}
	var expected []string
	if json.Unmarshal(output, &expected) != nil || len(expected) != len(inputs) {
		t.Fatal("invalid fixture response")
	}
	for i, input := range inputs {
		actual, err := mediaPlannedMessageID(input)
		if err != nil || actual != expected[i] {
			t.Fatal("cross-language identity mismatch")
		}
	}
	for _, input := range []string{"", strings.Repeat("A", 64), strings.Repeat("a", 63), strings.Repeat("a", 64) + "\n"} {
		if _, err := mediaPlannedMessageID(input); err == nil {
			t.Fatal("invalid fingerprint accepted")
		}
	}
}
