"""Trusted worker adapter. Instantiate with local configuration, never a chat-supplied origin or path."""
from contextlib import closing
from functools import lru_cache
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
SCHEMA_VERSION = 5
READABLE_SCHEMAS = (4, SCHEMA_VERSION)


class HistoryScopeError(ValueError):
    """A known policy refusal. Keep all account and chat data private."""


@lru_cache(maxsize=1)
def _snapshot_layout():
    """Derive importer requirements from trusted local DDL, never from an upload."""
    with closing(sqlite3.connect(':memory:')) as reference:
        reference.executescript(Path(__file__).with_name('context_v5.sql').read_text())
        tables = frozenset(row[0] for row in reference.execute(
            "SELECT name FROM sqlite_schema WHERE type='table'"))
        fields = {table:frozenset(row[1] for row in reference.execute(f'PRAGMA table_xinfo({table})'))
                  for table in ('schema_meta','chats','turns','dedupe_refs','dropped_counts')}
        return tables,fields


def _verify_layout(db,version):
    allowed,fields = _snapshot_layout()
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    if tables - allowed - {'sqlite_stat1','sqlite_stat4'}:
        raise ValueError('Unexpected context table')
    for table,expected in fields.items():
        if version==4 and table=='turns':
            expected = expected - {'role','reply_to_event_ref'}
        actual = {row[1] for row in db.execute(f'PRAGMA table_xinfo({table})') if not row[6]}
        if actual!=expected:
            raise ValueError('Unsupported context columns')


def snapshot_version(db):
    """A legacy file must not hide role data behind a v4 version stamp."""
    versions = db.execute("SELECT value FROM schema_meta WHERE key IN ('version','schema_version')").fetchall()
    if len(versions) != 1 or versions[0][0] not in tuple(map(str, READABLE_SCHEMAS)):
        raise ValueError('Invalid context version')
    version = int(versions[0][0])
    _verify_layout(db,version)
    if version == SCHEMA_VERSION and db.execute("""
        SELECT 1 FROM turns WHERE role IS NULL OR role NOT IN ('user','assistant')
           OR (role='user' AND reply_to_event_ref IS NOT NULL)
           OR (role='assistant' AND (typeof(reply_to_event_ref)!='text'
               OR length(CAST(reply_to_event_ref AS BLOB))!=32 OR length(reply_to_event_ref)!=32
               OR reply_to_event_ref GLOB '*[^0-9a-f]*' OR reply_to_event_ref=event_ref
               OR requester_name IS NOT NULL OR is_recall_question!=0))
           LIMIT 1""").fetchone():
        raise ValueError('Invalid context role or reply link')
    if version == SCHEMA_VERSION:
        verify_reply_targets(db)
    return version


def verify_reply_targets(db):
    # A trigger may have expired, but any remaining parent must be a request in the same lane.
    if db.execute("""
        SELECT 1 FROM turns r JOIN turns t ON r.account=t.account
            AND r.chat_id=t.chat_id AND r.reply_to_event_ref=t.event_ref
        WHERE r.role='assistant' AND (t.role!='user' OR t.caller_kind!=r.caller_kind)
        LIMIT 1""").fetchone():
        raise ValueError('Mismatched reply target')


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
                or db.execute("SELECT 1 FROM sqlite_schema WHERE type='view' LIMIT 1").fetchone()):
            raise ValueError('Invalid context database')
        version = snapshot_version(db)
    return dict(sha256=digest.hexdigest(), bytes=path.stat().st_size, schema_version=version)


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
                or grant['expires'] <= time.time() or grant['schema_version'] not in READABLE_SCHEMAS or not self._token):
            raise ValueError('Invalid grant')
        if upload:
            online_backup(source,self.file)
            proof = check_file(self.file)
            if proof['schema_version'] > grant['schema_version']:
                raise ValueError('Server cannot preserve this context version')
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


def verify_stage(root, sid, status, *, validate_scope):
    """Reopen a staged candidate and bind it to the transfer manifest before use."""
    if not re.fullmatch('[0-9a-f]{64}',sid) or status['switch_id']!=sid:
        raise ValueError('Invalid staged reference')
    folder = Path(root)/sid
    candidate = folder/'ready.sqlite'
    snapshot = folder/'snapshot.sqlite'
    digest = folder/'ready.sha256'
    if any(path.is_symlink() for path in (folder,candidate,snapshot,digest)):
        raise ValueError('Invalid stage location')
    manifest = check_file(snapshot)
    actual = check_file(candidate)['sha256']
    if (actual != digest.read_text()
            or (status.get('verification')=='grok_mcp' and actual!=status.get('staged_sha256'))
            or manifest['sha256'] != status['sha256'] or manifest['bytes'] != status['bytes']
            or manifest['schema_version'] != status.get('schema_version',manifest['schema_version'])):
        raise ValueError('Staged file changed')
    validate_scope(candidate)
    return candidate


def private_root(root):
    root = Path(root)
    if not root.is_dir() or root.is_symlink() or root.stat().st_mode & 0o077:
        raise ValueError('Private worker root required')
    return root.resolve(strict=True)


def _switch_record(path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('Invalid selection record')
    if not path.exists():
        return None
    sid = path.read_text()
    if not re.fullmatch('[0-9a-f]{64}',sid):
        raise ValueError('Invalid selection record')
    return sid


def selected_database(root, original=None, *, expected_switch=None):
    """Resolve on every open, including after restart. Never create a missing DB."""
    root = private_root(root)
    active = root/'active.sqlite'
    sid = _switch_record(root/'active.switch')
    expected = _switch_record(root/'committed.switch')
    if sid!=expected or (expected_switch is not None and expected_switch!=sid):
        raise ValueError('Committed selection mismatch')
    if sid is not None:
        folder = root/sid
        path = folder/'ready.sqlite'
        if folder.is_symlink() or not active.is_symlink() or os.readlink(active)!=str(path.absolute()):
            raise ValueError('Selection mismatch')
    elif active.is_symlink() or active.exists():
        raise ValueError('Unverified selection')
    elif original is None:
        return None  # A first restore may have no prior database.
    else:
        path = Path(original)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Database unavailable')
    return path.resolve(strict=True)


def _select(root, target, sid):
    """Writers must be quiesced. Interrupted updates leave mismatched selections unusable."""
    pointer = root/('.next-'+secrets.token_hex(8))
    marker = root/('.switch-'+secrets.token_hex(8))
    directory = os.open(root,os.O_RDONLY)
    try:
        if target is None:
            (root/'active.sqlite').unlink(missing_ok=True)
        else:
            pointer.symlink_to(target)
            os.replace(pointer,root/'active.sqlite')
        os.fsync(directory)
        for record in ('active.switch','committed.switch'):
            if sid is None:
                (root/record).unlink(missing_ok=True)
            else:
                with marker.open('x') as out:
                    out.write(sid)
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(marker,root/record)
            os.fsync(directory)
    finally:
        os.close(directory)
        pointer.unlink(missing_ok=True)
        marker.unlink(missing_ok=True)


def activate(root, sid, bot, status, assignment, *, validate_scope):
    """Resolve only authenticated current HA readbacks before the native activation."""
    if (not re.fullmatch('[0-9a-f]{64}',sid) or bot not in ('grok','dot')
            or status['switch_id']!=sid or status['phase']!='complete' or status['target']!=bot
            or assignment['default']!=bot or assignment['caller']!=bot
            or assignment['revision']!=status['source_revision']+1):
        raise ValueError('Stale assignment')
    root = private_root(root)
    candidate = verify_stage(root, sid, status, validate_scope=validate_scope)
    active = root/'active.sqlite'
    if active.exists() and not active.is_symlink():
        raise ValueError('Active database must be a pointer')
    previous = os.readlink(active) if active.is_symlink() else None
    prior_sid = _switch_record(root/'committed.switch')
    if prior_sid is not None or _switch_record(root/'active.switch') is not None:
        selected_database(root)
    if prior_sid==sid:
        return  # The stage and selection were both reverified.
    try:
        _select(root,candidate.absolute(),sid)
        selected = selected_database(root)
        if selected!=candidate.resolve() or check_file(selected)['sha256']!=(candidate.parent/'ready.sha256').read_text():
            raise ValueError('Selected database changed')
        validate_scope(selected)
    except Exception:
        _select(root,previous,prior_sid)
        raise


def run_controller(*, bot, sid, phase, root, origin, call, assignment, validate_scope,
                   source=None, merge=None):
    """Handle a verified private wake. Only the caller's trusted local config supplies callbacks."""
    reference = dict(switch_id=sid)
    def status():
        return call('context_db_status',reference)

    def verify(state):
        standalone = phase=="backup" and state["source"]==state["target"]==bot=="grok"
        live = assignment()
        role = 'source' if phase=='backup' else 'target'
        if (phase not in ('backup','restore') or state['switch_id']!=sid
                or state['phase']!=phase or state[role]!=bot or state['expires']<=time.time()
                or (not standalone and {state['source'],state['target']}!={'dot','grok'}) or live['caller']!=bot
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
            if bot=='grok' and initial.get('verification')=='grok_mcp':
                proof['staged_sha256'] = check_file(worker.folder/'ready.sqlite')['sha256']
        # A GET can reach the client just before the server commits its last block.
        for _ in range(10):
            latest = status()
            verify(latest)
            if latest['transferred']:
                break
            time.sleep(.05)
        if not latest['transferred'] or any(latest[k]!=proof[k] for k in ('sha256','bytes')):
            raise ValueError('Transfer not confirmed')
    except HistoryScopeError:
        # A local scope check failed before completion. Never transmit identifiers.
        try:
            call('context_db_failed',dict(reference,reason='scope_review'))
        except Exception:
            pass
        result = status()
        if result.get('phase')=='failed' and result.get('reason')=='scope_review':
            raise HistoryScopeError('Review backup scope') from None
        raise ValueError('Reconcile job status') from None
    except Exception:
        # The server may have committed the last block before a connection
        # dropped. Reconcile without issuing a second transfer or abort.
        try:
            result = status()
        except Exception:
            result = {}
        if result.get('phase')=='failed' and result.get('reason')=='scope_review':
            raise HistoryScopeError('Review backup scope') from None
        raise ValueError('Transfer uncertain. Reconcile job status.') from None
    # Never repeat an ambiguous completion. Resolve the authoritative phase instead.
    try:
        call('context_db_'+phase+'_complete',proof)
    except Exception:
        pass
    result = status()
    expected = ('restore','verify','complete') if phase=='backup' else ('verify','complete')
    if initial['source']==initial['target']:
        expected = ('backed_up',)
    if (result['phase'] not in expected or result['switch_id'] != sid
            or any(result[k]!=initial[k] for k in ('source','target','source_revision'))
            or any(result[k]!=proof[k] for k in ('sha256','bytes'))
            or result.get('schema_version',proof['schema_version']) != proof['schema_version']):
        raise ValueError('Handoff not confirmed')
    if phase=='restore' and initial.get('verification')=='grok_mcp':
        if result.get('verification')!='grok_mcp' or result.get('staged_sha256')!=proof['staged_sha256']:
            raise ValueError('Unconfirmed restore digest')
        # Selection belongs to the assignment handler after independent pinning.
        return result
    if phase=='restore' and result['phase']=='complete':
        activate(root,sid,bot,result,assignment(),validate_scope=validate_scope)
    return result
