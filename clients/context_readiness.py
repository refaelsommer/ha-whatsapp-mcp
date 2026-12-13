"""Private, responder-host-only verification. Never mount this reader in the controller."""
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
from secrets import token_hex
from typing import Callable
from urllib.parse import urlsplit

from context_handoff import check_file

MAX_RESPONSE_BYTES = 16 * 1024
TIMEOUT_SECONDS = 15
TOKEN = re.compile('[A-Za-z0-9_-]{43,128}')
DIGEST = re.compile('[a-f0-9]{64}')


@dataclass(frozen=True)
class ResponderVerifier:
    """Supply all bindings from the trusted host, never from a wake or tool arguments."""
    origin: str = field(repr=False)
    credential: Callable[[], str] = field(repr=False)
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
        digest = check_file(candidate)['sha256']
        if self.readback(candidate)!=digest:
            raise ValueError('Responder opened a different database')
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
