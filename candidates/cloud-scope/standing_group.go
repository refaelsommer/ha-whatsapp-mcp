// SPDX-License-Identifier: MPL-2.0

package mcpserver

import (
	"context"
	"errors"
	"os"
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
	"go.mau.fi/whatsmeow/types"
)

const maxStandingParticipants = 1023 // The creator occupies the remaining seat.

var standingParticipant = regexp.MustCompile(`^[1-9][0-9]{7,14}@s\.whatsapp\.net$`)

type standingGroupIn struct {
	Name         string   `json:"name" jsonschema:"exact group subject through 100 characters"`
	Participants []string `json:"participants" jsonschema:"one to 1023 distinct phone JIDs excluding the creator"`
}

// This registration is exclusive to the managed /mcp server. Never enable
// general group administration or change the separately pinned cloud catalog.
func newStandingWorker(version string, whatsapp WhatsApp, st *store.Store, opts Options) (*mcp.Server, error) {
	enabled := os.Getenv("HA_STANDING_GROUP_CREATE") == "true"
	if enabled && opts.GroupAdmin {
		return nil, errors.New("signed group operations cannot coexist with general group administration")
	}
	s, err := New(version, whatsapp, st, opts)
	if err != nil || opts.ReadOnly || !enabled ||
		os.Getenv("HA_DOT_SINGLE_APP_ACCOUNT") == "" || os.Getenv("HA_STANDING_TEXT_KEY") == "" {
		return s, err
	}
	p, err := newPolicy(opts)
	if err != nil {
		return nil, err
	}
	worker := &tools{wa: whatsapp, store: st, policy: p}
	mcp.AddTool(s, &mcp.Tool{
		Name:        "create_group",
		Description: "Create once with a signed account-specific roster. Inspect each member result. Never repeat on uncertainty.",
		Annotations: &mcp.ToolAnnotations{OpenWorldHint: new(true), IdempotentHint: false},
	}, worker.standingCreateGroup)
	mcp.AddTool(s, &mcp.Tool{
		Name:        "add_group_members",
		Description: "Add a signed roster once to an existing group after checking current linked account admin rights. Never repeat on uncertainty.",
		Annotations: &mcp.ToolAnnotations{OpenWorldHint: new(true), IdempotentHint: false},
	}, worker.standingAddGroupMembers)
	return s, nil
}

func (t *tools) standingCreateGroup(ctx context.Context, req *mcp.CallToolRequest, in standingGroupIn) (*mcp.CallToolResult, CreateGroupOut, error) {
	if in.Name == "" || strings.TrimSpace(in.Name) != in.Name || strings.IndexFunc(in.Name, unicode.IsControl) >= 0 ||
		utf8.RuneCountInString(in.Name) > 100 || len(in.Participants) < 1 || len(in.Participants) > maxStandingParticipants {
		return nil, CreateGroupOut{}, errors.New("require an exact group subject of 1–100 characters and 1–1023 participants")
	}
	if !validStandingRoster(in.Participants) {
		return nil, CreateGroupOut{}, errors.New("require distinct canonical international phone JIDs")
	}
	// Unlike legacy standing writes, this action has no unsigned fallback,
	// even when all participants appear on the original recipient allowlist.
	scoped, err := t.standingAction(req, "create_group", in.Participants[0], append([]string{in.Name}, in.Participants[1:]...)...)
	if err != nil || scoped == t {
		return nil, CreateGroupOut{}, errors.New("missing, expired or invalid group authorization; stop and check owner request")
	}
	scoped.policy, err = newPolicy(Options{AllowRecipients: in.Participants, Logger: t.policy.log})
	if err != nil {
		return nil, CreateGroupOut{}, err
	}
	scoped.policy.standingGroup = true
	return scoped.createGroup(ctx, req, CreateGroupIn(in))
}

func validStandingRoster(people []string) bool {
	if len(people) == 0 || len(people) > maxStandingParticipants {
		return false
	}
	seen := make(map[string]bool, len(people))
	for _, jid := range people {
		if !standingParticipant.MatchString(jid) || seen[jid] {
			return false
		}
		seen[jid] = true
	}
	return true
}

type standingAddIn struct {
	ChatJID      string   `json:"chat_jid"`
	Participants []string `json:"participants"`
}

type standingMember struct {
	JID    string `json:"jid"`
	Status string `json:"status"`
}

type standingAddOut struct {
	JID     string           `json:"jid"`
	State   string           `json:"state"`
	Members []standingMember `json:"members"`
}

func (t *tools) standingAddGroupMembers(ctx context.Context, req *mcp.CallToolRequest, in standingAddIn) (*mcp.CallToolResult, standingAddOut, error) {
	if !validStandingRoster(in.Participants) {
		return nil, standingAddOut{}, errors.New("require 1–1023 distinct canonical international phone JIDs")
	}
	scoped, err := t.standingAction(req, "add_group_members", in.ChatJID, in.Participants...)
	if err != nil || scoped == t {
		return nil, standingAddOut{}, errors.New("missing, expired or invalid authorization for the group and participants")
	}
	group, err := scoped.policy.groupChat(ctx, t.wa, in.ChatJID)
	if err != nil || group.String() != in.ChatJID {
		return nil, standingAddOut{}, errors.New("require the exact signed group JID")
	}
	// The one-use proof covers every participant in order. Keep the process
	// policy and general administration tools unchanged.
	scoped.policy.standingGroup = true
	people, err := scoped.policy.groupMembers(ctx, t.wa, in.Participants, false)
	if err != nil || len(people) != len(in.Participants) {
		return nil, standingAddOut{}, errors.New("check signed participant numbers and exclude the linked phone")
	}
	out := standingAddOut{JID: in.ChatJID, State: "admin_unverified", Members: []standingMember{}}
	account := t.wa.Status()
	if !account.LoggedIn || !account.Connected || !standingParticipant.MatchString(account.JID) {
		return nil, out, nil
	}
	info, err := t.wa.GroupInfo(ctx, group)
	if err != nil || info.JID != in.ChatJID || t.wa.Status().JID != account.JID {
		return nil, out, nil
	}
	roles := make(map[types.JID]string, len(info.Members))
	for _, m := range info.Members {
		parsed, err := types.ParseJID(m.JID)
		if err != nil || parsed.IsEmpty() {
			return nil, out, nil
		}
		jid := t.wa.Canonical(ctx, parsed)
		if _, duplicate := roles[jid]; duplicate {
			return nil, out, nil
		}
		roles[jid] = m.Role
	}
	self, _ := types.ParseJID(account.JID)
	switch roles[self] {
	case "admin", "super admin":
	case "member":
		out.State = "not_admin"
		return nil, out, nil
	default:
		return nil, out, nil
	}
	pending := make([]types.JID, 0, len(people))
	for i, jid := range people {
		if jid.String() != in.Participants[i] {
			return nil, out, errors.New("participant identity changed")
		}
		if _, present := roles[jid]; !present {
			pending = append(pending, jid)
		}
	}
	if len(pending)+len(info.Members) > maxStandingParticipants+1 {
		out.State = "capacity_exceeded"
		return nil, out, nil
	}
	// Only one mutation, always add. No response text, group metadata or
	// unrelated member identity is returned to the caller.
	statuses := make(map[types.JID]string, len(pending))
	if len(pending) > 0 {
		results, err := t.wa.UpdateGroupMembers(ctx, group, "add", pending)
		if err != nil {
			return nil, standingAddOut{}, errors.New("membership change uncertain; inspect the group and do not repeat")
		}
		for _, r := range results {
			status := "unknown"
			if _, duplicate := statuses[r.JID]; !duplicate {
				switch {
				case r.OK && r.Error == "":
					status = "added"
				case !r.OK && r.Error == "already a member":
					status = "existing"
				case !r.OK && r.Error != "" && r.Error != "WhatsApp did not report this member":
					status = "refused"
				}
			}
			statuses[r.JID] = status
		}
	}
	out.State = "processed"
	for _, jid := range people {
		status := statuses[jid]
		if _, present := roles[jid]; present {
			status = "existing"
		} else if status == "" {
			status = "unknown"
		}
		out.Members = append(out.Members, standingMember{jid.String(), status})
	}
	return nil, out, nil
}
