package mcpserver

import (
	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// NewMaintainedLegacyServer is a trusted construction dependency, not a new MCP
// action or an activation flag. Empty directory omits tracking only. Requested
// invalid maintenance fails construction; it never falls back to an untracked
// server. Existing Options, aliases, catalog and provider authorization stay in New.
func NewMaintainedLegacyServer(version string, whatsapp WhatsApp, st *store.Store, opts Options,
	directory, account string,
) (*mcp.Server, error) {
	if directory == "" {
		return newStandingWorker(version, whatsapp, st, opts)
	}
	clients, err := loadMaintenanceParticipants(directory, account, []string{"original"})
	if err != nil {
		return nil, err
	}
	tracking, err := maintenanceCalls(clients["original"])
	if err != nil {
		return nil, err
	}
	server, err := newStandingWorker(version, whatsapp, st, opts)
	if err != nil {
		return nil, err
	}
	server.AddReceivingMiddleware(tracking)
	return server, nil
}
