// SPDX-License-Identifier: MPL-2.0
// Copied into the verified patched upstream tree only by the integration runner.
package mcpserver

import (
    "bytes"
    "context"
    "encoding/json"
    "encoding/pem"
    "log/slog"
    "io"
    "net/http"
    "net/http/httptest"
    "os"
    "os/exec"
    "path/filepath"
    "strings"
    "testing"

    "github.com/StephanMeijer/whatsapp-mcp/internal/httpx"
    "github.com/StephanMeijer/whatsapp-mcp/internal/store"
    "github.com/StephanMeijer/whatsapp-mcp/internal/storetest"
)

// This intentionally demonstrates the current backend scope, not a desired
// cloud permission: a write-recipient list does not restrict archive reads.
// Keep this evidence until a separately scoped cloud endpoint is implemented.
func TestDirectRoutingReadScopeAudit(t *testing.T) {
    ctx := context.Background()
    unrelated := "31600000099@s.whatsapp.net"
    for _, readOnly := range []bool{false, true} {
        st := storetest.New(t)
        if err := st.Save(ctx, []store.Chat{{JID:alice},{JID:unrelated}}, []store.Message{
            {ChatJID:unrelated,MessageID:"scope-audit",SenderJID:unrelated,Timestamp:1796376600,Text:"synthetic scope fixture"},
        }); err != nil { t.Fatal(err) }
        pol, err := newPolicy(Options{ReadOnly:readOnly,AllowRecipients:[]string{alice},Logger:slog.New(slog.DiscardHandler)})
        if err != nil { t.Fatal(err) }
        backend := &tools{wa:&fakeWA{},store:st,policy:pol}
        if _, err := pol.checkRecipient(ctx,backend.wa,unrelated); err == nil {
            t.Fatal("audit fixture must deny writes to the unrelated recipient")
        }
        _, messages, err := backend.listMessages(ctx,nil,ListMessagesIn{ChatJID:unrelated,Limit:10})
        if err != nil || len(messages.Messages) != 1 || messages.Messages[0].ID != "scope-audit" {
            t.Fatalf("backend read behavior changed: review the direct-routing scope audit: %v",err)
        }
        _, matches, err := backend.searchMessages(ctx,nil,SearchMessagesIn{Query:"synthetic",Limit:10})
        if err != nil || len(matches.Messages) != 1 || matches.Messages[0].ChatJID != unrelated {
            t.Fatalf("backend global-search scope changed: review cloud policy: %v",err)
        }
    }
}

func TestDirectTunnelTransportOverTLS(t *testing.T) {
    runDirectTunnelTransport(t,nil)
}

func runDirectTunnelTransport(t *testing.T, endpoint func(string,string,WhatsApp,*store.Store,Options)(http.Handler,error)) {
    t.Helper()
    if os.Getenv("CLOUD_TEST_TUNNEL_BINARY") == "" { t.Skip("optional pinned tunnel binary not supplied") }
    repo := os.Getenv("CLOUD_READ_TEST_REPO")
    fixtures := map[string]any{}
    senders := map[string]*fakeWA{}
    for _, account := range []string{"a","b"} {
        st := storetest.New(t)
        if err := st.Save(context.Background(), []store.Chat{{JID:alice}}, []store.Message{
            {ChatJID:alice,MessageID:"direct-fixture",SenderJID:alice,Timestamp:1796376600,Text:"synthetic direct fixture"},
        }); err != nil { t.Fatal(err) }
        sender := &fakeWA{}
        senders[account] = sender
        token := strings.Repeat(account,32)
        opts := Options{AllowRecipients:[]string{alice},Logger:slog.New(slog.DiscardHandler)}
        var handler http.Handler
        if endpoint == nil {
            server,err := New("direct-fixture",sender,st,opts)
            if err != nil { t.Fatal(err) }
            handler=Handler(server,HandlerOptions{})
        } else {
            var err error
            handler,err=endpoint(account,token,sender,st,opts)
            if err != nil {t.Fatal(err)}
        }
        fault := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
            body, err := io.ReadAll(r.Body)
            if err != nil { t.Error(err); return }
            r.Body = io.NopCloser(bytes.NewReader(body))
            if bytes.Contains(body, []byte("synthetic lost response")) {
                // Execute the real MCP handler/fake WhatsApp send, then lose its
                // entire response. A retry here would duplicate the fake send.
                recorded := httptest.NewRecorder()
                handler.ServeHTTP(recorded,r)
                conn, _, err := w.(http.Hijacker).Hijack()
                if err != nil { t.Error(err); return }
                conn.Close()
                return
            }
            handler.ServeHTTP(w,r)
        })
        httpServer := httptest.NewTLSServer(httpx.RequireBearer(token,fault))
        t.Cleanup(httpServer.Close)
        cert := pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:httpServer.Certificate().Raw})
        fixtures[account] = map[string]string{"url":httpServer.URL+"/mcp","token":token,"ca_pem":string(cert),"jid":alice}
    }
    encoded,err := json.Marshal(fixtures)
    if err != nil { t.Fatal(err) }
    cmd := exec.Command("python3",filepath.Join(repo,"tests/integration/check_direct_tunnel.py"))
    cmd.Stdin = strings.NewReader(string(encoded))
    output,err := cmd.CombinedOutput()
    if err != nil { t.Fatalf("Direct tunnel integration failed: %v\n%s",err,output) }
    for account,sender := range senders {
        if len(sender.sent)!=2 || sender.sent[0]!=alice+": synthetic direct "+account ||
            sender.sent[1]!=alice+": synthetic lost response "+account {
            t.Fatalf("wrong fake dispatch count/content for %s: %v",account,sender.sent)
        }
    }
    t.Log(string(output))
}

func TestPythonCloudReadOverTLS(t *testing.T) {
    repo := os.Getenv("CLOUD_READ_TEST_REPO")
    if repo == "" { t.Fatal("CLOUD_READ_TEST_REPO required") }
    t.Setenv("HA_DOT_CLOUD_READ_IDENTITY","true")
    aliasRegistry(t,alice)
    fixtures := map[string]any{}
    for _, account := range []string{"a","b"} {
        st := storetest.New(t)
        if err := st.Save(context.Background(), []store.Chat{{JID:alice,Name:"Fixture "+account}}, []store.Message{
            {ChatJID:alice,MessageID:"inside-"+account,SenderJID:alice,Timestamp:1796376600,Text:"fixture "+account},
            {ChatJID:alice,MessageID:"outside-"+account,SenderJID:alice,Timestamp:1796370000,Text:"outside window"},
            {ChatJID:"31600000099@s.whatsapp.net",MessageID:"unrelated",SenderJID:alice,Timestamp:1796376600,Text:"other chat"},
        }); err != nil { t.Fatal(err) }
        server,err := New("integration-fixture",&fakeWA{},st,Options{ReadOnly:true,Logger:slog.New(slog.DiscardHandler)})
        if err != nil { t.Fatal(err) }
        token := strings.Repeat(account,32)
        httpServer := httptest.NewTLSServer(httpx.RequireBearer(token,Handler(server,HandlerOptions{})))
        t.Cleanup(httpServer.Close)
        cert := pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:httpServer.Certificate().Raw})
        fixtures[account] = map[string]string{"url":httpServer.URL+"/mcp","token":token,"ca_pem":string(cert),"jid":alice,"alias":testAlias}
    }
    encoded,err := json.Marshal(fixtures)
    if err != nil { t.Fatal(err) }
    cmd := exec.Command("python3",filepath.Join(repo,"tests/integration/check_cloud_read.py"))
    cmd.Stdin = strings.NewReader(string(encoded))
    output,err := cmd.CombinedOutput()
    if err != nil { t.Fatalf("Python integration failed: %v\n%s",err,output) }
    t.Log(string(output))
}


func TestPythonCloudWriteOverTLS(t *testing.T) {
    repo := os.Getenv("CLOUD_READ_TEST_REPO")
    if repo == "" { t.Fatal("CLOUD_READ_TEST_REPO required") }
    t.Setenv("HA_DOT_CLOUD_WRITE_PREFLIGHT","true")
    aliasRegistry(t,alice)
    fixtures := map[string]any{}
    senders := map[string]*fakeWA{}
    for _, account := range []string{"a","b"} {
        st := storetest.New(t)
        if err := st.Save(context.Background(), []store.Chat{{JID:alice,Name:"Fixture "+account}}, []store.Message{
            {ChatJID:alice,MessageID:"quote-"+account,SenderJID:alice,Timestamp:1796376600,Text:"fixture "+account},
        }); err != nil { t.Fatal(err) }
        sender := &fakeWA{}
        senders[account] = sender
        server,err := New("write-fixture",sender,st,Options{AllowRecipients:[]string{alice},Logger:slog.New(slog.DiscardHandler)})
        if err != nil { t.Fatal(err) }
        token := strings.Repeat(account,32)
        httpServer := httptest.NewTLSServer(httpx.RequireBearer(token,Handler(server,HandlerOptions{})))
        t.Cleanup(httpServer.Close)
        cert := pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:httpServer.Certificate().Raw})
        fixtures[account] = map[string]string{"url":httpServer.URL+"/mcp","token":token,"ca_pem":string(cert),"jid":alice,"alias":testAlias}
    }
    encoded,err := json.Marshal(fixtures)
    if err != nil { t.Fatal(err) }
    cmd := exec.Command("python3",filepath.Join(repo,"tests/integration/check_cloud_write.py"))
    cmd.Stdin = strings.NewReader(string(encoded))
    output,err := cmd.CombinedOutput()
    if err != nil { t.Fatalf("Python write integration failed: %v\n%s",err,output) }
    for account,sender := range senders {
        expected := alice+": 🤖 Fixture "+account+" (reply to quote-"+account+")"
        if len(sender.sent)!=1 || sender.sent[0]!=expected { t.Fatalf("wrong dispatch count/content for %s",account) }
    }
    t.Log(string(output))
}
