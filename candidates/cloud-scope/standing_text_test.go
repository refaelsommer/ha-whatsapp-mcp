// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"strings"
	"testing"
)

func TestStandingTextProof(t *testing.T) {
	t.Setenv("HA_STANDING_TEXT_KEY", "000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f")
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-d")
	const now = 1700000000
	proof := "1700000000." + strings.Repeat("a", 32) + ".c4e046d5be32166c733618e87b25b895524cc1431759673714b121d906e7c394"
	in := SendMessageIn{Recipient: "123456789@s.whatsapp.net", Text: "שלום", ReplyTo: "quote"}
	if verifyStandingText(proof, in, now) {
		t.Fatal("wrong account")
	}
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	other := in
	other.Recipient = "999999999@s.whatsapp.net"
	if verifyStandingText(proof, other, now) || verifyStandingText(proof, in, now+31) {
		t.Fatal("wrong target or expired")
	}
	other = in
	other.Text += "!"
	if verifyStandingText(proof, other, now) || !verifyStandingText(proof, in, now) || verifyStandingText(proof, in, now) {
		t.Fatal("expected one matching handoff only")
	}
}
