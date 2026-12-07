// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"regexp"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// NewApprovedCloudEndpoint checks the manifest against this exact server's
// complete catalog before returning any HTTP handler. The temporary local MCP
// session performs discovery only; it never calls a WhatsApp tool.
func NewApprovedCloudEndpoint(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken, account, revision string, manifest []byte, clock func() time.Time,
) (http.Handler, error) {
	return NewApprovedCloudEndpointWithMedia(version, whatsapp, st, opts, cloudToken, legacyToken, account, revision, manifest, clock, "")
}

// NewApprovedCloudEndpointWithMedia adds optional account-local jobs before
// catalog binding. This never adds tools to the independent legacy server.
func NewApprovedCloudEndpointWithMedia(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken, account, revision string, manifest []byte, clock func() time.Time, mediaSocket string,
) (http.Handler, error) {
	return newApprovedCloudEndpointJobs(version, whatsapp, st, opts, cloudToken, legacyToken, account, revision, manifest, clock, mediaSocket, nil, nil)
}

// NewApprovedCloudEndpointWithDownloads binds the download source to this exact
// account backend/store, then validates the extended catalog and manifest. It
// never mounts a route. The caller owns Shutdown on the returned job manager.
func NewApprovedCloudEndpointWithDownloads(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken, account, revision string, manifest []byte, clock func() time.Time,
	mediaSocket string, grant *DownloadGrant,
) (http.Handler, *DownloadJobs, error) {
	return newApprovedCloudEndpointWithMaintenance(version, whatsapp, st, opts, cloudToken, legacyToken, account, revision, manifest, clock, mediaSocket, grant, nil)
}

func newApprovedCloudEndpointWithMaintenance(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken, account, revision string, manifest []byte, clock func() time.Time,
	mediaSocket string, grant *DownloadGrant, participants map[string]*maintenanceClient,
) (http.Handler, *DownloadJobs, error) {
	var calls maintenanceParticipant
	if participants != nil {
		expected := 1
		if grant != nil {
			expected = 2
		}
		if len(participants) != expected || participants["original"] == nil || (grant != nil && participants["download"] == nil) {
			return nil, nil, maintenanceConfigDenied
		}
		calls = participants["original"]
	}
	var jobs *DownloadJobs
	if grant != nil {
		backend, ok := whatsapp.(DownloadBackend)
		if !ok {
			return nil, nil, errors.New("download backend unavailable")
		}
		source, err := NewApprovedMediaDownload(account, *grant, backend, st, clock)
		if err != nil {
			return nil, nil, err
		}
		jobs, err = NewDownloadJobs(source)
		if err != nil {
			return nil, nil, err
		}
	}
	if jobs != nil && participants != nil {
		if err := jobs.enableMaintenance(participants["download"]); err != nil {
			return nil, nil, err
		}
	}
	handler, err := newApprovedCloudEndpointJobs(version, whatsapp, st, opts, cloudToken, legacyToken, account, revision, manifest, clock, mediaSocket, jobs, calls)
	if err != nil {
		if jobs != nil {
			jobs.Shutdown(context.Background())
		}
		return nil, nil, err
	}
	return handler, jobs, nil
}

func newApprovedCloudEndpointJobs(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken, account, revision string, manifest []byte, clock func() time.Time, mediaSocket string, downloads *DownloadJobs, calls maintenanceParticipant,
) (http.Handler, error) {
	if mediaSocket != "" && opts.ReadOnly {
		return nil, errors.New("media jobs require a write-capable backend")
	}
	if err := validateCloudCredentials(cloudToken, legacyToken); err != nil {
		return nil, err
	}
	server, err := New(version, whatsapp, st, opts)
	if err != nil {
		return nil, errors.New("cloud backend configuration is invalid")
	}
	if err := RegisterConfiguredMediaJobTools(server, mediaSocket, account); err != nil {
		return nil, err
	}
	RegisterDownloadJobTools(server, downloads)
	if err := startApprovalNotices(whatsapp, st, opts); err != nil {
		return nil, err
	}
	if err := registerNoticeEdit(server, whatsapp, st, opts, account); err != nil {
		return nil, err
	}
	// Registration precedes catalog binding. No handler is exposed until the same
	// manifest is strictly validated below against the resulting full catalog.
	if os.Getenv("HA_DOT_AUTHORIZATION_STATUS") == "true" {
		var preview CloudManifest
		if len(manifest) > 65536 || json.Unmarshal(manifest, &preview) != nil {
			return nil, errors.New("invalid authorization status configuration")
		}
		previewGrants := make([]CloudGrant, 0, len(preview.Grants))
		for _, grant := range preview.Grants {
			previewGrants = append(previewGrants, CloudGrant{Tool: grant.Tool, StartsAt: grant.StartsAt, ExpiresAt: grant.ExpiresAt, Arguments: grant.Arguments})
		}
		digest := sha256.Sum256(manifest)
		if err := RegisterCloudAuthorizationStatus(server, account, hex.EncodeToString(digest[:]), previewGrants, clock); err != nil {
			return nil, err
		}
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	serverT, clientT := mcp.NewInMemoryTransports()
	ss, err := server.Connect(ctx, serverT, nil)
	if err != nil {
		return nil, errors.New("cloud catalog validation failed")
	}
	defer ss.Close()
	cs, err := mcp.NewClient(&mcp.Implementation{Name: "cloud-policy-validation"}, nil).Connect(ctx, clientT, nil)
	if err != nil {
		return nil, errors.New("cloud catalog validation failed")
	}
	defer cs.Close()
	catalog := []*mcp.Tool{}
	params := &mcp.ListToolsParams{}
	cursors := map[string]bool{}
	for {
		page, err := cs.ListTools(ctx, params)
		if err != nil {
			return nil, errors.New("cloud catalog validation failed")
		}
		catalog = append(catalog, page.Tools...)
		if len(catalog) > 1024 {
			return nil, errors.New("cloud catalog validation failed")
		}
		if page.NextCursor == "" {
			break
		}
		if cursors[page.NextCursor] {
			return nil, errors.New("cloud catalog validation failed")
		}
		cursors[page.NextCursor] = true
		params.Cursor = page.NextCursor
	}
	grants, err := ParseCloudManifest(manifest, account, revision, catalog)
	if err != nil {
		return nil, err
	}
	scope, err := accountCloudScope(account, grants, clock, st)
	if err != nil {
		return nil, err
	}
	if calls != nil {
		tracking, err := maintenanceCalls(calls)
		if err != nil {
			return nil, err
		}
		server.AddReceivingMiddleware(func(next mcp.MethodHandler) mcp.MethodHandler { return scope(tracking(next)) })
	} else {
		server.AddReceivingMiddleware(scope)
	}
	return httpx.RequireBearer(cloudToken, Handler(server, HandlerOptions{})), nil
}

func validateCloudCredentials(cloudToken, legacyToken string) error {
	tokenPattern := regexp.MustCompile(`^[A-Za-z0-9_-]{32,512}$`)
	if !tokenPattern.MatchString(cloudToken) || !tokenPattern.MatchString(legacyToken) ||
		subtle.ConstantTimeCompare([]byte(cloudToken), []byte(legacyToken)) == 1 {
		return errors.New("separate valid cloud credentials are required")
	}
	return nil
}

// NewCloudEndpoint constructs a separate MCP server/session namespace using the
// same account backend and its existing policy. It never modifies a legacy
// server or registers an HTTP route. The caller must mount it explicitly on a
// dedicated HTTPS route after scope approval. No /media-download access is added.
// Tokens must be distinct random credentials, provisioned outside source control.
func NewCloudEndpoint(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken string, grants []CloudGrant, clock func() time.Time,
) (http.Handler, error) {
	if err := validateCloudCredentials(cloudToken, legacyToken); err != nil {
		return nil, err
	}
	scope, err := CloudScope(grants, clock)
	if err != nil {
		return nil, err
	}
	server, err := New(version, whatsapp, st, opts)
	if err != nil {
		return nil, errors.New("cloud backend configuration is invalid")
	}
	server.AddReceivingMiddleware(scope)
	return httpx.RequireBearer(cloudToken, Handler(server, HandlerOptions{})), nil
}
