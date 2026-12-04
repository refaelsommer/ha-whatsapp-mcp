package mcpserver

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
)

func TestDownloadDurableRecoveryWithoutRefetch(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		for _, release := range []bool{false, true} {
			t.Run(account+map[bool]string{false: "-interrupted", true: "-released"}[release], func(t *testing.T) {
				ctx := context.Background()
				st := interactStore(t)
				now := time.Now()
				if err := st.Save(ctx, nil, []store.Message{{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("ref")}}); err != nil {
					t.Fatal(err)
				}
				fake := &downloadFake{data: []byte("fixture"), directory: t.TempDir()}
				grant := DownloadGrant{Account: account, Approval: "durable", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
				source, err := NewApprovedMediaDownload(account, grant, fake, st, nil)
				if err != nil {
					t.Fatal(err)
				}
				directory := t.TempDir()
				if err := os.Chmod(directory, 0700); err != nil {
					t.Fatal(err)
				}
				jobs, _ := NewDownloadJobs(source)
				if err = jobs.EnablePersistence(directory); err != nil {
					t.Fatal(err)
				}
				contender, _ := NewDownloadJobs(source)
				if contender.EnablePersistence(directory) == nil {
					t.Fatal("two managers own ledger")
				}
				initial, err := jobs.Begin(account, "private-request-key")
				if err != nil {
					t.Fatal(err)
				}
				if ready := waitDownload(t, jobs, account, initial.Job); ready.State != "ready" {
					t.Fatal("not ready")
				}
				if release {
					if _, err = jobs.Release(account, initial.Job); err != nil {
						t.Fatal(err)
					}
				}
				if err = jobs.Shutdown(ctx); err != nil {
					t.Fatal(err)
				}
				restarted, _ := NewDownloadJobs(source)
				if err = restarted.EnablePersistence(directory); err != nil {
					t.Fatal(err)
				}
				defer restarted.Shutdown(ctx)
				retry, err := restarted.Begin(account, "private-request-key")
				expected := map[bool]string{false: "interrupted", true: "released"}[release]
				if err != nil || retry.Job != initial.Job || retry.State != expected || retry.Metadata != nil {
					t.Fatal("incorrect recovered job", retry, err)
				}
				if _, err = restarted.Begin(account, "replacement-key"); err == nil {
					t.Fatal("approval reused after restart")
				}
				if _, err = restarted.Read(ctx, account, initial.Job, 0, 1); err == nil {
					t.Fatal("lost bytes readable")
				}
				if _, err = restarted.Status("foreign", initial.Job); err == nil {
					t.Fatal("foreign job exposed")
				}
				if fake.calls != 1 {
					t.Fatal("restart refetched attachment")
				}
				faultDir := t.TempDir()
				if err := os.Chmod(faultDir, 0700); err != nil {
					t.Fatal(err)
				}
				fault, _ := NewDownloadJobs(source)
				if err := fault.EnablePersistence(faultDir); err != nil {
					t.Fatal(err)
				}
				fault.ledger.close() // force durable-write failure before dispatch
				if _, err := fault.Begin(account, "fault-key"); err == nil || fault.done != nil {
					t.Fatal("fetch started without durable claim")
				}
				if fake.calls != 1 {
					t.Fatal("failed durable claim dispatched")
				}
				files, err := filepath.Glob(filepath.Join(directory, "job-*.json"))
				if err != nil || len(files) != 1 {
					t.Fatal("missing durable record")
				}
				raw, err := os.ReadFile(files[0])
				if err != nil {
					t.Fatal(err)
				}
				for _, secret := range []string{alice, "private-request-key", "fixture", "filename", "data_base64"} {
					if strings.Contains(string(raw), secret) {
						t.Fatal("ledger contains payload/source metadata")
					}
				}
			})
		}
	}
}

func TestDownloadLedgerRejectsCorruptionAndChangedGrant(t *testing.T) {
	for _, kind := range []string{"corrupt", "symlink", "permissions", "changed-grant", "queued-recovery"} {
		t.Run(kind, func(t *testing.T) {
			now := time.Now()
			grant := DownloadGrant{Account: "person-a", Approval: "durable", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}
			source, err := NewApprovedMediaDownload("person-a", grant, &downloadFake{}, interactStore(t), nil)
			if err != nil {
				t.Fatal(err)
			}
			directory := t.TempDir()
			if err := os.Chmod(directory, 0700); err != nil {
				t.Fatal(err)
			}
			jobs, _ := NewDownloadJobs(source)
			if err = jobs.EnablePersistence(directory); err != nil {
				t.Fatal(err)
			}
			// Simulate a durable claim written before a process exits without fetching.
			record := downloadRecord{Version: 1, Grant: jobs.ledger.grant, Key: downloadDigest([]byte("request")), Job: "download_" + strings.Repeat("a", 32), State: "queued"}
			if err = jobs.ledger.save(record); err != nil {
				t.Fatal(err)
			}
			name := filepath.Join(directory, jobs.ledger.name)
			jobs.ledger.close()
			switch kind {
			case "corrupt":
				if err = os.WriteFile(name, []byte(`{"version":1,"version":1}`), 0600); err != nil {
					t.Fatal(err)
				}
			case "symlink":
				if err = os.Remove(name); err != nil {
					t.Fatal(err)
				}
				if err = os.Symlink("download.json", name); err != nil {
					t.Fatal(err)
				}
			case "permissions":
				if err = os.Chmod(name, 0644); err != nil {
					t.Fatal(err)
				}
			case "changed-grant":
				source.grant.MessageID = "other"
			}
			recovered, _ := NewDownloadJobs(source)
			err = recovered.EnablePersistence(directory)
			if kind != "queued-recovery" {
				if err == nil {
					recovered.Shutdown(context.Background())
					t.Fatal("unsafe recovery accepted")
				}
				return
			}
			if err != nil {
				t.Fatal(err)
			}
			defer recovered.Shutdown(context.Background())
			status, err := recovered.Begin("person-a", "request")
			if err != nil || status.State != "interrupted" || status.Job != record.Job {
				t.Fatal("queued claim not recovered safely", err)
			}
		})
	}
}
