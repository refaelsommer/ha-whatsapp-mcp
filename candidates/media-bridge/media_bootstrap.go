package mcpserver

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

// StartConfiguredMedia starts only the private provider and waits for the
// separately supervised coordinator. Failure leaves legacy MCP untouched.
func StartConfiguredMedia(ctx context.Context, directory, account string, backend WhatsApp, opts Options) (*MediaProviderListener, string, error) {
	var provider *MediaProviderListener
	var err error
	switch os.Getenv("HA_DOT_MEDIA_PROTOCOL") {
	case "", "v1":
		config, loadErr := LoadMediaConfiguration(directory, account)
		if loadErr != nil {
			return nil, "", loadErr
		}
		provider, err = StartMediaProvider(filepath.Join(directory, "provider.sock"), backend, opts, config.Grant, nil)
	case "v2":
		config, loadErr := LoadMediaAdmissionConfiguration(directory, account)
		if loadErr != nil {
			return nil, "", loadErr
		}
		provider, err = StartMediaAdmissionProvider(filepath.Join(directory, "provider.sock"), backend, opts, config.Policy, nil)
	default:
		return nil, "", errors.New("invalid media protocol")
	}
	if err != nil {
		return nil, "", err
	}
	fail := func() (*MediaProviderListener, string, error) {
		stop, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		defer cancel()
		provider.Shutdown(stop)
		return nil, "", errors.New("media coordinator startup unavailable")
	}
	deadline := time.NewTimer(20 * time.Second)
	defer deadline.Stop()
	ticker := time.NewTicker(50 * time.Millisecond)
	defer ticker.Stop()
	rpc := filepath.Join(directory, "rpc.sock")
	for {
		info, err := os.Lstat(rpc)
		if err == nil {
			owner, ok := info.Sys().(*syscall.Stat_t)
			if !ok || owner.Uid != uint32(os.Geteuid()) || info.Mode()&os.ModeSocket == 0 || info.Mode().Perm() != 0600 {
				return fail()
			}
			return provider, rpc, nil
		}
		if !os.IsNotExist(err) {
			return fail()
		}
		select {
		case <-ctx.Done():
			return fail()
		case <-deadline.C:
			return fail()
		case <-ticker.C:
		}
	}
}
