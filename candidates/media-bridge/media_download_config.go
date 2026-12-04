package mcpserver

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"os"
	"syscall"
	"unicode/utf8"
)

// ParseDownloadConfiguration consumes protected supervisor configuration only.
// Exact source identity never comes from an MCP tool argument.
func ParseDownloadConfiguration(raw []byte, account string) (DownloadGrant, error) {
	denied := errors.New("invalid download configuration")
	var empty DownloadGrant
	if len(raw) == 0 || len(raw) > 16384 || !utf8.Valid(raw) {
		return empty, denied
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	if uniqueMediaJSON(decoder, 0) != nil {
		return empty, denied
	}
	if _, err := decoder.Token(); err != io.EOF {
		return empty, denied
	}
	var envelope struct {
		Version int             `json:"version"`
		Grant   json.RawMessage `json:"grant"`
	}
	decoder = json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&envelope) != nil || envelope.Version != 1 {
		return empty, denied
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(envelope.Grant, &fields) != nil || len(fields) != 8 {
		return empty, denied
	}
	for _, key := range []string{"account", "approval", "chat_jid", "message_id", "max_bytes", "expected_sha256", "starts_at", "expires_at"} {
		value, ok := fields[key]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return empty, denied
		}
	}
	var grant DownloadGrant
	decoder = json.NewDecoder(bytes.NewReader(envelope.Grant))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&grant) != nil || validateDownloadGrant(account, grant) != nil {
		return empty, denied
	}
	return grant, nil
}

// LoadDownloadConfiguration rejects symlinks, non-regular files and permissions
// other than a process-owned 0700 directory and 0600 configuration file.
func LoadDownloadConfiguration(directory, account string) (DownloadGrant, error) {
	denied := errors.New("download configuration unavailable")
	var empty DownloadGrant
	private := func(info os.FileInfo, mode os.FileMode) bool {
		owner, ok := info.Sys().(*syscall.Stat_t)
		return ok && owner.Uid == uint32(os.Geteuid()) && info.Mode().Perm() == mode
	}
	info, err := os.Lstat(directory)
	if err != nil || !info.IsDir() || !private(info, 0700) {
		return empty, denied
	}
	root, err := os.OpenRoot(directory)
	if err != nil {
		return empty, denied
	}
	defer root.Close()
	before, err := root.Lstat("download.json")
	if err != nil || !before.Mode().IsRegular() || !private(before, 0600) {
		return empty, denied
	}
	file, err := root.OpenFile("download.json", os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return empty, denied
	}
	defer file.Close()
	info, err = file.Stat()
	if err != nil || !os.SameFile(before, info) || !info.Mode().IsRegular() || !private(info, 0600) || info.Size() > 16384 {
		return empty, denied
	}
	raw, err := io.ReadAll(io.LimitReader(file, 16385))
	if err != nil {
		return empty, denied
	}
	return ParseDownloadConfiguration(raw, account)
}
