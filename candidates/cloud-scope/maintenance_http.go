package mcpserver

import (
	"bufio"
	"errors"
	"net"
	"net/http"
	"strconv"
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
		ticket, err := admitMaintenance(r.Context(), p, "http_", "download")
		if err != nil {
			deny()
			return
		}
		defer ticket.finish()
		if r.Context().Err() != nil {
			ticket.unknown = false
			deny()
			return
		}
		tracked := &maintenanceResponse{ResponseWriter: w}
		next.ServeHTTP(tracked, r)
		ticket.unknown = tracked.failed || r.Context().Err() != nil || tracked.status >= 400
		tracked.recordHeader(http.StatusOK) // An empty handler commits on return.
		if length := tracked.contentLength; length != "" {
			expected, err := strconv.ParseInt(length, 10, 64)
			if err != nil || expected < 0 || expected != tracked.written {
				ticket.unknown = true
			}
		}
	})
}

type maintenanceResponse struct {
	http.ResponseWriter
	contentLength string
	status        int
	written       int64
	failed        bool
}

func (w *maintenanceResponse) Unwrap() http.ResponseWriter { return w.ResponseWriter }
func (w *maintenanceResponse) recordHeader(status int) {
	if status >= http.StatusOK && w.status == 0 {
		w.status = status
		w.contentLength = w.Header().Get("Content-Length")
	}
}
func (w *maintenanceResponse) WriteHeader(status int) {
	w.recordHeader(status)
	w.ResponseWriter.WriteHeader(status)
}
func (w *maintenanceResponse) Write(data []byte) (int, error) {
	w.recordHeader(http.StatusOK)
	n, err := w.ResponseWriter.Write(data)
	w.written += int64(n)
	if err != nil || n != len(data) {
		w.failed = true
	}
	return n, err
}
func (w *maintenanceResponse) FlushError() error {
	w.recordHeader(http.StatusOK)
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
