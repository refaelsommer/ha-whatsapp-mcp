"""Offline one-message write policy; no network adapter or live startup wiring.

Backend preflight must check current upstream send permission, recipient eligibility,
resolved identity and quoted message ownership without sending. send_text must
retain upstream authorization checks. Neither method may log payloads/credentials.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re
import threading
from types import MappingProxyType

from read_policy import utc
from send_ledger import identifier


class WriteDenied(ValueError):
    pass


@dataclass(frozen=True, repr=False)
class WriteGrant:
    account_id: str
    approval_id: str
    chat_ref: str
    canonical_jid: str
    text: str
    reply_to: str
    starts_at: str
    expires_at: str
    enabled: bool = False

    def __post_init__(self):
        try:
            identifier(self.account_id)
            identifier(self.approval_id)
            identifier(self.reply_to)
            if not isinstance(self.chat_ref, str) or not 1 <= len(self.chat_ref) <= 128:
                raise ValueError()
            if not isinstance(self.canonical_jid, str) or not re.fullmatch(
                    r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us|lid)', self.canonical_jid):
                raise ValueError()
            if not isinstance(self.text, str) or not self.text.startswith('🤖') or not 1 <= len(self.text.encode('utf-8')) <= 2048:
                raise ValueError()
            if type(self.enabled) is not bool or not 0 < (utc(self.expires_at)-utc(self.starts_at)).total_seconds() <= 3600:
                raise ValueError()
        except (ValueError, TypeError):
            raise WriteDenied('Invalid write grant') from None

    def fingerprint(self):
        # Bind approval to its exact account, destination, content, quote and window.
        values = [self.account_id, self.approval_id, self.chat_ref, self.canonical_jid,
                  self.text, self.reply_to, self.starts_at, self.expires_at]
        return hashlib.sha256(json.dumps(values, ensure_ascii=False,
            separators=(',', ':')).encode('utf-8')).hexdigest()


@dataclass(frozen=True, repr=False)
class WriteBinding:
    grant: WriteGrant
    backend: object = field(repr=False)


class WriteGateway:
    def __init__(self, ledger, bindings=(), clock=None):
        registry = {}
        for binding in bindings:
            if binding.grant.account_id in registry:
                raise WriteDenied('Duplicate account binding')
            registry[binding.grant.account_id] = binding
        self._bindings = MappingProxyType(registry)
        self._locks = {account: threading.RLock() for account in registry}
        self._ledger = ledger
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _active(self, grant):
        return grant.enabled and utc(grant.starts_at) <= self._clock() < utc(grant.expires_at)

    def _binding(self, account):
        if not isinstance(account, str) or account not in self._bindings:
            raise WriteDenied('Write scope unavailable')
        return self._bindings[account]

    def catalog(self, account):
        binding = self._bindings.get(account)
        if binding is None:
            return []
        result = [{'name': 'approved_text_status',
            'description': 'Read account-scoped send status, including unknown outcomes. Never resend an unknown outcome.',
            'inputSchema': {'type': 'object', 'properties': {'job_id': {'type':'string', 'maxLength':128}},
                'required':['job_id'], 'additionalProperties':False},
            'annotations': {'readOnlyHint':True, 'destructiveHint':False, 'idempotentHint':True, 'openWorldHint':False}}]
        if self._active(binding.grant):
            result.append({'name':'approved_text_send',
                'description':'Queue the one exact owner-approved text and recipient. Retries must use the same key. No arbitrary text or recipient input.',
                'inputSchema': {'type':'object', 'properties': {
                    'approval_id':{'type':'string','enum':[binding.grant.approval_id]},
                    'idempotency_key':{'type':'string','pattern':'^[A-Za-z0-9_-]{1,128}$'}},
                    'required':['approval_id','idempotency_key'], 'additionalProperties':False},
                'annotations': {'readOnlyHint':False, 'destructiveHint':False, 'idempotentHint':True, 'openWorldHint':True}})
        return result

    def call(self, account, tool, args):
        binding = self._binding(account)
        grant = binding.grant
        try:
            if tool == 'approved_text_status':
                if not isinstance(args, dict) or set(args) != {'job_id'}:
                    raise ValueError()
                return self._ledger.status(account, args['job_id'])
            if tool != 'approved_text_send' or not self._active(grant):
                raise ValueError()
            if not isinstance(args, dict) or set(args) != {'approval_id','idempotency_key'} or args['approval_id'] != grant.approval_id:
                raise ValueError()
            return self._ledger.reserve(account, grant.approval_id,
                args['idempotency_key'], grant.fingerprint())
        except Exception:
            raise WriteDenied('Write request denied') from None

    def accounts(self):
        return tuple(self._bindings)

    def pending(self, account):
        grant = self._binding(account).grant
        return self._ledger.pending(account, grant.fingerprint())

    def execute(self, account, job_id, should_stop=lambda: False):
        """Internal worker entry, never a caller-controlled MCP tool.

        Returns promptly for duplicate/terminal jobs. No automatic send retries.
        An unavailable ledger fails closed; dispatch evidence must survive rollback.
        """
        binding = self._binding(account)
        grant = binding.grant
        with self._locks[account]:
            state = self._ledger.status(account, job_id)
            if state['state'] != 'queued':
                return state
            if should_stop():
                return state
            if not self._active(grant):
                return self._ledger.finish(account, job_id, 'expired' if self._clock() >= utc(grant.expires_at) else 'cancelled')
            try:
                evidence = binding.backend.preflight(chat_ref=grant.chat_ref,
                    canonical_jid=grant.canonical_jid, reply_to=grant.reply_to)
                if not isinstance(evidence, dict) or any(evidence.get(k) != v for k, v in {
                    'jid':grant.canonical_jid, 'reply_chat_jid':grant.canonical_jid,
                    'reply_id':grant.reply_to}.items()) or evidence.get('allow_send') is not True or evidence.get('recipient_allowed') is not True:
                    raise ValueError()
            except Exception:
                return self._ledger.finish(account, job_id, 'failed_before_dispatch')
            if not self._active(grant):
                return self._ledger.finish(account, job_id, 'expired')
            if should_stop():
                return self._ledger.status(account, job_id)
            # claim validates the fingerprint; changed configuration cannot send
            # a queued intent from an older policy/recipient/window.
            if not self._ledger.claim(account, job_id, grant.fingerprint()):
                return self._ledger.status(account, job_id)
            try:
                result = binding.backend.send_text(recipient=grant.canonical_jid,
                    text=grant.text, reply_to=grant.reply_to)
                if not isinstance(result, dict) or set(result) != {'message_id'}:
                    raise ValueError()
                identifier(result['message_id'])
            except Exception:
                return self._ledger.finish(account, job_id, 'unknown_outcome')
            # If receipt persistence fails, leave dispatching for recovery; never
            # claim a definite failure or automatically call send_text again.
            return self._ledger.finish(account, job_id, 'succeeded', result['message_id'])
