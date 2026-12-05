// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "context"
    "encoding/json"
    "os"
    "path/filepath"
    "testing"
    "time"
)

func privateHealthFiles(t *testing.T)(string,OperatorHealthServerConfig){
    t.Helper();cfg:=healthServerFixture(t);directory:=t.TempDir()
    if err:=os.Chmod(directory,0700);err!=nil{t.Fatal(err)}
    raw,_:=json.Marshal(map[string]any{"version":1,"account":cfg.Account,"address":cfg.Address,"token":cfg.Token})
    for name,raw:=range map[string][]byte{"health.json":raw,"tls-cert.pem":cfg.CertificatePEM,"tls-key.pem":cfg.KeyPEM}{
        if err:=os.WriteFile(filepath.Join(directory,name),raw,0600);err!=nil{t.Fatal(err)}
    }
    return directory,cfg
}

func TestOperatorHealthPrivateConfiguredStartup(t *testing.T){
    if owner,err:=StartConfiguredOperatorHealth(false,"/missing","",nil,nil);owner!=nil || err!=nil{t.Fatal("disabled startup touched configuration")}
    directory,cfg:=privateHealthFiles(t)
    loaded,err:=LoadOperatorHealthServerConfig(directory,"person-a",[]string{"other-token"})
    if err!=nil || loaded.Token!=cfg.Token || loaded.Address!=cfg.Address{t.Fatal("private config mismatch",err)}
    owner,err:=StartConfiguredOperatorHealth(true,directory,"person-a",[]string{"other-token"},func()OperatorHealthStatus{return OperatorHealthStatus{Connected:true}})
    if err!=nil{t.Fatal(err)}
    ctx,cancel:=context.WithTimeout(context.Background(),time.Second);defer cancel()
    if err:=owner.Close(ctx);err!=nil{t.Fatal(err)}
}

func TestOperatorHealthPrivateConfigDenials(t *testing.T){
    directory,cfg:=privateHealthFiles(t)
    if _,err:=LoadOperatorHealthServerConfig(directory,"person-b",nil);err==nil{t.Fatal("foreign account accepted")}
    if _,err:=LoadOperatorHealthServerConfig(directory,"person-a",[]string{cfg.Token});err==nil{t.Fatal("credential reuse accepted")}
    target:=filepath.Join(directory,"health.json")
    original,err:=os.ReadFile(target);if err!=nil{t.Fatal(err)}
    os.Chmod(target,0644)
    if _,err:=LoadOperatorHealthServerConfig(directory,"person-a",nil);err==nil{t.Fatal("public credential accepted")}
    os.Chmod(target,0600)
    for _,raw:=range []string{`{"version":1,"version":1,"account":"person-a","address":"x","token":"x"}`,string(original)+` {}`,`{"version":true}`,`[]`}{
        os.WriteFile(target,[]byte(raw),0600)
        if _,err:=LoadOperatorHealthServerConfig(directory,"person-a",nil);err==nil{t.Fatal("malformed configuration accepted")}
    }
    os.WriteFile(target,original,0600)
    alias:=filepath.Join(directory,"linked")
    if err:=os.Link(target,alias);err!=nil{t.Fatal(err)}
    if _,err:=LoadOperatorHealthServerConfig(directory,"person-a",nil);err==nil{t.Fatal("linked credential accepted")}
    os.Remove(alias);os.Rename(target,alias);os.Symlink(alias,target)
    if _,err:=LoadOperatorHealthServerConfig(directory,"person-a",nil);err==nil{t.Fatal("symlink credential accepted")}
}
