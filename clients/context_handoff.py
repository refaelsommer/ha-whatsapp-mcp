"""Trusted worker adapter. Instantiate with local configuration, never a chat-supplied origin or path."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit
import os
import re
import secrets
import sqlite3
import time

BLOCK = 256 * 1024
LIMIT = 200 * 1024 * 1024


def online_backup(source, destination):
    """Include committed WAL pages without copying an active database file."""
    if destination.exists() or destination.is_symlink():
        raise ValueError('Destination already exists')
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro', uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst, pages=256)


def check_file(path):
    if not 0 < path.stat().st_size <= LIMIT:
        raise ValueError('Invalid snapshot size')
    digest = sha256()
    with path.open('rb') as file:
        while block := file.read(BLOCK):
            digest.update(block)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?immutable=1&mode=ro', uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        if (db.execute('PRAGMA quick_check(1)').fetchone() != ('ok',)
                or not db.execute("SELECT 1 FROM schema_meta WHERE key IN ('version','schema_version') AND value='4'").fetchone()):
            raise ValueError('Invalid context database')
    return dict(sha256=digest.hexdigest(), bytes=path.stat().st_size, schema_version=4)


class Handoff:
    """One private worker per event. No transfer credential in MCP, arguments or receipts."""
    def __init__(self, root, origin, sid, phase):
        site = urlsplit(origin)
        if (site.scheme != 'https' or not site.hostname or site.username is not None
                or site.path not in ('','/') or site.fragment or site.query
                or phase not in ('backup','restore') or not re.fullmatch('[0-9a-f]{64}',sid)):
            raise ValueError('Invalid handoff settings')
        self.host, self.port = site.hostname, site.port
        self.sid, self.phase = sid, phase
        self.folder = Path(root)/sid
        self.folder.mkdir(mode=0o700)
        self.file = self.folder/'snapshot.sqlite'
        self._token = secrets.token_hex(32)

    def challenge(self):
        value = sha256(f'{self.sid}:{self.phase}:{self._token}'.encode()).hexdigest()
        return dict(switch_id=self.sid,challenge=value)

    def exchange(self, grant, *, source=None, validate_scope):
        """Return only the completion fields. The caller supplies a trusted scope validator."""
        upload = self.phase=='backup'
        method = 'PUT' if upload else 'GET'
        if (grant['phase'] != self.phase or grant['method'] != method or grant['path']!='/context-db'
                or grant['expires'] <= time.time() or grant['schema_version']!=4 or not self._token):
            raise ValueError('Invalid grant')
        if upload:
            online_backup(source,self.file)
            proof = check_file(self.file)
            validate_scope(self.file)
        token, self._token = self._token, None
        headers = {'Authorization':'Bearer '+token}
        with closing(HTTPSConnection(self.host,self.port,timeout=15)) as conn:
            if upload:
                headers['Content-Length']=str(proof['bytes'])
                with self.file.open('rb') as file:
                    conn.request(method,'/context-db',file,headers)
            else:
                conn.request(method,'/context-db',headers=headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise ValueError('Transfer refused')
                if not upload:
                    if not 0 < grant['bytes'] <= LIMIT or response.length != grant['bytes']:
                        raise ValueError('Unexpected response size')
                    with self.file.open('xb') as file:
                        while block := response.read(BLOCK):
                            file.write(block)
                        file.flush()
                        os.fsync(file.fileno())
                    proof = check_file(self.file)
                    if any(proof[k]!=grant[k] for k in proof):
                        raise ValueError('Invalid restore digest')
                    validate_scope(self.file)
        return dict(switch_id=self.sid,**proof)

    def stage(self, proof, *, merge, validate_scope):
        """Build a separate candidate. Never overwrite either bot's running database."""
        if self.phase!='restore' or proof != dict(switch_id=self.sid,**check_file(self.file)):
            raise ValueError('Invalid staging request')
        candidate = self.folder/'ready.sqlite'
        merge(self.file,candidate)
        ready = check_file(candidate)
        validate_scope(candidate)
        with (self.folder/'ready.sha256').open('x') as digest:
            digest.write(ready['sha256'])
            digest.flush()
            os.fsync(digest.fileno())
        with candidate.open('rb') as file:
            os.fsync(file.fileno())
        directory = os.open(self.folder,os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return dict(proof,integrity_ok=True)


def successor(previous, exported_digest):
    """Create a merge callback for a single writer with an unchanged standby replica."""
    def stage(incoming, candidate):
        if candidate.exists():
            raise ValueError('Already staged')
        if previous is not None:
            # A locally diverged history needs explicit schema-specific reconciliation.
            # Copying only the authoritative successor preserves all deletions.
            if not exported_digest:
                raise ValueError('Unknown standby history')
            baseline = candidate.with_name('baseline.sqlite')
            try:
                online_backup(previous,baseline)
                if check_file(baseline)['sha256'] != exported_digest:
                    raise ValueError('Standby history changed')
            finally:
                baseline.unlink(missing_ok=True)
        online_backup(incoming,candidate)
    return stage


def activate(root, sid, bot, status, assignment, *, validate_scope):
    """Resolve only authenticated current HA readbacks before the native activation."""
    if (not re.fullmatch('[0-9a-f]{64}',sid) or bot not in ('grok','dot')
            or status['switch_id']!=sid or status['phase']!='complete' or status['target']!=bot
            or assignment['default']!=bot or assignment['caller']!=bot
            or assignment['revision']!=status['source_revision']+1):
        raise ValueError('Stale assignment')
    root = Path(root)
    candidate = root/sid/'ready.sqlite'
    if (root/'active.sqlite').is_symlink() and (root/'active.sqlite').resolve()==candidate.resolve():
        validate_scope(candidate)
        return
    if (check_file(candidate)['sha256'] != (root/sid/'ready.sha256').read_text()
            or check_file(root/sid/'snapshot.sqlite')['sha256'] != status['sha256']):
        raise ValueError('Staged file changed')
    validate_scope(candidate)
    pointer = root/('.next-'+secrets.token_hex(8))
    try:
        pointer.symlink_to(candidate.resolve())
        os.replace(pointer,root/'active.sqlite')
        directory = os.open(root,os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        pointer.unlink(missing_ok=True)


def run_controller(*, bot, sid, phase, root, origin, call, assignment, validate_scope,
                   source=None, merge=None):
    """Handle a verified private wake. Only the caller's trusted local config supplies callbacks."""
    reference = dict(switch_id=sid)
    def status():
        return call('context_db_status',reference)

    def verify(state):
        live = assignment()
        role = 'source' if phase=='backup' else 'target'
        if (phase not in ('backup','restore') or state['switch_id']!=sid
                or state['phase']!=phase or state[role]!=bot or state['expires']<=time.time()
                or {state['source'],state['target']}!={'dot','grok'} or live['caller']!=bot
                or live['default']!=state['source'] or live['revision']!=state['source_revision']):
            raise ValueError('Stale handoff')

    initial = status()
    verify(initial)
    if initial['transferred']:
        raise ValueError('Reconcile the previous attempt')
    worker = Handoff(root,origin,sid,phase)
    grant = call('context_db_transfer',worker.challenge())
    try:
        if grant['source_bot']!=initial['source'] or grant['expires']!=initial['expires']:
            raise ValueError('Mismatched grant')
        proof = worker.exchange(grant,source=source,validate_scope=validate_scope)
        if phase=='restore':
            proof = worker.stage(proof,merge=merge,validate_scope=validate_scope)
        # A GET can reach the client just before the server commits its last block.
        for _ in range(10):
            latest = status()
            verify(latest)
            if latest['transferred']:
                break
            time.sleep(.05)
        if not latest['transferred'] or any(latest[k]!=proof[k] for k in ('sha256','bytes')):
            raise ValueError('Transfer not confirmed')
    except Exception:
        # This stage has not attempted completion. A stale failure is fenced by HA.
        try:
            call('context_db_failed',reference)
        except Exception:
            pass
        raise ValueError('Local transfer or verification failed') from None
    # Never repeat an ambiguous completion. Resolve the authoritative phase instead.
    try:
        call('context_db_'+phase+'_complete',proof)
    except Exception:
        pass
    result = status()
    expected = ('restore','complete') if phase=='backup' else ('complete',)
    if result['phase'] not in expected or result['sha256']!=proof['sha256']:
        raise ValueError('Handoff not confirmed')
    if phase=='restore':
        activate(root,sid,bot,result,assignment(),validate_scope=validate_scope)
    return result
