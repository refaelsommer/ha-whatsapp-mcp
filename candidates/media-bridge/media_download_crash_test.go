package mcpserver

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
)

// The child deliberately stays alive with its ledger lock and (for queued/ready)
// an unlinked payload descriptor. The parent kills it without Shutdown/defer.
func TestDownloadCrashHelper(t *testing.T) {
	directory := os.Getenv("WA_TEST_DOWNLOAD_CRASH_ROOT")
	if directory == "" {
		t.Skip("subprocess helper")
	}
	var grant DownloadGrant
	if err := json.Unmarshal([]byte(os.Getenv("WA_TEST_DOWNLOAD_CRASH_GRANT")), &grant); err != nil {
		t.Fatal(err)
	}
	state := os.Getenv("WA_TEST_DOWNLOAD_CRASH_STATE")
	st := interactStore(t)
	if err := st.Save(context.Background(), nil, []store.Message{{ChatJID: alice, MessageID: "crash-fixture", Timestamp: time.Now().Unix(), MediaType: store.MediaDocument, MediaRef: []byte("synthetic")}}); err != nil {
		t.Fatal(err)
	}
	fake := &downloadFake{data: []byte("synthetic crash fixture"), directory: filepath.Join(directory, "payload")}
	opened := make(chan struct{})
	if state == "queued" {
		fake.after = func() { close(opened); select {} }
	}
	source, err := NewApprovedMediaDownload(grant.Account, grant, fake, st, nil)
	if err != nil {
		t.Fatal(err)
	}
	jobs, _ := NewDownloadJobs(source)
	if err = jobs.EnablePersistence(filepath.Join(directory, "ledger")); err != nil {
		t.Fatal(err)
	}
	initial, err := jobs.Begin(grant.Account, "crash-request")
	if err != nil {
		t.Fatal(err)
	}
	if state == "queued" {
		<-opened
	} else {
		if ready := waitDownload(t, jobs, grant.Account, initial.Job); ready.State != "ready" {
			t.Fatal("not ready")
		}
		if state == "released" {
			if _, err = jobs.Release(grant.Account, initial.Job); err != nil {
				t.Fatal(err)
			}
		}
	}
	fmt.Println("CRASH_READY " + initial.Job)
	// Keep timers live so the test cannot exit on a deadlock diagnostic.
	for {
		time.Sleep(time.Second)
	}
}

func TestDownloadAbruptProcessRecovery(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, state := range []string{"queued", "ready", "released"} {
			t.Run(account+"-"+state, func(t *testing.T) {
				root := t.TempDir()
				for _, name := range []string{"ledger", "payload", "child-tmp"} {
					if err := os.Mkdir(filepath.Join(root, name), 0700); err != nil {
						t.Fatal(err)
					}
				}
				now := time.Now().UTC().Truncate(time.Second)
				grant := DownloadGrant{Account: account, Approval: "crash-fixture", ChatJID: alice, MessageID: "crash-fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
				raw, _ := json.Marshal(grant)
				ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
				defer cancel()
				command := exec.CommandContext(ctx, os.Args[0], "-test.run=^TestDownloadCrashHelper$")
				command.Env = append(os.Environ(), "WA_TEST_DOWNLOAD_CRASH_ROOT="+root, "WA_TEST_DOWNLOAD_CRASH_GRANT="+string(raw), "WA_TEST_DOWNLOAD_CRASH_STATE="+state, "TMPDIR="+filepath.Join(root, "child-tmp"))
				var stderr bytes.Buffer
				command.Stderr = &stderr
				stdout, err := command.StdoutPipe()
				if err != nil {
					t.Fatal(err)
				}
				if err = command.Start(); err != nil {
					t.Fatal(err)
				}
				// Always reap the child, even if readiness fails.
				reaped := false
				defer func() {
					if !reaped {
						command.Process.Kill()
						command.Wait()
					}
				}()
				scanner := bufio.NewScanner(stdout)
				id := ""
				for scanner.Scan() {
					if strings.HasPrefix(scanner.Text(), "CRASH_READY ") {
						id = strings.TrimPrefix(scanner.Text(), "CRASH_READY ")
						break
					}
				}
				if id == "" {
					t.Fatal("child did not reach crash boundary", stderr.String())
				}
				if err = command.Process.Kill(); err != nil {
					t.Fatal(err)
				}
				err = command.Wait()
				reaped = true
				if err == nil || ctx.Err() != nil {
					t.Fatal("child did not terminate at requested boundary", err)
				}
				fake := &downloadFake{data: []byte("must not refetch"), directory: filepath.Join(root, "payload")}
				source, err := NewApprovedMediaDownload(account, grant, fake, interactStore(t), nil)
				if err != nil {
					t.Fatal(err)
				}
				recovered, _ := NewDownloadJobs(source)
				if err = recovered.EnablePersistence(filepath.Join(root, "ledger")); err != nil {
					t.Fatal(err)
				}
				defer recovered.Shutdown(context.Background())
				status, err := recovered.Begin(account, "crash-request")
				expected := "interrupted"
				if state == "released" {
					expected = "released"
				}
				if err != nil || status.Job != id || status.State != expected || status.Metadata != nil {
					t.Fatal("incorrect crash recovery", status, err)
				}
				if _, err = recovered.Begin(account, "replacement"); err == nil {
					t.Fatal("crash allowed approval reuse")
				}
				if _, err = recovered.Read(context.Background(), account, id, 0, 1); err == nil {
					t.Fatal("lost payload exposed")
				}
				if recovered.done != nil || fake.calls != 0 {
					t.Fatal("recovery dispatched a fetch")
				}
				files, err := os.ReadDir(filepath.Join(root, "payload"))
				if err != nil || len(files) != 0 {
					t.Fatal("named crash payload retained", err)
				}
			})
		}
	}
}
