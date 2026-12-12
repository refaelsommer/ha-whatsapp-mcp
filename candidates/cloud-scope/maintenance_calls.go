package mcpserver

import (
	"context"
	"errors"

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
			ticket, err := admitMaintenance(ctx, participant, "call_", "original_call")
			if err != nil {
				return denied()
			}
			defer ticket.finish()
			if ctx.Err() != nil {
				ticket.unknown = false
				return denied()
			} // admitted, never dispatched
			result, err := next(ctx, method, req)
			tool, ok := result.(*mcp.CallToolResult)
			ticket.unknown = err != nil || !ok || tool == nil || tool.IsError || ctx.Err() != nil
			// Preserve the original response, especially successful write receipts. An
			// accounting error must not turn a completed write into an apparent retry.
			return result, err
		}
	}, nil
}
