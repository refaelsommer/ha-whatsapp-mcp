package mcpserver

import (
	"bytes"
	"encoding/json"
	"errors"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"io"
	"path/filepath"
	"regexp"
	"time"
	"unicode/utf8"
)

type ArchiveConfiguration struct {
	Job   string
	Grant ArchiveSendGrant
}

func ParseArchiveConfiguration(raw []byte, account string) (ArchiveConfiguration, error) {
	empty := ArchiveConfiguration{}
	denied := errors.New("invalid archive reconciliation configuration")
	if len(raw) == 0 || len(raw) > 16384 || !utf8.Valid(raw) || !validMediaJSONUnicode(raw) {
		return empty, denied
	}
	check := json.NewDecoder(bytes.NewReader(raw))
	if uniqueMediaJSON(check, 0) != nil {
		return empty, denied
	}
	if _, err := check.Token(); err != io.EOF {
		return empty, denied
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || len(fields) != 6 {
		return empty, denied
	}
	for _, value := range fields {
		if bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return empty, denied
		}
	}
	var input struct {
		Version     int             `json:"version"`
		Job         string          `json:"job"`
		Approval    string          `json:"approval"`
		Grant       json.RawMessage `json:"grant"`
		ReadStarts  int64           `json:"read_starts"`
		ReadExpires int64           `json:"read_expires"`
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&input) != nil || input.Version != 1 || !regexp.MustCompile(`^media_[a-f0-9]{32}$`).MatchString(input.Job) ||
		!regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`).MatchString(input.Approval) ||
		input.ReadStarts < 0 || input.ReadExpires > 253402300799 || input.ReadExpires <= input.ReadStarts || input.ReadExpires-input.ReadStarts > 3600 {
		return empty, denied
	}
	grant, err := parseAdmissionGrant(input.Grant)
	if err != nil || grant.Account != account || grant.StartsAt.Unix() < 0 || grant.ExpiresAt.Unix() > 253402300799 {
		return empty, denied
	}
	if _, err := newMediaProviderHandler(nil, Options{}, grant, nil, "", 24*time.Hour); err != nil {
		return empty, denied
	}
	return ArchiveConfiguration{input.Job, ArchiveSendGrant{account, input.Approval, grant, time.Unix(input.ReadStarts, 0), time.Unix(input.ReadExpires, 0)}}, nil
}

func LoadArchiveConfiguration(directory, account string) (ArchiveConfiguration, error) {
	raw, err := readProtectedMediaFile(directory, "archive.json")
	if err != nil {
		return ArchiveConfiguration{}, err
	}
	return ParseArchiveConfiguration(raw, account)
}

// StartConfiguredArchiveRead is an explicit opt-in lifecycle helper. No existing
// HA entrypoint invokes it. Disabled mode never reads files or creates sockets.
func StartConfiguredArchiveRead(directory, account string, st *store.Store, enabled bool) (*MediaProviderListener, error) {
	if !enabled {
		return nil, nil
	}
	config, err := LoadArchiveConfiguration(directory, account)
	if err != nil {
		return nil, err
	}
	now := time.Now()
	if now.Before(config.Grant.ReadStartsAt) || !now.Before(config.Grant.ReadExpiresAt) {
		return nil, errors.New("archive read scope inactive")
	}
	verifier, err := newApprovedArchiveSend(account, config.Grant, st, nil)
	if err != nil {
		return nil, err
	}
	return startMediaProviderListener(filepath.Join(directory, "archive.sock"), archiveSendHandler(verifier), 8192)
}
