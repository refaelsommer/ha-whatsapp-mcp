// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "context"
    "encoding/pem"
    "net/http/httptest"
    "os"
    "os/exec"
    "path/filepath"
    "strings"
    "sync/atomic"
    "testing"
    "time"
)

func TestOperatorHealthPythonTLSInterop(t *testing.T) {
    if os.Getenv("WA_OPERATOR_HEALTH_INTEROP") != "1" {
        t.Skip("explicit Python client integration fixture required")
    }
    scripts := os.Getenv("WA_OPERATOR_SCRIPTS")
    if !filepath.IsAbs(scripts) { t.Fatal("absolute client source fixture required") }
    python, err := exec.LookPath("python3")
    if err != nil { t.Fatal("Python integration runtime unavailable") }
    for _, account := range []string{"person-a", "person-b"} {
        t.Run(account, func(t *testing.T) {
            var calls atomic.Int32
            handler, err := NewOperatorHealthHandler(account, strings.Repeat("s",32), func() OperatorHealthStatus {
                calls.Add(1)
                return OperatorHealthStatus{Connected:true, LoggedIn:true, Pairing:false}
            })
            if err != nil { t.Fatal(err) }
            server := httptest.NewTLSServer(handler)
            defer server.Close()
            ca := filepath.Join(t.TempDir(),"fixture-ca.pem")
            if err := os.WriteFile(ca,pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:server.Certificate().Raw}),0600);err!=nil {t.Fatal(err)}
            code := `
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from cloud_operator_health import OperatorHealthClient
from cloud_account_observation import AccountObservationError
url,ca,account=sys.argv[2:]
client=OperatorHealthClient(account,url,Path(ca).read_text(),'s'*32)
expected={'connected':True,'logged_in':True,'pairing':False}
assert client.connection_status()==expected
assert client.connection_status()==expected
foreign='person-b' if account=='person-a' else 'person-a'
try:
    OperatorHealthClient(foreign,url,Path(ca).read_text(),'s'*32).connection_status()
except AccountObservationError:
    pass
else:
    raise AssertionError('foreign account response accepted')
try:
    OperatorHealthClient(account,url,Path(ca).read_text(),'x'*32).connection_status()
except AccountObservationError:
    pass
else:
    raise AssertionError('foreign credential accepted')
print('Go handler/Python private TLS: '+account+' PASS')
`
            ctx, cancel := context.WithTimeout(context.Background(),30*time.Second)
            defer cancel()
            command := exec.CommandContext(ctx,python,"-B","-c",code,scripts,server.URL+"/internal/operator-health",ca,account)
            output, err := command.CombinedOutput()
            if err != nil { t.Fatalf("private health interoperability failed: %v\n%s",err,output) }
            if calls.Load()!=3 { t.Fatal("unauthorized request reached status or client retried") }
            t.Log(strings.TrimSpace(string(output)))
        })
    }
}
