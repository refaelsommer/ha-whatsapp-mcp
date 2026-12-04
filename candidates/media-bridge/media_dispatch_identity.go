package mcpserver

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"regexp"
	"strings"
)

// Identity primitive, not a receipt or an instruction to retry. Dispatch must
// persist this identity and make the provider use it before reconciliation can
// rely on it. Never retroactively assign identities to historical jobs.
func mediaPlannedMessageID(fingerprint string) (string, error) {
	if !regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(fingerprint) {
		return "", errors.New("invalid dispatch binding")
	}
	digest := sha256.Sum256([]byte("ha-whatsapp-media-dispatch-v1\n" + fingerprint))
	return "3EB0" + strings.ToUpper(hex.EncodeToString(digest[:9])), nil
}
