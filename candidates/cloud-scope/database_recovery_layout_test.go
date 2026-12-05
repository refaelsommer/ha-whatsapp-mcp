// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "context"
    "encoding/json"
    "io"
    "log/slog"
    "path/filepath"
    "strings"
    "testing"

    "github.com/StephanMeijer/whatsapp-mcp/internal/db"
    "github.com/StephanMeijer/whatsapp-mcp/internal/store"
    "github.com/StephanMeijer/whatsapp-mcp/internal/wa"
)

// Build an empty synthetic archive/device store through pinned production
// constructors. Never Start the WhatsApp client: no connection or pairing.
func TestRecoveryDatabaseLayout(t *testing.T) {
    ctx := context.Background()
    database, err := db.Open("sqlite://" + filepath.Join(t.TempDir(), "fixture.sqlite3"))
    if err != nil { t.Fatal(err) }
    defer database.Close()
    archive, err := store.New(ctx, database)
    if err != nil { t.Fatal(err) }
    client, err := wa.New(ctx, database.SQL, database.Dialect, archive,
        slog.New(slog.NewTextHandler(io.Discard, nil)), io.Discard)
    if err != nil { t.Fatal(err) }
    defer client.Stop()
    rows, err := database.SQL.QueryContext(ctx,
        "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    if err != nil { t.Fatal(err) }
    names := []string{}
    for rows.Next() {
        var name string
        if err := rows.Scan(&name); err != nil { rows.Close(); t.Fatal(err) }
        names = append(names, name)
    }
    if err := rows.Err(); err != nil { rows.Close(); t.Fatal(err) }
    rows.Close()
    layout := map[string][]string{}
    for _, name := range names {
        columns, err := database.SQL.QueryContext(ctx, `PRAGMA table_info("` + strings.ReplaceAll(name, `"`, `""`) + `")`)
        if err != nil { t.Fatal(err) }
        layout[name] = []string{}
        for columns.Next() {
            var cid, required, primary int
            var column, kind string
            var defaultValue any
            if err := columns.Scan(&cid, &column, &kind, &required, &defaultValue, &primary); err != nil {
                columns.Close(); t.Fatal(err)
            }
            layout[name] = append(layout[name], column)
        }
        if err := columns.Err(); err != nil { columns.Close(); t.Fatal(err) }
        columns.Close()
    }
    for _, table := range []string{"chats", "messages", "whatsmeow_device"} {
        if len(layout[table]) == 0 { t.Fatalf("required synthetic table absent: %s", table) }
    }
    // Schema names only, from a newly created test DB. No rows, credentials,
    // paths, device IDs or user archive content are emitted.
    encoded, err := json.Marshal(layout)
    if err != nil { t.Fatal(err) }
    t.Log("RECOVERY_SYNTHETIC_LAYOUT=" + string(encoded))
}
