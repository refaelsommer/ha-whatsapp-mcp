package mcpserver

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"unicode/utf8"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// RegisterDownloadJobTools must be called only on an authenticated cloud server
// before its exact catalog/policy binding. Nil leaves the catalog unchanged.
// The bound account/source comes from supervisor approval, never tool inputs.
// Registration alone is not authentication or authorization for an endpoint.
func RegisterDownloadJobTools(server *mcp.Server, jobs *DownloadJobs) {
	if jobs == nil {
		return
	}
	for _, name := range []string{"media_download_begin", "media_download_status", "media_download_chunk", "media_download_release"} {
		name := name
		properties := map[string]any{"job": map[string]any{"type": "string", "pattern": "^download_[a-f0-9]{32}$"}}
		required := []string{"job"}
		description := "Inspect this account's approved download job. Terminal jobs never refetch; missing jobs after restart are not proof of completion."
		switch name {
		case "media_download_begin":
			properties = map[string]any{"request_key": map[string]any{"type": "string", "pattern": "^[A-Za-z0-9_-]{1,128}$"}}
			required = []string{"request_key"}
			description = "Start the one explicitly approved attachment download in the background. Retain the returned job and poll media_download_status until ready. Reuse the same request_key for retries."
		case "media_download_chunk":
			properties["offset"] = map[string]any{"type": "integer", "minimum": 0, "maximum": 800 * 1024 * 1024}
			properties["limit"] = map[string]any{"type": "integer", "minimum": 1, "maximum": 256 * 1024}
			required = append(required, "offset", "limit")
			description = "Read up to 262144 bytes from a ready approved download. Decode data_base64, verify chunk SHA-256 and follow next_offset until eof; verify full size/hash from status, then release. Identical range retries are safe."
		case "media_download_release":
			description = "Release an approved download's temporary payload, or cancel its pending fetch. Repeating release is safe. Released jobs cannot provide bytes or refetch."
		}
		server.AddTool(&mcp.Tool{Name: name, Description: description, InputSchema: map[string]any{"type": "object", "properties": properties, "required": required, "additionalProperties": false}, Annotations: &mcp.ToolAnnotations{ReadOnlyHint: name == "media_download_status" || name == "media_download_chunk", IdempotentHint: true}}, func(ctx context.Context, req *mcp.CallToolRequest) (*mcp.CallToolResult, error) {
			denied := errors.New("approved download request denied")
			args, err := decodeDownloadArguments(req.Params.Arguments, required)
			if err != nil {
				return nil, denied
			}
			var job, key string
			var offset int64
			var limit int
			if value, ok := args["job"]; ok && json.Unmarshal(value, &job) != nil {
				return nil, denied
			}
			if value, ok := args["request_key"]; ok && json.Unmarshal(value, &key) != nil {
				return nil, denied
			}
			if value, ok := args["offset"]; ok && json.Unmarshal(value, &offset) != nil {
				return nil, denied
			}
			if value, ok := args["limit"]; ok && json.Unmarshal(value, &limit) != nil {
				return nil, denied
			}
			var result any
			switch name {
			case "media_download_begin":
				result, err = jobs.Begin(jobs.account, key)
			case "media_download_status":
				result, err = jobs.Status(jobs.account, job)
			case "media_download_chunk":
				result, err = jobs.Read(ctx, jobs.account, job, offset, limit)
			case "media_download_release":
				result, err = jobs.Release(jobs.account, job)
			}
			if err != nil {
				return nil, denied
			}
			encoded, err := json.Marshal(result)
			if err != nil {
				return nil, denied
			}
			var structured map[string]any
			if json.Unmarshal(encoded, &structured) != nil {
				return nil, denied
			}
			return &mcp.CallToolResult{StructuredContent: structured, Content: []mcp.Content{&mcp.TextContent{Text: string(encoded)}}}, nil
		})
	}
}

func decodeDownloadArguments(raw []byte, required []string) (map[string]json.RawMessage, error) {
	denied := errors.New("invalid download arguments")
	if len(raw) > 2048 || !utf8.Valid(raw) {
		return nil, denied
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	if uniqueMediaJSON(decoder, 0) != nil {
		return nil, denied
	}
	if _, err := decoder.Token(); err != io.EOF {
		return nil, denied
	}
	var result map[string]json.RawMessage
	if json.Unmarshal(raw, &result) != nil || len(result) != len(required) {
		return nil, denied
	}
	for _, key := range required {
		value, ok := result[key]
		if !ok || bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return nil, denied
		}
	}
	return result, nil
}
