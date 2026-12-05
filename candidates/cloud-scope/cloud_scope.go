// SPDX-License-Identifier: MPL-2.0
// Offline candidate, copied into the patched upstream only by the test runner.
package mcpserver

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"reflect"
	"regexp"
	"strings"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/chatalias"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func decodeCloudJSON(raw []byte, target any) error {
	check := json.NewDecoder(bytes.NewReader(raw))
	check.UseNumber()
	if err := checkCloudJSON(check, 0); err != nil {
		return err
	}
	if _, err := check.Token(); err != io.EOF {
		return errors.New("invalid cloud JSON value")
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	if err := decoder.Decode(target); err != nil {
		return err
	}
	if _, err := decoder.Token(); err != io.EOF {
		return errors.New("invalid cloud JSON value")
	}
	return nil
}

// CloudGrant authorizes one existing tool for a bounded time. Every constrained
// argument is required and must equal one of its permitted JSON values. An empty
// constraint map explicitly grants all arguments accepted by that upstream tool;
// it must never be inferred from a write-recipient list or a client annotation.
// This is an additional restriction: upstream validation/authorization still run.
type CloudGrant struct {
	TextEditOnly        bool
	Tool                string
	StartsAt, ExpiresAt time.Time
	Arguments           map[string][]json.RawMessage
}

type compiledCloudGrant struct {
	textEditOnly bool
	start, end   time.Time
	arguments    map[string][]any
}

// CloudScope returns middleware for a SEPARATE cloud MCP server instance.
// Do not attach it to the existing Mac server. The endpoint, credential and
// account binding belong to the server supervisor, never to tool arguments.
// Grants are deep-copied; changing the caller's maps cannot change authorization.
// No WhatsApp tool is reimplemented here, and no write retry is performed.
func CloudScope(grants []CloudGrant, clock func() time.Time) (mcp.Middleware, error) {
	return accountCloudScope("", grants, clock, nil)
}

func accountCloudScope(account string, grants []CloudGrant, clock func() time.Time, archive *store.Store) (mcp.Middleware, error) {
	if clock == nil {
		clock = time.Now
	}
	rules := map[string]compiledCloudGrant{}
	identifier := regexp.MustCompile(`^[a-z][a-z0-9_]*$`)
	for _, grant := range grants {
		if !identifier.MatchString(grant.Tool) || grant.StartsAt.IsZero() ||
			!grant.ExpiresAt.After(grant.StartsAt) {
			return nil, errors.New("invalid cloud grant")
		}
		if _, exists := rules[grant.Tool]; exists {
			return nil, errors.New("duplicate cloud grant")
		}
		rule := compiledCloudGrant{grant.TextEditOnly, grant.StartsAt, grant.ExpiresAt, map[string][]any{}}
		for field, values := range grant.Arguments {
			if !identifier.MatchString(field) || len(values) == 0 {
				return nil, errors.New("invalid cloud constraint")
			}
			for _, raw := range values {
				var value any
				if decodeCloudJSON(raw, &value) != nil {
					return nil, errors.New("invalid cloud constraint")
				}
				rule.arguments[field] = append(rule.arguments[field], value)
			}
		}
		rules[grant.Tool] = rule
	}
	active := func(name string) (compiledCloudGrant, bool) {
		grant, ok := rules[name]
		now := clock()
		return grant, ok && !now.Before(grant.start) && now.Before(grant.end)
	}
	denied := func() (mcp.Result, error) {
		return &mcp.CallToolResult{IsError: true, Content: []mcp.Content{
			&mcp.TextContent{Text: "Operation is outside the approved cloud scope"},
		}}, nil
	}
	return func(next mcp.MethodHandler) mcp.MethodHandler {
		return func(ctx context.Context, method string, req mcp.Request) (mcp.Result, error) {
			switch method {
			case "initialize", "ping", "notifications/initialized", "notifications/cancelled":
				return next(ctx, method, req)
			case "tools/list":
				result, err := next(ctx, method, req)
				if err != nil {
					return nil, err
				}
				list, ok := result.(*mcp.ListToolsResult)
				if !ok {
					return nil, errors.New("invalid upstream tool catalog")
				}
				copied := *list
				copied.Tools = make([]*mcp.Tool, 0, len(list.Tools))
				for _, tool := range list.Tools {
					if _, ok := active(tool.Name); ok {
						copied.Tools = append(copied.Tools, tool)
					}
				}
				// Keep upstream cursors, metadata and tool schemas untouched.
				return &copied, nil
			case "tools/call":
				call, ok := req.(*mcp.CallToolRequest)
				if !ok || call.Params == nil {
					return denied()
				}
				grant, ok := active(call.Params.Name)
				if !ok {
					return denied()
				}
				// Validate before alias rewriting, which otherwise discards duplicate
				// object keys. Scope and upstream decoding must see one meaning.
				original := call.Params.Arguments
				if len(original) == 0 {
					original = json.RawMessage(`{}`)
				}
				var originalArgs map[string]any
				if decodeCloudJSON(original, &originalArgs) != nil || originalArgs == nil {
					return denied()
				}
				if account == "person-b" && !validPersonBCloudWrite(call.Params.Name, originalArgs) {
					return denied()
				}
				// encoding/json matches struct fields case-insensitively. A second
				// spelling must not override an exact constrained field downstream.
				for field := range grant.arguments {
					for supplied := range originalArgs {
						if supplied != field && strings.EqualFold(supplied, field) {
							return denied()
						}
					}
				}
				raw, err := chatalias.Arguments(call.Params.Name, original)
				if err != nil {
					return denied()
				}
				var args map[string]any
				if len(raw) == 0 {
					raw = json.RawMessage(`{}`)
				}
				if decodeCloudJSON(raw, &args) != nil || args == nil {
					return denied()
				}
				// Identity tools use chat_ref rather than the usual addressing
				// fields. Resolve it before policy checks so an alias grant cannot
				// silently follow a later mapping change to a different chat.
				if reference, ok := args["chat_ref"].(string); ok {
					resolved, err := chatalias.Resolve(reference)
					if err != nil {
						return denied()
					}
					args["chat_ref"] = resolved
					raw, err = json.Marshal(args)
					if err != nil {
						return denied()
					}
				}
				for field, values := range grant.arguments {
					value, present := args[field]
					matched := false
					if present {
						for _, allowed := range values {
							if reflect.DeepEqual(value, allowed) {
								matched = true
								break
							}
						}
					}
					if !matched {
						return denied()
					}
				}
				if grant.textEditOnly {
					chat, _ := args["chat_jid"].(string)
					id, _ := args["message_id"].(string)
					_, textPresent := args["text"].(string)
					if archive == nil || len(args) != 3 || chat == "" || id == "" || !textPresent {
						return denied()
					}
					target, err := archive.MessageByID(ctx, chat, id)
					if err != nil || !target.FromMe || target.MediaType != "" || target.Forwarded {
						return denied()
					}
				}
				// Expiry is checked again at dispatch, after alias resolution.
				if _, ok := active(call.Params.Name); !ok {
					return denied()
				}
				copied, params := *call, *call.Params
				params.Arguments = raw
				copied.Params = &params
				return next(ctx, method, &copied)
			default:
				// Future resources/prompts/custom methods need an explicit audit.
				return nil, errors.New("MCP method is outside the approved cloud scope")
			}
		}
	}, nil
}

// Keep the reply-only contract of the previously authorized Person B client.
func validPersonBCloudWrite(tool string, args map[string]any) bool {
	switch tool {
	case "send_message":
		recipient, _ := args["recipient"].(string)
		text, _ := args["text"].(string)
		reply, _ := args["reply_to"].(string)
		return len(args) == 3 && recipient != "" && strings.HasPrefix(text, "🤖") && strings.TrimSpace(reply) != ""
	case "typing":
		chat, _ := args["chat_jid"].(string)
		_, boolean := args["on"].(bool)
		return len(args) == 2 && chat != "" && boolean
	case "edit_message":
		return false
	default:
		return true
	}
}
