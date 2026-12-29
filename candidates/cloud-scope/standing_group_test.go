// SPDX-License-Identifier: MPL-2.0

package mcpserver

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestStandingGroupCatalog(t *testing.T) {
	t.Setenv("HA_STANDING_TEXT_KEY", strings.Repeat("01", 32))
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	for _, mode := range []string{"disabled", "read-only", "enabled", "general-conflict"} {
		t.Setenv("HA_STANDING_GROUP_CREATE", fmt.Sprint(mode != "disabled"))
		s, err := NewMaintainedLegacyServer("fixture", &fakeWA{}, storetest.New(t), Options{ReadOnly: mode == "read-only", GroupAdmin: mode == "general-conflict"}, "", "")
		if mode == "general-conflict" {
			if err == nil {
				t.Fatal("general group administration enabled")
			}
			continue
		}
		if err != nil {
			t.Fatal(err)
		}
		ctx := context.Background()
		a, b := mcp.NewInMemoryTransports()
		ss, err := s.Connect(ctx, a, nil)
		if err != nil {
			t.Fatal(err)
		}
		defer ss.Close()
		cs, err := mcp.NewClient(&mcp.Implementation{Name: "fixture"}, nil).Connect(ctx, b, nil)
		if err != nil {
			t.Fatal(err)
		}
		defer cs.Close()
		list, err := cs.ListTools(ctx, nil)
		if err != nil {
			t.Fatal(err)
		}
		var got []string
		for _, tool := range list.Tools {
			if slices.Contains(groupAdminTools, tool.Name) {
				got = append(got, tool.Name)
			}
		}
		if (mode == "enabled" && !slices.Equal(got, []string{"create_group"})) || (mode != "enabled" && len(got) != 0) {
			t.Fatalf("unexpected group tools %s: %v", mode, got)
		}
	}
}

func TestStandingGroupCreate(t *testing.T) {
	key := make([]byte, 32)
	t.Setenv("HA_STANDING_TEXT_KEY", fmt.Sprintf("%x", key))
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	fake := &fakeWA{refuseMembers: map[string]string{gaCarol: "privacy"}}
	base, err := newPolicy(Options{AllowRecipients: []string{gaAlice}})
	if err != nil {
		t.Fatal(err)
	}
	worker := &tools{wa: fake, store: storetest.New(t), policy: base}
	n := 0
	sign := func(in standingGroupIn) *mcp.CallToolRequest {
		n++
		stamp, nonce := fmt.Sprint(time.Now().Unix()), fmt.Sprintf("ab%030x", n)
		mac := hmac.New(sha256.New, key)
		mac.Write([]byte(strings.Join(append([]string{"create_group", "person-a", stamp, nonce, in.Participants[0], in.Name}, in.Participants[1:]...), "\x00")))
		req := &mcp.CallToolRequest{Extra: &mcp.RequestExtra{Header: http.Header{}}}
		req.Extra.Header.Set("X-HA-Standing-Action", fmt.Sprintf("%s.%s.%x", stamp, nonce, mac.Sum(nil)))
		return req
	}
	ctx := context.Background()
	denied := func(req *mcp.CallToolRequest, in standingGroupIn) {
		t.Helper()
		count := len(fake.sent)
		if _, _, err := worker.standingCreateGroup(ctx, req, in); err == nil || len(fake.sent) != count {
			t.Fatal("bad group request dispatched")
		}
	}
	const title = "וועדת תרבות"
	in := standingGroupIn{title, []string{gaAlice, gaCarol}}
	req := sign(in)
	denied(nil, standingGroupIn{title, []string{gaAlice}})
	denied(req, standingGroupIn{title + "!", in.Participants})
	denied(req, standingGroupIn{title, []string{gaAlice}})
	denied(req, standingGroupIn{title, []string{gaCarol, gaAlice}})
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-b")
	denied(req, in)
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	_, out, err := worker.standingCreateGroup(ctx, req, in)
	if err != nil || len(fake.sent) != 1 || out.Name != title || out.JID == "" || len(out.Members) != 2 ||
		!out.Members[0].Added || out.Members[0].Name != "" || out.Members[1].Added || out.Members[1].Error != "privacy" ||
		strings.Contains(out.Note, "restart") || worker.policy != base || base.standingGroup || len(base.allowed) != 1 {
		t.Fatalf("bad partial result %+v %v", out, err)
	}
	denied(req, in)
	for _, bad := range []standingGroupIn{
		{title, []string{gaSelf}}, {title, []string{gaAlice, gaAlice}},
		{title, []string{gaAliceLID}}, {title, []string{gaListed}},
		{strings.Repeat("א", 101), in.Participants},
	} {
		denied(sign(bad), bad)
	}
	big := standingGroupIn{Name: strings.Repeat("א", 100)}
	for i := 0; i < 1023; i++ {
		big.Participants = append(big.Participants, fmt.Sprintf("1555%07d@s.whatsapp.net", i))
	}
	_, out, err = worker.standingCreateGroup(ctx, sign(big), big)
	if err != nil || len(fake.sent) != 2 || len(out.Members) != 1023 {
		t.Fatalf("max group failed: %v", err)
	}
	big.Participants = append(big.Participants, gaAlice)
	denied(sign(big), big)
}
