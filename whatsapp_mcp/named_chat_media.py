"""Serve media for an approved chat while allowing concurrent permission changes."""
from contextlib import closing

from accounts import account_is_current
from chat_payloads import MAX_MESSAGE_ID_LENGTH, result
import chat_permissions
from codex_sends import WorkerTextClient
import legacy_permissions
from named_chat_catalog import CHAT_MEDIA


class ApprovedMediaReads:
    def __init__(self, accounts, workers, ref, generation, all_access, archive):
        self.accounts = accounts
        self.workers = workers
        self.ref = ref
        self.generation = generation
        self.all_access = all_access
        self.archive = archive

    def _authorized_worker(self, binding, jid, operation, field, expected=None):
        with self.workers.lock, closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            if binding[:2] != (self.ref, self.generation) or not account_is_current(db, *binding[:2]):
                raise ValueError('Account unavailable')
            if not self.all_access(db, self.generation) and not any(
                    chat_permissions.state(db, binding, role) == 'approved' for role in ('read', 'write')):
                return None
            if legacy_permissions.blocked(db, self.ref, self.generation, operation, field, jid):
                return None
            worker = self.workers.running.get(self.ref)
            if worker is None or (expected is not None and worker is not expected) or worker.process.poll() is not None:
                raise ValueError('Account unavailable')
            return worker

    def read(self, name, args, binding, jid):
        attachment = name == CHAT_MEDIA
        if attachment:
            mid = args.get('message_id')
            output = args.get('audio_output', 'native')
            if (set(args) - {'alias', 'message_id', 'audio_output'} or not isinstance(mid, str)
                    or not 1 <= len(mid) <= MAX_MESSAGE_ID_LENGTH or output not in ('native', 'base64')):
                raise ValueError('Invalid attachment request')
            operation, field = 'get_media', 'chat_jid'
            visibility = dict(operation='attachment_visible', jid=jid, message_id=mid)
        else:
            preview = args.get('preview', False)
            if set(args) - {'alias', 'preview'} or type(preview) is not bool:
                raise ValueError('Invalid profile picture request')
            operation, field = 'get_profile_picture', 'jid'

        worker = self._authorized_worker(binding, jid, operation, field)
        if worker is None:
            return result(dict(error_code='READ_NOT_GRANTED'), True)
        client = WorkerTextClient(self.ref, worker.token)
        if attachment:
            if not self.archive(visibility):
                return result(dict(error_code='ATTACHMENT_UNAVAILABLE'), True)
            if self._authorized_worker(binding, jid, operation, field, expected=worker) is None:
                return result(dict(error_code='READ_NOT_GRANTED'), True)
            endpoint = client.endpoint(self.ref, {operation})
            response = endpoint.call_tool(operation, dict(chat_jid=jid, message_id=mid, audio_output=output))
            if not self.archive(visibility):
                return result(dict(error_code='ATTACHMENT_UNAVAILABLE'), True)
        else:
            response = client.request('tools/call', dict(name=operation, arguments=dict(jid=jid, preview=preview)))

        if self._authorized_worker(binding, jid, operation, field, expected=worker) is None:
            return result(dict(error_code='READ_NOT_GRANTED'), True)
        return response
