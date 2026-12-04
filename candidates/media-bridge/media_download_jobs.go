package mcpserver

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"regexp"
	"sync"
	"time"
)

// DownloadJobs owns one exact-source approval. Account identity is supplied by
// trusted routing, never from caller-selected tool arguments. No
// payload survives restart. Managed startup enables durable reconciliation metadata;
// interrupted jobs cannot refetch under the same approval.
type DownloadJobs struct {
	mu                                                 sync.Mutex
	source                                             *ApprovedMediaDownload
	account, key, id, state                            string
	file                                               *os.File
	metadata                                           DownloadMetadata
	cancel                                             context.CancelFunc
	done                                               chan struct{}
	closed                                             bool
	ledger                                             *downloadLedger
	maintenance                                        downloadMaintenanceParticipant
	maintenanceActive, fetchActive, maintenanceUnknown bool
}

// Internal optional dependency. Trusted startup must configure this before Begin.
// It is deliberately independent of cloud-only files so legacy builds still compile.
type downloadMaintenanceParticipant interface {
	Admit(context.Context, string, string) error
	Finish(context.Context, string, bool) error
}

func (j *DownloadJobs) enableMaintenance(p downloadMaintenanceParticipant) error {
	j.mu.Lock()
	defer j.mu.Unlock()
	if p == nil || j.id != "" || j.closed || j.maintenance != nil {
		return errors.New("download maintenance configuration denied")
	}
	j.maintenance = p
	return nil
}

// Called with mu held. The ticket covers both the fetch worker and the ready
// payload lifetime. A terminal state alone does not prove that fetch has stopped.
func (j *DownloadJobs) finishMaintenance() {
	if !j.maintenanceActive || j.fetchActive || j.state == "queued" || j.state == "ready" {
		return
	}
	j.maintenanceActive = false // one attempt only; a lost acknowledgement needs review
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()
	if j.maintenance.Finish(ctx, j.id, j.maintenanceUnknown) != nil {
		j.maintenanceUnknown = true
	}
}

type DownloadJobStatus struct {
	Job      string            `json:"job"`
	State    string            `json:"state"`
	Metadata *DownloadMetadata `json:"metadata,omitempty"`
}

type DownloadChunk struct {
	Data       []byte `json:"data_base64"`
	SHA256     string `json:"sha256"`
	NextOffset int64  `json:"next_offset"`
	EOF        bool   `json:"eof"`
}

func NewDownloadJobs(source *ApprovedMediaDownload) (*DownloadJobs, error) {
	if source == nil {
		return nil, errors.New("download source unavailable")
	}
	return &DownloadJobs{source: source, account: source.grant.Account}, nil
}

func (j *DownloadJobs) snapshot() DownloadJobStatus {
	result := DownloadJobStatus{Job: j.id, State: j.state}
	if j.state == "ready" {
		copy := j.metadata
		result.Metadata = &copy
	}
	return result
}

func (j *DownloadJobs) terminal(state string) {
	if j.file != nil {
		if closeDownloadFile(j.file) != nil {
			j.maintenanceUnknown = true
		}
		j.file = nil
	}
	j.metadata = DownloadMetadata{}
	j.state = state
	if j.persist() != nil {
		j.state = "interrupted"
		j.maintenanceUnknown = true
	}
	if j.cancel != nil {
		j.cancel()
	}
	j.finishMaintenance()
}

func (j *DownloadJobs) validate(account, id string) error {
	if account != j.account || id == "" || id != j.id || j.closed {
		return errors.New("download job unavailable")
	}
	if !j.source.clock().Before(j.source.grant.ExpiresAt) && (j.state == "queued" || j.state == "ready") {
		j.terminal("expired")
	}
	return nil
}

func (j *DownloadJobs) Begin(account, requestKey string) (DownloadJobStatus, error) {
	j.mu.Lock()
	defer j.mu.Unlock()
	if j.closed || account != j.account || !regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`).MatchString(requestKey) {
		return DownloadJobStatus{}, errors.New("download request denied")
	}
	key := downloadDigest([]byte(requestKey))
	if j.id != "" {
		if key != j.key {
			return DownloadJobStatus{}, errors.New("download approval already used")
		}
		if err := j.validate(account, j.id); err != nil {
			return DownloadJobStatus{}, err
		}
		return j.snapshot(), nil
	}
	now := j.source.clock()
	if now.Before(j.source.grant.StartsAt) || !now.Before(j.source.grant.ExpiresAt) {
		return DownloadJobStatus{}, errors.New("download approval inactive")
	}
	var random [16]byte
	if _, err := rand.Read(random[:]); err != nil {
		return DownloadJobStatus{}, errors.New("download unavailable")
	}
	j.id, j.key, j.state = "download_"+hex.EncodeToString(random[:]), key, "queued"
	if j.persist() != nil {
		j.state = "interrupted"
		return DownloadJobStatus{}, errors.New("download recovery unavailable")
	}
	if j.maintenance != nil {
		admitCtx, admitCancel := context.WithTimeout(context.Background(), 2*time.Second)
		err := j.maintenance.Admit(admitCtx, j.id, "download")
		admitCancel()
		if err != nil {
			// Admission may have committed. Never dispatch or invent another ticket.
			j.state = "interrupted"
			_ = j.persist()
			return DownloadJobStatus{}, errors.New("download maintenance confirmation unavailable")
		}
		j.maintenanceActive = true
	}
	j.fetchActive = true
	ctx, cancel := context.WithDeadline(context.Background(), j.source.grant.ExpiresAt)
	j.cancel, j.done = cancel, make(chan struct{})
	context.AfterFunc(ctx, func() {
		j.mu.Lock()
		defer j.mu.Unlock()
		if j.state == "queued" || j.state == "ready" {
			j.terminal("expired")
		}
	})
	go func() {
		defer close(j.done)
		file, metadata, err := j.source.Fetch(ctx)
		j.mu.Lock()
		defer j.mu.Unlock()
		defer func() { j.fetchActive = false; j.finishMaintenance() }()
		if err != nil {
			j.maintenanceUnknown = true
		}
		if j.closed || j.state != "queued" || ctx.Err() != nil {
			if file != nil {
				if closeDownloadFile(file) != nil {
					j.maintenanceUnknown = true
				}
			}
			if j.state == "queued" {
				j.terminal("expired")
			}
			return
		}
		if err != nil {
			j.terminal("failed")
			return
		}
		j.file, j.metadata, j.state = file, metadata, "ready"
		if j.persist() != nil {
			j.terminal("interrupted")
		}
	}()
	return j.snapshot(), nil
}

func (j *DownloadJobs) Status(account, id string) (DownloadJobStatus, error) {
	j.mu.Lock()
	defer j.mu.Unlock()
	if err := j.validate(account, id); err != nil {
		return DownloadJobStatus{}, err
	}
	return j.snapshot(), nil
}

func (j *DownloadJobs) Read(ctx context.Context, account, id string, offset int64, limit int) (DownloadChunk, error) {
	j.mu.Lock()
	defer j.mu.Unlock()
	denied := errors.New("download chunk unavailable")
	if err := j.validate(account, id); err != nil {
		return DownloadChunk{}, denied
	}
	if j.state != "ready" || offset < 0 || offset > j.metadata.Size || limit < 1 || limit > 256*1024 {
		return DownloadChunk{}, denied
	}
	// Recheck deletion, expiry and the fetched source version before disclosure.
	current, err := j.source.visible(ctx)
	if err != nil || downloadVersion(current) != j.metadata.sourceVersion {
		j.terminal("revoked")
		return DownloadChunk{}, denied
	}
	remaining := j.metadata.Size - offset
	if int64(limit) > remaining {
		limit = int(remaining)
	}
	data := make([]byte, limit)
	count, err := j.file.ReadAt(data, offset)
	if (err != nil && err != io.EOF) || count != limit {
		j.terminal("failed")
		return DownloadChunk{}, denied
	}
	hash := sha256.Sum256(data)
	return DownloadChunk{Data: data, SHA256: hex.EncodeToString(hash[:]), NextOffset: offset + int64(count), EOF: offset+int64(count) == j.metadata.Size}, nil
}

func (j *DownloadJobs) Release(account, id string) (DownloadJobStatus, error) {
	j.mu.Lock()
	defer j.mu.Unlock()
	if err := j.validate(account, id); err != nil {
		return DownloadJobStatus{}, err
	}
	if j.state == "queued" || j.state == "ready" {
		j.terminal("released")
	}
	return j.snapshot(), nil
}

// Shutdown closes admission and payloads, cancels the worker, and waits only as
// long as its caller allows. A timed-out backend must be drained before unload.
func (j *DownloadJobs) Shutdown(ctx context.Context) error {
	j.mu.Lock()
	j.closed = true
	if j.state == "queued" || j.state == "ready" {
		j.terminal("interrupted")
	}
	done := j.done
	ledger := j.ledger
	j.mu.Unlock()
	if done == nil {
		if ledger != nil {
			ledger.close()
		}
		return nil
	}
	select {
	case <-done:
		if ledger != nil {
			ledger.close()
		}
		return nil
	case <-ctx.Done():
		if ledger != nil {
			go func() { <-done; ledger.close() }()
		}
		return ctx.Err()
	}
}
