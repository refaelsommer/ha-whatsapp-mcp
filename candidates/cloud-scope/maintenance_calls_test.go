package mcpserver

import (
	"context"
	"encoding/json"
	"errors"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

type callMaintenanceRecorder struct {
	mu                  sync.Mutex
	ids                 map[string]bool
	admits, finishes    int
	unknown             bool
	admitErr, finishErr error
	cancel              context.CancelFunc
}

func (p *callMaintenanceRecorder) Admit(ctx context.Context, id, kind string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.admits++
	if kind != "original_call" || !maintenanceID.MatchString(id) {
		return errors.New("invalid ticket")
	}
	if p.ids == nil {
		p.ids = map[string]bool{}
	}
	if p.ids[id] {
		return errors.New("ticket reused")
	}
	p.ids[id] = true
	if p.cancel != nil {
		p.cancel()
	}
	return p.admitErr
}
func (p *callMaintenanceRecorder) Finish(ctx context.Context, id string, unknown bool) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	if !p.ids[id] || ctx.Err() != nil {
		return errors.New("invalid finish")
	}
	p.finishes++
	p.unknown = unknown
	return p.finishErr
}
func (p *callMaintenanceRecorder) counts() (int, int, bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.admits, p.finishes, p.unknown
}
func maintenanceCallRequest() *mcp.CallToolRequest {
	return &mcp.CallToolRequest{Params: &mcp.CallToolParamsRaw{Name: "fixture"}}
}

func TestMaintenanceCallsPreserveSuccessAndNoRetry(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			p := &callMaintenanceRecorder{finishErr: errors.New("lost finish reply")}
			wrapper, _ := maintenanceCalls(p)
			result := &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: "synthetic receipt"}}}
			calls := 0
			handler := wrapper(func(context.Context, string, mcp.Request) (mcp.Result, error) { calls++; return result, nil })
			for i := 0; i < 2; i++ {
				actual, err := handler(context.Background(), "tools/call", maintenanceCallRequest())
				if err != nil || actual != result {
					t.Fatal("write receipt changed")
				}
			}
			if a, f, u := p.counts(); a != 2 || f != 2 || u || calls != 2 {
				t.Fatal("unexpected retries or outcome")
			}
		})
	}
}
func TestMaintenanceCallsAdmissionDenied(t *testing.T) {
	p := &callMaintenanceRecorder{admitErr: errors.New("lost admission reply")}
	wrapper, _ := maintenanceCalls(p)
	handler := wrapper(func(context.Context, string, mcp.Request) (mcp.Result, error) {
		t.Fatal("dispatched after uncertain admission")
		return nil, nil
	})
	result, err := handler(context.Background(), "tools/call", maintenanceCallRequest())
	if err != nil || !result.(*mcp.CallToolResult).IsError {
		t.Fatal("not denied")
	}
	if a, f, _ := p.counts(); a != 1 || f != 0 {
		t.Fatal("uncertain admission cleared")
	}
}
func TestMaintenanceCallsUnknownOutcomes(t *testing.T) {
	for _, mode := range []string{"error", "tool_error", "nil_result", "cancel", "panic"} {
		t.Run(mode, func(t *testing.T) {
			p := &callMaintenanceRecorder{}
			wrapper, _ := maintenanceCalls(p)
			ctx, cancel := context.WithCancel(context.Background())
			defer cancel()
			handler := wrapper(func(context.Context, string, mcp.Request) (mcp.Result, error) {
				switch mode {
				case "error":
					return nil, errors.New("provider unavailable")
				case "tool_error":
					return &mcp.CallToolResult{IsError: true}, nil
				case "nil_result":
					return (*mcp.CallToolResult)(nil), nil
				case "cancel":
					cancel()
				case "panic":
					panic("fixture")
				}
				return &mcp.CallToolResult{}, nil
			})
			func() {
				defer func() {
					r := recover()
					if (r != nil) != (mode == "panic") {
						t.Error("panic propagation changed")
					}
				}()
				handler(ctx, "tools/call", maintenanceCallRequest())
			}()
			if a, f, u := p.counts(); a != 1 || f != 1 || !u {
				t.Fatal("uncertain outcome marked known")
			}
		})
	}
}
func TestMaintenanceCallsCancellationWaitsForHandler(t *testing.T) {
	p := &callMaintenanceRecorder{}
	wrapper, _ := maintenanceCalls(p)
	entered, resume, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	handler := wrapper(func(context.Context, string, mcp.Request) (mcp.Result, error) {
		close(entered)
		<-resume
		return &mcp.CallToolResult{}, nil
	})
	go func() { defer close(done); handler(ctx, "tools/call", maintenanceCallRequest()) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("handler did not start")
	}
	cancel()
	if _, f, _ := p.counts(); f != 0 {
		t.Fatal("cancel finished active handler")
	}
	close(resume)
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("handler did not return")
	}
	if a, f, u := p.counts(); a != 1 || f != 1 || !u {
		t.Fatal("cancelled outcome not unknown")
	}
}
func TestMaintenanceCallsBeforeDispatchAndMetadata(t *testing.T) {
	if _, err := maintenanceCalls(nil); err == nil {
		t.Fatal("nil participant accepted")
	}
	p := &callMaintenanceRecorder{}
	wrapper, _ := maintenanceCalls(p)
	calls := 0
	handler := wrapper(func(context.Context, string, mcp.Request) (mcp.Result, error) {
		calls++
		return &mcp.CallToolResult{}, nil
	})
	handler(context.Background(), "tools/list", nil)
	handler(context.Background(), "tools/call", nil)
	handler(context.Background(), "tools/call", (*mcp.CallToolRequest)(nil))
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	handler(ctx, "tools/call", maintenanceCallRequest())
	if a, f, _ := p.counts(); a != 0 || f != 0 || calls != 1 {
		t.Fatal("metadata or invalid request accounting wrong")
	}
	ctx, cancel = context.WithCancel(context.Background())
	defer cancel()
	p.cancel = cancel
	handler(ctx, "tools/call", maintenanceCallRequest())
	if a, f, u := p.counts(); a != 1 || f != 1 || u || calls != 1 {
		t.Fatal("cancel after admission dispatched or lost known outcome")
	}
}

func TestMaintenanceCallsSDKAuthorizationOrder(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			defer cancel()
			p := &callMaintenanceRecorder{}
			wrapper, _ := maintenanceCalls(p)
			now := time.Now()
			scope, err := CloudScope([]CloudGrant{{Tool: "fixture", StartsAt: now.Add(-time.Minute), ExpiresAt: now.Add(time.Minute), Arguments: map[string][]json.RawMessage{"approved": {json.RawMessage("true")}}}}, nil)
			if err != nil {
				t.Fatal(err)
			}
			server := mcp.NewServer(&mcp.Implementation{Name: account}, nil)
			var effects atomic.Int32
			mcp.AddTool(server, &mcp.Tool{Name: "fixture", Description: "Synthetic test only"}, func(context.Context, *mcp.CallToolRequest, struct {
				Approved bool `json:"approved"`
			}) (*mcp.CallToolResult, any, error) { effects.Add(1); return &mcp.CallToolResult{Content: []mcp.Content{&mcp.TextContent{Text: "🤖 synthetic receipt"}}}, nil, nil })
			server.AddReceivingMiddleware(func(next mcp.MethodHandler) mcp.MethodHandler { return scope(wrapper(next)) })
			a, b := mcp.NewInMemoryTransports()
			ss, err := server.Connect(ctx, a, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer ss.Close()
			client, err := mcp.NewClient(&mcp.Implementation{Name: "fixture-client"}, nil).Connect(ctx, b, nil)
			if err != nil {
				t.Fatal(err)
			}
			defer client.Close()
			if _, err := client.ListTools(ctx, nil); err != nil {
				t.Fatal(err)
			}
			result, err := client.CallTool(ctx, &mcp.CallToolParams{Name: "fixture", Arguments: map[string]any{"approved": false}})
			if err != nil || !result.IsError || effects.Load() != 0 {
				t.Fatal("authorization bypass")
			}
			if a, _, _ := p.counts(); a != 0 {
				t.Fatal("unauthorized call enrolled")
			}
			result, err = client.CallTool(ctx, &mcp.CallToolParams{Name: "fixture", Arguments: map[string]any{"approved": true}})
			if err != nil || result.IsError || resultText(result) != "🤖 synthetic receipt" || effects.Load() != 1 {
				t.Fatal("approved response changed")
			}
			if a, f, u := p.counts(); a != 1 || f != 1 || u {
				t.Fatal("successful call not accounted")
			}
			p.mu.Lock()
			p.admitErr = errors.New("maintenance draining")
			p.mu.Unlock()
			result, err = client.CallTool(ctx, &mcp.CallToolParams{Name: "fixture", Arguments: map[string]any{"approved": true}})
			if err != nil || !result.IsError || effects.Load() != 1 {
				t.Fatal("draining call executed")
			}
		})
	}
}
