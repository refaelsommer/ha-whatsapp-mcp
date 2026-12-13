"""Private, responder-host-only verification. Never mount this reader in the controller."""
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPSConnection
import json
import sqlite3
from pathlib import Path
import re
from secrets import token_hex
from typing import Callable
from urllib.parse import urlsplit

from context_handoff import check_file, verify_stage

MAX_RESPONSE_BYTES = 16 * 1024
TIMEOUT_SECONDS = 15
TOKEN = re.compile('[A-Za-z0-9_-]{43,128}')
DIGEST = re.compile('[a-f0-9]{64}')


def frozen_digest(path):
    # SQLite immutable reads ignore the WAL. The paused candidate must be standalone.
    for suffix in ('-wal', '-journal'):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.is_symlink() or (sidecar.exists() and sidecar.stat().st_size):
            raise ValueError('Mutable selection')
    return check_file(path)['sha256']


@dataclass(frozen=True)
class ResponderVerifier:
    """Supply all bindings from the trusted host, never from a wake or tool arguments."""
    origin: str = field(repr=False)
    credential: Callable[[], str] | None = field(repr=False)
    readback: Callable[[Path], str] = field(repr=False)

    def _exchange(self, token, method, args):
        site = urlsplit(self.origin)
        if (site.scheme != 'https' or not site.hostname or site.username is not None
                or site.path not in ('','/') or site.query or site.fragment
                or method not in ('context_db_preflight','context_db_ready')):
            raise ValueError('Invalid verification route')
        request_id = token_hex(16)
        body = json.dumps(dict(jsonrpc='2.0', id=request_id, method='tools/call',
                               params=dict(name=method, arguments=args)))
        with closing(HTTPSConnection(site.hostname,site.port,timeout=TIMEOUT_SECONDS)) as conn:
            conn.request('POST','/mcp',body,{'Content-Type':'application/json','Authorization':'Bearer '+token})
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError('Reader unavailable')
            data = response.read(MAX_RESPONSE_BYTES+1)
        if len(data)>MAX_RESPONSE_BYTES:
            raise ValueError('Invalid reader response')
        rpc = json.loads(data)
        if (rpc.get('id')!=request_id or rpc.get('jsonrpc')!='2.0' or 'error' in rpc
                or rpc['result'].get('isError')):
            raise ValueError('Reader refused verification')
        return rpc['result']['structuredContent']

    def verify(self, worker, sid):
        """Run only from the actual standby responder's trusted verification entry point."""
        try:
            return self._verify(worker,sid)
        except Exception:
            # Never include upstream errors, credentials, file paths or proof material.
            raise ValueError('Responder readiness not confirmed; check the current switch') from None

    def _verify(self,worker,sid):
        if worker.bot!='grok' or worker.origin!=self.origin:
            raise ValueError('Incorrect responder')
        status, candidate = worker.verified_stage(sid)
        digest = frozen_digest(candidate)
        if self.readback(candidate)!=digest or frozen_digest(candidate)!=digest:
            raise ValueError('Responder opened a different database')
        if self.credential is None:
            if (status.get('verification')!='grok_mcp' or status['staged_sha256']!=digest
                    or worker._assignment()['direct_responder']!='dot'):
                raise ValueError('Unverified restore mode')
            with closing(sqlite3.connect(candidate.as_uri()+'?mode=ro',uri=True)) as db:
                db.execute('PRAGMA trusted_schema=OFF')
                if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                    raise ValueError('Invalid staged copy')
            if frozen_digest(candidate)!=digest:
                raise ValueError('Stage changed')
            args = {k:status[k] for k in ('switch_id','source_revision','sha256','staged_sha256')}
            try:
                worker._call('context_db_grok_ready',dict(args,reopened=True,integrity_ok=True))
            except Exception:
                # A lost response can mean the assignment already committed.
                pass
            return worker.reconcile_ready(sid,status)
        token = self.credential()
        if not TOKEN.fullmatch(token):
            raise ValueError('Private credential required')
        def exchange(method,args):
            return self._exchange(token,method,args)
        proof = exchange('context_db_preflight',dict(switch_id=sid))
        if (any(proof[k]!=status[k] for k in ('switch_id','source_revision','sha256'))
                or not DIGEST.fullmatch(proof['canary'])):
            raise ValueError('Mismatched proof')
        return worker.preflight(sid,proof['canary'],responder_call=exchange,expected_digest=digest)

    def confirm_selection(self, worker, sid, expected_digest):
        """Cold responder check before native enablement. Never acknowledge here."""
        try:
            return self._confirm_selection(worker, sid, expected_digest)
        except Exception:
            raise ValueError('Responder selection not confirmed; keep traffic fenced') from None

    def _confirm_selection(self, worker, sid, expected_digest):
        if (worker.bot != 'grok' or worker.origin != self.origin or not DIGEST.fullmatch(sid)
                or not DIGEST.fullmatch(expected_digest) or worker.expected_switch is None):
            raise ValueError('Untrusted responder binding')
        worker._check_root()

        def current_selection():
            status = worker._call('context_db_status', dict(switch_id=sid))
            live = worker._assignment()
            pending = live['pending_context_activation']
            fields = ('switch_id','source','target','source_revision','sha256','bytes')
            if self.credential is None:
                if status.get('verification')!='grok_mcp' or status['staged_sha256']!=expected_digest:
                    raise ValueError('Wrong return receipt')
                fields += ('verification','staged_sha256')
            if (status['phase'] != 'complete' or status['switch_id'] != sid
                    or status['source'] != 'dot' or status['target'] != 'grok'
                    or any(live[key] != 'grok' for key in ('caller','default','direct_responder'))
                    or live['revision'] != status['source_revision'] + 1
                    or any(pending[key] != status[key] for key in fields)
                    or worker.expected_switch() != sid):
                raise ValueError('Inactive selection')
            path = worker.database_path()
            candidate = verify_stage(worker.root, sid, status, validate_scope=worker._scope)
            if path.resolve(strict=True) != candidate.resolve(strict=True):
                raise ValueError('Different selection')
            if frozen_digest(path) != expected_digest:
                raise ValueError('Selection changed')
            return path, live, tuple(status[key] for key in fields)

        before = current_selection()
        if self.readback(before[0]) != expected_digest or current_selection() != before:
            raise ValueError('Cold readback changed')
        return dict(switch_id=sid, revision=before[1]['revision'], readback_verified=True)
