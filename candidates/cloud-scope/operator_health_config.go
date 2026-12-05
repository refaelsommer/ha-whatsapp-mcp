// SPDX-License-Identifier: MPL-2.0
package mcpserver

import (
    "bytes"
    "encoding/json"
    "errors"
    "io"
    "os"
    "path/filepath"
    "syscall"
)

// LoadOperatorHealthServerConfig reads only the explicit account-private directory.
// The runtime owner must own mode-0700 directory and mode-0600 single-link files.
// No listeners, environment discovery, credential fallback or file writes occur.
func LoadOperatorHealthServerConfig(directory, account string, forbiddenTokens []string) (OperatorHealthServerConfig,error) {
    denied:=errors.New("private health server configuration unavailable")
    empty:=OperatorHealthServerConfig{}
    if !filepath.IsAbs(directory) || filepath.Clean(directory)!=directory || (account!="person-a" && account!="person-b") {return empty,denied}
    resolved,err:=filepath.EvalSymlinks(directory)
    if err!=nil || resolved!=directory {return empty,denied}
    private:=func(info os.FileInfo,mode os.FileMode)bool{
        owner,ok:=info.Sys().(*syscall.Stat_t)
        return ok && owner.Uid==uint32(os.Geteuid()) && info.Mode().Perm()==mode
    }
    before,err:=os.Lstat(directory)
    if err!=nil || !before.IsDir() || !private(before,0700) {return empty,denied}
    read:=func(name string)([]byte,error){
        file,err:=os.OpenFile(filepath.Join(directory,name),os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK,0)
        if err!=nil {return nil,denied};defer file.Close()
        info,err:=file.Stat()
        if err!=nil || !info.Mode().IsRegular() || !private(info,0600) || info.Size()<=0 || info.Size()>1024*1024 {return nil,denied}
        if info.Sys().(*syscall.Stat_t).Nlink!=1 {return nil,denied}
        raw,err:=io.ReadAll(io.LimitReader(file,1024*1024+1))
        if err!=nil || int64(len(raw))!=info.Size() {return nil,denied}
        after,err:=os.Lstat(filepath.Join(directory,name))
        if err!=nil || !os.SameFile(info,after) || after.Size()!=info.Size() || !after.ModTime().Equal(info.ModTime()) || !private(after,0600) {return nil,denied}
        return raw,nil
    }
    names:=[]string{"health.json","tls-cert.pem","tls-key.pem"}
    files:=map[string][]byte{}
    for _,name:=range names {raw,err:=read(name);if err!=nil{return empty,denied};files[name]=raw}
    if len(files["health.json"])>4096 {return empty,denied}
    decoder:=json.NewDecoder(bytes.NewReader(files["health.json"]))
    token,err:=decoder.Token();if err!=nil || token!=json.Delim('{') {return empty,denied}
    values:=map[string]json.RawMessage{}
    for decoder.More(){
        key,err:=decoder.Token();if err!=nil{return empty,denied}
        name,ok:=key.(string);if !ok{return empty,denied}
        if _,exists:=values[name];exists{return empty,denied}
        var raw json.RawMessage
        if decoder.Decode(&raw)!=nil{return empty,denied};values[name]=raw
    }
    if _,err:=decoder.Token();err!=nil{return empty,denied}
    if _,err:=decoder.Token();err!=io.EOF{return empty,denied}
    if len(values)!=4 || !bytes.Equal(bytes.TrimSpace(values["version"]),[]byte("1")){return empty,denied}
    cfg:=OperatorHealthServerConfig{Enabled:true,CertificatePEM:files["tls-cert.pem"],KeyPEM:files["tls-key.pem"]}
    if json.Unmarshal(values["account"],&cfg.Account)!=nil || cfg.Account!=account ||
        json.Unmarshal(values["address"],&cfg.Address)!=nil || json.Unmarshal(values["token"],&cfg.Token)!=nil {return empty,denied}
    if _,err:=NewOperatorHealthHandler(cfg.Account,cfg.Token,func()OperatorHealthStatus{return OperatorHealthStatus{}});err!=nil{return empty,denied}
    for _,other:=range forbiddenTokens {if cfg.Token==other{return empty,denied}}
    for _,name:=range names {raw,err:=read(name);if err!=nil || !bytes.Equal(raw,files[name]){return empty,denied}}
    after,err:=os.Lstat(directory)
    if err!=nil || !os.SameFile(before,after) || !private(after,0700){return empty,denied}
    return cfg,nil
}

// StartConfiguredOperatorHealth is an explicit trusted hook, not a default mount.
// Forbidden tokens should include the account's existing cloud and legacy tokens.
func StartConfiguredOperatorHealth(enabled bool,directory,account string,forbiddenTokens []string,status func()OperatorHealthStatus)(*OperatorHealthServer,error){
    if !enabled{return nil,nil}
    cfg,err:=LoadOperatorHealthServerConfig(directory,account,forbiddenTokens)
    if err!=nil{return nil,err}
    return StartOperatorHealthServer(cfg,status)
}
