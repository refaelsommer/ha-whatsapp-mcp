package mcpserver

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"strconv"
	"unicode/utf8"
)

type MediaAdmissionConfiguration struct {
	Policy  MediaAdmissionPolicy
	Quota   int64
	Reserve int64
}

func LoadMediaAdmissionConfiguration(directory, account string) (MediaAdmissionConfiguration, error) {
	raw, err := readProtectedMediaConfiguration(directory)
	if err != nil {
		return MediaAdmissionConfiguration{}, err
	}
	return ParseMediaAdmissionConfiguration(raw, account)
}

// Explicit v2 parser. Legacy ParseMediaConfiguration still rejects version 2.
func ParseMediaAdmissionConfiguration(raw []byte, account string) (MediaAdmissionConfiguration, error) {
	var empty MediaAdmissionConfiguration
	denied := errors.New("invalid media admission configuration")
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
	var envelope struct {
		Version int             `json:"version"`
		Policy  json.RawMessage `json:"policy"`
		Quota   int64           `json:"quota"`
		Reserve int64           `json:"reserve"`
	}
	var root map[string]json.RawMessage
	if json.Unmarshal(raw, &root) != nil || len(root) != 4 {
		return empty, denied
	}
	for _, key := range []string{"version", "policy", "quota", "reserve"} {
		if _, ok := root[key]; !ok {
			return empty, denied
		}
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&envelope) != nil || envelope.Version != 2 {
		return empty, denied
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(envelope.Policy, &fields) != nil || len(fields) != 9 {
		return empty, denied
	}
	for _, key := range []string{"account", "approval", "recipients", "starts", "expires", "max_file_bytes", "max_active_jobs", "job_seconds", "caption_prefix"} {
		value, ok := fields[key]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return empty, denied
		}
	}
	var policy MediaAdmissionPolicy
	decoder = json.NewDecoder(bytes.NewReader(envelope.Policy))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&policy) != nil || policy.Account != account {
		return empty, denied
	}
	if _, err := policy.fingerprint(); err != nil {
		return empty, denied
	}
	if envelope.Quota < policy.MaxFileBytes || envelope.Quota > 2000000000 || envelope.Reserve < 64*1024*1024 || envelope.Reserve > 2000000000 {
		return empty, denied
	}
	return MediaAdmissionConfiguration{Policy: policy, Quota: envelope.Quota, Reserve: envelope.Reserve}, nil
}

// encoding/json replaces unpaired escaped surrogates with U+FFFD. Reject them
// instead, matching Python UTF-8 validation and avoiding silent policy changes.
func validMediaJSONUnicode(raw []byte) bool {
	for i := 0; i < len(raw); i++ {
		if raw[i] != '\\' {
			continue
		}
		if i+1 >= len(raw) {
			return false
		}
		if raw[i+1] != 'u' {
			i++
			continue
		}
		if i+6 > len(raw) {
			return false
		}
		value, err := strconv.ParseUint(string(raw[i+2:i+6]), 16, 16)
		if err != nil {
			return false
		}
		if value >= 0xdc00 && value <= 0xdfff {
			return false
		}
		if value >= 0xd800 && value <= 0xdbff {
			if i+12 > len(raw) || raw[i+6] != '\\' || raw[i+7] != 'u' {
				return false
			}
			low, err := strconv.ParseUint(string(raw[i+8:i+12]), 16, 16)
			if err != nil || low < 0xdc00 || low > 0xdfff {
				return false
			}
			i += 6
		}
		i += 5
	}
	return true
}
