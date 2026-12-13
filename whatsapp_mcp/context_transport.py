"""Private binary transfer adapter. No HTTP reads or writes inside a registry transaction."""
from contextlib import closing
import hashlib
import os
import re
import secrets
import sqlite3
import stat

from backup_files import open_regular_backup, stream_digest, sync_directory
from context_handoff import BLOCK, LIMIT, HistoryScopeError
from context_repository import current, stop
from runtime_config import CONTEXT_IO_TIMEOUT_SECONDS, CONTEXT_PROGRESS_BYTES


def file_stamp(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns


class ContextTransport:
    def upload_stamp(self, sid):
        """Identify the exact regular file checked before committing the slot."""
        try:
            info = (self.sync.root / sid).lstat()
        except OSError:
            return None
        if stat.S_ISREG(info.st_mode):
            return file_stamp(info)

    def verify_upload(self, snapshot):
        """Rehash outside the registry write lock so cancellation stays responsive."""
        sid = snapshot['sid']
        try:
            with open_regular_backup(self.sync.root / sid) as stream:
                info = os.fstat(stream.fileno())
                if info.st_size==snapshot['bytes'] and stream_digest(stream)==snapshot['digest']:
                    return file_stamp(info)
        except (OSError,ValueError):
            return None

    def __init__(self, sync, verify_snapshot, ticket_pattern, scope_review):
        self.sync = sync
        self.verify_snapshot = verify_snapshot
        self.ticket_pattern = ticket_pattern
        self.scope_review = scope_review

    def stream(self,h):
        """No network IO under the registry lock. Cancel invalidates the next block."""
        auth = h.headers.get('Authorization','')
        if not auth.startswith('Bearer ') or h.headers.get('Origin') or h.headers.get('Transfer-Encoding'):
            raise ValueError('Denied')
        if not re.fullmatch(self.ticket_pattern,auth[7:]):
            raise ValueError('Denied')
        upload = h.command=='PUT'
        with closing(self.sync.accounts.connect()) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                row = db.execute('SELECT sid,phase,ticket FROM context_switch WHERE ticket IS NOT NULL').fetchone()
                if not row:
                    raise ValueError('Denied')
                sid,phase,ticket = row
                proof = hashlib.sha256(f'{sid}:{phase}:{auth[7:]}'.encode()).hexdigest()
                if not secrets.compare_digest(proof,ticket):
                    raise ValueError('Denied')
                s = self.sync.check(db,sid)
                if upload != (s['phase']=='backup'):
                    raise ValueError('Wrong direction')
                db.execute("UPDATE context_switch SET ticket=NULL,transferred=-1 WHERE sid=?",(sid,))
            try:
                self._copy(h,db,s,upload)
            except (KeyError,TypeError,ValueError,OSError,sqlite3.Error) as exc:
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    if current(db).get('sid')==sid:
                        stop(db,self.scope_review if isinstance(exc,HistoryScopeError) else 'Transfer failed')
                self.sync.cleanup_needed = True
                raise ValueError('Transfer failed') from None

    def _copy(self,h,db,s,upload):
        sid = s['sid']
        path = self.sync.root / sid
        size = int(h.headers['Content-Length'] or '0') if upload else s['bytes']
        if not 0 < size <= LIMIT:
            raise ValueError('Invalid size')
        h.connection.settimeout(CONTEXT_IO_TIMEOUT_SECONDS)
        sha = hashlib.sha256()
        with path.open('xb' if upload else 'rb') as file:
            if not upload:
                h.stream_started = True
                h.send_response(200)
                h.send_header('Cache-Control','no-store')
                h.send_header('Content-Type','application/octet-stream')
                h.send_header('Content-Length',str(size))
                h.end_headers()
            remaining = size
            while remaining:
                self.sync.check(db,sid)
                data = (h.rfile if upload else file).read(min(remaining,BLOCK))
                if not data:
                    raise ValueError('Short transfer')
                if upload and remaining==size and not data.startswith(b'SQLite format 3\0'):
                    raise ValueError('Invalid SQLite')
                sha.update(data)
                (file if upload else h.wfile).write(data)
                remaining -= len(data)
                if not remaining or (size-remaining) % CONTEXT_PROGRESS_BYTES==0:
                    with db:
                        if not db.execute("""UPDATE context_switch SET bytes=?,progress=?,updated=unixepoch()
                            WHERE sid=? AND transferred=-1 AND phase=?""",(size,size-remaining,sid,s['phase'])).rowcount:
                            raise ValueError('Stopped')
            if upload:
                file.flush()
                os.fsync(file.fileno())
        if upload:
            version = self.verify_snapshot(path)
            if self.sync.service:
                self.sync.service.validate(path)
            sync_directory(self.sync.root)
        with db:
            db.execute('BEGIN IMMEDIATE')
            self.sync.check(db,sid)
            if not upload and sha.hexdigest()!=s['digest']:
                stop(db,'Checksum mismatch')
                return
            if upload:
                db.execute('INSERT INTO context_evidence(sid,version) VALUES(?,?)',(sid,version))
            db.execute('UPDATE context_switch SET transferred=1,bytes=?,digest=?,updated=unixepoch()',
                       (size,sha.hexdigest()))
        if upload:
            h.respond(200,dict(bytes=size,sha256=sha.hexdigest()))
