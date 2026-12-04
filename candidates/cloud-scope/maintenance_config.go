package mcpserver

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"syscall"
)

var maintenanceConfigDenied = errors.New("maintenance configuration unavailable")

// Internal trusted-startup loader. No environment lookup or caller-selected
// paths. JSON cannot select a socket: it is controller.sock beside this file.
func loadMaintenanceParticipants(directory, account string, roles []string) (map[string]*maintenanceClient, error) {
	if !filepath.IsAbs(directory) || filepath.Clean(directory) != directory || !maintenanceID.MatchString(account) || len(roles) == 0 {
		return nil, maintenanceConfigDenied
	}
	required := map[string]bool{}
	for _, role := range roles {
		switch role {
		case "upload", "provider", "reconciliation", "original", "download", "invocation":
		default:
			return nil, maintenanceConfigDenied
		}
		if required[role] {
			return nil, maintenanceConfigDenied
		}
		required[role] = true
	}
	before, err := os.Lstat(directory)
	if err != nil || !before.IsDir() || !maintenancePrivate(before, 0700) {
		return nil, maintenanceConfigDenied
	}
	root, err := os.OpenRoot(directory)
	if err != nil {
		return nil, maintenanceConfigDenied
	}
	defer root.Close()
	info, err := root.Stat(".")
	if err != nil || !os.SameFile(before, info) || !maintenancePrivate(info, 0700) {
		return nil, maintenanceConfigDenied
	}
	file, err := root.OpenFile("participants.json", os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, maintenanceConfigDenied
	}
	defer file.Close()
	valid := func(info os.FileInfo) bool {
		owner, ok := info.Sys().(*syscall.Stat_t)
		return ok && info.Mode().IsRegular() && maintenancePrivate(info, 0600) && owner.Nlink == 1 && info.Size() > 0 && info.Size() <= 8192
	}
	info, err = file.Stat()
	if err != nil || !valid(info) {
		return nil, maintenanceConfigDenied
	}
	raw, err := io.ReadAll(io.LimitReader(file, 8193))
	if err != nil || int64(len(raw)) != info.Size() {
		return nil, maintenanceConfigDenied
	}
	after, err := file.Stat()
	if err != nil || !valid(after) || after.Size() != info.Size() || !after.ModTime().Equal(info.ModTime()) {
		return nil, maintenanceConfigDenied
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	if checkCloudJSON(decoder, 0) != nil {
		return nil, maintenanceConfigDenied
	}
	if _, err := decoder.Token(); err != io.EOF {
		return nil, maintenanceConfigDenied
	}
	var value map[string]json.RawMessage
	if json.Unmarshal(raw, &value) != nil || len(value) != 3 || !bytes.Equal(bytes.TrimSpace(value["version"]), []byte("1")) {
		return nil, maintenanceConfigDenied
	}
	var bound string
	if json.Unmarshal(value["account"], &bound) != nil || bound != account {
		return nil, maintenanceConfigDenied
	}
	var tokens map[string]string
	if json.Unmarshal(value["participants"], &tokens) != nil || len(tokens) != len(required) {
		return nil, maintenanceConfigDenied
	}
	clients := map[string]*maintenanceClient{}
	seen := map[string]bool{}
	for role, token := range tokens {
		if !required[role] || seen[token] {
			return nil, maintenanceConfigDenied
		}
		seen[token] = true
		client, err := newMaintenanceClient(filepath.Join(directory, "controller.sock"), token)
		if err != nil {
			return nil, maintenanceConfigDenied
		}
		clients[role] = client
	}
	return clients, nil
}
