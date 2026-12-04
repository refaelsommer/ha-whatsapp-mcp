package mcpserver

import (
	"context"
	"errors"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

// MediaProviderListener owns only a private Unix socket, never a TCP listener.
// Shutdown stops admission and waits for active sends. A deadline error means
// sends may still be in flight; the supervisor must preserve outcome evidence.
type MediaProviderListener struct {
	server   *http.Server
	path     string
	identity os.FileInfo
}

func StartMediaProvider(socket string, backend WhatsApp, opts Options, grant MediaProviderGrant, clock func() time.Time) (*MediaProviderListener, error) {
	handler, err := NewMediaProviderHandler(backend, opts, grant, clock)
	if err != nil {
		return nil, err
	}
	return startMediaProviderListener(socket, handler, 8192)
}

func StartMediaAdmissionProvider(socket string, backend WhatsApp, opts Options, policy MediaAdmissionPolicy, clock func() time.Time) (*MediaProviderListener, error) {
	handler, err := NewMediaAdmissionProviderHandler(backend, opts, policy, clock)
	if err != nil {
		return nil, err
	}
	return startMediaProviderListener(socket, handler, 24576)
}

func startMediaProviderListener(socket string, handler http.Handler, maxHeaderBytes int) (*MediaProviderListener, error) {
	if !filepath.IsAbs(socket) {
		return nil, errors.New("invalid provider socket")
	}
	parent, err := os.Lstat(filepath.Dir(socket))
	if err != nil {
		return nil, errors.New("invalid provider directory")
	}
	owner, ok := parent.Sys().(*syscall.Stat_t)
	if !ok || owner.Uid != uint32(os.Geteuid()) || !parent.IsDir() || parent.Mode().Perm() != 0700 {
		return nil, errors.New("invalid provider directory")
	}
	// Never delete a pre-existing listener, symlink or regular file.
	if _, err := os.Lstat(socket); !os.IsNotExist(err) {
		return nil, errors.New("provider socket already exists or unavailable")
	}
	listener, err := net.ListenUnix("unix", &net.UnixAddr{Name: socket, Net: "unix"})
	if err != nil {
		return nil, errors.New("provider listener unavailable")
	}
	listener.SetUnlinkOnClose(false)
	identity, err := os.Lstat(socket)
	if err != nil {
		listener.Close()
		return nil, err
	}
	service := &MediaProviderListener{path: socket, identity: identity}
	if err := os.Chmod(socket, 0600); err != nil {
		listener.Close()
		service.removeSocket()
		return nil, err
	}
	service.server = &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: time.Hour, WriteTimeout: time.Hour, IdleTimeout: 5 * time.Second, MaxHeaderBytes: maxHeaderBytes}
	go service.server.Serve(listener)
	return service, nil
}
func (s *MediaProviderListener) removeSocket() {
	current, err := os.Lstat(s.path)
	if err == nil && os.SameFile(current, s.identity) {
		os.Remove(s.path)
	}
}
func (s *MediaProviderListener) Shutdown(ctx context.Context) error {
	if err := s.server.Shutdown(ctx); err != nil {
		return err
	}
	s.removeSocket()
	return nil
}
