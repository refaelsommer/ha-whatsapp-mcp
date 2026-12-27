"""Invocation-only access to an account's own named chats, including paired phones."""
from contextlib import closing
import re
import time

from accounts import account_is_current
import archive_client
from chat_alias import ALIAS, CHAT, alias_for_chat
from chat_payloads import result, validate_native_fields
import chat_permissions
from chat_registration import blocked_read
from cloud_catalog import AccountEndpoint, all_chats_binding, cross_account_call
from invocation_provider import MESSAGE_ID
import legacy_permissions
from named_chat_writes import ApprovedChatWrites
from tool_failures import failure


MAX_PAGE = 50
RESOLVE = 'resolve_chat_by_name'
READ = 'list_messages'
SEND = 'send_message'


class OwnerChatAdapter:
    """The caller supplies a mandatory invocation or scheduled-action guard."""

    def __init__(self, accounts, workers, ref, generation, profile, guard):
        self.accounts = accounts
        self.workers = workers
        self.ref = ref
        self.generation = generation
        self.token = profile['token']
        self.guard = guard
        # Internal native text dispatch only. No catalog registration or scoped fallback.
        endpoint = AccountEndpoint(ref, frozenset({SEND}), None, None)
        self.writer = ApprovedChatWrites(accounts, workers, endpoint, generation, profile, None,
                                         lambda gen, jid: alias_for_chat(self.token, ref, gen, jid))

    def alias(self, jid):
        if not isinstance(jid, str) or not CHAT.fullmatch(jid):
            raise ValueError('Invalid chat identity')
        return alias_for_chat(self.token, self.ref, self.generation, jid)

    def _binding(self, alias):
        if not isinstance(alias, str) or not re.fullmatch(ALIAS, alias):
            raise ValueError('Invalid chat alias')
        return self.ref, self.generation, alias

    def _current(self, db):
        if (cross_account_call.get() or all_chats_binding.get() is not None
                or not account_is_current(db, self.ref, self.generation)):
            raise ValueError('Account unavailable')

    def _check(self, db, jid, operation):
        self._current(db)
        if self.guard(db, jid, operation) is False:
            raise ValueError('Invocation outside approved route')

    def _lookup(self, db, alias):
        row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                         self._binding(alias)).fetchone()
        if not row or alias != self.alias(row[0]):
            raise ValueError('Invalid chat alias')
        return row[0]

    def target(self, alias):
        """Resolve an already registered identity. Grants are checked under dispatch lock."""
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            self._current(db)
            return self._lookup(db, alias)

    def _register(self, db, binding, jid, label):
        db.execute('INSERT OR IGNORE INTO named_aliases VALUES(?,?,?,?)', (*binding, jid))
        if self._lookup(db, binding[2]) != jid:
            raise ValueError('Invalid chat alias')
        db.execute('INSERT OR IGNORE INTO named_read_labels VALUES(?,?,?,?)', (*binding, label))

    @staticmethod
    def _readable(db, binding, jid):
        return (chat_permissions.standing_grant(db, binding)
                and not blocked_read(db, binding, jid, READ))

    def resolve(self, name, chat_type):
        if (not isinstance(name, str) or not name.strip() or len(name) > 256
                or chat_type not in ('contact', 'group')):
            return failure('INVALID_ARGUMENT', 'Provide an exact name and contact or group type.')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN')
            self._check(db, None, RESOLVE)
        if chat_type == 'contact' and name.strip().casefold() == 'self':
            identity = archive_client.paired_identity(self.workers.storage, self.ref)
            matches = [identity] if identity else []
        elif CHAT.fullmatch(name):
            rows = archive_client.query(self.workers.storage, self.ref, dict(
                operation='list_approved', permitted_jids=[name], query='', limit=1))
            matches = [name] if len(rows) == 1 and rows[0].get('chat_jid') == name else []
        else:
            matches = archive_client.query(self.workers.storage, self.ref, dict(
                operation='resolve', name=name, chat_type=chat_type))
        missing = failure('NOT_FOUND', 'No unique approved chat matched the exact name and type.')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            jid = matches[0] if len(matches) == 1 else None
            self._check(db, jid, RESOLVE)
            if not jid or jid.endswith('@g.us') != (chat_type == 'group'):
                return missing
            alias = self.alias(jid)
            binding = self._binding(alias)
            if not self._readable(db, binding, jid):
                return missing
            self._register(db, binding, jid, name if name.isprintable() else alias)
            return result(dict(alias=alias))

    def read(self, alias, limit, before_cursor=None):
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE or (
                before_cursor is not None and (not isinstance(before_cursor, str)
                or not re.fullmatch(r'[0-9]{1,18}:[0-9]{1,18}', before_cursor))):
            return failure('INVALID_ARGUMENT', 'Use a limit from 1 to 50 and the returned cursor.')
        binding = self._binding(alias)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN')
            jid = self._lookup(db, alias)
            self._check(db, jid, READ)
            if not self._readable(db, binding, jid):
                return failure('READ_NOT_GRANTED', 'Standing Read or Write is required for this chat.')
        until = int(time.time())
        rows = archive_client.query(self.workers.storage, self.ref, dict(
            operation='read', jid=jid, since=0, until=until, limit=limit+1, cursor=before_cursor,
            paged=True, include_reactions=False))
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN')
            self._check(db, jid, READ)
            if self._lookup(db, alias) != jid or not self._readable(db, binding, jid):
                return failure('READ_NOT_GRANTED', 'Chat access changed during the read. Discard results.')
            cursor = rows[limit-1]['cursor'] if len(rows) > limit else None
            messages = [{k:v for k,v in row.items() if k != 'cursor'} for row in rows[:limit]]
            return result(dict(alias=alias, messages=messages, since=0, until=until, next_cursor=cursor))

    def check_send(self, db, alias, jid, text, reply_to=None):
        """Validate and bind a scheduled or immediate destination inside its transaction."""
        if not db.in_transaction:
            raise ValueError('Registry transaction required')
        binding = self._binding(alias)
        if alias != self.alias(jid):
            raise ValueError('Invalid chat alias')
        fields = dict(text=text)
        if reply_to is not None:
            if not isinstance(reply_to, str) or not MESSAGE_ID.fullmatch(reply_to):
                raise ValueError('Invalid quote message ID')
            fields['reply_to'] = reply_to
        validate_native_fields(SEND, fields)
        if self.ref == 'person-b':
            self.writer._require_quoted_reply(fields)
        if (not chat_permissions.standing_grant(db, binding, write=True)
                or legacy_permissions.blocked(db, *binding[:2], SEND, 'recipient', jid)):
            raise ValueError('Shared Write permission required')
        self._check(db, jid, SEND)
        self._register(db, binding, jid, alias)
        return fields

    def send(self, alias, text, reply_to=None):
        with self.writer._authorized_dispatch(self._binding(alias), SEND) as db:
            jid = self._lookup(db, alias)
            if not getattr(self.workers.running.get(self.ref), 'standing_text_key', ''):
                raise ValueError('Account unavailable')
            fields = self.check_send(db, alias, jid, text, reply_to)
            return self.writer._standing_worker_call(db, SEND, jid, fields)
