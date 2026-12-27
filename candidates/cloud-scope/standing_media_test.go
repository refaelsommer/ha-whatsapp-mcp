// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"fmt"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestStandingMedia(t *testing.T) {
	key := make([]byte, 32)
	for i := range key {
		key[i] = byte(i)
	}
	t.Setenv("HA_STANDING_TEXT_KEY", fmt.Sprintf("%x", key))
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	in := SendMediaIn{Recipient: "120363000123@g.us", Kind: "document", MIMEType: "application/pdf", FileName: "fixture.pdf", Caption: "🤖 שלום", Data: "JVBERg=="}
	const now = 1700000000
	proof := "1700000000." + strings.Repeat("a", 32) + ".0a184d8f9dd3d364b27d6e132e72040c271bac84771edbc7f0818b30ba34a802"
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-b")
	if verifyStandingMedia(proof, in, now) {
		t.Fatal("wrong account")
	}
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	for i := 0; i < 8; i++ {
		other := in
		fields := []*string{&other.Recipient, &other.Kind, &other.MIMEType, &other.FileName, &other.Caption, &other.Data, &other.Path, &other.SourceURL}
		*fields[i] += "x"
		if verifyStandingMedia(proof, other, now) {
			t.Fatalf("accepted changed field %d", i)
		}
	}
	if verifyStandingMedia(proof, in, now+31) || !verifyStandingMedia(proof, in, now) || verifyStandingMedia(proof, in, now) {
		t.Fatal("expected one current matching authorization")
	}

	// Exercise the production handler with a group outside the static list.
	base, err := newPolicy(Options{AllowRecipients: []string{alice}})
	if err != nil {
		t.Fatal(err)
	}
	fake := &cloudInlineMediaFake{fakeWA: &fakeWA{}}
	worker := &tools{wa: fake, store: storetest.New(t), policy: base}
	ctx := context.Background()
	if _, _, err := worker.sendMedia(ctx, nil, in); err == nil || fake.target != "" {
		t.Fatal("unsigned group send")
	}
	stamp, nonce := fmt.Sprint(time.Now().Unix()), strings.Repeat("e", 32)
	in.Data = strings.Repeat("QUJD", 210528/3) // exact original incident size, synthetic bytes
	mac := hmac.New(sha256.New, key)
	mac.Write([]byte(strings.Join([]string{"send_media", "person-a", stamp, nonce, in.Recipient, in.Kind, in.MIMEType, in.FileName, in.Caption, fmt.Sprintf("%x", sha256.Sum256([]byte(in.Data)))}, "\x00")))
	req := &mcp.CallToolRequest{Extra: &mcp.RequestExtra{Header: http.Header{}}}
	req.Extra.Header.Set(standingMediaHeader, fmt.Sprintf("%s.%s.%x", stamp, nonce, mac.Sum(nil)))
	if _, _, err := worker.sendMedia(ctx, req, in); err != nil || fake.target != in.Recipient || len(fake.media.Data) != 210528 {
		t.Fatalf("authorized document: %v", err)
	}
	fake.target = ""
	for _, r := range []*mcp.CallToolRequest{req, nil} {
		if _, _, err := worker.sendMedia(ctx, r, in); err == nil || fake.target != "" {
			t.Fatal("reused approval or changed worker policy")
		}
	}
}

func TestStandingActionsIsolated(t *testing.T) {
	key := make([]byte, 32)
	t.Setenv("HA_STANDING_TEXT_KEY", fmt.Sprintf("%x", key))
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	base, err := newPolicy(Options{AllowRecipients: []string{alice}})
	if err != nil {
		t.Fatal(err)
	}
	worker := &tools{policy: base}
	const jid = "120363000123@g.us"
	for i, op := range []string{"send_poll", "react", "edit_message", "delete_message", "typing", "get_profile_picture"} {
		stamp, nonce := fmt.Sprint(time.Now().Unix()), fmt.Sprintf("%032x", 7720+i)
		mac := hmac.New(sha256.New, key)
		mac.Write([]byte(strings.Join([]string{op, "person-a", stamp, nonce, jid, "value"}, "\x00")))
		req := &mcp.CallToolRequest{Extra: &mcp.RequestExtra{Header: http.Header{}}}
		req.Extra.Header.Set("X-HA-Standing-Action", fmt.Sprintf("%s.%s.%x", stamp, nonce, mac.Sum(nil)))
		if _, err := worker.standingAction(req, op, jid, "changed"); err == nil {
			t.Fatal("changed payload")
		}
		if _, err := worker.standingAction(req, op, alice, "value"); err == nil {
			t.Fatal("changed chat")
		}
		got, err := worker.standingAction(req, op, jid, "value")
		if err != nil || got.policy == base || worker.policy != base || len(got.policy.allowed) != 1 || got.policy.allowed[0].String() != jid {
			t.Fatalf("scope %s: %v", op, err)
		}
		if _, err := worker.standingAction(req, op, jid, "value"); err == nil {
			t.Fatal("replay")
		}
	}
}
