package mcpserver

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"regexp"
	"sync"
	"syscall"
)

// Only reconciliation metadata is durable. Never persist payload bytes, source
// identifiers, URLs, filenames, captions or credentials in this ledger.
type downloadRecord struct {
	Version int    `json:"version"`
	Grant   string `json:"grant"`
	Key     string `json:"key"`
	Job     string `json:"job"`
	State   string `json:"state"`
}
type downloadLedger struct {
	root        *os.Root
	lock        *os.File
	name, grant string
	once        sync.Once
}

func downloadDigest(value []byte) string { h := sha256.Sum256(value); return hex.EncodeToString(h[:]) }
func privateDownloadFile(info os.FileInfo, mode os.FileMode) bool {
	owner, ok := info.Sys().(*syscall.Stat_t)
	return ok && owner.Uid == uint32(os.Geteuid()) && info.Mode().Perm() == mode
}
func (l *downloadLedger) close() {
	l.once.Do(func() { syscall.Flock(int(l.lock.Fd()), syscall.LOCK_UN); l.lock.Close(); l.root.Close() })
}
func (l *downloadLedger) save(record downloadRecord) error {
	var nonce [16]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		return err
	}
	temporary := ".job-" + hex.EncodeToString(nonce[:])
	file, err := l.root.OpenFile(temporary, os.O_WRONLY|os.O_CREATE|os.O_EXCL|syscall.O_NOFOLLOW, 0600)
	if err != nil {
		return err
	}
	defer l.root.Remove(temporary)
	raw, err := json.Marshal(record)
	if err == nil {
		_, err = file.Write(raw)
	}
	if err == nil {
		err = file.Sync()
	}
	closeErr := file.Close()
	if err == nil {
		err = closeErr
	}
	if err != nil {
		return err
	}
	if err = l.root.Rename(temporary, l.name); err != nil {
		return err
	}
	directory, err := l.root.Open(".")
	if err != nil {
		return err
	}
	defer directory.Close()
	return directory.Sync()
}

// EnablePersistence is called only by trusted startup, before mounting a route.
// The lock owns the account's ledger until Shutdown has drained its worker.
func (j *DownloadJobs) EnablePersistence(directory string) error {
	j.mu.Lock()
	defer j.mu.Unlock()
	denied := errors.New("download recovery unavailable")
	if j.id != "" || j.closed || j.ledger != nil {
		return denied
	}
	info, err := os.Lstat(directory)
	if err != nil || !info.IsDir() || !privateDownloadFile(info, 0700) {
		return denied
	}
	root, err := os.OpenRoot(directory)
	if err != nil {
		return denied
	}
	lockInfo, statErr := root.Lstat("jobs.lock")
	flags := os.O_RDWR | syscall.O_NOFOLLOW | syscall.O_NONBLOCK
	if errors.Is(statErr, os.ErrNotExist) {
		flags |= os.O_CREATE | os.O_EXCL
	} else if statErr != nil || !lockInfo.Mode().IsRegular() || !privateDownloadFile(lockInfo, 0600) {
		root.Close()
		return denied
	}
	lock, err := root.OpenFile("jobs.lock", flags, 0600)
	if err != nil {
		root.Close()
		return denied
	}
	info, err = lock.Stat()
	if err != nil || !info.Mode().IsRegular() || !privateDownloadFile(info, 0600) || (lockInfo != nil && !os.SameFile(lockInfo, info)) {
		lock.Close()
		root.Close()
		return denied
	}
	if syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB) != nil {
		lock.Close()
		root.Close()
		return denied
	}
	raw, _ := json.Marshal(j.source.grant)
	identity, _ := json.Marshal([]string{j.account, j.source.grant.Approval})
	ledger := &downloadLedger{root: root, lock: lock, name: "job-" + downloadDigest(identity) + ".json", grant: downloadDigest(raw)}
	success := false
	defer func() {
		if !success {
			ledger.close()
		}
	}()
	recordInfo, err := root.Lstat(ledger.name)
	if errors.Is(err, os.ErrNotExist) {
		j.ledger = ledger
		success = true
		return nil
	}
	if err != nil || !recordInfo.Mode().IsRegular() || !privateDownloadFile(recordInfo, 0600) || recordInfo.Size() > 2048 {
		return denied
	}
	file, err := root.OpenFile(ledger.name, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return denied
	}
	defer file.Close()
	info, err = file.Stat()
	if err != nil || !os.SameFile(recordInfo, info) || !info.Mode().IsRegular() || !privateDownloadFile(info, 0600) || info.Size() > 2048 {
		return denied
	}
	raw, err = io.ReadAll(io.LimitReader(file, 2049))
	if err != nil || len(raw) > 2048 {
		return denied
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	if uniqueMediaJSON(decoder, 0) != nil {
		return denied
	}
	if _, err = decoder.Token(); err != io.EOF {
		return denied
	}
	var record downloadRecord
	decoder = json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	if decoder.Decode(&record) != nil || record.Version != 1 || record.Grant != ledger.grant ||
		!regexp.MustCompile(`^[a-f0-9]{64}$`).MatchString(record.Key) ||
		!regexp.MustCompile(`^download_[a-f0-9]{32}$`).MatchString(record.Job) {
		return denied
	}
	switch record.State {
	case "queued", "ready":
		record.State = "interrupted"
	case "interrupted", "released", "expired", "revoked", "failed":
	default:
		return denied
	}
	if ledger.save(record) != nil {
		return denied
	}
	j.id, j.key, j.state = record.Job, record.Key, record.State
	j.ledger = ledger
	success = true
	return nil
}
func (j *DownloadJobs) persist() error {
	if j.ledger == nil || j.id == "" {
		return nil
	}
	return j.ledger.save(downloadRecord{Version: 1, Grant: j.ledger.grant, Key: j.key, Job: j.id, State: j.state})
}
