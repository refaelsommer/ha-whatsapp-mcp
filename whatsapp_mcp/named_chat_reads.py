"""Read an approved chat with short authorization checks around external I/O."""
from contextlib import closing
import re
import time

from accounts import account_is_current
from chat_alias import ALIAS
from chat_registration import blocked_read
from chat_payloads import MAX_MESSAGE_ID_LENGTH, image_result, result, validate_native_fields
import chat_permissions
from cloud_catalog import all_chats_binding, cross_account_call, requesting_only
from codex_sends import WorkerTextClient
import legacy_permissions
from audio_transfer import AudioTransfer, PAGE_BYTES
from responder_context import caller
import hashlib
from drive_jobs import MAX_DOCUMENT_BYTES
from named_chat_catalog import CHAT_MEDIA, DOCUMENT_COMPAT, REACTIONS
from video_preview import VideoJobs
from scoped_client import InlineMediaTooLarge, MAX_INLINE_AUDIO_BYTES, MAX_RESPONSE_BYTES, ReadInitializationError
from runtime_config import WORKER_POLL_SECONDS


def _direct_reader():
    return (caller.get() in ('dot', 'grok') and not cross_account_call.get()
            and not requesting_only.get() and all_chats_binding.get() is None)


def _media_limit(detail, kind, preview):
    """Return only scope-appropriate guidance after the final visibility check."""
    code = detail['error_code']
    inline = code == 'MEDIA_INLINE_TOO_LARGE'
    scope = 'inline_worker_response' if inline else 'video_preview' if preview else 'original_file'
    reason = ('The encoded worker response exceeded the inline attachment limit.' if inline else
              'This clip exceeds the video preview limit.' if preview else
              'The original file exceeds the total file limit.')
    step = 'Stop. Request a smaller file. Paging cannot increase the total file limit.'
    if inline or preview:
        step = 'Stop. Check the current reader scope and supported fields. Do not switch routes.'
        if not inline and detail.get('bytes', 0) > MAX_DOCUMENT_BYTES:
            step = 'Stop. This clip also exceeds the original file limit. Request a smaller file.'
        elif _direct_reader() and kind in ('document', 'audio', 'image', 'video'):
            step = (f'For an authorized original up to {MAX_DOCUMENT_BYTES} bytes, check the live schema of the '
                    f'same account’s {CHAT_MEDIA}. Keep the same alias and message_id. When supported, use '
                    'file_output=original alone and a private random 64-lowercase-hex transfer_key from the first '
                    'page onward. ')
            if kind == 'document':
                step += DOCUMENT_COMPAT + ' '
            elif kind == 'audio':
                step += 'For an authorized audio read, audio_output=base64 alone with paging also supports audio. '
            step += (f'Start at byte_offset=0 with byte_limit={PAGE_BYTES} or smaller. Follow next_byte_offset, '
                     'verify chunk_sha256, bytes and sha256. Stop on unsupported fields, denial, cancellation '
                     'or uncertainty. Never repeat the failed inline or preview request.')
    return result(dict(detail, reason=reason, next_step=step, automatic_retry=False,
                       limit_scope=scope, max_file_bytes=MAX_DOCUMENT_BYTES, max_page_bytes=PAGE_BYTES), True)


class ApprovedChatReads:
    def __init__(self, accounts, workers, ref, generation, all_access, archive, chat_alias):
        self.accounts = accounts
        self.workers = workers
        self.videos = VideoJobs()
        self.audio = AudioTransfer(getattr(workers, 'transfer_progress', None), ref, generation)
        self.ref = ref
        self.generation = generation
        self.all_access = all_access
        self.archive = archive
        self.chat_alias = chat_alias

    def _can_read(self, db, binding):
        return chat_permissions.standing_grant(db, binding, self.all_access) is not None

    def _reaction_source(self, target):
        with closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            if not account_is_current(db, self.ref, self.generation):
                return None, 'ACCOUNT_UNAVAILABLE'
            if re.fullmatch(ALIAS, target):
                alias = target
                row = db.execute('SELECT jid FROM named_aliases WHERE account=? AND generation=? AND alias=?',
                                 (self.ref, self.generation, alias)).fetchone()
                jid = row[0] if row else ''
            else:
                jid = target
                alias = self.chat_alias(self.generation, jid)
            binding = (self.ref, self.generation, alias)
            if (not legacy_permissions.CHAT.fullmatch(jid) or alias != self.chat_alias(self.generation, jid)
                    or legacy_permissions.blocked(db, self.ref, self.generation, REACTIONS, 'chat_jid', jid)
                    or not self._can_read(db, binding)):
                return None, 'READ_NOT_GRANTED'
            return jid, None

    def read_reactions(self, target, mid, limit):
        jid, error = self._reaction_source(target)
        if error:
            return result(dict(error_code=error), True)
        value = self.archive(dict(operation=REACTIONS, jid=jid, message_id=mid, limit=limit))
        current_jid, error = self._reaction_source(target)
        if error or current_jid != jid:
            return result(dict(error_code=error or 'READ_NOT_GRANTED'), True)
        return result(value, 'error_code' in value)

    def _authorized_worker(self, binding, jid, operation, field, expected=None, *, native=False):
        with self.workers.account_locks[self.ref], closing(self.accounts.connect()) as db:
            db.execute('BEGIN')
            if binding[:2] != (self.ref, self.generation) or not account_is_current(db, *binding[:2]):
                raise ValueError('Account unavailable')
            if not native and blocked_read(db, binding, jid, operation):
                return None
            if not self._can_read(db, binding):
                return None
            if legacy_permissions.blocked(db, self.ref, self.generation, operation, field, jid):
                if native:
                    raise ValueError('This account operation was revoked for this chat')
                return None
            worker = self.workers.running.get(self.ref)
            if worker is None or (expected is not None and worker is not expected) or worker.process.poll() is not None:
                raise ValueError('Account unavailable')
            return worker

    def read_native(self, operation, binding, jid, fields, scoped_call):
        worker = self._authorized_worker(binding, jid, operation, 'chat_jid', native=True)
        if worker is None:
            return scoped_call(operation, {**fields, 'chat_jid': jid})
        validate_native_fields(operation, fields)
        request = dict(name=operation, arguments={**fields, 'chat_jid': jid})
        for attempt in range(2):
            try:
                response = WorkerTextClient(self.ref, worker.token).request('tools/call', request)
                break
            except ReadInitializationError as exc:
                if attempt or exc.reason != 'refused':
                    return result(dict(error_code='WORKER_READ_UNAVAILABLE', failed_stage='initialize'), True)
                # Refused before HTTP. Never replay an operation or cross a worker replacement.
                time.sleep(WORKER_POLL_SECONDS)
                if self._authorized_worker(binding, jid, operation, 'chat_jid', expected=worker, native=True) is None:
                    return result(dict(error_code='READ_NOT_GRANTED'), True)
        if self._authorized_worker(binding, jid, operation, 'chat_jid', expected=worker, native=True) is None:
            return result(dict(error_code='READ_NOT_GRANTED'), True)
        return response

    def read_media(self, name, args, binding, jid):
        observations = []
        reservation = None
        attachment = name == CHAT_MEDIA
        if attachment:
            mid = args.get('message_id')
            output = args.get('audio_output', 'native')
            offset, limit = args.get('byte_offset', 0), args.get('byte_limit', PAGE_BYTES)
            legacy = 'byte_offset' not in args and 'byte_limit' not in args
            cancel = 'cancel' in args
            owner = None
            if 'transfer_key' in args or cancel:
                secret = args.get('transfer_key')
                if (not isinstance(secret,str) or not re.fullmatch('[0-9a-f]{64}', secret)
                        or cancel and (args['cancel'] is not True or set(args) != {'alias','message_id','transfer_key','cancel'})
                        or not cancel and not ('file_output' in args or 'video_output' in args
                                                or output in ('base64','video_audio') and not legacy)):
                    raise ValueError('Invalid attachment request')
                owner = (caller.get(), binding, hashlib.sha256(secret.encode()).digest())
            raw_file = 'file_output' in args
            # Old connectors expose both paging fields but lack file_output.
            # Never infer a document request from an inline read or an audio mode.
            document_pages = (set(args) == {'alias', 'message_id', 'byte_offset', 'byte_limit'}
                              and _direct_reader())
            parallel = args.get('parallel', False)
            window_id = args.get('window_id')
            if ('parallel' in args or 'window_id' in args) and (
                    not raw_file or type(parallel) is not bool or
                    (not parallel or not offset) and 'window_id' in args or
                    parallel and offset and (not isinstance(window_id, str) or not re.fullmatch('[a-f0-9]{32}', window_id))):
                raise ValueError('Invalid original file batch. Start with parallel=true at offset zero, then supply its window_id.')
            if raw_file and (args['file_output'] != 'original' or {'video_output','image_output','audio_output'} & args.keys()):
                raise ValueError('Invalid attachment request')
            original = 'video_output' in args
            if original and (args['video_output'] != 'original' or 'audio_output' in args or 'image_output' in args):
                raise ValueError('Invalid attachment request')
            image_only = 'image_output' in args
            if image_only and (args['image_output'] != 'base64' or 'audio_output' in args or not legacy):
                raise ValueError('Invalid attachment request')
            if (type(offset) is not int or not 0 <= offset < MAX_DOCUMENT_BYTES
                    or type(limit) is not int or not 1 <= limit <= PAGE_BYTES
                    or (not legacy and not original and not raw_file and not document_pages and output == 'native')
                    or set(args) - {'alias', 'message_id', 'audio_output', 'image_output', 'video_output', 'file_output', 'transfer_key', 'cancel', 'parallel', 'window_id', 'byte_offset', 'byte_limit'} or not isinstance(mid, str)
                    or not 1 <= len(mid) <= MAX_MESSAGE_ID_LENGTH or output not in ('native', 'base64', 'video_audio')):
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
            kind = self.archive(visibility)
            if not kind:
                return result(dict(error_code='ATTACHMENT_UNAVAILABLE'), True)
            if self._authorized_worker(binding, jid, operation, field, expected=worker) is None:
                return result(dict(error_code='READ_NOT_GRANTED'), True)
            if cancel:
                return self.audio.cancel_requested(worker, jid, mid, owner)
            if document_pages:
                if kind != 'document':
                    return result(dict(error_code='INVALID_ARGUMENT', automatic_retry=False,
                                       reason='Paging without an output mode is for WhatsApp documents only.',
                                       next_step='Stop. Check this account’s media schema and the attachment type.'), True)
                # Keep these pages separate from unkeyed or keyed explicit downloads,
                # and never let another responder continue the same transfer.
                owner = (caller.get(), binding, 'document_pages')
                raw_file = True
            if image_only and kind != 'image':
                return result(dict(error_code='IMAGE_FORMAT_UNSUPPORTED',
                                   reason='The selected attachment is not an image. Check the quoted message ID.'), True)
            # Older hosted catalogs only expose audio_output. Never interpret a
            # paged audio read as an image request.
            as_image = kind == 'image' and legacy and (image_only or output == 'base64')
            if raw_file:
                if kind not in ('video', 'document', 'image', 'audio'):
                    return result(dict(error_code='FILE_FORMAT_UNSUPPORTED', reason='Select a visible document, video, image or audio attachment.'), True)
                response = self.audio.read(worker, client, jid, mid, offset, limit, False, observations=observations, owner=owner, mode='file',
                                           parallel=parallel, window_id=window_id)
                if parallel:
                    reservation = response.get('structuredContent', {}).get('window_id')
            elif original:
                if kind not in ('video', 'document'):
                    return result(dict(error_code='VIDEO_FORMAT_UNSUPPORTED', reason='Select an MP4 video or MP4 document.'), True)
                response = self.audio.read(worker, client, jid, mid, offset, limit, False, observations=observations, owner=owner, mode='video')
            elif output == 'video_audio':
                if kind != 'video':
                    return result(dict(error_code='VIDEO_FORMAT_UNSUPPORTED'), True)
                response = self.audio.read(worker, client, jid, mid, offset, limit, False, observations=observations, owner=owner, mode='video_audio')
            elif output == 'base64' and not as_image:
                if kind not in ('audio', 'document'):
                    return result(dict(error_code='AUDIO_FORMAT_UNSUPPORTED'), True)
                response = self.audio.read(worker, client, jid, mid, offset, limit, legacy, observations=observations, owner=owner)
            elif kind == 'video':
                response = self.videos.read(worker, client, jid, mid)
            else:
                endpoint = client.endpoint(self.ref, {operation})
                try:
                    response = endpoint.call_tool(operation, dict(chat_jid=jid, message_id=mid, audio_output='native'))
                except InlineMediaTooLarge:
                    response = result(dict(error_code='MEDIA_INLINE_TOO_LARGE', limit_bytes=MAX_RESPONSE_BYTES), True)
            if as_image:
                response = image_result(response)
        else:
            client.standing_text_key = getattr(worker, 'standing_text_key', '')
            response = client.request('tools/call', dict(name=operation, arguments=dict(jid=jid, preview=preview)))

        allowed = released = False
        try:
            visible = not attachment or self.archive(visibility) == kind
            allowed = visible and self._authorized_worker(binding, jid, operation, field, expected=worker) is not None
        finally:
            if reservation:
                released = self.audio.release_page(reservation, offset, allowed)
            elif not allowed:
                for key, _, _ in observations:
                    self.audio.deny_page(key)
        if allowed and (reservation or observations):
            mode = 'file' if raw_file else 'video' if original else 'video_audio' if output == 'video_audio' else 'audio'
            stopped = self.audio.cancellation((jid, mid, mode), owner)
            if stopped:
                return stopped
            if reservation and not released:
                return result(dict(error_code='AUDIO_TRANSFER_EXPIRED', reason='Transfer expired. Discard partial output.'), True)
        if not allowed:
            code = 'READ_NOT_GRANTED' if visible else 'ATTACHMENT_UNAVAILABLE'
            if not reservation:
                return result(dict(error_code=code), True)
            return result(dict(error_code=code, reason='File access or visibility changed. Discard partial output.'), True)
        if attachment and response.get('isError'):
            detail = response.get('structuredContent', {})
            if detail.get('error_code') in ('MEDIA_INLINE_TOO_LARGE', 'VIDEO_TOO_LARGE', 'FILE_TOO_LARGE', 'AUDIO_TOO_LARGE'):
                preview = kind == 'video' and not raw_file and not original and output == 'native'
                if output != 'video_audio':
                    return _media_limit(detail, kind, preview)
        # Some older clients preserve only the text block. Bound duplication to
        # the existing small inline block size and never echo a modern page.
        if (attachment and document_pages and limit <= MAX_INLINE_AUDIO_BYTES
                and 'base64' in response.get('structuredContent', {})):
            response = result(response['structuredContent'])
        # Only count pages released by the final visibility and access checks.
        for key, end, size in observations:
            self.audio.observe(key, 'reading', end, size)
            if end == size:
                self.audio.observe(key, 'complete')
        return response
