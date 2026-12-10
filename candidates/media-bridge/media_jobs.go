// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"syscall"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func driveDocumentFilenameSchema() map[string]any {
    return map[string]any{"type":"string", "maxLength":128, "pattern":`^([A-Za-z0-9_.-]+|[A-Za-z0-9_.() -]+\.([zZ][iI][pP]|[pP][dD][fF]|[tT][xX][tT]|[cC][sS][vV]|[dD][oO][cC][xX]|[xX][lL][sS][xX]|[pP][pP][tT][xX]))$`}
}

// RegisterMediaJobTools is opt-in. Call only on the cloud server, before catalog
// binding; never on the legacy server. Empty path leaves its catalog unchanged.
// Socket selection is supervisor configuration, never a tool argument.
func RegisterMediaJobTools(s *mcp.Server, socket string) error {
	return registerMediaJobTools(s, socket, nil)
}

func RegisterConfiguredMediaJobTools(s *mcp.Server, socket, account string) error {
	if socket == "" {
		return nil
	}
	switch os.Getenv("HA_DOT_MEDIA_PROTOCOL") {
	case "", "v1":
		return RegisterMediaJobTools(s, socket)
	case "v2":
		config, err := LoadMediaAdmissionConfiguration(filepath.Dir(socket), account)
		if err != nil {
			return err
		}
		return registerMediaJobTools(s, socket, &config.Policy)
	default:
		return errors.New("invalid media protocol")
	}
}

func registerMediaJobTools(s *mcp.Server, socket string, policy *MediaAdmissionPolicy) error {
	if socket == "" {
		return nil
	}
	if !filepath.IsAbs(socket) {
		return errors.New("invalid media coordinator")
	}
	for _, p := range []string{filepath.Dir(socket), socket} {
		info, err := os.Lstat(p)
		if err != nil {
			return errors.New("media coordinator unavailable")
		}
		owner, ok := info.Sys().(*syscall.Stat_t)
		if !ok || owner.Uid != uint32(os.Geteuid()) {
			return errors.New("invalid media coordinator owner")
		}
		if p == socket {
			if info.Mode()&os.ModeSocket == 0 || info.Mode().Perm() != 0600 {
				return errors.New("invalid media coordinator socket")
			}
		} else if !info.IsDir() || info.Mode().Perm() != 0700 {
			return errors.New("invalid media coordinator directory")
		}
	}
	transport := &http.Transport{DialContext: func(ctx context.Context, _, _ string) (net.Conn, error) {
		return (&net.Dialer{Timeout: 2 * time.Second}).DialContext(ctx, "unix", socket)
	}, DisableKeepAlives: true}
	client := &http.Client{Transport: transport, Timeout: 5 * time.Second,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return errors.New("media redirect denied") }}
	str := func(max int) map[string]any {
		return map[string]any{"type": "string", "minLength": 1, "maxLength": max}
	}
	route := "/call"
	if policy != nil {
		if _, err := policy.fingerprint(); err != nil {
			return err
		}
		route = "/v2/call"
	}
	names := []string{"media_begin", "media_upload_chunk", "media_commit", "media_status", "media_cancel"}
	if policy != nil && os.Getenv("HA_DOT_DRIVE_ENABLED") == "true" {
		names = append(names, "drive_begin", "drive_commit", "drive_status")
	}
	for _, name := range names {
		name := name
		properties := map[string]any{"job": str(128)}
		required := []string{"job"}
		description := "Control an account-bound, explicitly approved media job. Does not change recipient permissions."
		if name == "media_begin" || name == "drive_begin" {
			properties = map[string]any{"request_key": str(128)}
			required = []string{"request_key"}
			if policy != nil {
				properties["recipient"] = map[string]any{"type": "string", "enum": append([]string(nil), policy.Recipients...)}
				properties["filename"] = map[string]any{"type": "string", "pattern": "^[A-Za-z0-9_.-]{1,128}$"}
				if name == "drive_begin" {
                    properties["filename"] = driveDocumentFilenameSchema()
                }
                properties["mime_type"] = map[string]any{"type": "string", "pattern": "^[a-z0-9.+-]+/[a-z0-9.+-]+$"}
				properties["caption"] = map[string]any{"type": "string", "maxLength": 2048}
				properties["size"] = map[string]any{"type": "integer", "minimum": 1, "maximum": policy.MaxFileBytes}
				properties["sha256"] = map[string]any{"type": "string", "pattern": "^[a-f0-9]{64}$"}
				required = append(required, "recipient", "filename", "mime_type", "caption", "size", "sha256")
				description = "Begin a file transfer under this account's configured recipient policy. Reuse the same request_key and identical metadata for retries. A different key is a new send intent; never replace a key after an uncertain outcome. No recipient permissions are changed. Caption and policy deadlines are additionally enforced by the server."
			}
		}
		if name == "drive_begin" { description = "Start a private Drive upload for this account. Upload original bytes directly to upload_url using Google resumable PUT. Keep the session URL private. Then call drive_commit with the job ID." }
		if name == "drive_commit" { description = "After Drive upload completes, fetch and verify file bytes on HA and queue one WhatsApp document. Reuse the job ID; poll drive_status." }
		if name == "drive_status" { description = "Check the WhatsApp receipt and Drive cleanup. Complete only when media_state is succeeded and drive_state is deleted." }
		if name == "media_upload_chunk" {
			properties["offset"] = map[string]any{"type": "integer", "minimum": 0, "maximum": 2000000000}
			properties["data_base64"] = str(349528)
			properties["sha256"] = map[string]any{"type": "string", "pattern": "^[a-f0-9]{64}$"}
			required = append(required, "offset", "data_base64", "sha256")
			description = "Upload at most 262144 decoded bytes to this account's approved job. Use canonical base64 and SHA-256; identical offset retries are safe."
		}
		if name == "media_commit" {
			description = "Queue a fully uploaded approved file after size/hash verification. Poll media_status; never treat queued as delivered or replay an unknown outcome."
		}
		s.AddTool(&mcp.Tool{Name: name, Description: description,
			InputSchema: map[string]any{"type": "object", "properties": properties, "required": required, "additionalProperties": false},
			Annotations: &mcp.ToolAnnotations{ReadOnlyHint: name == "media_status" || name == "drive_status", IdempotentHint: true}},
			func(ctx context.Context, req *mcp.CallToolRequest) (*mcp.CallToolResult, error) {
				denied := func() (*mcp.CallToolResult, error) {
					return mediaJobFailure("COORDINATOR_UNAVAILABLE", "Media coordinator response unavailable. Query the same job status before retrying a commit; never create a replacement request key."), nil
				}
				body, err := json.Marshal(struct {
					Tool      string          `json:"tool"`
					Arguments json.RawMessage `json:"arguments"`
				}{name, req.Params.Arguments})
				if err != nil || len(body) > 384*1024 {
					return denied()
				}
				request, err := http.NewRequestWithContext(ctx, "POST", "http://media.local"+route, bytes.NewReader(body))
				if err != nil {
					return denied()
				}
				request.Header.Set("Content-Type", "application/json")
				response, err := client.Do(request)
				if err != nil {
					return denied()
				}
				defer response.Body.Close()
				raw, err := io.ReadAll(io.LimitReader(response.Body, 16385))
				if err != nil || len(raw) > 16384 {
					return denied()
				}
				if response.StatusCode == http.StatusBadRequest {
					// Never distinguish an unknown job from a foreign account's job,
					// and never forward coordinator internals or request contents.
					return mediaJobFailure("REQUEST_DENIED", "Media request denied. Do not change account, recipient or request key to bypass this rejection."), nil
				}
				if response.StatusCode != http.StatusOK {
					return denied()
				}
				var envelope struct {
					Result map[string]any `json:"result"`
				}
				if json.Unmarshal(raw, &envelope) != nil || envelope.Result == nil {
					return denied()
				}
				encoded, err := json.Marshal(envelope.Result)
				if err != nil {
					return denied()
				}
				return &mcp.CallToolResult{StructuredContent: envelope.Result, Content: []mcp.Content{&mcp.TextContent{Text: string(encoded)}}}, nil
			})
	}
	return nil
}

// Structured errors are client guidance, not permission to replay an operation.
// An HTTP rejection says nothing about the outcome of an earlier commit.
func mediaJobFailure(code, message string) *mcp.CallToolResult {
	value := map[string]any{"error_code": code, "message": message, "automatic_retry": false}
	encoded, _ := json.Marshal(value)
	return &mcp.CallToolResult{IsError: true, StructuredContent: value, Content: []mcp.Content{&mcp.TextContent{Text: string(encoded)}}}

}
