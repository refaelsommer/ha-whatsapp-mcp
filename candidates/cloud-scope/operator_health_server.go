// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "context"
    "crypto/tls"
    "crypto/x509"
    "errors"
    "log"
    "io"
    "net"
    "net/http"
    "strconv"
    "time"
)

// OperatorHealthServerConfig is supplied only by trusted private startup code.
// Disabled is the default and performs no credential, listener or callback work.
type OperatorHealthServerConfig struct {
    Enabled bool
    Account string
    Address string
    Token string
    CertificatePEM []byte
    KeyPEM []byte
}

// OperatorHealthServer owns its private TLS listener until Close succeeds.
// It never registers routes on the public/cloud/legacy HTTP servers.
type OperatorHealthServer struct {
    server *http.Server
    done chan struct{}
}

func StartOperatorHealthServer(cfg OperatorHealthServerConfig, status func() OperatorHealthStatus) (*OperatorHealthServer,error) {
    if !cfg.Enabled {return nil,nil}
    unavailable:=errors.New("private health server startup unavailable")
    host,port,err:=net.SplitHostPort(cfg.Address)
    if err!=nil {return nil,unavailable}
    ip:=net.ParseIP(host)
    number,err:=strconv.Atoi(port)
    if err!=nil || number<1 || number>65535 || ip==nil ||
        (!ip.IsPrivate() && !ip.IsLoopback()) || ip.IsUnspecified() || ip.IsMulticast() {return nil,unavailable}
    if len(cfg.CertificatePEM)>1024*1024 || len(cfg.KeyPEM)>1024*1024 {return nil,unavailable}
    certificate,err:=tls.X509KeyPair(cfg.CertificatePEM,cfg.KeyPEM)
    if err!=nil || len(certificate.Certificate)==0 {return nil,unavailable}
    leaf,err:=x509.ParseCertificate(certificate.Certificate[0])
    now:=time.Now()
    if err!=nil || leaf.VerifyHostname(host)!=nil || now.Before(leaf.NotBefore) || now.After(leaf.NotAfter) {return nil,unavailable}
    handler,err:=NewOperatorHealthHandler(cfg.Account,cfg.Token,status)
    if err!=nil {return nil,unavailable}
    listener,err:=net.Listen("tcp",cfg.Address)
    if err!=nil {return nil,unavailable}
    owner:=&OperatorHealthServer{done:make(chan struct{})}
    owner.server=&http.Server{Handler:handler,ReadHeaderTimeout:4*time.Second,
        ReadTimeout:4*time.Second,WriteTimeout:4*time.Second,IdleTimeout:4*time.Second,
        MaxHeaderBytes:4096,ErrorLog:log.New(io.Discard,"",0)}
    secured:=tls.NewListener(listener,&tls.Config{MinVersion:tls.VersionTLS12,Certificates:[]tls.Certificate{certificate}})
    go func(){
        defer close(owner.done)
        _=owner.server.Serve(secured)
        _=secured.Close()
    }()
    return owner,nil
}

func (s *OperatorHealthServer) Check() error {
    if s==nil {return errors.New("private health server unavailable")}
    select {
    case <-s.done:return errors.New("private health server unavailable")
    default:return nil
    }
}

// Close must complete before the status provider/backend is released. A timeout
// retains ownership; callers may explicitly await cleanup again, never restart
// another server on the assumption that an interrupted shutdown succeeded.
func (s *OperatorHealthServer) Close(ctx context.Context) error {
    if s==nil {return nil}
    if err:=s.server.Shutdown(ctx);err!=nil {return errors.New("private health shutdown incomplete")}
    select {
    case <-s.done:return nil
    case <-ctx.Done():return errors.New("private health shutdown incomplete")
    }
}


// Done reports listener termination. A nil disabled owner supplies a nil channel,
// so the same select can supervise enabled and disabled account startup safely.
func (s *OperatorHealthServer) Done() <-chan struct{} {
    if s==nil{return nil}
    return s.done
}
