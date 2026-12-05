// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "context"
    "crypto/x509"
    "crypto/tls"
    "io"
    "sync"
    "encoding/pem"
    "net"
    "net/http"
    "net/http/httptest"
    "strings"
    "testing"
    "time"
)

func healthServerFixture(t *testing.T) OperatorHealthServerConfig {
    t.Helper()
    fixture:=httptest.NewTLSServer(http.HandlerFunc(func(http.ResponseWriter,*http.Request){}))
    certificate:=fixture.TLS.Certificates[0];fixture.Close()
    private,err:=x509.MarshalPKCS8PrivateKey(certificate.PrivateKey);if err!=nil {t.Fatal(err)}
    listener,err:=net.Listen("tcp","127.0.0.1:0");if err!=nil {t.Fatal(err)}
    address:=listener.Addr().String();listener.Close()
    return OperatorHealthServerConfig{Enabled:true,Account:"person-a",Address:address,Token:strings.Repeat("s",32),
        CertificatePEM:pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE",Bytes:certificate.Certificate[0]}),
        KeyPEM:pem.EncodeToMemory(&pem.Block{Type:"PRIVATE KEY",Bytes:private})}
}

func TestOperatorHealthOwnedServer(t *testing.T) {
    var disabled *OperatorHealthServer
    if disabled.Done()!=nil {t.Fatal("disabled owner has active completion channel")}
    cfg:=healthServerFixture(t)
    owner,err:=StartOperatorHealthServer(cfg,func()OperatorHealthStatus{return OperatorHealthStatus{Connected:true}})
    if err!=nil {t.Fatal(err)}
    defer owner.Close(context.Background())
    if err:=owner.Check();err!=nil {t.Fatal(err)}
    // A second owner cannot silently replace the listener.
    if _,err:=StartOperatorHealthServer(cfg,func()OperatorHealthStatus{return OperatorHealthStatus{}});err==nil {t.Fatal("duplicate listener accepted")}
    ctx,cancel:=context.WithTimeout(context.Background(),time.Second);defer cancel()
    if err:=owner.Close(ctx);err!=nil {t.Fatal(err)}
    if err:=owner.Close(ctx);err!=nil {t.Fatal(err)}
    if owner.Check()==nil {t.Fatal("closed owner reported ready")}
    select {case <-owner.Done():default:t.Fatal("closed listener did not report termination")}
    listener,err:=net.Listen("tcp",cfg.Address);if err!=nil {t.Fatal("listener retained after close")};listener.Close()
}

func TestOperatorHealthServerDisabledAndInvalidBindings(t *testing.T) {
    if owner,err:=StartOperatorHealthServer(OperatorHealthServerConfig{},nil);owner!=nil || err!=nil {t.Fatal("disabled startup did work")}
    base:=healthServerFixture(t)
    for _,address:=range []string{"0.0.0.0:8443","8.8.8.8:8443","127.0.0.1:0","localhost:8443","127.0.0.2:8443"} {
        cfg:=base;cfg.Address=address
        if _,err:=StartOperatorHealthServer(cfg,func()OperatorHealthStatus{return OperatorHealthStatus{}});err==nil {t.Fatal("invalid binding accepted",address)}
    }
    cfg:=base;cfg.KeyPEM=[]byte("PRIVATE")
    if _,err:=StartOperatorHealthServer(cfg,func()OperatorHealthStatus{return OperatorHealthStatus{}});err==nil || strings.Contains(err.Error(),"PRIVATE") {t.Fatal("key validation failed")}
}


func TestOperatorHealthServerShutdownWaitsForCallback(t *testing.T) {
    cfg:=healthServerFixture(t)
    started,release,finished:=make(chan struct{}),make(chan struct{}),make(chan struct{})
    var once sync.Once
    unblock:=func(){once.Do(func(){close(release)})}
    defer unblock()
    owner,err:=StartOperatorHealthServer(cfg,func()OperatorHealthStatus{
        close(started);<-release;close(finished);return OperatorHealthStatus{Connected:true}
    })
    if err!=nil {t.Fatal(err)}
    defer func(){unblock();ctx,cancel:=context.WithTimeout(context.Background(),time.Second);defer cancel();_ = owner.Close(ctx)}()
    roots:=x509.NewCertPool();roots.AppendCertsFromPEM(cfg.CertificatePEM)
    transport:=&http.Transport{TLSClientConfig:&tls.Config{RootCAs:roots,MinVersion:tls.VersionTLS12}}
    defer transport.CloseIdleConnections()
    client:=&http.Client{Transport:transport,Timeout:2*time.Second}
    result:=make(chan error,1)
    go func(){
        request,_:=http.NewRequest(http.MethodGet,"https://"+cfg.Address+"/internal/operator-health",nil)
        request.Header.Set("Authorization","Bearer "+cfg.Token);request.Header.Set("X-Request-Nonce",strings.Repeat("a",32))
        response,err:=client.Do(request)
        if err==nil {_,err=io.Copy(io.Discard,response.Body);response.Body.Close()}
        result<-err
    }()
    select {case <-started:case <-time.After(time.Second):t.Fatal("callback not reached")}
    ctx,cancel:=context.WithTimeout(context.Background(),20*time.Millisecond)
    err=owner.Close(ctx);cancel()
    if err==nil {t.Fatal("in-flight callback silently abandoned")}
    select {case <-finished:t.Fatal("callback released without owner");default:}
    unblock()
    ctx,cancel=context.WithTimeout(context.Background(),time.Second);defer cancel()
    if err:=owner.Close(ctx);err!=nil {t.Fatal(err)}
    if err:=<-result;err!=nil {t.Fatal(err)}
}
