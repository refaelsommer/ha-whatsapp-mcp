package mcpserver

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"regexp"
	"sort"
	"strings"
	"time"
	"unicode/utf8"
)

// MediaAdmissionPolicy is trusted configuration, never an MCP argument.
// The coordinator owns durable intent/retry arbitration; this provider checks
// policy independently before streaming and retains the backend recipient gate.
type MediaAdmissionPolicy struct {
	Account       string   `json:"account"`
	Approval      string   `json:"approval"`
	Recipients    []string `json:"recipients"`
	Starts        int64    `json:"starts"`
	Expires       int64    `json:"expires"`
	MaxFileBytes  int64    `json:"max_file_bytes"`
	MaxActiveJobs int      `json:"max_active_jobs"`
	JobSeconds    int64    `json:"job_seconds"`
	CaptionPrefix string   `json:"caption_prefix"`
}

func (p MediaAdmissionPolicy) fingerprint() (string, error) {
	id := regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`)
	jid := regexp.MustCompile(`^[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)$`)
	if !id.MatchString(p.Account) || !id.MatchString(p.Approval) || (len(p.Recipients) == 0 && p.Approval != "standing_documents_v1") || len(p.Recipients) > 1000 ||
		p.Starts < 0 || p.Expires <= p.Starts || p.Expires > 253402300799 || p.MaxFileBytes < 1 || p.MaxFileBytes > 2000000000 ||
		p.MaxActiveJobs < 1 || p.MaxActiveJobs > 64 || p.JobSeconds < 1 || p.JobSeconds > 86400 ||
		!utf8.ValidString(p.CaptionPrefix) || len(p.CaptionPrefix) > 2048 {
		return "", errors.New("invalid media admission policy")
	}
	seen := map[string]bool{}
	for _, recipient := range p.Recipients {
		if !jid.MatchString(recipient) || seen[recipient] {
			return "", errors.New("invalid media admission policy")
		}
		seen[recipient] = true
	}
	recipients := append([]string{}, p.Recipients...)
	sort.Strings(recipients)
	// A map provides sorted JSON keys, matching Python's immutable policy hash.
	return mediaCanonicalFingerprint(map[string]any{
		"account": p.Account, "approval": p.Approval, "recipients": recipients,
		"starts": p.Starts, "expires": p.Expires, "max_file_bytes": p.MaxFileBytes,
		"max_active_jobs": p.MaxActiveJobs, "job_seconds": p.JobSeconds, "caption_prefix": p.CaptionPrefix,
	})
}

func parseAdmissionGrant(raw []byte) (MediaProviderGrant, error) {
	var empty MediaProviderGrant
	denied := errors.New("invalid media declaration")
	if len(raw) == 0 || len(raw) > 16384 || !utf8.Valid(raw) || !validMediaJSONUnicode(raw) {
		return empty, denied
	}
	check := json.NewDecoder(bytes.NewReader(raw))
	if uniqueMediaJSON(check, 0) != nil {
		return empty, denied
	}
	if _, err := check.Token(); err != io.EOF {
		return empty, denied
	}
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || len(fields) != 10 {
		return empty, denied
	}
	for _, value := range fields {
		if bytes.Equal(bytes.TrimSpace(value), []byte("null")) {
			return empty, denied
		}
	}
	var input mediaGrantJSON
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&input) != nil {
		return empty, denied
	}
	grant := MediaProviderGrant{Account: input.Account, Approval: input.Approval, Recipient: input.Recipient,
		Filename: input.Filename, MIMEType: input.MIMEType, Caption: input.Caption, Size: input.Size, SHA256: input.SHA256,
		StartsAt: time.Unix(input.Starts, 0), ExpiresAt: time.Unix(input.Expires, 0)}
	var err error
	grant.Fingerprint, err = mediaGrantFingerprint(grant)
	return grant, err
}

// Only install on a private owner-only Unix listener. This opt-in v2 handler
// cannot be reached through the existing v1 provider or public MCP mux.
func NewMediaAdmissionProviderHandler(backend WhatsApp, opts Options, policy MediaAdmissionPolicy, clock func() time.Time) (http.Handler, error) {
	fingerprint, err := policy.fingerprint()
	if err != nil || opts.ReadOnly {
		return nil, errors.New("invalid media admission provider")
	}
	if _, err := newPolicy(opts); err != nil {
		return nil, errors.New("invalid media admission provider")
	}
	var standingKey []byte
	if key := os.Getenv("HA_STANDING_MEDIA_KEY"); key != "" {
		standingKey, err = hex.DecodeString(key)
		if err != nil || len(standingKey) != 32 || os.Getenv("HA_DOT_SINGLE_APP_ACCOUNT") != policy.Account {
			return nil, errors.New("invalid standing media binding")
		}
	}
	if len(policy.Recipients) == 0 && standingKey == nil {
		return nil, errors.New("missing standing media binding")
	}
	policy.Recipients = append([]string(nil), policy.Recipients...)
	if clock == nil {
		clock = time.Now
	}
	busy := make(chan struct{}, 1) // Account-wide serialization, across all grants.
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		fail := func() { http.Error(w, "Media provider request denied", http.StatusForbidden) }
		if r.Method != "POST" || (r.URL.Path != "/v2/preflight" && r.URL.Path != "/v2/send") ||
			len(r.Header.Values("X-Media-Policy")) != 1 || subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Media-Policy")), []byte(fingerprint)) != 1 ||
			len(r.Header.Values("X-Media-Declaration")) != 1 {
			fail()
			return
		}
		encoded := r.Header.Get("X-Media-Declaration")
		if len(encoded) > 21848 {
			fail()
			return
		}
		raw, err := base64.StdEncoding.Strict().DecodeString(encoded)
		if err != nil || base64.StdEncoding.EncodeToString(raw) != encoded {
			fail()
			return
		}
		grant, err := parseAdmissionGrant(raw)
		now := clock()
		if err != nil || grant.Account != policy.Account || grant.Size <= 0 || grant.Size > policy.MaxFileBytes ||
			grant.StartsAt.Unix() < policy.Starts || grant.StartsAt.After(now) || now.Unix() >= policy.Expires ||
			!now.Before(grant.ExpiresAt) || !strings.HasPrefix(grant.Caption, policy.CaptionPrefix) {
			fail()
			return
		}
		expires := grant.StartsAt.Unix() + policy.JobSeconds
		if expires > policy.Expires {
			expires = policy.Expires
		}
		if grant.ExpiresAt.Unix() != expires {
			fail()
			return
		}
		allowed := false
		for _, recipient := range policy.Recipients {
			if recipient == grant.Recipient {
				allowed = true
			}
		}
		requestOpts := opts
		if signatures := r.Header.Values("X-Media-Standing"); len(signatures) != 0 {
			// A private coordinator proof binds exactly one approved-chat
			// declaration to this account, policy and worker generation.
			mac := hmac.New(sha256.New, standingKey)
			io.WriteString(mac, "standing-document-v1\n"+fingerprint+"\n"+grant.Fingerprint)
			if standingKey == nil || len(signatures) != 1 ||
				!hmac.Equal([]byte(signatures[0]), []byte(hex.EncodeToString(mac.Sum(nil)))) {
				fail()
				return
			}
			requestOpts.AllowRecipients = []string{grant.Recipient}
		} else if !allowed {
			fail()
			return
		}
		dispatchID, err := mediaPlannedMessageID(grant.Fingerprint)
		if err != nil || len(r.Header.Values("X-Media-Dispatch-ID")) != 1 || r.Header.Get("X-Media-Dispatch-ID") != dispatchID {
			fail()
			return
		}
		handler, err := newMediaProviderHandler(backend, requestOpts, grant, clock, dispatchID, 24*time.Hour)
		if err != nil {
			fail()
			return
		}
		if r.URL.Path == "/v2/send" {
			select {
			case busy <- struct{}{}:
				defer func() { <-busy }()
			default:
				http.Error(w, "Media provider busy", 409)
				return
			}
		}
		forward := r.Clone(r.Context())
		forward.URL.Path = strings.TrimPrefix(r.URL.Path, "/v2")
		// Preserve the coordinator's supplied fingerprint: the exact-file handler
		// checks it against independently decoded and validated fields.
		handler.ServeHTTP(w, forward)
	}), nil
}
