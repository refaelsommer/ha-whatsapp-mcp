package mcpserver

import (
	"bufio"
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"net"
	"net/http"
	"strconv"
	"time"
)

// NewMaintainedMediaHTTPHandler is a trusted dependency for an authenticated
// direct-download route. Caller must keep authentication outside this wrapper.
// Empty directory preserves the existing handler. No route is mounted here.
func NewMaintainedMediaHTTPHandler(next http.Handler, directory, account string) (http.Handler, error) {
	if next == nil {
		return nil, errors.New("media HTTP handler unavailable")
	}
	if directory == "" {
		return next, nil
	}
	clients, err := loadMaintenanceParticipants(directory, account, []string{"download"})
	if err != nil {
		return nil, err
	}
	return maintenanceMediaHTTP(next, clients["download"]), nil
}

func maintenanceMediaHTTP(next http.Handler, p maintenanceParticipant) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		deny := func() {
			w.Header().Set("Cache-Control", "no-store")
			http.Error(w, "Media maintenance confirmation unavailable", http.StatusServiceUnavailable)
		}
		if r.Context().Err() != nil {
			deny()
			return
		}
		var nonce [16]byte
		if _, err := rand.Read(nonce[:]); err != nil {
			deny()
			return
		}
		id := "http_" + hex.EncodeToString(nonce[:])
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		err := p.Admit(ctx, id, "download")
		cancel()
		if err != nil {
			deny()
			return
		}
		unknown := true
		defer func() {
			ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
			defer cancel()
			_ = p.Finish(ctx, id, unknown)
		}()
		if r.Context().Err() != nil {
			unknown = false
			deny()
			return
		}
		tracked := &maintenanceResponse{ResponseWriter: w}
		next.ServeHTTP(tracked, r)
		unknown = tracked.failed || r.Context().Err() != nil || tracked.status >= 400
		if length := tracked.Header().Get("Content-Length"); length != "" {
			expected, err := strconv.ParseInt(length, 10, 64)
			if err != nil || expected < 0 || expected != tracked.written {
				unknown = true
			}
		}
	})
}

type maintenanceResponse struct {
	http.ResponseWriter
	status  int
	written int64
	failed  bool
}

func (w *maintenanceResponse) Unwrap() http.ResponseWriter { return w.ResponseWriter }
func (w *maintenanceResponse) WriteHeader(status int) {
	if status >= 200 && w.status == 0 {
		w.status = status
	}
	w.ResponseWriter.WriteHeader(status)
}
func (w *maintenanceResponse) Write(data []byte) (int, error) {
	if w.status == 0 {
		w.status = http.StatusOK
	}
	n, err := w.ResponseWriter.Write(data)
	w.written += int64(n)
	if err != nil || n != len(data) {
		w.failed = true
	}
	return n, err
}
func (w *maintenanceResponse) FlushError() error {
	if w.status == 0 {
		w.status = http.StatusOK
	}
	err := http.NewResponseController(w.ResponseWriter).Flush()
	if err != nil {
		w.failed = true
	}
	return err
}
func (w *maintenanceResponse) Flush() { _ = w.FlushError() }

// A hijacked connection outlives ServeHTTP and cannot be covered by this ticket.
func (w *maintenanceResponse) Hijack() (net.Conn, *bufio.ReadWriter, error) {
	w.failed = true
	return nil, nil, http.ErrNotSupported
}
