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

func TestInvocationReactionProofBindsSourceRoleAndDeadline(t *testing.T) {
	key := []byte(strings.Repeat("k", 32))
	in := invocationReactionIn{Chat: "1@g.us", Source: "source", Emoji: "👀", Expires: 120}
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte(strings.Join([]string{"invocation-reaction-v1", "person-a", in.Chat, in.Source, in.Emoji, "120"}, "\x00")))
	in.Proof = hex.EncodeToString(mac.Sum(nil))
	if !verifiedInvocationReaction(key, "person-a", in, 105) {
		t.Fatal("valid invocation proof rejected")
	}
	for _, change := range []func(*invocationReactionIn){
		func(v *invocationReactionIn) { v.Chat = "2@g.us" },
		func(v *invocationReactionIn) { v.Source = "other" },
		func(v *invocationReactionIn) { v.Emoji = "✅" },
		func(v *invocationReactionIn) { v.Expires++ },
	} {
		altered := in
		change(&altered)
		if verifiedInvocationReaction(key, "person-a", altered, 105) {
			t.Fatal("altered invocation proof accepted")
		}
	}
	if verifiedInvocationReaction(key, "person-b", in, 105) || verifiedInvocationReaction(key, "person-a", in, 121) {
		t.Fatal("foreign or expired invocation proof accepted")
	}
}
