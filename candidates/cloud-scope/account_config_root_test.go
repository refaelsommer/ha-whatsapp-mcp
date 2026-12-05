// SPDX-License-Identifier: MPL-2.0
package mcpserver

import "testing"

func TestAccountConfigRoot(t *testing.T) {
	if path, err := AccountConfigRoot("", "person-b"); err != nil || path != "/data" {
		t.Fatal("legacy layout changed")
	}
	for letter := 'a'; letter <= 'j'; letter++ {
		slot := "person-" + string(letter)
		if path, err := AccountConfigRoot(slot, slot, "", slot); err != nil || path != "/data/account-config/"+slot {
			t.Fatal("incorrect worker root", slot)
		}
	}
	for _, slot := range []string{"person-k", "../person-a", "person-A", "x"} {
		if _, err := AccountConfigRoot(slot); err == nil {
			t.Fatal("invalid slot accepted")
		}
	}
	if _, err := AccountConfigRoot("person-a", "person-a", "person-b"); err == nil {
		t.Fatal("foreign binding accepted")
	}
}
