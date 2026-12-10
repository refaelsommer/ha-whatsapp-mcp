// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
 "strings"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"regexp"
	"sort"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// CloudManifest contains no bearer credentials. It records an externally
// approved policy; possession of this file is not evidence of owner approval.
type CloudManifest struct {
	Version         int                  `json:"version"`
	Account         string               `json:"account"`
	ApprovalID      string               `json:"approval_id"`
	BackendRevision string               `json:"backend_revision"`
	CatalogSHA256   string               `json:"catalog_sha256"`
	Grants          []CloudManifestGrant `json:"grants"`
}

type CloudManifestGrant struct {
	Tool          string                       `json:"tool"`
	StartsAt      time.Time                    `json:"starts_at"`
	ExpiresAt     time.Time                    `json:"expires_at"`
	ArgumentScope string                       `json:"argument_scope"`
	Arguments     map[string][]json.RawMessage `json:"arguments"`
}

// CloudCatalogDigest includes complete tool definitions, sorted by name. Schema,
// description, annotation and optional-feature changes require a new review.
func CloudCatalogDigest(tools []*mcp.Tool) (string, error) {
	ordered := append([]*mcp.Tool(nil), tools...)
	seen := map[string]bool{}
	for _, tool := range ordered {
		if tool == nil || tool.Name == "" || seen[tool.Name] {
			return "", errors.New("invalid cloud catalog")
		}
		seen[tool.Name] = true
	}
	sort.Slice(ordered, func(i, j int) bool { return ordered[i].Name < ordered[j].Name })
	encoded, err := json.Marshal(ordered)
	if err != nil {
		return "", errors.New("invalid cloud catalog")
	}
	hash := sha256.Sum256(encoded)
	return hex.EncodeToString(hash[:]), nil
}

// Compare an existing manifest against the exact predecessor of the display-name
// schema. Every other property and every other tool still contributes to the pin.
func matchesPreviousDriveFilenameCatalog(tools []*mcp.Tool, expected string) bool {
    previous := append([]*mcp.Tool(nil), tools...)
    for i, tool := range tools {
        if tool.Name != "drive_begin" {
            continue
        }
        raw, err := json.Marshal(tool.InputSchema)
        if err != nil { return false }
        var schema map[string]any
        if json.Unmarshal(raw, &schema) != nil { return false }
        props, ok := schema["properties"].(map[string]any)
        if !ok { return false }
        actual, err := json.Marshal(props["filename"])
        current, _ := json.Marshal(driveDocumentFilenameSchema())
        if err != nil || !bytes.Equal(actual, current) { return false }
        props["filename"] = map[string]any{"type":"string", "pattern":"^[A-Za-z0-9_.-]{1,128}$"}
        clone := *tool
        clone.InputSchema = schema
        previous[i] = &clone
        hash, err := CloudCatalogDigest(previous)
        if err == nil && hash == expected { return true }
        old := driveDocumentFilenameSchema()
        old["pattern"] = strings.Replace(old["pattern"].(string), "[zZ][iI][pP]|", "", 1)
        props["filename"] = old
        hash, err = CloudCatalogDigest(previous)
        return err == nil && hash == expected
    }
    return false
}

// Reject duplicate keys before decoding so approval files have one unambiguous
// meaning across parsers. Limit nesting as well as bytes to bound startup work.
func checkCloudJSON(decoder *json.Decoder, depth int) error {
	if depth > 32 {
		return errors.New("excessive nesting")
	}
	token, err := decoder.Token()
	if err != nil {
		return err
	}
	delim, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		keys := map[string]bool{}
		for decoder.More() {
			token, err := decoder.Token()
			if err != nil {
				return err
			}
			key, ok := token.(string)
			if !ok || keys[key] {
				return errors.New("duplicate key")
			}
			keys[key] = true
			if err := checkCloudJSON(decoder, depth+1); err != nil {
				return err
			}
		}
	case '[':
		for decoder.More() {
			if err := checkCloudJSON(decoder, depth+1); err != nil {
				return err
			}
		}
	default:
		return errors.New("invalid JSON delimiter")
	}
	_, err = decoder.Token()
	return err
}

// ParseCloudManifest uses server-provided identity/revision/catalog, never
// caller-selected tool arguments. All errors omit private policy values.
func ParseCloudManifest(data []byte, account, revision string, catalog []*mcp.Tool) ([]CloudGrant, error) {
	invalid := errors.New("cloud approval manifest is invalid or does not match this backend")
	if len(data) == 0 || len(data) > 65536 {
		return nil, invalid
	}
	check := json.NewDecoder(bytes.NewReader(data))
	if checkCloudJSON(check, 0) != nil {
		return nil, invalid
	}
	if _, err := check.Token(); err != io.EOF {
		return nil, invalid
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var manifest CloudManifest
	if decoder.Decode(&manifest) != nil {
		return nil, invalid
	}
	if manifest.Version != 1 || manifest.Account != account ||
		!regexp.MustCompile(`^person-[a-z][a-z0-9-]*$`).MatchString(account) ||
		!regexp.MustCompile(`^[a-f0-9]{40}$`).MatchString(revision) ||
		manifest.BackendRevision != revision ||
		!regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`).MatchString(manifest.ApprovalID) ||
		len(manifest.Grants) > 128 {
		return nil, invalid
	}
	digest, err := CloudCatalogDigest(catalog)
	if err != nil || (manifest.CatalogSHA256 != digest && !matchesPreviousDriveFilenameCatalog(catalog, manifest.CatalogSHA256)) {
		return nil, invalid
	}
	names := map[string]bool{}
	for _, tool := range catalog {
		names[tool.Name] = true
	}
	grants := make([]CloudGrant, 0, len(manifest.Grants))
	for _, grant := range manifest.Grants {
		if !names[grant.Tool] {
			return nil, invalid
		}
		switch grant.ArgumentScope {
		case "text_edit":
			if grant.Tool != "edit_message" || account != "person-a" || len(grant.Arguments["chat_jid"]) == 0 {
				return nil, invalid
			}
		case "constrained":
			if len(grant.Arguments) == 0 {
				return nil, invalid
			}
		case "all_arguments":
			if len(grant.Arguments) != 0 {
				return nil, invalid
			}
		default:
			return nil, invalid
		}
		grants = append(grants, CloudGrant{TextEditOnly: grant.ArgumentScope == "text_edit", Tool: grant.Tool, StartsAt: grant.StartsAt, ExpiresAt: grant.ExpiresAt, Arguments: grant.Arguments})
	}
	if _, err := CloudScope(grants, nil); err != nil {
		return nil, invalid
	}
	return grants, nil
}
