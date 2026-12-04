package mcpserver

import (
	"context"
	"encoding/hex"
	"errors"
	"regexp"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

// ArchiveSendGrant is a separate operator-approved exact-message read scope.
// It is never inferred from a send grant or accepted as public tool arguments.
// No listener, configuration loader or MCP tool currently enables this candidate.
type ArchiveSendGrant struct {
	Account       string
	Approval      string
	Original      MediaProviderGrant
	ReadStartsAt  time.Time
	ReadExpiresAt time.Time
}

// ArchiveSendEvidence establishes an archived outgoing attempt, not recipient
// delivery/read status or independently downloaded file integrity. No media
// keys, URLs, payloads, recipient or other messages leave this verifier.
type ArchiveSendEvidence struct {
	Account          string `json:"account"`
	Approval         string `json:"approval"`
	GrantFingerprint string `json:"grant_fingerprint"`
	MessageID        string `json:"message_id"`
	SentAt           int64  `json:"sent_at"`
	ObservedAt       int64  `json:"observed_at"`
}

type approvedArchiveSend struct {
	grant     ArchiveSendGrant
	messageID string
	store     *store.Store
	clock     func() time.Time
}

func newApprovedArchiveSend(account string, grant ArchiveSendGrant, st *store.Store, clock func() time.Time) (*approvedArchiveSend, error) {
	denied := errors.New("invalid archive reconciliation scope")
	fingerprint, err := mediaGrantFingerprint(grant.Original)
	if err != nil || st == nil || account != grant.Account || account != grant.Original.Account ||
		!regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`).MatchString(account) ||
		!regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`).MatchString(grant.Approval) ||
		fingerprint != grant.Original.Fingerprint ||
		grant.ReadExpiresAt.Sub(grant.ReadStartsAt) <= 0 || grant.ReadExpiresAt.Sub(grant.ReadStartsAt) > time.Hour ||
		grant.Original.Size <= 0 || grant.Original.Size > 2_000_000_000 {
		return nil, denied
	}
	// Reuse the exact-file validator without enabling any writes or invoking it.
	if _, err := newMediaProviderHandler(nil, Options{}, grant.Original, clock, "", 24*time.Hour); err != nil {
		return nil, denied
	}
	messageID, err := mediaPlannedMessageID(fingerprint)
	if err != nil {
		return nil, denied
	}
	if clock == nil {
		clock = time.Now
	}
	return &approvedArchiveSend{grant, messageID, st, clock}, nil
}

func (v *approvedArchiveSend) Verify(ctx context.Context) (ArchiveSendEvidence, error) {
	empty := ArchiveSendEvidence{}
	denied := errors.New("archive send evidence unavailable; outcome remains unknown")
	now := v.clock()
	if ctx.Err() != nil || now.Before(v.grant.ReadStartsAt) || !now.Before(v.grant.ReadExpiresAt) {
		return empty, denied
	}
	ctx, cancel := context.WithDeadline(ctx, v.grant.ReadExpiresAt)
	defer cancel()
	original := v.grant.Original
	message, err := v.store.MessageByID(ctx, original.Recipient, v.messageID)
	if err != nil || message.ChatJID != original.Recipient || message.MessageID != v.messageID || !message.FromMe ||
		message.Deleted || message.EditedAt != 0 || message.MediaType != store.MediaDocument ||
		message.Timestamp < original.StartsAt.Unix() || message.Timestamp > original.ExpiresAt.Unix() ||
		(message.ExpiresAt != 0 && message.ExpiresAt <= now.Unix()) || len(message.MediaRef) == 0 || len(message.MediaRef) > 256*1024 {
		return empty, denied
	}
	var document waE2E.DocumentMessage
	if proto.Unmarshal(message.MediaRef, &document) != nil || document.GetFileLength() != uint64(original.Size) ||
		hex.EncodeToString(document.GetFileSHA256()) != original.SHA256 || document.GetFileName() != original.Filename ||
		document.GetMimetype() != original.MIMEType || document.GetCaption() != original.Caption {
		return empty, denied
	}
	observed := v.clock()
	if ctx.Err() != nil || observed.Before(v.grant.ReadStartsAt) || !observed.Before(v.grant.ReadExpiresAt) {
		return empty, denied
	}
	return ArchiveSendEvidence{v.grant.Account, v.grant.Approval, original.Fingerprint, v.messageID, message.Timestamp, observed.Unix()}, nil
}
