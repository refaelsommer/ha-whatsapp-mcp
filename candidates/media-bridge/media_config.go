package mcpserver

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"os"
	"syscall"
	"time"
	"unicode/utf8"

	"golang.org/x/sys/unix"
)

type MediaConfiguration struct {
	Grant   MediaProviderGrant
	Quota   int64
	Reserve int64
}
type mediaGrantJSON struct {
	Account   string `json:"account"`
	Approval  string `json:"approval"`
	Recipient string `json:"recipient"`
	Filename  string `json:"filename"`
	MIMEType  string `json:"mime_type"`
	Caption   string `json:"caption"`
	Size      int64  `json:"size"`
	SHA256    string `json:"sha256"`
	Starts    int64  `json:"starts"`
	Expires   int64  `json:"expires"`
}

func ParseMediaConfiguration(raw []byte, account string) (MediaConfiguration, error) {
	var empty MediaConfiguration
	denied := errors.New("invalid media configuration")
	if len(raw) == 0 || len(raw) > 16384 || !utf8.Valid(raw) {
		return empty, denied
	}
	check := json.NewDecoder(bytes.NewReader(raw))
	if err := uniqueMediaJSON(check, 0); err != nil {
		return empty, denied
	}
	if _, err := check.Token(); err != io.EOF {
		return empty, denied
	}
	var envelope struct {
		Version int             `json:"version"`
		Grant   json.RawMessage `json:"grant"`
		Quota   int64           `json:"quota"`
		Reserve int64           `json:"reserve"`
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&envelope) != nil || envelope.Version != 1 {
		return empty, denied
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(envelope.Grant, &fields) != nil || len(fields) != 10 {
		return empty, denied
	}
	var input mediaGrantJSON
	decoder = json.NewDecoder(bytes.NewReader(envelope.Grant))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&input) != nil || input.Account != account || input.Size <= 0 || envelope.Quota < input.Size || envelope.Quota > 2000000000 || envelope.Reserve < 64*1024*1024 || envelope.Reserve > 2000000000 {
		return empty, denied
	}
	// Go decodes null scalars as zero values. Reject every null grant field so it
	// has the same meaning as the Python dataclass; all ten fields are required.
	for _, value := range fields {
		if bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return empty, denied
		}
	}
	grant := MediaProviderGrant{Account: input.Account, Approval: input.Approval, Recipient: input.Recipient, Filename: input.Filename, MIMEType: input.MIMEType, Caption: input.Caption, Size: input.Size, SHA256: input.SHA256, StartsAt: time.Unix(input.Starts, 0), ExpiresAt: time.Unix(input.Expires, 0)}
	fingerprint, err := mediaGrantFingerprint(grant)
	if err != nil {
		return empty, denied
	}
	grant.Fingerprint = fingerprint
	// Reuse provider structural validation without any network operation.
	if _, err := NewMediaProviderHandler(nil, Options{}, grant, nil); err != nil {
		return empty, denied
	}
	return MediaConfiguration{Grant: grant, Quota: envelope.Quota, Reserve: envelope.Reserve}, nil
}

func uniqueMediaJSON(d *json.Decoder, depth int) error {
	if depth > 16 {
		return errors.New("nesting")
	}
	token, err := d.Token()
	if err != nil {
		return err
	}
	delim, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		keys := map[string]bool{}
		for d.More() {
			token, err := d.Token()
			if err != nil {
				return err
			}
			key, ok := token.(string)
			if !ok || keys[key] {
				return errors.New("duplicate")
			}
			keys[key] = true
			if err := uniqueMediaJSON(d, depth+1); err != nil {
				return err
			}
		}
	case '[':
		for d.More() {
			if err := uniqueMediaJSON(d, depth+1); err != nil {
				return err
			}
		}
	default:
		return errors.New("delimiter")
	}
	_, err = d.Token()
	return err
}

func LoadMediaConfiguration(directory, account string) (MediaConfiguration, error) {
	raw, err := readProtectedMediaConfiguration(directory)
	if err != nil {
		return MediaConfiguration{}, err
	}
	return ParseMediaConfiguration(raw, account)
}

func readProtectedMediaConfiguration(directory string) ([]byte, error) {
	return readProtectedMediaFile(directory, "media.json")
}

func readProtectedMediaFile(directory, name string) ([]byte, error) {
	var empty []byte
	denied := errors.New("media configuration unavailable")
	if name != "media.json" && name != "archive.json" {
		return empty, denied
	}
	private := func(info os.FileInfo, mode os.FileMode) bool {
		owner, ok := info.Sys().(*syscall.Stat_t)
		return ok && owner.Uid == uint32(os.Geteuid()) && info.Mode().Perm() == mode
	}
	dirFD, err := unix.Open(directory, unix.O_RDONLY|unix.O_DIRECTORY|unix.O_NOFOLLOW, 0)
	if err != nil {
		return empty, denied
	}
	root := os.NewFile(uintptr(dirFD), "protected-media-directory")
	defer root.Close()
	dir, err := root.Stat()
	if err != nil || !dir.IsDir() || !private(dir, 0700) {
		return empty, denied
	}
	fileFD, err := unix.Openat(dirFD, name, unix.O_RDONLY|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
	if err != nil {
		return empty, denied
	}
	file := os.NewFile(uintptr(fileFD), "protected-media-configuration")
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() || !private(info, 0600) || info.Size() > 16384 {
		return empty, denied
	}
	raw, err := io.ReadAll(io.LimitReader(file, 16385))
	if err != nil {
		return empty, denied
	}
	return raw, nil
}
