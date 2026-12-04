package mcpserver

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func maintenanceFixture(t *testing.T, handler http.HandlerFunc) (*maintenanceClient, string) {
	t.Helper()
	root, err := os.MkdirTemp("", "maint-")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.RemoveAll(root) })
	socketPath := filepath.Join(root, "ipc")
	listener, err := net.Listen("unix", socketPath)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.Chmod(socketPath, 0600); err != nil {
		t.Fatal(err)
	}
	server := &http.Server{Handler: handler}
	go server.Serve(listener)
	t.Cleanup(func() { server.Close() })
	client, err := newMaintenanceClient(socketPath, strings.Repeat("m", 32))
	if err != nil {
		t.Fatal(err)
	}
	return client, socketPath
}
func maintenanceReply(w http.ResponseWriter, body string) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Content-Length", fmt.Sprint(len(body)))
	w.Write([]byte(body))
}
func TestGoMaintenanceClientExactProtocol(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			var calls atomic.Int32
			client, _ := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
				calls.Add(1)
				if r.Method != "POST" || r.URL.Path != "/participant" || r.Header.Get("Authorization") != "Bearer "+strings.Repeat("m", 32) {
					t.Error("protocol/auth changed")
				}
				var in map[string]any
				if json.NewDecoder(r.Body).Decode(&in) != nil {
					t.Error("bad body")
				}
				if in["work_id"] != account+"_job" || len(in) != 3 {
					t.Error("ticket/fields changed")
				}
				switch in["operation"] {
				case "admit":
					if in["kind"] != "download" {
						t.Error("wrong kind")
					}
					maintenanceReply(w, `{"result":{"admitted":true}}`)
				case "finish":
					if in["outcome"] != "unknown" {
						t.Error("lost unknown state")
					}
					maintenanceReply(w, `{"result":{"outcome_recorded":true}}`)
				default:
					t.Error("unexpected operation")
				}
			})
			if err := client.Admit(context.Background(), account+"_job", "download"); err != nil {
				t.Fatal(err)
			}
			if err := client.Finish(context.Background(), account+"_job", true); err != nil {
				t.Fatal(err)
			}
			if strings.Contains(fmt.Sprintf("%+v %#v", client, client), strings.Repeat("m", 32)) {
				t.Fatal("credential printed")
			}
			if calls.Load() != 2 {
				t.Fatal("request count changed")
			}
		})
	}
}
func TestGoMaintenanceClientLostReplyNeverRetries(t *testing.T) {
	var calls atomic.Int32
	client, _ := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		conn, _, err := w.(http.Hijacker).Hijack()
		if err == nil {
			conn.Close()
		}
	})
	if err := client.Admit(context.Background(), "job", "download"); err != maintenanceDenied {
		t.Fatal("lost reply accepted")
	}
	if calls.Load() != 1 {
		t.Fatal("uncertain admission retried")
	}
}
func TestGoMaintenanceClientStrictResults(t *testing.T) {
	for _, body := range []string{`{"result":{"admitted":1}}`, `{"result":{"admitted":true,"admitted":true}}`, `{"result":{"Admitted":true}}`, `{"result":{"outcome_recorded":true}}`, `{"result":{"admitted":true},"extra":1}`, `{"result":{"admitted":true}} {}`, strings.Repeat("x", 4097)} {
		t.Run(fmt.Sprint(len(body))+body[:1], func(t *testing.T) {
			client, _ := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) { maintenanceReply(w, body) })
			if client.Admit(context.Background(), "job", "download") != maintenanceDenied {
				t.Fatal("malformed confirmation accepted")
			}
		})
	}
}
func TestGoMaintenanceClientPrivatePathAndArguments(t *testing.T) {
	var calls atomic.Int32
	client, path := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		maintenanceReply(w, `{"result":{"admitted":true}}`)
	})
	if client.Admit(context.Background(), "../bad", "download") != maintenanceDenied || client.Admit(context.Background(), "job", "admin") != maintenanceDenied {
		t.Fatal("bad arguments accepted")
	}
	os.Chmod(path, 0666)
	if client.Admit(context.Background(), "job", "download") != maintenanceDenied {
		t.Fatal("public socket accepted")
	}
	os.Chmod(path, 0600)
	alias := path + "_link"
	os.Symlink(path, alias)
	other, err := newMaintenanceClient(alias, strings.Repeat("m", 32))
	if err != nil {
		t.Fatal(err)
	}
	if other.Admit(context.Background(), "job", "download") != maintenanceDenied {
		t.Fatal("symlink accepted")
	}
	if calls.Load() != 0 {
		t.Fatal("invalid request connected")
	}
	if _, err := newMaintenanceClient("relative", "short"); err == nil {
		t.Fatal("invalid configuration accepted")
	}
}
func TestGoMaintenanceClientDeadlineAndRedirect(t *testing.T) {
	for _, mode := range []string{"slow", "redirect"} {
		t.Run(mode, func(t *testing.T) {
			var calls atomic.Int32
			client, _ := maintenanceFixture(t, func(w http.ResponseWriter, r *http.Request) {
				calls.Add(1)
				if mode == "redirect" {
					w.Header().Set("Location", "http://invalid.example/")
					w.WriteHeader(302)
					return
				}
				select {
				case <-r.Context().Done():
					return
				case <-time.After(time.Second):
					maintenanceReply(w, `{"result":{"admitted":true}}`)
				}
			})
			ctx, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
			defer cancel()
			start := time.Now()
			if client.Admit(ctx, "job", "download") != maintenanceDenied {
				t.Fatal("unconfirmed request accepted")
			}
			if time.Since(start) > 500*time.Millisecond || calls.Load() != 1 {
				t.Fatal("deadline exceeded or request retried")
			}
		})
	}
}

// This uses the actual Python SQLite controller and IPC handler, not a Go fake.
func TestGoMaintenanceClientPythonController(t *testing.T) {
	repo := os.Getenv("CLOUD_READ_TEST_REPO")
	if repo == "" {
		t.Fatal("CLOUD_READ_TEST_REPO required for controller interoperability")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "python3", filepath.Join(repo, "tests/integration/maintenance_interop_fixture.py"))
	in, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	out, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	var diagnostics bytes.Buffer
	cmd.Stderr = &diagnostics
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	waited := false
	t.Cleanup(func() {
		in.Close()
		if !waited {
			cancel()
			cmd.Wait()
		}
	})
	scanner := bufio.NewScanner(out)
	if !scanner.Scan() {
		t.Fatal("controller did not start")
	}
	var paths []string
	if json.Unmarshal(scanner.Bytes(), &paths) != nil || len(paths) != 2 {
		t.Fatal("invalid fixture paths")
	}
	clients := make([]*maintenanceClient, 2)
	for i, token := range []string{strings.Repeat("a", 32), strings.Repeat("b", 32)} {
		clients[i], err = newMaintenanceClient(paths[i], token)
		if err != nil {
			t.Fatal(err)
		}
		if clients[i].Admit(ctx, "same_local_id", "download") != nil {
			t.Fatal("admission failed")
		}
		foreign, _ := newMaintenanceClient(paths[1-i], token)
		if foreign.Admit(ctx, "foreign", "download") == nil {
			t.Fatal("cross-account credential accepted")
		}
		other, _ := newMaintenanceClient(paths[i], strings.ToUpper(token))
		if other.Finish(ctx, "same_local_id", false) == nil {
			t.Fatal("cross-participant finish accepted")
		}
		if clients[i].Admit(ctx, "forbidden_kind", "provider") == nil {
			t.Fatal("unapproved work kind accepted")
		}
	}
	if _, err := fmt.Fprintln(in, "drain"); err != nil {
		t.Fatal(err)
	}
	if !scanner.Scan() || scanner.Text() != "draining" {
		t.Fatal("controller drain failed")
	}
	for i, client := range clients {
		if client.Admit(ctx, "after_drain", "download") == nil {
			t.Fatal("admitted while draining")
		}
		if client.Finish(ctx, "same_local_id", i == 1) != nil {
			t.Fatal("finish failed")
		}
		if client.Finish(ctx, "same_local_id", i == 1) != nil {
			t.Fatal("identical finish retry failed")
		}
	}
	if clients[1].Finish(ctx, "same_local_id", false) == nil {
		t.Fatal("unknown cleared without review")
	}
	if _, err := fmt.Fprintln(in, "verify"); err != nil {
		t.Fatal(err)
	}
	if !scanner.Scan() || scanner.Text() != "verified" {
		t.Fatal("controller verification failed")
	}
	in.Close()
	err = cmd.Wait()
	waited = true
	if err != nil {
		t.Fatalf("controller failed: %v %s", err, diagnostics.String())
	}
}
