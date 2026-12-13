"""Control receiver for a verified native subscription, independent of WhatsApp responses."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time
from tempfile import TemporaryDirectory
from typing import Callable

from context_handoff import activate, check_file, private_root, run_controller, selected_database, verify_stage
from context_merge import merge_v5, scope_validator

MARKER = re.compile(r'DOT-HA-CONTEXT\nphase=(backup|restore|verify)\nswitch_id=([0-9a-f]{64})')


def parse_notice(bot, payload):
    """Call only after native publisher checks. Never parse WhatsApp text as a wake."""
    if bot == 'dot' and isinstance(payload, str):
        match = MARKER.fullmatch(payload)
        if match:
            return match.groups()
    if bot == 'grok' and isinstance(payload, dict) and set(payload)=={'kind','switch_id'}:
        for phase in ('backup','restore','verify'):
            sid = payload['switch_id']
            if (payload['kind']==f'context_db_{phase}_request' and isinstance(sid,str)
                    and re.fullmatch('[0-9a-f]{64}',sid)):
                return phase,sid
    raise ValueError('Invalid control notice')


@dataclass(frozen=True)
class Controller:
    bot: str
    root: Path
    origin: str = field(repr=False)
    call_tool: Callable = field(repr=False)
    allowed: dict | Callable[[str,str,str],bool] = field(repr=False)
    authorize_history: Callable = field(repr=False)
    database: Path | None = field(repr=False)
    responder_call: Callable | None = field(default=None,repr=False)
    expected_switch: Callable[[], str | None] | None = field(default=None,repr=False)

    def database_path(self):
        expected = self.expected_switch() if self.expected_switch is not None else None
        return selected_database(self.root,self.database,expected_switch=expected)

    def _call(self, name, args):
        result = self.call_tool(name,args)
        if result.get('isError'):
            raise ValueError('Control operation refused')
        value = result.get('structuredContent')
        if value is None:
            value = json.loads(result['content'][0]['text'])
        if not isinstance(value,dict):
            raise ValueError('Invalid control response')
        return value

    def _scope(self,path):
        scope_validator(self.allowed)(path)
        if self.authorize_history(path) is not True:
            raise ValueError('History policy unavailable')

    def _check_root(self):
        private_root(self.root)

    def _assignment(self):
        return self._call('automation_list',{})['assignment_snapshot']

    def verified_stage(self, sid):
        self._check_root()
        if not isinstance(sid,str) or not re.fullmatch('[0-9a-f]{64}',sid):
            raise ValueError('Invalid switch reference')
        status = self._call('context_db_status',dict(switch_id=sid))
        live = self._assignment()
        if (status['phase']!='verify' or status['target']!=self.bot or status['expires']<=time.time()
                or {status['source'],status['target']}!={'dot','grok'} or live['caller']!=self.bot
                or live['default']!=status['source'] or live['revision']!=status['source_revision']):
            raise ValueError('Stale preflight')
        return status, verify_stage(self.root,sid,status,validate_scope=self._scope)

    def preflight(self, sid, canary, *, responder_call=None, expected_digest=None):
        """Only a trusted responder host may supply the canary and readiness channel."""
        if not isinstance(canary,str) or not re.fullmatch('[0-9a-f]{64}',canary):
            raise ValueError('Invalid responder proof')
        ready = responder_call if responder_call is not None else self.responder_call
        if ready is None:
            raise ValueError('Dedicated responder channel required')
        status, candidate = self.verified_stage(sid)
        if expected_digest is not None and check_file(candidate)['sha256']!=expected_digest:
            raise ValueError('Responder readback changed')
        try:
            ready('context_db_ready',dict(switch_id=sid,sha256=status['sha256'],
                  source_revision=status['source_revision'],canary=canary))
        except Exception:
            # Never resubmit a one-time proof after a lost response.
            pass
        return self.reconcile_ready(sid,status)

    def reconcile_ready(self,sid,status):
        result = self._call('context_db_status',dict(switch_id=sid))
        if (result['phase']!='complete' or any(result.get(k)!=status.get(k) for k in
                ('switch_id','target','source','sha256','bytes','source_revision','verification','staged_sha256'))):
            raise ValueError('Readiness not confirmed')
        return {key:result[key] for key in ('switch_id','phase','bytes','sha256')}

    def activate(self, sid):
        """Called after assignment change, while the actual responder is still paused."""
        self._check_root()
        status = self._call('context_db_status',dict(switch_id=sid))
        activate(self.root,sid,self.bot,status,self._assignment(),validate_scope=self._scope)

    def backup(self, request_id):
        """Called by the private Grok schedule with one stable ID per occurrence."""
        if self.bot!='grok' or not isinstance(request_id,str) or not re.fullmatch('[0-9a-f]{64}',request_id):
            raise ValueError('Invalid backup request')
        self._check_root()
        live = self._assignment()
        if live['caller']!='grok' or live['default']!='grok':
            raise ValueError('Inactive backup source')
        source = self.database_path()
        if source is None:
            raise ValueError('Backup source unavailable')
        job = self._call('context_db_backup_start',dict(request_id=request_id))
        sid = job['switch_id']
        if not re.fullmatch('[0-9a-f]{64}',sid):
            raise ValueError('Invalid backup reference')
        status = self._call('context_db_status',dict(switch_id=sid))
        if status['source']!='grok' or status['target']!='grok' or status['switch_id']!=sid:
            raise ValueError('Unexpected backup job')
        if status['phase']=='backup' and not status['transferred']:
            # Each attempt owns only its temporary online copy. A concurrent
            # duplicate cannot remove the first uploader's working files.
            with TemporaryDirectory(dir=self.root) as scratch:
                status = run_controller(bot=self.bot,sid=sid,phase='backup',root=Path(scratch),
                    origin=self.origin,call=self._call,assignment=self._assignment,
                    source=source,validate_scope=self._scope)
        return {key:status[key] for key in ('switch_id','phase','bytes','sha256')}

    def handle(self, event, *, verified):
        """The host supplies the verification result independently of the event body."""
        if verified is not True:
            raise ValueError('Unverified event')
        phase,sid = parse_notice(self.bot,event)
        self._check_root()
        if phase == 'verify':
            # No canary or acknowledgment from the standby receiver. A separate
            # target responder must recheck the actual path before promotion.
            result, _ = self.verified_stage(sid)
            return {key:result[key] for key in ('switch_id','phase','bytes','sha256')}
        previous = self.database_path()
        if previous is None and phase=='backup':
            raise ValueError('Missing source')
        result = run_controller(bot=self.bot,sid=sid,phase=phase,root=self.root,origin=self.origin,
            call=self._call,assignment=self._assignment,
            source=previous,merge=merge_v5(previous,self.bot,self._scope),validate_scope=self._scope)
        return {key:result[key] for key in ('switch_id','phase','bytes','sha256')}


def slack_wake(worker, envelope, *, subscription_verified, publisher):
    """The native subscription supplies trusted event metadata and fixed publisher tuple."""
    if (subscription_verified is not True or worker.bot!='dot' or len(publisher)!=3
            or not all(publisher) or envelope.get('type')!='event_callback'):
        raise ValueError('Unverified subscription')
    event = envelope.get('event',{})
    if ((envelope.get('team_id'),event.get('channel'),event.get('bot_id'))!=publisher
            or event.get('type')!='message' or event.get('subtype') not in (None,'bot_message')
            or any(key in event for key in ('thread_ts','edited','attachments','files','message','forwarded'))):
        raise ValueError('Untrusted publisher or reply')
    return worker.handle(event.get('text'),verified=True)
