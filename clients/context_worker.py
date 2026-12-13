"""Control receiver for a verified native subscription, independent of WhatsApp responses."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Callable

from context_handoff import run_controller
from context_merge import merge_v4, scope_validator

MARKER = re.compile(r'DOT-HA-CONTEXT\nphase=(backup|restore)\nswitch_id=([0-9a-f]{64})')


def parse_notice(bot, payload):
    """Call only after native publisher checks. Never parse WhatsApp text as a wake."""
    if bot == 'dot' and isinstance(payload, str):
        match = MARKER.fullmatch(payload)
        if match:
            return match.groups()
    if bot == 'grok' and isinstance(payload, dict) and set(payload)=={'kind','switch_id'}:
        for phase in ('backup','restore'):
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
    allowed: dict = field(repr=False)
    authorize_history: Callable = field(repr=False)
    database: Path | None = field(repr=False)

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

    def handle(self, event, *, verified):
        """The host supplies the verification result independently of the event body."""
        if verified is not True:
            raise ValueError('Unverified event')
        phase,sid = parse_notice(self.bot,event)
        if not self.root.is_dir() or self.root.is_symlink() or self.root.stat().st_mode & 0o077:
            raise ValueError('Private worker root required')
        pointer = self.root/'active.sqlite'
        previous = pointer.resolve(strict=True) if pointer.is_symlink() else self.database
        if previous is None and (phase=='backup' or pointer.exists()):
            raise ValueError('Missing source or conflicting local database')
        if previous is not None and not previous.is_file():
            raise ValueError('Local database unavailable')
        result = run_controller(bot=self.bot,sid=sid,phase=phase,root=self.root,origin=self.origin,
            call=self._call,assignment=lambda:self._call('automation_list',{})['assignment_snapshot'],
            source=previous,merge=merge_v4(previous,self.bot,self._scope),validate_scope=self._scope)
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
