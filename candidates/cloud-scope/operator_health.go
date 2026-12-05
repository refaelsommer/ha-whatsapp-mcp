// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "crypto/subtle"
    "encoding/json"
    "errors"
    "net/http"
    "regexp"
)

// OperatorHealthStatus deliberately cannot carry JIDs, names, QR codes or messages.
type OperatorHealthStatus struct {
    Connected bool `json:"connected"`
    LoggedIn bool `json:"logged_in"`
    Pairing bool `json:"pairing"`
}

// NewOperatorHealthHandler prepares a private, read-only connection-state handler.
// It mounts nothing. Trusted startup must provide a separate operator credential,
// authenticated private transport and a bounded local-memory status callback.
// Never supply an MCP dispatcher or expose this handler through the cloud route.
// Account admission remains unchanged; this handler cannot perform account work.
func NewOperatorHealthHandler(account, token string, status func() OperatorHealthStatus) (http.Handler, error) {
    if (account != "person-a" && account != "person-b") || status == nil ||
        !regexp.MustCompile(`^[\x21-\x7e]{32,256}$`).MatchString(token) {
        return nil, errors.New("invalid private health binding")
    }
    noncePattern := regexp.MustCompile(`^[a-f0-9]{32}$`)
    return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
        w.Header().Set("Cache-Control", "no-store")
        deny := func() { http.Error(w, "Private health unavailable", http.StatusForbidden) }
        if r.Method != http.MethodGet || r.URL.Path != "/internal/operator-health" ||
            r.URL.RawQuery != "" || r.ContentLength != 0 || len(r.TransferEncoding) != 0 {
            deny(); return
        }
        auth, nonce := r.Header.Values("Authorization"), r.Header.Values("X-Request-Nonce")
        if len(auth) != 1 || len(nonce) != 1 || !noncePattern.MatchString(nonce[0]) ||
            subtle.ConstantTimeCompare([]byte(auth[0]), []byte("Bearer "+token)) != 1 {
            deny(); return
        }
        // Callback failure must not expose panic contents or partial metadata.
        defer func() {
            if recover() != nil { http.Error(w, "Private health unavailable", http.StatusServiceUnavailable) }
        }()
        value := status()
        response := struct {
            Protocol int `json:"protocol"`
            Account string `json:"account"`
            Nonce string `json:"nonce"`
            OperatorHealthStatus
        }{1, account, nonce[0], value}
        w.Header().Set("Content-Type", "application/json")
        _ = json.NewEncoder(w).Encode(response)
    }), nil
}
