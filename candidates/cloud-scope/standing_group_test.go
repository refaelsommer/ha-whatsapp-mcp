// SPDX-License-Identifier: MPL-2.0

package mcpserver

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"errors"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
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
			if tool.Name == "add_group_members" || slices.Contains(groupAdminTools, tool.Name) {
				got = append(got, tool.Name)
			}
		}
		slices.Sort(got)
		if (mode == "enabled" && !slices.Equal(got, []string{"add_group_members", "create_group"})) || (mode != "enabled" && len(got) != 0) {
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

func TestStandingGroupAdd(t *testing.T) {
	ctx := context.Background()
	key := make([]byte, 32)
	key[0] = 3
	t.Setenv("HA_STANDING_TEXT_KEY", fmt.Sprintf("%x", key))
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	const selfLID = "222@lid"
	const bob = "31600000002@s.whatsapp.net"
	const dan = "31600000004@s.whatsapp.net"
	fake := &fakeWA{
		groups:        map[string]wa.Group{},
		lids:          map[string]string{selfLID: gaSelf, gaAliceLID: gaAlice},
		refuseMembers: map[string]string{gaCarol: "privacy", dan: "WhatsApp did not report this member"},
	}
	base, err := newPolicy(Options{AllowRecipients: []string{gaListed, gaAlice, bob, gaCarol, dan}})
	if err != nil {
		t.Fatal(err)
	}
	worker := &tools{wa: fake, store: storetest.New(t), policy: base}
	count := 0
	sign := func(in standingAddIn) *mcp.CallToolRequest {
		count++
		stamp, nonce := fmt.Sprint(time.Now().Unix()), fmt.Sprintf("cd%030x", count)
		mac := hmac.New(sha256.New, key)
		mac.Write([]byte(strings.Join(append([]string{"add_group_members", "person-a", stamp, nonce, in.ChatJID}, in.Participants...), "\x00")))
		req := &mcp.CallToolRequest{Extra: &mcp.RequestExtra{Header: http.Header{}}}
		req.Extra.Header.Set("X-HA-Standing-Action", fmt.Sprintf("%s.%s.%x", stamp, nonce, mac.Sum(nil)))
		return req
	}
	denied := func(req *mcp.CallToolRequest, in standingAddIn) {
		t.Helper()
		sent, reads := len(fake.sent), len(fake.groupCalls)
		if _, _, err := worker.standingAddGroupMembers(ctx, req, in); err == nil || len(fake.sent) != sent || len(fake.groupCalls) != reads {
			t.Fatal("unauthorized request reached provider")
		}
	}
	in := standingAddIn{gaListed, []string{gaAlice, bob, gaCarol, dan}}
	req := sign(in)
	denied(nil, in)
	denied(req, standingAddIn{gaUnlisted, in.Participants})
	denied(req, standingAddIn{gaListed, []string{bob, gaAlice, gaCarol, dan}})
	for _, bad := range []standingAddIn{
		{gaAlice, in.Participants}, {gaListed, nil}, {gaListed, []string{gaSelf}}, {gaListed, []string{gaAliceLID}},
		{gaListed, []string{bob, bob}}, {gaListed, []string{gaUnlisted}},
	} {
		denied(sign(bad), bad)
	}
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-b")
	denied(req, in)
	t.Setenv("HA_DOT_SINGLE_APP_ACCOUNT", "person-a")
	base.readOnly = true
	denied(req, in)
	base.readOnly = false
	roster := []wa.GroupMember{{JID: selfLID, Role: "admin"}, {JID: gaAliceLID, Role: "member"}}
	for _, test := range []struct {
		group wa.Group
		want  string
	}{
		{wa.Group{}, "admin_unverified"},
		{wa.Group{JID: gaUnlisted, Members: roster}, "admin_unverified"},
		{wa.Group{JID: gaListed, Members: roster[1:]}, "admin_unverified"},
		{wa.Group{JID: gaListed, Members: append(slices.Clone(roster), wa.GroupMember{JID: gaSelf, Role: "member"})}, "admin_unverified"},
		{wa.Group{JID: gaListed, Members: []wa.GroupMember{{JID: gaSelf, Role: "member"}}}, "not_admin"},
	} {
		fake.groups[gaListed] = test.group
		_, out, err := worker.standingAddGroupMembers(ctx, sign(in), in)
		if err != nil || out.State != test.want || len(fake.sent) != 0 || len(out.Members) != 0 {
			t.Fatalf("bad admin decision %+v %v", out, err)
		}
	}
	fake.groups[gaListed] = wa.Group{JID: gaListed, Members: roster}
	_, out, err := worker.standingAddGroupMembers(ctx, req, in)
	want := []standingMember{{gaAlice, "existing"}, {bob, "added"}, {gaCarol, "refused"}, {dan, "unknown"}}
	if err != nil || out.State != "processed" || out.JID != gaListed || !slices.Equal(out.Members, want) || !slices.Equal(fake.sent, []string{fmt.Sprintf("add %s [%s %s %s]", gaListed, bob, gaCarol, dan)}) || base.standingGroup || base.groupAdmin {
		t.Fatalf("bad add result %+v %v or wrong provider call %v", out, err, fake.sent)
	}
	denied(req, in)
	onlyExisting := standingAddIn{gaListed, []string{gaAlice}}
	_, out, err = worker.standingAddGroupMembers(ctx, sign(onlyExisting), onlyExisting)
	if err != nil || !slices.Equal(out.Members, want[:1]) || len(fake.sent) != 1 {
		t.Fatal("existing participant was resent")
	}
	big := standingAddIn{ChatJID: gaListed}
	for i := 0; i < 1023; i++ {
		big.Participants = append(big.Participants, fmt.Sprintf("1555%07d@s.whatsapp.net", i))
	}
	_, out, err = worker.standingAddGroupMembers(ctx, sign(big), big)
	if err != nil || out.State != "capacity_exceeded" || len(fake.sent) != 1 {
		t.Fatal("overflowing group dispatched")
	}
	fake.groups[gaListed] = wa.Group{JID: gaListed, Members: []wa.GroupMember{{JID: gaSelf, Role: "super admin"}}}
	_, out, err = worker.standingAddGroupMembers(ctx, sign(big), big)
	if err != nil || out.State != "processed" || len(out.Members) != 1023 || len(fake.sent) != 2 {
		t.Fatal("full capacity or super admin failed")
	}
	big.Participants = append(big.Participants, gaAlice)
	denied(sign(big), big)
	fake.writeErr = errors.New("uncertain")
	req = sign(in)
	if _, _, err = worker.standingAddGroupMembers(ctx, req, in); err == nil {
		t.Fatal("ambiguous dispatch returned success")
	}
	denied(req, in)
}
