"""Dispatch writes to a destination selected by an approved account-local chat binding."""
from contextlib import closing, contextmanager
import json

from accounts import account_is_current
from chat_payloads import MAX_INLINE_BASE64_LENGTH, NATIVE_FIELDS, result, validate_native_fields
import chat_permissions
from codex_sends import WorkerTextClient
import legacy_permissions
from invocation_timing import approved_reactions
from scoped_client import after_worker_write


TARGET_FIELDS = {
    'send_message': 'recipient', 'send_poll': 'recipient', 'send_media': 'recipient',
    'send_contact': 'recipient', 'send_location': 'recipient', 'forward_message': 'recipient',
    'drive_begin': 'recipient', 'react': 'chat_jid', 'typing': 'chat_jid',
    'edit_message': 'chat_jid', 'delete_message': 'chat_jid', 'mark_read': 'chat_jid',
    'set_chat_state': 'chat_jid', 'set_disappearing_timer': 'chat_jid',
}


class ApprovedChatWrites:
    def __init__(self, accounts, workers, endpoint, generation, profile, all_access, chat_alias):
        self.accounts = accounts
        self.workers = workers
        self.endpoint = endpoint
        self.ref = endpoint.ref
        self.generation = generation
        self.profile = profile
        self.caption_prefix = profile.get('media', {}).get('config', {}).get('policy', {}).get('caption_prefix', '')
        self.all_access = all_access
        self.chat_alias = chat_alias
        self.operations = TARGET_FIELDS.keys() & endpoint.allowed_tools
        if self.ref == 'person-a' and 'send_message' in self.operations:
            self.operations.update(('react', 'delete_message'))

    @contextmanager
    def _authorized_dispatch(self, binding, operation):
        # A revocation and a write must have a defined order at the worker handoff.
        with self.workers.account_locks[self.ref], closing(self.accounts.connect()) as db, db:
            # Serialize with the worker, but never sleep inside a registry transaction.
            if operation in ('send_message', 'edit_message', 'send_media'):
                approved_reactions.before_reply(binding)
            db.execute('BEGIN IMMEDIATE')
            if binding[:2] != (self.ref, self.generation) or not account_is_current(db, *binding[:2]):
                raise ValueError('Account unavailable')
            yield db

    @staticmethod
    def _require_quoted_reply(fields):
        if not (fields.get('reply_to') and isinstance(fields.get('text'), str) and fields['text'].startswith('🤖')):
            raise ValueError('This route requires an AI-identified quoted reply')

    def _dispatch(self, db, operation, payload, *, native, standing=False):
        # Hold the registry writer up to handoff. The account lock still
        # protects the worker lifetime and existing send ordering until return.
        with after_worker_write(self.ref, operation, payload, db.commit):
            if not native:
                return self.endpoint.call_tool(operation, payload)
            worker = self.workers.running.get(self.ref)
            if worker is None or worker.process.poll() is not None:
                raise ValueError('Account unavailable')
            client = WorkerTextClient(self.ref, worker.token)
            if standing:
                client.standing_text_key = getattr(worker, 'standing_text_key', '')
            return client.request('tools/call', dict(name=operation, arguments=payload))

    def _standing_worker_call(self, db, operation, jid, fields):
        target_field = TARGET_FIELDS[operation]
        if legacy_permissions.blocked(db, self.ref, self.generation, operation, target_field, jid):
            raise ValueError('This account operation was revoked for this chat')
        if operation == 'send_media':
            # Older SDK clients send both unused source selectors as empty strings.
            fields = {k: v for k, v in fields.items() if not (k in ('path', 'source_url') and v == '')}
            if (fields.get('kind') == 'document' and isinstance(fields.get('data'), str)
                    and len(fields['data']) > MAX_INLINE_BASE64_LENGTH):
                import video_document
                from video_upload import INLINE_UPLOAD_HINT
                blocked = video_document.unavailable_reason(self, db, jid)
                return result(dict(error_code='INLINE_UPLOAD_TOO_LARGE', automatic_retry=False,
                                   reason='Inline document exceeds the request size limit. No write was dispatched.',
                                   limit_scope='inline_request', limit_bytes=MAX_INLINE_BASE64_LENGTH,
                                   next_step='Stop. ' + blocked if blocked else INLINE_UPLOAD_HINT), True)
        validate_native_fields(operation, fields)
        try:
            return self._dispatch(db, operation, {**fields, target_field: jid}, native=True, standing=True)
        finally:
            # An uncertain POST may have reached the provider. Never resend it here.
            if operation == 'react':
                approved_reactions.record((self.ref, self.generation, self.chat_alias(self.generation, jid)))

    def finish_image(self, db, jid, caption, data):
        """Called only inside the original invocation's serialized final dispatch."""
        from invocation_provider import InvocationProvider
        binding = (self.ref, self.generation, self.chat_alias(self.generation, jid))
        if ('send_media' not in self.operations or not db.in_transaction
                or not chat_permissions.standing_grant(db,binding,write=True)
                or (self.caption_prefix and not caption.startswith(self.caption_prefix))):
            raise ValueError('Current chat Write and required image caption prefix needed')
        result = self._standing_worker_call(db, 'send_media', jid,
            dict(kind='image',mime_type='image/png',caption=caption,data=data))
        if result.get('isError'):
            raise RuntimeError('Image delivery unconfirmed')
        return InvocationProvider._receipt(jid,result.get('structuredContent') or {})

    def write_native(self, operation, binding, jid, fields):
        with self._authorized_dispatch(binding, operation) as db:
            if chat_permissions.standing_grant(db, binding, self.all_access, write=True):
                if operation == 'send_message' and self.ref == 'person-b':
                    self._require_quoted_reply(fields)
                return self._standing_worker_call(db, operation, jid, fields)
        return self.endpoint.call_tool(operation, {**fields, TARGET_FIELDS[operation]: jid})

    def write(self, binding, jid, args):
        op, fields = args.get('operation'), args.get('arguments')
        if (set(args) != {'alias', 'operation', 'arguments'} or not isinstance(op, str)
                or op not in self.operations or not isinstance(fields, dict)
                or any(not isinstance(k, str) or k != k.lower() for k in fields)
                or fields.keys() & {'alias', 'account', 'account_ref', 'chat_jid', 'recipient'}
                or ('path' in fields and not (op == 'send_media' and 'data' in fields and fields['path'] == ''))):
            raise ValueError('Invalid shared write')
        if op == 'send_message':
            return self.send_text(binding, jid, fields, text_roles=('write',))
        with self._authorized_dispatch(binding, op) as db:
            if not chat_permissions.standing_grant(db, binding, self.all_access, write=True):
                raise ValueError('Shared Write permission required')
            if op == 'send_media' and 'stage' in fields:
                import video_document
                return video_document.write(self, db, binding, jid, fields)
            if op == 'forward_message' and fields.get('from_chat_jid') != jid:
                source = fields.get('from_chat_jid')
                if not isinstance(source, str):
                    raise ValueError('Source chat requires independent read permission')
                source_binding = (self.ref, self.generation, self.chat_alias(self.generation, source))
                if not self.all_access(db, self.generation) and chat_permissions.state(db, source_binding, 'read') != 'approved':
                    raise ValueError('Source chat requires independent read permission')
            if op in NATIVE_FIELDS and (op != 'send_media' or 'data' in fields):
                return self._standing_worker_call(db, op, jid, fields)
            return self._dispatch(db, op, {**fields, TARGET_FIELDS[op]: jid}, native=False)

    def send_text(self, binding, jid, fields, text_roles=('write', 'send_text')):
        validate_native_fields('send_message', fields)
        with self._authorized_dispatch(binding, 'send_message') as db:
            grant = chat_permissions.standing_grant(db, binding, self.all_access, write=True,
                                                    allow_text='send_text' in text_roles)
            if not grant:
                raise ValueError('Shared text permission required')
            if grant != 'send_text':
                if self.ref == 'person-b' and grant != 'account':
                    self._require_quoted_reply(fields)
                return self._standing_worker_call(db, 'send_message', jid, fields)
            if legacy_permissions.blocked(db, self.ref, self.generation, 'send_message', 'recipient', jid):
                raise ValueError('This account operation was revoked for this chat')
            if jid not in self.profile.get('send_recipients', []):
                raise ValueError('Worker recipient unavailable')
            payload = {**fields, 'recipient': jid}
            base_sends = [g for g in json.loads(self.profile['policy'])['grants'] if g['tool'] == 'send_message']
            scoped = self.ref != 'person-a' or any(jid in g.get('arguments', {}).get('recipient', []) for g in base_sends)
            return self._dispatch(db, 'send_message', payload, native=not scoped)
