package mcpserver

import (
	"context"
	"errors"
	"regexp"
	"sort"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// CloudAuthorizationStatus is a disclosure-limited description of cloud scope,
// not a bypass or a preflight of the WhatsApp provider's own permissions.
type CloudAuthorizationStatus struct {
	Account                    string                   `json:"account"`
	PolicySHA256               string                   `json:"policy_sha256"`
	ObservedAt                 string                   `json:"observed_at"`
	UpstreamPermissionsChecked bool                     `json:"upstream_permissions_checked"`
	WhatsAppAccessAttempted    bool                     `json:"whatsapp_access_attempted"`
	Tools                      []CloudToolAuthorization `json:"tools"`
}
type CloudToolAuthorization struct {
	Tool              string   `json:"tool"`
	State             string   `json:"state"`
	StartsAt          string   `json:"starts_at"`
	ExpiresAt         string   `json:"expires_at"`
	ArgumentScope     string   `json:"argument_scope"`
	ConstrainedFields []string `json:"constrained_fields"`
}

// RegisterCloudAuthorizationStatus is candidate-only, explicitly attached by a
// caller to a separate cloud server. Candidate startup opts in explicitly;
// installed releases do not contain this feature.
// The same grants must also be enforced by CloudScope; no implicit status grant
// is added. The digest identifies the exact reviewed policy without disclosing it.
func RegisterCloudAuthorizationStatus(server *mcp.Server, account, policySHA256 string, grants []CloudGrant, clock func() time.Time) error {
	if server == nil || !regexp.MustCompile(`^[a-z][a-z0-9_-]{0,63}$`).MatchString(account) || !regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(policySHA256) {
		return errors.New("invalid authorization status configuration")
	}
	if _, err := CloudScope(grants, clock); err != nil {
		return err
	}
	if clock == nil {
		clock = time.Now
	}
	// Capture only non-sensitive values; later caller map edits cannot alter output.
	snapshot := make([]CloudToolAuthorization, 0, len(grants))
	for _, grant := range grants {
		fields := make([]string, 0, len(grant.Arguments))
		for field := range grant.Arguments {
			fields = append(fields, field)
		}
		sort.Strings(fields)
		scope := "all_arguments"
		if len(fields) > 0 {
			scope = "constrained"
		}
		snapshot = append(snapshot, CloudToolAuthorization{Tool: grant.Tool, StartsAt: grant.StartsAt.UTC().Format(time.RFC3339Nano), ExpiresAt: grant.ExpiresAt.UTC().Format(time.RFC3339Nano), ArgumentScope: scope, ConstrainedFields: fields})
	}
	sort.Slice(snapshot, func(i, j int) bool { return snapshot[i].Tool < snapshot[j].Tool })
	mcp.AddTool(server, &mcp.Tool{Name: "cloud_authorization_status", Description: "Read the current account-bound cloud policy status without accessing WhatsApp. Reports times, tool names and constraint field names, never private constraint values. Does not grant access or check provider permissions. Server-side authorization remains enforced on every operation.", Annotations: &mcp.ToolAnnotations{ReadOnlyHint: true, IdempotentHint: true}}, func(ctx context.Context, req *mcp.CallToolRequest, in struct{}) (*mcp.CallToolResult, CloudAuthorizationStatus, error) {
		now := clock()
		out := CloudAuthorizationStatus{Account: account, PolicySHA256: policySHA256, ObservedAt: now.UTC().Format(time.RFC3339Nano), Tools: make([]CloudToolAuthorization, len(snapshot))}
		for i, entry := range snapshot {
			start, _ := time.Parse(time.RFC3339Nano, entry.StartsAt)
			end, _ := time.Parse(time.RFC3339Nano, entry.ExpiresAt)
			entry.State = "active"
			if now.Before(start) {
				entry.State = "not_yet_active"
			} else if !now.Before(end) {
				entry.State = "expired"
			}
			entry.ConstrainedFields = append([]string{}, entry.ConstrainedFields...)
			out.Tools[i] = entry
		}
		return nil, out, nil
	})
	return nil
}
