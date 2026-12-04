// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"crypto/subtle"
	"errors"
	"net/http"
	"regexp"
	"time"

	"github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
)

// NewCloudEndpoint constructs a separate MCP server/session namespace using the
// same account backend and its existing policy. It never modifies a legacy
// server or registers an HTTP route. The caller must mount it explicitly on a
// dedicated HTTPS route after scope approval. No /media-download access is added.
// Tokens must be distinct random credentials, provisioned outside source control.
func NewCloudEndpoint(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	cloudToken, legacyToken string, grants []CloudGrant, clock func() time.Time,
) (http.Handler, error) {
	tokenPattern := regexp.MustCompile(`^[A-Za-z0-9_-]{32,512}$`)
	if !tokenPattern.MatchString(cloudToken) || !tokenPattern.MatchString(legacyToken) ||
		subtle.ConstantTimeCompare([]byte(cloudToken), []byte(legacyToken)) == 1 {
		return nil, errors.New("separate valid cloud credentials are required")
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
