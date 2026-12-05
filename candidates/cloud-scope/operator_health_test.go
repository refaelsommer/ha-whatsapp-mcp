// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "encoding/json"
    "net/http"
    "net/http/httptest"
    "strings"
    "testing"
)

func TestOperatorHealthPrivateStatus(t *testing.T) {
    for _, account := range []string{"person-a", "person-b"} {
        calls := 0
        handler, err := NewOperatorHealthHandler(account, strings.Repeat("s",32), func() OperatorHealthStatus {
            calls++; return OperatorHealthStatus{Connected:true, LoggedIn:false, Pairing:true}
        })
        if err != nil { t.Fatal(err) }
        req := httptest.NewRequest(http.MethodGet, "/internal/operator-health", nil)
        req.Header.Set("Authorization", "Bearer "+strings.Repeat("s",32))
        req.Header.Set("X-Request-Nonce", strings.Repeat("a",32))
        output := httptest.NewRecorder(); handler.ServeHTTP(output, req)
        var result map[string]any
        if err := json.Unmarshal(output.Body.Bytes(), &result); err != nil { t.Fatal(err) }
        if output.Code != 200 || calls != 1 || len(result) != 6 || result["account"] != account ||
            result["connected"] != true || result["logged_in"] != false || result["pairing"] != true ||
            result["nonce"] != strings.Repeat("a",32) || output.Header().Get("Cache-Control") != "no-store" {
            t.Fatal("private status mismatch")
        }
    }
}

func TestOperatorHealthDenialsNeverProbe(t *testing.T) {
    calls := 0
    handler, _ := NewOperatorHealthHandler("person-a", strings.Repeat("s",32), func() OperatorHealthStatus {
        calls++; return OperatorHealthStatus{}
    })
    cases := []func(*http.Request){
        func(r *http.Request){r.Method=http.MethodPost},
        func(r *http.Request){r.URL.Path="/cloud/mcp"},
        func(r *http.Request){r.URL.RawQuery="account=person-b"},
        func(r *http.Request){r.ContentLength=1},
        func(r *http.Request){r.TransferEncoding=[]string{"chunked"}},
        func(r *http.Request){r.Header.Del("Authorization")},
        func(r *http.Request){r.Header.Add("Authorization","Bearer foreign")},
        func(r *http.Request){r.Header.Set("Authorization","Bearer foreign")},
        func(r *http.Request){r.Header.Set("X-Request-Nonce","invalid")},
        func(r *http.Request){r.Header.Add("X-Request-Nonce",strings.Repeat("a",32))},
    }
    for _, mutate := range cases {
        req:=httptest.NewRequest(http.MethodGet,"/internal/operator-health",nil)
        req.Header.Set("Authorization","Bearer "+strings.Repeat("s",32))
        req.Header.Set("X-Request-Nonce",strings.Repeat("a",32)); mutate(req)
        output:=httptest.NewRecorder();handler.ServeHTTP(output,req)
        if output.Code != http.StatusForbidden || calls != 0 {t.Fatal("invalid request reached status")}
    }
}

func TestOperatorHealthConfigurationAndFailure(t *testing.T) {
    for _, account := range []string{"", "gateway", "person-c"} {
        if _, err:=NewOperatorHealthHandler(account,strings.Repeat("s",32),func()OperatorHealthStatus{return OperatorHealthStatus{}});err==nil {t.Fatal("invalid account accepted")}
    }
    if _,err:=NewOperatorHealthHandler("person-a",strings.Repeat("s",32),nil);err==nil {t.Fatal("missing provider accepted")}
    if _,err:=NewOperatorHealthHandler("person-a","short",func()OperatorHealthStatus{return OperatorHealthStatus{}});err==nil {t.Fatal("weak token accepted")}
    handler,_:=NewOperatorHealthHandler("person-a",strings.Repeat("s",32),func()OperatorHealthStatus{panic("PRIVATE")})
    req:=httptest.NewRequest(http.MethodGet,"/internal/operator-health",nil)
    req.Header.Set("Authorization","Bearer "+strings.Repeat("s",32));req.Header.Set("X-Request-Nonce",strings.Repeat("a",32))
    output:=httptest.NewRecorder();handler.ServeHTTP(output,req)
    if output.Code!=http.StatusServiceUnavailable || strings.Contains(output.Body.String(),"PRIVATE") {t.Fatal("provider failure leaked")}
}
