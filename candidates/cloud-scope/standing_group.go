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
		return nil, errors.New("signed group creation cannot coexist with general group administration")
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
	return s, nil
}

func (t *tools) standingCreateGroup(ctx context.Context, req *mcp.CallToolRequest, in standingGroupIn) (*mcp.CallToolResult, CreateGroupOut, error) {
	if in.Name == "" || strings.TrimSpace(in.Name) != in.Name || strings.IndexFunc(in.Name, unicode.IsControl) >= 0 ||
		utf8.RuneCountInString(in.Name) > 100 || len(in.Participants) < 1 || len(in.Participants) > maxStandingParticipants {
		return nil, CreateGroupOut{}, errors.New("require an exact group subject of 1–100 characters and 1–1023 participants")
	}
	seen := make(map[string]bool, len(in.Participants))
	for _, jid := range in.Participants {
		if !standingParticipant.MatchString(jid) || seen[jid] {
			return nil, CreateGroupOut{}, errors.New("require distinct canonical international phone JIDs")
		}
		seen[jid] = true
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
