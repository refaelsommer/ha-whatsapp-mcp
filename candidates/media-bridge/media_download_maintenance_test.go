package mcpserver

import (
	"context"
	"errors"
	"os"
	"sync"
	"testing"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
)

type downloadMaintenanceFake struct {
	mu                  sync.Mutex
	admits, finishes    int
	id                  string
	unknown             bool
	admitErr, finishErr error
}

func (p *downloadMaintenanceFake) Admit(_ context.Context, id, kind string) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.admits++
	p.id = id
	if kind != "download" {
		return errors.New("wrong kind")
	}
	return p.admitErr
}
func (p *downloadMaintenanceFake) Finish(_ context.Context, id string, unknown bool) error {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.finishes++
	p.unknown = unknown
	if id != p.id {
		return errors.New("wrong ticket")
	}
	return p.finishErr
}
func (p *downloadMaintenanceFake) counts() (int, int, bool) {
	p.mu.Lock()
	defer p.mu.Unlock()
	return p.admits, p.finishes, p.unknown
}
func maintenanceDownloadFixture(t *testing.T, account string, backend DownloadBackend, p *downloadMaintenanceFake) *DownloadJobs {
	t.Helper()
	st := interactStore(t)
	now := time.Now()
	if err := st.Save(context.Background(), nil, []store.Message{{ChatJID: alice, MessageID: "fixture", Timestamp: now.Unix(), MediaType: store.MediaDocument, MediaRef: []byte("ref")}}); err != nil {
		t.Fatal(err)
	}
	source, err := NewApprovedMediaDownload(account, DownloadGrant{Account: account, Approval: "fixture", ChatJID: alice, MessageID: "fixture", MaxBytes: 100, StartsAt: now.Add(-time.Second), ExpiresAt: now.Add(time.Minute)}, backend, st, nil)
	if err != nil {
		t.Fatal(err)
	}
	jobs, _ := NewDownloadJobs(source)
	if err := jobs.enableMaintenance(p); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		jobs.Shutdown(ctx)
	})
	return jobs
}
func TestDownloadMaintenanceReadyLifetime(t *testing.T) {
	for _, account := range []string{"person-a", "person-b"} {
		t.Run(account, func(t *testing.T) {
			p := &downloadMaintenanceFake{}
			fake := &downloadFake{data: []byte("fixture"), directory: t.TempDir()}
			jobs := maintenanceDownloadFixture(t, account, fake, p)
			job, err := jobs.Begin(account, "request")
			if err != nil {
				t.Fatal(err)
			}
			if waitDownload(t, jobs, account, job.Job).State != "ready" {
				t.Fatal("not ready")
			}
			if a, f, _ := p.counts(); a != 1 || f != 0 {
				t.Fatal("ready payload released ticket")
			}
			retry, err := jobs.Begin(account, "request")
			if err != nil || retry.Job != job.Job {
				t.Fatal("retry changed job")
			}
			if jobs.enableMaintenance(p) == nil {
				t.Fatal("late configuration accepted")
			}
			if _, err := jobs.Release(account, job.Job); err != nil {
				t.Fatal(err)
			}
			if _, err := jobs.Release(account, job.Job); err != nil {
				t.Fatal(err)
			}
			if a, f, u := p.counts(); a != 1 || f != 1 || u {
				t.Fatal("ticket not finished exactly once")
			}
		})
	}
}
func TestDownloadMaintenanceLostAdmission(t *testing.T) {
	p := &downloadMaintenanceFake{admitErr: errors.New("lost ack")}
	fake := &downloadFake{data: []byte("fixture"), directory: t.TempDir()}
	jobs := maintenanceDownloadFixture(t, "person-a", fake, p)
	if _, err := jobs.Begin("person-a", "request"); err == nil {
		t.Fatal("lost admission accepted")
	}
	retry, err := jobs.Begin("person-a", "request")
	if err != nil || retry.State != "interrupted" {
		t.Fatal("ambiguous admission not retained")
	}
	if _, err := jobs.Begin("person-a", "replacement"); err == nil {
		t.Fatal("replacement accepted")
	}
	if fake.calls != 0 {
		t.Fatal("backend called without confirmed admission")
	}
	if a, f, _ := p.counts(); a != 1 || f != 0 {
		t.Fatal("admission replayed or uncertain ticket cleared")
	}
}
func TestDownloadMaintenanceLostFinish(t *testing.T) {
	p := &downloadMaintenanceFake{finishErr: errors.New("lost ack")}
	jobs := maintenanceDownloadFixture(t, "person-b", &downloadFake{data: []byte("fixture"), directory: t.TempDir()}, p)
	job, err := jobs.Begin("person-b", "request")
	if err != nil {
		t.Fatal(err)
	}
	waitDownload(t, jobs, "person-b", job.Job)
	jobs.Release("person-b", job.Job)
	jobs.Release("person-b", job.Job)
	if a, f, _ := p.counts(); a != 1 || f != 1 {
		t.Fatal("uncertain finish retried")
	}
}

// Deliberately ignores cancellation until the test permits its return.
type maintenanceSlowDownload struct {
	downloadFake
	entered, resume chan struct{}
}

func (b *maintenanceSlowDownload) OpenMedia(ctx context.Context, _ store.Message, _ int64) (wa.Media, *os.File, error) {
	close(b.entered)
	<-b.resume
	return wa.Media{}, nil, ctx.Err()
}
func TestDownloadMaintenanceWaitsForCancelledWorker(t *testing.T) {
	p := &downloadMaintenanceFake{}
	backend := &maintenanceSlowDownload{entered: make(chan struct{}), resume: make(chan struct{})}
	resumed := false
	defer func() {
		if !resumed {
			close(backend.resume)
		}
	}()
	jobs := maintenanceDownloadFixture(t, "person-a", backend, p)
	job, err := jobs.Begin("person-a", "request")
	if err != nil {
		t.Fatal(err)
	}
	select {
	case <-backend.entered:
	case <-time.After(time.Second):
		t.Fatal("fetch did not start")
	}
	jobs.Release("person-a", job.Job)
	if _, f, _ := p.counts(); f != 0 {
		t.Fatal("released ticket before worker stopped")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	if jobs.Shutdown(ctx) == nil {
		t.Fatal("undrained shutdown accepted")
	}
	if _, f, _ := p.counts(); f != 0 {
		t.Fatal("timeout cleared active ticket")
	}
	close(backend.resume)
	resumed = true
	select {
	case <-jobs.done:
	case <-time.After(time.Second):
		t.Fatal("worker failed to finish")
	}
	if a, f, u := p.counts(); a != 1 || f != 1 || !u {
		t.Fatal("fetch error must retain unknown outcome")
	}

}

func TestDownloadMaintenanceReadyTerminalPaths(t *testing.T) {
	for _, mode := range []string{"expiry", "shutdown", "cleanup_error"} {
		t.Run(mode, func(t *testing.T) {
			p := &downloadMaintenanceFake{}
			jobs := maintenanceDownloadFixture(t, "person-a", &downloadFake{data: []byte("fixture"), directory: t.TempDir()}, p)
			job, err := jobs.Begin("person-a", "request")
			if err != nil {
				t.Fatal(err)
			}
			if waitDownload(t, jobs, "person-a", job.Job).State != "ready" {
				t.Fatal("not ready")
			}
			switch mode {
			case "expiry":
				jobs.mu.Lock()
				expires := jobs.source.grant.ExpiresAt
				jobs.source.clock = func() time.Time { return expires }
				jobs.mu.Unlock()
				result, err := jobs.Status("person-a", job.Job)
				if err != nil || result.State != "expired" {
					t.Fatal("expiry failed")
				}
			case "shutdown":
				if err := jobs.Shutdown(context.Background()); err != nil {
					t.Fatal(err)
				}
			case "cleanup_error":
				jobs.mu.Lock()
				jobs.file.Close()
				jobs.mu.Unlock()
				jobs.Release("person-a", job.Job)
			}
			if a, f, u := p.counts(); a != 1 || f != 1 || u != (mode == "cleanup_error") {
				t.Fatal("incorrect terminal outcome")
			}
		})
	}
}
