package mcpserver

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"syscall"
)

// Internal dependency only. No startup options or public MCP methods expose it.
type maintenanceParticipant interface {
	Admit(context.Context, string, string) error
	Finish(context.Context, string, bool) error
}

type maintenanceClient struct{ socketPath, token string }

func (c *maintenanceClient) String() string   { return "maintenanceClient(private)" }
func (c *maintenanceClient) GoString() string { return c.String() }

const maintenanceResponseByteLimit = 4096

var maintenanceID = regexp.MustCompile(`^[A-Za-z0-9_-]{1,128}$`)
var maintenanceToken = regexp.MustCompile(`^[\x21-\x7e]{32,256}$`)
var maintenanceDenied = errors.New("maintenance confirmation unavailable; do not dispatch or retry automatically")

func newMaintenanceClient(socketPath, token string) (*maintenanceClient, error) {
	if !filepath.IsAbs(socketPath) || filepath.Clean(socketPath) != socketPath || !maintenanceToken.MatchString(token) {
		return nil, maintenanceDenied
	}
	return &maintenanceClient{socketPath: socketPath, token: token}, nil
}
func (c *maintenanceClient) Admit(ctx context.Context, id, kind string) error {
	if !maintenanceID.MatchString(id) {
		return maintenanceDenied
	}
	switch kind {
	case "original_call", "upload", "download", "provider", "reconciliation", "invocation", "supervisor":
	default:
		return maintenanceDenied
	}
	return c.call(ctx, map[string]any{"operation": "admit", "work_id": id, "kind": kind}, "admitted")
}
func (c *maintenanceClient) Finish(ctx context.Context, id string, unknown bool) error {
	if !maintenanceID.MatchString(id) {
		return maintenanceDenied
	}
	outcome := "known"
	if unknown {
		outcome = "unknown"
	}
	return c.call(ctx, map[string]any{"operation": "finish", "work_id": id, "outcome": outcome}, "outcome_recorded")
}
func maintenancePrivate(info os.FileInfo, mode os.FileMode) bool {
	owner, ok := info.Sys().(*syscall.Stat_t)
	return ok && int(owner.Uid) == os.Geteuid() && info.Mode().Perm() == mode
}
func (c *maintenanceClient) call(ctx context.Context, args map[string]any, resultKey string) error {
	ctx, cancel := context.WithTimeout(ctx, maintenanceConfirmationTimeout)
	defer cancel()
	parent, err := os.Lstat(filepath.Dir(c.socketPath))
	if err != nil || !parent.IsDir() || !maintenancePrivate(parent, 0700) {
		return maintenanceDenied
	}
	entry, err := os.Lstat(c.socketPath)
	if err != nil || entry.Mode()&os.ModeSocket == 0 || !maintenancePrivate(entry, 0600) {
		return maintenanceDenied
	}
	transport := &http.Transport{DisableKeepAlives: true, DisableCompression: true, ResponseHeaderTimeout: maintenanceConfirmationTimeout}
	transport.DialContext = func(ctx context.Context, _, _ string) (net.Conn, error) {
		conn, err := (&net.Dialer{Timeout: maintenanceConfirmationTimeout}).DialContext(ctx, "unix", c.socketPath)
		if err != nil {
			return nil, maintenanceDenied
		}
		after, err := os.Lstat(c.socketPath)
		if err != nil || !os.SameFile(entry, after) {
			conn.Close()
			return nil, maintenanceDenied
		}
		return conn, nil
	}
	defer transport.CloseIdleConnections()
	client := &http.Client{Transport: transport, Timeout: maintenanceConfirmationTimeout, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	body, err := json.Marshal(args)
	if err != nil {
		return maintenanceDenied
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, "http://maintenance/participant", bytes.NewReader(body))
	if err != nil {
		return maintenanceDenied
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json")
	response, err := client.Do(req)
	if err != nil {
		return maintenanceDenied
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK || response.ContentLength < 1 || response.ContentLength > maintenanceResponseByteLimit || len(response.TransferEncoding) != 0 || (len(response.Header.Values("Content-Type")) != 1 || response.Header.Get("Content-Type") != "application/json") || response.Header.Get("Content-Encoding") != "" {
		return maintenanceDenied
	}
	raw, err := io.ReadAll(io.LimitReader(response.Body, maintenanceResponseByteLimit+1))
	if err != nil || int64(len(raw)) != response.ContentLength || ctx.Err() != nil {
		return maintenanceDenied
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	if checkCloudJSON(decoder, 0) != nil {
		return maintenanceDenied
	}
	if _, err = decoder.Token(); err != io.EOF {
		return maintenanceDenied
	}
	var envelope map[string]json.RawMessage
	if json.Unmarshal(raw, &envelope) != nil || len(envelope) != 1 {
		return maintenanceDenied
	}
	var result map[string]json.RawMessage
	if json.Unmarshal(envelope["result"], &result) != nil || len(result) != 1 || !bytes.Equal(bytes.TrimSpace(result[resultKey]), []byte("true")) {
		return maintenanceDenied
	}
	return nil
}
