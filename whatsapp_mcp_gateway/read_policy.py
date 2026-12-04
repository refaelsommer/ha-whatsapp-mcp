"""Offline read authorization boundary. No network, credentials or startup wiring.

A future authenticated adapter must implement resolve(ref) and recent(**query).
It must enforce byte/time limits before decoding upstream responses. This module
adds policy and semantic validation; it does not make an untrusted adapter safe.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import re
from types import MappingProxyType


class ReadDenied(ValueError):
    pass


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', value):
        raise ReadDenied('Expected whole-second UTC timestamp')
    try:
        return datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except ValueError:
        raise ReadDenied('Invalid timestamp') from None


@dataclass(frozen=True, repr=False)
class ReadScope:
    account_id: str
    chat_ref: str
    canonical_jid: str
    since: str
    until: str
    expires_at: str
    enabled: bool = False

    def __post_init__(self):
        if not all(isinstance(x, str) and x and len(x) <= 128 for x in
                   (self.account_id, self.chat_ref, self.canonical_jid)):
            raise ReadDenied('Invalid scope identity')
        start, end = utc(self.since), utc(self.until)
        if not 0 < (end-start).total_seconds() <= 3600:
            raise ReadDenied('Scope must cover at most one hour')
        utc(self.expires_at)
        if type(self.enabled) is not bool:
            raise ReadDenied('Invalid enabled flag')


@dataclass(frozen=True, repr=False)
class Binding:
    scope: ReadScope
    backend: object = field(repr=False)


class ReadGateway:
    """Immutable, server-selected account bindings; empty by default."""
    def __init__(self, bindings=(), clock=None):
        registry = {}
        for binding in bindings:
            key = binding.scope.account_id
            if key in registry:
                raise ReadDenied('Duplicate account binding')
            registry[key] = binding
        self._bindings = MappingProxyType(registry)
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def catalog(self, account):
        binding = self._bindings.get(account)
        if binding is None or not binding.scope.enabled or self._clock() >= utc(binding.scope.expires_at):
            return []
        reference = {'type': 'string', 'enum': [binding.scope.chat_ref]}
        tools = []
        for name in ('approved_chat_identity', 'approved_chat_messages'):
            properties = {'chat_ref': reference}
            required = ['chat_ref']
            if name == 'approved_chat_messages':
                properties.update(since={'type': 'string', 'description': 'Whole-second UTC timestamp within approved interval'},
                                  until={'type': 'string', 'description': 'Exclusive whole-second UTC timestamp within approved interval'},
                                  limit={'type': 'integer', 'minimum': 1, 'maximum': 20, 'default': 5})
                required += ['since', 'until']
            tools.append({'name': name,
                'description': 'Read only the explicitly approved chat. No write permission. Approval expires; account routing is server controlled.',
                'inputSchema': {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False},
                'annotations': {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}})
        return tools

    def _authorize(self, account, name, args):
        if not isinstance(account, str) or account not in self._bindings:
            raise ReadDenied('Read scope unavailable')
        binding = self._bindings[account]
        scope = binding.scope
        if not scope.enabled or self._clock() >= utc(scope.expires_at):
            raise ReadDenied('Read scope unavailable')
        if name not in ('approved_chat_identity', 'approved_chat_messages'):
            raise ReadDenied('Tool unavailable')
        required = {'chat_ref'} if name == 'approved_chat_identity' else {'chat_ref', 'since', 'until'}
        allowed = required if name == 'approved_chat_identity' else required | {'limit'}
        if not isinstance(args, dict) or not required <= set(args) or set(args)-allowed:
            raise ReadDenied('Invalid read arguments')
        if args['chat_ref'] != scope.chat_ref:
            raise ReadDenied('Read scope unavailable')
        if name == 'approved_chat_messages':
            start, end = utc(args['since']), utc(args['until'])
            limit = args.get('limit', 5)
            if not utc(scope.since) <= start < end <= utc(scope.until):
                raise ReadDenied('Read interval outside approved scope')
            if type(limit) is not int or not 1 <= limit <= 20:
                raise ReadDenied('Read limit must be 1 to 20')
        return binding

    def call(self, account, name, args):
        binding = self._authorize(account, name, args)
        scope = binding.scope
        try:
            # Resolve only the already approved reference, never arbitrary input.
            identity = binding.backend.resolve(scope.chat_ref)
            if (not isinstance(identity, dict) or identity.get('jid') != scope.canonical_jid
                    or not isinstance(identity.get('name', ''), str)
                    or len(identity.get('name', '')) > 256):
                raise ReadDenied('Approved chat identity changed or unavailable')
            # Recheck expiry after a potentially slow identity lookup.
            self._authorize(account, name, args)
            if name == 'approved_chat_identity':
                return {'account_id': account, 'chat_ref': scope.chat_ref,
                        'name': identity.get('name', ''), 'write_access': False}
            limit = args.get('limit', 5)
            result = binding.backend.recent(chat_jid=scope.canonical_jid,
                since=args['since'], until=args['until'], limit=limit, include_from_me=True)
            self._authorize(account, name, args)
            return self._messages(scope, args, result, limit)
        except ReadDenied:
            raise
        except Exception:
            # Never echo upstream errors containing tokens, URLs or message bodies.
            raise ReadDenied('Approved read failed') from None

    def _messages(self, scope, args, result, limit):
        if not isinstance(result, dict) or len(json.dumps(result).encode()) > 65536:
            raise ReadDenied('Invalid or oversized upstream response')
        chats = result.get('chats')
        if not isinstance(chats, list) or len(chats) > 1 or type(result.get('truncated')) is not bool:
            raise ReadDenied('Invalid upstream response')
        messages = []
        if chats:
            chat = chats[0]
            if not isinstance(chat, dict) or chat.get('jid') != scope.canonical_jid or not isinstance(chat.get('messages'), list):
                raise ReadDenied('Upstream identity mismatch')
            messages = chat['messages']
        if len(messages) > limit or type(result.get('total')) is not int or result['total'] != len(messages):
            raise ReadDenied('Invalid upstream message count')
        output, seen = [], set()
        for msg in messages:
            if not isinstance(msg, dict) or msg.get('chat_jid') != scope.canonical_jid:
                raise ReadDenied('Upstream identity mismatch')
            stamp = utc(msg.get('timestamp'))
            if not utc(args['since']) <= stamp < utc(args['until']):
                raise ReadDenied('Upstream message outside approved interval')
            identifier = msg.get('id')
            if not isinstance(identifier, str) or not 1 <= len(identifier) <= 128 or identifier in seen:
                raise ReadDenied('Invalid upstream message identity')
            seen.add(identifier)
            text = msg.get('text', '')
            if not isinstance(text, str) or len(text.encode()) > 8192 or type(msg.get('from_me')) is not bool:
                raise ReadDenied('Invalid or oversized upstream message')
            # Deliberately omit raw JIDs, contacts, media links and unknown fields.
            output.append({'id': identifier, 'timestamp': msg['timestamp'],
                           'text': text, 'from_me': msg['from_me']})
        output.sort(key=lambda message: message['timestamp'])
        return {'account_id': scope.account_id, 'chat_ref': scope.chat_ref,
                'messages': output, 'truncated': result['truncated'], 'write_access': False}
