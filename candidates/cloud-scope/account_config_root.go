// SPDX-License-Identifier: MPL-2.0
package mcpserver

import "errors"

// AccountConfigRoot chooses a fixed directory from the process owner's slot.
// An empty slot preserves the data layout of separately installed account apps.
func AccountConfigRoot(slot string, bindings ...string) (string, error) {
	if slot == "" {
		return "/data", nil
	}
	if len(slot) != len("person-a") || slot[:7] != "person-" || slot[7] < 'a' || slot[7] > 'j' {
		return "", errors.New("invalid single-app account")
	}
	for _, bound := range bindings {
		if bound != "" && bound != slot {
			return "", errors.New("inconsistent single-app account binding")
		}
	}
	return "/data/account-config/" + slot, nil
}
