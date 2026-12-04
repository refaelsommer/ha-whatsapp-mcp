package mcpserver

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// maintenanceCalls is internal and does not install itself. It accounts for the
// handler lifetime only. Any worker spawned by a handler must obtain a separate
// ticket before returning; this middleware alone is not a complete stop barrier.
// Existing authorization middleware and recipient checks remain necessary.
func maintenanceCalls(participant maintenanceParticipant) (mcp.Middleware, error) {
	if participant == nil {
		return nil, errors.New("maintenance participant required")
	}
	denied := func() (mcp.Result, error) {
		return &mcp.CallToolResult{IsError: true, Content: []mcp.Content{&mcp.TextContent{Text: "Maintenance confirmation unavailable; operation was not dispatched"}}}, nil
	}
	return func(next mcp.MethodHandler) mcp.MethodHandler {
		return func(ctx context.Context, method string, req mcp.Request) (mcp.Result, error) {
			if method != "tools/call" {
				return next(ctx, method, req)
			}
			call, ok := req.(*mcp.CallToolRequest)
			if !ok || call == nil || call.Params == nil || call.Params.Name == "" || ctx.Err() != nil {
				return denied()
			}
			var nonce [16]byte
			if _, err := rand.Read(nonce[:]); err != nil {
				return denied()
			}
			id := "call_" + hex.EncodeToString(nonce[:])
			admission, cancel := context.WithTimeout(ctx, 2*time.Second)
			err := participant.Admit(admission, id, "original_call")
			cancel()
			if err != nil {
				return denied()
			}
			unknown := true
			// Also runs during a panic. Never use the possibly-cancelled call context
			// for recording its outcome. Lost confirmation leaves controller work active.
			defer func() {
				finish, stop := context.WithTimeout(context.Background(), 2*time.Second)
				defer stop()
				_ = participant.Finish(finish, id, unknown)
			}()
			if ctx.Err() != nil {
				unknown = false
				return denied()
			} // admitted, never dispatched
			result, err := next(ctx, method, req)
			tool, ok := result.(*mcp.CallToolResult)
			unknown = err != nil || !ok || tool == nil || tool.IsError || ctx.Err() != nil
			// Preserve the original response, especially successful write receipts. An
			// accounting error must not turn a completed write into an apparent retry.
			return result, err
		}
	}, nil
}
