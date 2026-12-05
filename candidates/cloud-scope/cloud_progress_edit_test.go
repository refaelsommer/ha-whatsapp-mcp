package mcpserver

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"strings"
	"testing"
)

func TestNoticeProofBindsJobAccountAndReceipt(t *testing.T) {
	key := []byte(strings.Repeat("k", 32))
	job := "media_" + strings.Repeat("a", 32)
	in := progressEditIn{Job: job, Chat: "1@g.us", Receipt: "notice", Quote: "source", Text: "🤖 Sending", Expires: 120}
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte(strings.Join([]string{"notice-edit-v1", "person-b", job, in.Chat, in.Receipt, in.Quote, in.Text, "120"}, "\x00")))
	in.Proof = hex.EncodeToString(mac.Sum(nil))
	if !verifiedNoticeEdit(key, "person-b", in, 100) {
		t.Fatal("valid proof rejected")
	}
	if verifiedNoticeEdit(key, "person-a", in, 100) || verifiedNoticeEdit(key, "person-b", in, 121) {
		t.Fatal("foreign or expired proof accepted")
	}
	in.Receipt = "other"
	if verifiedNoticeEdit(key, "person-b", in, 100) {
		t.Fatal("changed receipt accepted")
	}
}
