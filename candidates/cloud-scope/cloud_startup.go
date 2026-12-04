// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
	"context"
	"errors"
	"io"
	"net/http"
	"os"
	"strings"

	"github.com/StephanMeijer/whatsapp-mcp/internal/store"
)

// CloudBuildRevision must be set by a reviewed image build through -ldflags -X.
// Empty is intentional: an unversioned candidate cannot activate cloud access.
var CloudBuildRevision string

type CloudStartup struct {
	Enabled              bool
	Directory            string
	Account              string
	BuildRevision        string
	MediaSocket          string // Empty by default; supervisor-owned, never caller input.
	MaintenanceDirectory string // Empty preserves existing startup; trusted private participant root.
	DownloadDirectory    string // Empty disables downloads; requires managed mounting.
}

// MountCloudEndpoint adds only /cloud/mcp, and only after all checks pass.
// Disabled mode performs no file I/O or backend construction. On error the caller
// can retain the legacy route and log a generic message; it must not fall back to
// the legacy token/handler for the cloud path.
func MountCloudEndpoint(mux *http.ServeMux, cfg CloudStartup, version string,
	whatsapp WhatsApp, st *store.Store, opts Options, legacyToken string,
) error {
	if cfg.Enabled && cfg.DownloadDirectory != "" {
		return errors.New("download startup requires managed lifecycle")
	}
	_, err := MountManagedCloudEndpoint(mux, cfg, version, whatsapp, st, opts, legacyToken)
	return err
}

// MountManagedCloudEndpoint returns the owned download jobs, if enabled. The
// caller must call Shutdown before closing the backend/store. Disabled startup
// performs no I/O. A configured download failure prevents mounting the cloud
// route; it never silently falls back to a different tool catalog.
func MountManagedCloudEndpoint(mux *http.ServeMux, cfg CloudStartup, version string,
	whatsapp WhatsApp, st *store.Store, opts Options, legacyToken string,
) (*DownloadJobs, error) {
	if !cfg.Enabled {
		return nil, nil
	}
	unavailable := errors.New("cloud endpoint configuration unavailable or invalid")
	var participants map[string]*maintenanceClient
	if cfg.MaintenanceDirectory != "" {
		roles := []string{"original"}
		if cfg.DownloadDirectory != "" {
			roles = append(roles, "download")
		}
		var err error
		participants, err = loadMaintenanceParticipants(cfg.MaintenanceDirectory, cfg.Account, roles)
		if err != nil {
			return nil, unavailable
		}
	}
	root, err := os.OpenRoot(cfg.Directory)
	if err != nil {
		return nil, unavailable
	}
	defer root.Close()
	dir, err := root.Stat(".")
	if err != nil || dir.Mode().Perm()&0077 != 0 {
		return nil, unavailable
	}
	read := func(name string, limit int64) ([]byte, error) {
		file, err := root.Open(name)
		if err != nil {
			return nil, unavailable
		}
		defer file.Close()
		info, err := file.Stat()
		if err != nil || !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 || info.Size() > limit {
			return nil, unavailable
		}
		data, err := io.ReadAll(io.LimitReader(file, limit+1))
		if err != nil || int64(len(data)) > limit {
			return nil, unavailable
		}
		return data, nil
	}
	token, err := read("token", 513)
	if err != nil {
		return nil, unavailable
	}
	manifest, err := read("policy.json", 65536)
	if err != nil {
		return nil, unavailable
	}
	var grant *DownloadGrant
	if cfg.DownloadDirectory != "" {
		configured, err := LoadDownloadConfiguration(cfg.DownloadDirectory, cfg.Account)
		if err != nil {
			return nil, unavailable
		}
		grant = &configured
	}
	handler, jobs, err := newApprovedCloudEndpointWithMaintenance(version, whatsapp, st, opts,
		strings.TrimSuffix(string(token), "\n"), legacyToken, cfg.Account, cfg.BuildRevision, manifest, nil, cfg.MediaSocket, grant, participants)
	if err != nil {
		return nil, unavailable
	}
	if jobs != nil {
		if err := jobs.EnablePersistence(cfg.DownloadDirectory); err != nil {
			jobs.Shutdown(context.Background())
			return nil, unavailable
		}
	}
	mux.Handle("/cloud/mcp", handler)
	return jobs, nil
}
