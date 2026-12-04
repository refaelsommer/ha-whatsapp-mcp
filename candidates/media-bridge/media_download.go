package mcpserver

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path"
	"regexp"
	"strings"
	"syscall"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
	"go.mau.fi/whatsmeow/types"
)

// DownloadGrant binds one archived attachment, independently of write approval.
// It is supervisor configuration, not caller-supplied tool arguments.
type DownloadGrant struct {
	Account        string    `json:"account"`
	Approval       string    `json:"approval"`
	ChatJID        string    `json:"chat_jid"`
	MessageID      string    `json:"message_id"`
	MaxBytes       int64     `json:"max_bytes"`
	ExpectedSHA256 string    `json:"expected_sha256"`
	StartsAt       time.Time `json:"starts_at"`
	ExpiresAt      time.Time `json:"expires_at"`
}

type DownloadBackend interface {
	Canonical(context.Context, types.JID) types.JID
	OpenMedia(context.Context, store.Message, int64) (wa.Media, *os.File, error)
}

// Private source version is retained only in memory; never serialized to clients.
type downloadSourceVersion struct {
	reference [32]byte
	editedAt  int64
	expiresAt int64
	kind      store.MediaKind
}

func downloadVersion(message store.Message) downloadSourceVersion {
	return downloadSourceVersion{sha256.Sum256(message.MediaRef), message.EditedAt, message.ExpiresAt, message.MediaType}
}

type DownloadMetadata struct {
	sourceVersion downloadSourceVersion
	Size          int64  `json:"size"`
	SHA256        string `json:"sha256"`
	Filename      string `json:"filename"`
	MIMEType      string `json:"mime_type"`
}

type ApprovedMediaDownload struct {
	grant   DownloadGrant
	backend DownloadBackend
	store   *store.Store
	clock   func() time.Time
}

func NewApprovedMediaDownload(account string, grant DownloadGrant, backend DownloadBackend, st *store.Store, clock func() time.Time) (*ApprovedMediaDownload, error) {
	if err := validateDownloadGrant(account, grant); err != nil {
		return nil, err
	}
	if backend == nil || st == nil {
		return nil, errors.New("invalid download backend")
	}
	if clock == nil {
		clock = time.Now
	}
	return &ApprovedMediaDownload{grant: grant, backend: backend, store: st, clock: clock}, nil
}

func validateDownloadGrant(account string, grant DownloadGrant) error {
	id := regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`)
	if account != grant.Account || !id.MatchString(account) || !id.MatchString(grant.Approval) || !id.MatchString(grant.MessageID) ||
		!regexp.MustCompile(`^[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)$`).MatchString(grant.ChatJID) ||
		grant.MaxBytes <= 0 || grant.MaxBytes > wa.MaxStreamMediaBytes || grant.ExpiresAt.Sub(grant.StartsAt) <= 0 || grant.ExpiresAt.Sub(grant.StartsAt) > time.Hour ||
		(grant.ExpectedSHA256 != "" && !regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(grant.ExpectedSHA256)) {
		return errors.New("invalid download approval")
	}
	return nil
}

func (d *ApprovedMediaDownload) visible(ctx context.Context) (store.Message, error) {
	denied := errors.New("approved attachment unavailable")
	now := d.clock()
	if now.Before(d.grant.StartsAt) || !now.Before(d.grant.ExpiresAt) {
		return store.Message{}, denied
	}
	jid, err := types.ParseJID(d.grant.ChatJID)
	if err != nil || d.backend.Canonical(ctx, jid).String() != d.grant.ChatJID {
		return store.Message{}, denied
	}
	message, err := d.store.MessageByID(ctx, d.grant.ChatJID, d.grant.MessageID)
	if err != nil || message.ChatJID != d.grant.ChatJID || message.MessageID != d.grant.MessageID || len(message.MediaRef) == 0 ||
		(message.ExpiresAt != 0 && message.ExpiresAt <= now.Unix()) {
		return store.Message{}, denied
	}
	switch message.MediaType {
	case store.MediaImage, store.MediaVideo, store.MediaAudio, store.MediaDocument, store.MediaSticker:
	default:
		return store.Message{}, denied
	}
	return message, nil
}

// Fetch is for a background job, never a long-running MCP handler. The caller
// owns the returned unlinked descriptor and must close it on release/expiry.
// No bytes leave this function until size/hash/source visibility are verified.
func (d *ApprovedMediaDownload) Fetch(ctx context.Context) (file *os.File, metadata DownloadMetadata, err error) {
	denied := errors.New("approved attachment download failed")
	deadline := d.clock().Add(20 * time.Minute)
	if d.grant.ExpiresAt.Before(deadline) {
		deadline = d.grant.ExpiresAt
	}
	ctx, cancel := context.WithDeadline(ctx, deadline)
	defer cancel()
	message, err := d.visible(ctx)
	if err != nil {
		return nil, metadata, denied
	}
	media, file, err := d.backend.OpenMedia(ctx, message, d.grant.MaxBytes)
	if err != nil || file == nil {
		if file != nil {
			closeDownloadFile(file)
		}
		return nil, metadata, denied
	}
	keep := false
	owned := file
	defer func() {
		if !keep {
			closeDownloadFile(owned)
		}
	}()
	info, err := file.Stat()
	if err != nil {
		return nil, metadata, denied
	}
	native, ok := info.Sys().(*syscall.Stat_t)
	// An old named-file downloader is not silently accepted by the new route.
	if !ok || native.Nlink != 0 || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > d.grant.MaxBytes {
		return nil, metadata, denied
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return nil, metadata, denied
	}
	digest := sha256.New()
	count, err := io.Copy(digest, io.LimitReader(downloadContextReader{ctx, file}, d.grant.MaxBytes+1))
	if err != nil || count != info.Size() {
		return nil, metadata, denied
	}
	sum := hex.EncodeToString(digest.Sum(nil))
	if d.grant.ExpectedSHA256 != "" && sum != d.grant.ExpectedSHA256 {
		return nil, metadata, denied
	}
	latest, err := d.visible(ctx)
	if err != nil || downloadVersion(latest) != downloadVersion(message) {
		return nil, metadata, denied
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return nil, metadata, denied
	}
	filename := path.Base(strings.ReplaceAll(media.FileName, "\\", "/"))
	if filename == "" || filename == "." || filename == ".." || filename == "/" {
		filename = "attachment"
	}
	runes := []rune(filename)
	if len(runes) > 128 {
		filename = string(runes[:128])
	}
	mime := media.MIMEType
	if !regexp.MustCompile(`^[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+$`).MatchString(mime) {
		mime = "application/octet-stream"
	}
	keep = true
	return file, DownloadMetadata{Size: count, SHA256: sum, Filename: filename, MIMEType: mime, sourceVersion: downloadVersion(message)}, nil
}

type downloadContextReader struct {
	ctx    context.Context
	reader io.Reader
}

func (r downloadContextReader) Read(p []byte) (int, error) {
	if err := r.ctx.Err(); err != nil {
		return 0, err
	}
	return r.reader.Read(p)
}

func closeDownloadFile(file *os.File) error {
	// Remove only the exact regular pathname still owned by this descriptor.
	// Report uncertainty to maintenance accounting; never delete a replacement.
	info, statErr := file.Stat()
	var cleanupErr error
	if statErr == nil && info.Mode().IsRegular() {
		current, err := os.Lstat(file.Name())
		if err == nil {
			if os.SameFile(info, current) {
				cleanupErr = os.Remove(file.Name())
			} else {
				cleanupErr = errors.New("download pathname changed")
			}
		} else if !os.IsNotExist(err) {
			cleanupErr = err
		}
	} else {
		cleanupErr = statErr
	}
	return errors.Join(cleanupErr, file.Close())
}
