package mcpserver

import (
	"context"
	"encoding/json"
	"errors"
	"github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

type httpMaintenanceRecorder struct {
	mu                  sync.Mutex
	admitted, finished  int
	unknown             bool
	admitErr, finishErr error
}

func (p *httpMaintenanceRecorder) Admit(_ context.Context, id, kind string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.admitted++
	if !maintenanceID.MatchString(id) || kind != "download" {
		return errors.New("wrong ticket")
	}
	return p.admitErr
}
func (p *httpMaintenanceRecorder) Finish(ctx context.Context, _ string, unknown bool) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.finished++
	p.unknown = unknown
	if ctx.Err() != nil {
		return errors.New("cancelled finish")
	}
	return p.finishErr
}
func (p *httpMaintenanceRecorder) state() (int, int, bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.admitted, p.finished, p.unknown
}

func TestMaintenanceHTTPStreamingTLS(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			p := &httpMaintenanceRecorder{finishErr: errors.New("lost finish reply")}
			payload := strings.Repeat("synthetic\x00", 32768)
			handler := maintenanceMediaHTTP(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.Header().Set("Content-Length", strconv.Itoa(len(payload)))
				if err := http.NewResponseController(w).SetWriteDeadline(time.Now().Add(time.Second)); err != nil {
					t.Error(err)
				}
				io.WriteString(w, payload[:65536])
				if err := http.NewResponseController(w).Flush(); err != nil {
					t.Error(err)
				}
				io.WriteString(w, payload[65536:])
			}), p)
			server := httptest.NewTLSServer(handler)
			defer server.Close()
			response, err := server.Client().Post(server.URL, "application/json", strings.NewReader("{}"))
			if err != nil {
				t.Fatal(err)
			}
			body, err := io.ReadAll(response.Body)
			response.Body.Close()
			if err != nil || response.StatusCode != 200 || string(body) != payload {
				t.Fatal("stream changed", err)
			}
			deadline := time.Now().Add(time.Second)
			for {
				a, f, u := p.state()
				if f == 1 {
					if a != 1 || u {
						t.Fatal("wrong completion")
					}
					break
				}
				if time.Now().After(deadline) {
					t.Fatal("not finished")
				}
				time.Sleep(time.Millisecond)
			}
		})
	}
}
func TestMaintenanceHTTPDenialAndUnknown(t *testing.T) {
	for _, mode := range []string{"admission", "error_status", "short_body", "panic", "hijack"} {
		t.Run(mode, func(t *testing.T) {
			p := &httpMaintenanceRecorder{}
			if mode == "admission" {
				p.admitErr = errors.New("lost admission")
			}
			calls := 0
			handler := maintenanceMediaHTTP(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				calls++
				switch mode {
				case "error_status":
					http.Error(w, "fixture", 500)
				case "short_body":
					w.Header().Set("Content-Length", "10")
					w.Write([]byte("x"))
				case "panic":
					panic("fixture")
				case "hijack":
					if _, _, err := http.NewResponseController(w).Hijack(); err != http.ErrNotSupported {
						t.Error("hijack enabled")
					}
				}
			}), p)
			response := httptest.NewRecorder()
			func() {
				defer func() {
					if (recover() != nil) != (mode == "panic") {
						t.Error("panic behavior changed")
					}
				}()
				handler.ServeHTTP(response, httptest.NewRequest("POST", "http://fixture", nil))
			}()
			a, f, u := p.state()
			if mode == "admission" {
				if a != 1 || f != 0 || calls != 0 || response.Code != 503 {
					t.Fatal("admission failure dispatched")
				}
			} else if a != 1 || f != 1 || !u {
				t.Fatal("unknown result cleared")
			}
		})
	}
}
func TestMaintenanceHTTPUsesCommittedLength(t *testing.T) {
	for _, tc := range []struct {
		name, declared, late string
		unknown              bool
	}{
		{"truncated-response", "10", "1", true},
		{"complete-response", "1", "10", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			p := &httpMaintenanceRecorder{}
			handler := maintenanceMediaHTTP(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				w.Header().Set("Content-Length", tc.declared)
				_, _ = w.Write([]byte("x"))
				w.Header().Set("Content-Length", tc.late)
			}), p)
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/download", nil))
			if response.Result().Header.Get("Content-Length") != tc.declared {
				t.Fatal("fixture did not commit original length")
			}
			if a, f, unknown := p.state(); a != 1 || f != 1 || unknown != tc.unknown {
				t.Fatalf("admitted=%d finished=%d unknown=%v", a, f, unknown)
			}
		})
	}
}

func TestMaintenanceHTTPCancelWaitsForHandler(t *testing.T) {
	p := &httpMaintenanceRecorder{}
	entered, release, done := make(chan struct{}), make(chan struct{}), make(chan struct{})
	handler := maintenanceMediaHTTP(http.HandlerFunc(func(http.ResponseWriter, *http.Request) { close(entered); <-release }), p)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	request := httptest.NewRequest("POST", "http://fixture", nil).WithContext(ctx)
	go func() { defer close(done); handler.ServeHTTP(httptest.NewRecorder(), request) }()
	select {
	case <-entered:
	case <-time.After(time.Second):
		t.Fatal("not started")
	}
	cancel()
	if _, f, _ := p.state(); f != 0 {
		t.Fatal("cancel finished running handler")
	}
	close(release)
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("not returned")
	}
	if a, f, u := p.state(); a != 1 || f != 1 || !u {
		t.Fatal("cancel outcome wrong")
	}
}

type maintenanceFaultWriter struct {
	header http.Header
	short  bool
}

func (w *maintenanceFaultWriter) Header() http.Header { return w.header }
func (w *maintenanceFaultWriter) WriteHeader(int)     {}
func (w *maintenanceFaultWriter) Write(data []byte) (int, error) {
	if w.short {
		return len(data) - 1, nil
	}
	return 0, errors.New("synthetic write failure")
}
func TestMaintenanceHTTPWriteAndFlushFailures(t *testing.T) {
	for _, mode := range []string{"write_error", "short_write", "flush_error"} {
		t.Run(mode, func(t *testing.T) {
			p := &httpMaintenanceRecorder{}
			handler := maintenanceMediaHTTP(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if mode == "flush_error" {
					_ = http.NewResponseController(w).Flush()
				} else {
					_, _ = w.Write([]byte("fixture"))
				}
			}), p)
			handler.ServeHTTP(&maintenanceFaultWriter{header: make(http.Header), short: mode == "short_write"}, httptest.NewRequest("POST", "http://fixture", nil))
			if a, f, u := p.state(); a != 1 || f != 1 || !u {
				t.Fatal("transport failure not retained")
			}
		})
	}
}
func TestMaintenanceHTTPConfiguredAndAuthenticated(t *testing.T) {
	var admitted, finished atomic.Int32
	_, path := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+strings.Repeat("m", 32) {
			w.WriteHeader(401)
			return
		}
		var value map[string]any
		if json.NewDecoder(r.Body).Decode(&value) != nil {
			w.WriteHeader(400)
			return
		}
		if value["operation"] == "admit" {
			admitted.Add(1)
			maintenanceReply(w, `{"result":{"admitted":true}}`)
		} else {
			finished.Add(1)
			maintenanceReply(w, `{"result":{"outcome_recorded":true}}`)
		}
	})
	directory := filepath.Dir(path)
	if err := os.Rename(path, filepath.Join(directory, "controller.sock")); err != nil {
		t.Fatal(err)
	}
	config, _ := json.Marshal(map[string]any{"version": 1, "account": "person-a", "participants": map[string]string{"download": strings.Repeat("m", 32)}})
	if err := os.WriteFile(filepath.Join(directory, "participants.json"), config, 0600); err != nil {
		t.Fatal(err)
	}
	next := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Length", "7")
		w.Write([]byte("fixture"))
	})
	handler, err := NewMaintainedMediaHTTPHandler(next, directory, "person-a")
	if err != nil {
		t.Fatal(err)
	}
	protected := httpx.RequireBearer(strings.Repeat("l", 32), handler)
	denied := httptest.NewRecorder()
	protected.ServeHTTP(denied, httptest.NewRequest("POST", "http://fixture", nil))
	if denied.Code != 401 || admitted.Load() != 0 {
		t.Fatal("authentication not outermost")
	}
	req := httptest.NewRequest("POST", "http://fixture", nil)
	req.Header.Set("Authorization", "Bearer "+strings.Repeat("l", 32))
	allowed := httptest.NewRecorder()
	protected.ServeHTTP(allowed, req)
	if allowed.Code != 200 || allowed.Body.String() != "fixture" || admitted.Load() != 1 || finished.Load() != 1 {
		t.Fatal("configured handler failed")
	}
	if h, err := NewMaintainedMediaHTTPHandler(next, directory, "person-b"); err == nil || h != nil {
		t.Fatal("wrong account accepted")
	}
	if _, err := NewMaintainedMediaHTTPHandler(next, "", ""); err != nil {
		t.Fatal("default changed")
	}
	if _, err := NewMaintainedMediaHTTPHandler(nil, "", ""); err == nil {
		t.Fatal("nil handler accepted")
	}
}
