package mcpserver

import (
	"crypto/subtle"
	"encoding/json"
	"net/http"
)

// Private handler only: lifecycle/configuration must explicitly install a fresh
// read scope on an owner-only Unix socket. Never attach to a public MCP mux.
func archiveSendHandler(verifier *approvedArchiveSend) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		fail := func() { http.Error(w, "Archive evidence unavailable; outcome remains unknown", http.StatusForbidden) }
		if verifier == nil || r.Method != "POST" || r.URL.Path != "/archive-send" || r.URL.RawQuery != "" ||
			r.ContentLength != 0 || len(r.TransferEncoding) != 0 ||
			len(r.Header.Values("X-Archive-Approval")) != 1 || r.Header.Get("X-Archive-Approval") != verifier.grant.Approval ||
			len(r.Header.Values("X-Media-Grant")) != 1 || subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Media-Grant")), []byte(verifier.grant.Original.Fingerprint)) != 1 {
			fail()
			return
		}
		evidence, err := verifier.Verify(r.Context())
		if err != nil {
			fail()
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(evidence)
	})
}
