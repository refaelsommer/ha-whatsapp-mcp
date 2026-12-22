// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"net/http"
	"path"
	"regexp"
	"strings"
	"time"
	"unicode/utf16"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/StephanMeijer/whatsapp-mcp/internal/wa"
)

var legacyFilename = regexp.MustCompile(`^[A-Za-z0-9_.-]{1,128}$`)
var documentFilename = regexp.MustCompile(`^[A-Za-z0-9_.() -]{1,128}$`)
var documentMIME = map[string]string{
".zip": "application/zip",
".pdf": "application/pdf",
".txt": "text/plain",
".csv": "text/csv",
".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}

func validDisplayFilename(name, mime string) bool {
    if legacyFilename.MatchString(name) {
        return name != "." && name != ".."
    }
    expected, ok := documentMIME[strings.ToLower(path.Ext(name))]
    return ok && expected == mime && documentFilename.MatchString(name)
}

// MediaProviderGrant is supervisor-provisioned exact-file acceptance scope.
// Fingerprint must come from the same validated immutable grant as coordinator.
// This handler is ONLY for an owner-only Unix listener, never the public mux.
type MediaProviderGrant struct {
	Fingerprint string
	Account     string
	Approval    string
	Recipient   string
	Filename    string
	MIMEType    string
	Caption     string
	Size        int64
	SHA256      string
	StartsAt    time.Time
	ExpiresAt   time.Time
}

func NewMediaProviderHandler(backend WhatsApp, opts Options, grant MediaProviderGrant, clock func() time.Time) (http.Handler, error) {
	return newMediaProviderHandler(backend, opts, grant, clock, "", time.Hour)
}

func newMediaProviderHandler(backend WhatsApp, opts Options, grant MediaProviderGrant, clock func() time.Time, dispatchID string, maxDuration time.Duration) (http.Handler, error) {
	pol, err := newPolicy(opts)
	validHash := regexp.MustCompile(`^[a-f0-9]{64}$`)
	computed, fingerprintErr := mediaGrantFingerprint(grant)
	if (maxDuration != time.Hour && maxDuration != 24*time.Hour) || err != nil || fingerprintErr != nil || computed != grant.Fingerprint || opts.ReadOnly || !validHash.MatchString(grant.Fingerprint) || !validHash.MatchString(grant.SHA256) ||
		(!regexp.MustCompile(`^[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)$`).MatchString(grant.Recipient) &&
			!(dispatchID != "" && regexp.MustCompile(`^[0-9]+@lid$`).MatchString(grant.Recipient))) ||
		!validDisplayFilename(grant.Filename, grant.MIMEType) ||
		grant.Size <= 0 || grant.Size > wa.MaxDocumentBytes || grant.Filename == "" || path.Base(grant.Filename) != grant.Filename ||
		len(grant.Filename) > 128 || strings.ContainsAny(grant.Filename, "\\\r\n") || len(grant.Caption) > 2048 ||
		!regexp.MustCompile(`^[a-z0-9.+-]+/[a-z0-9.+-]+$`).MatchString(grant.MIMEType) ||
		grant.ExpiresAt.Sub(grant.StartsAt) <= 0 || grant.ExpiresAt.Sub(grant.StartsAt) > maxDuration {
		return nil, errors.New("invalid media provider configuration")
	}
	if clock == nil {
		clock = time.Now
	}
	eligible := func(ctx context.Context) bool {
		now := clock()
		if now.Before(grant.StartsAt) || !now.Before(grant.ExpiresAt) {
			return false
		}
		to, err := pol.checkRecipient(ctx, backend, grant.Recipient)
		return err == nil && to.String() == grant.Recipient
	}
	busy := make(chan struct{}, 1)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		fail := func(status int) { http.Error(w, "Media provider request denied", status) }
		if r.Method != "POST" || (r.URL.Path != "/preflight" && r.URL.Path != "/send") ||
			len(r.Header.Values("X-Media-Grant")) != 1 || subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Media-Grant")), []byte(grant.Fingerprint)) != 1 || !eligible(r.Context()) {
			fail(403)
			return
		}
		if r.URL.Path == "/preflight" {
			if r.ContentLength != 0 {
				fail(400)
				return
			}
			w.Header().Set("Content-Type", "application/json")
			if dispatchID == "" {
				io.WriteString(w, `{"allowed":true}`)
			} else {
				json.NewEncoder(w).Encode(map[string]any{"allowed": true, "dispatch_id": dispatchID})
			}
			return
		}
		if r.ContentLength != grant.Size || len(r.TransferEncoding) != 0 || r.Header.Get("Content-Type") != "application/octet-stream" {
			fail(400)
			return
		}
		select {
		case busy <- struct{}{}:
			defer func() { <-busy }()
		default:
			fail(409)
			return
		}
		// Enforce the upload deadline on a blocked request-body read as well as
		// on WhatsApp operations. Production uses the standard HTTP server.
		deadline := grant.ExpiresAt
		if requestLimit := clock().Add(time.Hour); requestLimit.Before(deadline) {
			deadline = requestLimit
		}
		controller := http.NewResponseController(w)
		if err := controller.SetReadDeadline(deadline); err != nil && !errors.Is(err, http.ErrNotSupported) {
			fail(503)
			return
		}
		// No new dispatch may start after expiry. An already started upload has a
		// bounded deadline; interrupted/ambiguous outcomes are reconciled by ledger.
		ctx, cancel := context.WithDeadline(r.Context(), deadline)
		defer cancel()
		checked := &verifiedMediaReader{source: r.Body, remaining: grant.Size, digest: sha256.New(), expected: grant.SHA256}
		message, err := backend.SendMedia(ctx, grant.Recipient, wa.OutgoingMedia{Kind: store.MediaDocument, Reader: checked, Size: grant.Size, MIMEType: grant.MIMEType, Caption: grant.Caption, FileName: grant.Filename, DispatchID: dispatchID})
		if err != nil || !checked.verified || message.MessageID == "" || message.ChatJID != grant.Recipient || !message.FromMe || (dispatchID != "" && message.MessageID != dispatchID) {
			fail(502)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]string{"receipt": message.MessageID})
	}), nil
}

// Verify on the last declared byte, before the upload can report success. A
// short or mismatched source returns an error to WhatsApp's upload reader.
type verifiedMediaReader struct {
	source    io.Reader
	remaining int64
	digest    hash.Hash
	expected  string
	verified  bool
}

func (r *verifiedMediaReader) Read(p []byte) (int, error) {
	if len(p) == 0 {
		return 0, nil
	}
	if r.remaining == 0 {
		if r.verified {
			return 0, io.EOF
		}
		return 0, errors.New("media integrity failed")
	}
	if int64(len(p)) > r.remaining {
		p = p[:r.remaining]
	}
	n, err := r.source.Read(p)
	r.remaining -= int64(n)
	r.digest.Write(p[:n])
	if r.remaining == 0 {
		if hex.EncodeToString(r.digest.Sum(nil)) != r.expected {
			return n, errors.New("media integrity failed")
		}
		r.verified = true
	} else if err == io.EOF {
		err = io.ErrUnexpectedEOF
	}
	return n, err
}

// Match the coordinator's sorted, compact ASCII JSON fingerprint exactly,
// including Unicode captions. A supplied fingerprint cannot authorize different
// Go-side recipient/file fields through a provisioning mismatch.
func mediaGrantFingerprint(g MediaProviderGrant) (string, error) {
	id := regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`)
	if !id.MatchString(g.Account) || !id.MatchString(g.Approval) || g.StartsAt.Nanosecond() != 0 || g.ExpiresAt.Nanosecond() != 0 {
		return "", errors.New("invalid media binding")
	}
	fields := map[string]any{"account": g.Account, "approval": g.Approval, "recipient": g.Recipient, "filename": g.Filename, "mime_type": g.MIMEType, "caption": g.Caption, "size": g.Size, "sha256": g.SHA256, "starts": g.StartsAt.Unix(), "expires": g.ExpiresAt.Unix()}
	return mediaCanonicalFingerprint(fields)
}

func mediaCanonicalFingerprint(fields any) (string, error) {
	var encoded bytes.Buffer
	encoder := json.NewEncoder(&encoded)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(fields); err != nil {
		return "", err
	}
	var ascii strings.Builder
	for _, r := range strings.TrimSuffix(encoded.String(), "\n") {
		if r < 128 {
			ascii.WriteRune(r)
		} else if r <= 0xffff {
			fmt.Fprintf(&ascii, `\u%04x`, r)
		} else {
			a, b := utf16.EncodeRune(r)
			fmt.Fprintf(&ascii, `\u%04x\u%04x`, a, b)
		}
	}
	return fmt.Sprintf("%x", sha256.Sum256([]byte(ascii.String()))), nil
}
