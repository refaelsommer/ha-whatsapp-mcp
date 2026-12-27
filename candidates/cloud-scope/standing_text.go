// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const standingTextHeader = "X-HA-Standing-Text"
const standingTextLifetime = 30

var usedTextProofs = struct {
	sync.Mutex
	until map[string]int64
}{until: make(map[string]int64)}

// Only the registry parent can attest a standing Write handoff. Never mutate
// the process policy or change permissions for other tools or later calls.
func standingTextPolicy(base *policy, req *mcp.CallToolRequest, in SendMessageIn) (*policy, error) {
	if req == nil || req.Extra == nil || len(req.Extra.Header.Values(standingTextHeader)) == 0 {
		return base, nil
	}
	values := req.Extra.Header.Values(standingTextHeader)
	if base.readOnly || len(values) != 1 || !verifyStandingText(values[0], in, time.Now().Unix()) {
		return nil, errors.New("standing text authorization invalid or expired; stop and check the current account and grant")
	}
	return newPolicy(Options{AllowRecipients: []string{in.Recipient}, Logger: base.log})
}

func verifyStandingText(proof string, in SendMessageIn, now int64) bool {
	parts := strings.Split(proof, ".")
	account := os.Getenv("HA_DOT_SINGLE_APP_ACCOUNT")
	key, err := hex.DecodeString(os.Getenv("HA_STANDING_TEXT_KEY"))
	if err != nil || len(key) != 32 || account == "" || len(parts) != 3 || !identityJID.MatchString(in.Recipient) ||
		strings.ContainsRune(in.ReplyTo, 0) || len(parts[1]) != 32 {
		return false
	}
	stamp, err := strconv.ParseInt(parts[0], 10, 64)
	if err != nil || stamp > now || stamp < now-standingTextLifetime {
		return false
	}
	sig, err := hex.DecodeString(parts[2])
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte(strings.Join([]string{"send_message", account, parts[0], parts[1], in.Recipient, in.ReplyTo, in.Text}, "\x00")))
	if err != nil || !hmac.Equal(sig, mac.Sum(nil)) {
		return false
	}
	usedTextProofs.Lock()
	defer usedTextProofs.Unlock()
	for nonce, expiry := range usedTextProofs.until {
		if expiry < now {
			delete(usedTextProofs.until, nonce)
		}
	}
	if _, duplicate := usedTextProofs.until[parts[1]]; duplicate {
		return false
	}
	usedTextProofs.until[parts[1]] = stamp + standingTextLifetime
	return true
}
