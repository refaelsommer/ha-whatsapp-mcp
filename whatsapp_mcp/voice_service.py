"""Authorized voice reads. Only the calling thread can release a transcript."""
from contextlib import closing
from contextvars import copy_context
from threading import Event, Lock, Thread
from time import monotonic

from invocation_timing import CHAT_LEASE_SECONDS

from accounts import account_is_current
import archive_client
from chat_alias import alias_for_chat
import chat_permissions
import legacy_permissions
import voice_transcription as voice
from voice_audio import CHUNK_BYTES, chunk

WAIT_SECONDS = 10
POLL_SECONDS = 10
PAGE_CHARS = 6000
READY_SECONDS = 120


class VoiceJobs:
    """One bounded task per account, shared by identical polls only."""
    def __init__(self):
        self.lock = Lock()
        self.current = {}

    def _run(self, slot, job, compute):
        def progress(percent):
            job['percent'] = percent
        try:
            job['result'] = compute(progress)
        except voice.TranscriptionError as exc:
            job['error'] = str(exc)
        except Exception:
            job['error'] = 'TRANSCRIPTION_FAILED'
        job['done'].set()
        # Listening to a single long part can take longer than the transcript cache TTL.
        ttl = CHAT_LEASE_SECONDS if job['direct'] else READY_SECONDS
        deadline = monotonic() + ttl
        while not job['consumed'].wait(max(0, deadline - monotonic())):
            with self.lock:
                if self.current.get(slot) is not job:
                    return
                deadline = job.get('idle_deadline', deadline)
                if monotonic() >= deadline:
                    del self.current[slot]
                    return

    def read(self, slot, worker, source, compute, offset=None, renew=None, *, part=None, byte_offset=0, byte_limit=CHUNK_BYTES):
        with self.lock:
            job = self.current.get(slot)
            if job and (job['worker'] is not worker or job['source'] != source):
                raise voice.TranscriptionError('TRANSCRIPTION_BUSY')
            if part is not None and (type(part) is not int or not 0 <= part < voice.PROGRESS_PARTS
                                     or (part or byte_offset) and (not job or not job['done'].is_set())):
                raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
            if offset is not None and (type(offset) is not int or offset < 0 or offset % PAGE_CHARS):
                raise voice.TranscriptionError('TRANSCRIPT_OFFSET_INVALID')
            if offset and (not job or not job['done'].is_set() or
                           offset >= len(job.get('result', {}).get('transcript', ''))):
                raise voice.TranscriptionError('TRANSCRIPT_PAGE_EXPIRED')
            if renew:
                renew()
            if not job:
                job = dict(worker=worker, source=source, done=Event(), consumed=Event(), percent=0, direct=part is not None)
                thread = Thread(target=copy_context().run, args=(self._run, slot, job, compute), daemon=True)
                thread.start()
                self.current[slot] = job
        if not job['done'].wait(WAIT_SECONDS):
            return dict(error_code='TRANSCRIPTION_PREPARING', state='processing',
                        progress_percent=job['percent'], retry_after_seconds=POLL_SECONDS)
        value = job.get('result')
        if part is not None and 'result' in job:
            with self.lock:
                if (self.current.get(slot) is not job or part != job.get('next_part', 0)
                        or part >= len(value)):
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                if byte_offset != job.get('byte_offset',0):
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                result = dict(chunk(value[part],byte_offset,byte_limit), part=part, parts=len(value))
                job['idle_deadline'] = monotonic() + CHAT_LEASE_SECONDS
                job['byte_offset'] = result.get('next_byte_offset',0)
                if not result['part_complete']:
                    return result
                if part + 1 < len(value):
                    job['next_part'] = result['next_part'] = part + 1
                else:
                    del self.current[slot]
                    job['consumed'].set()
                return result
        if offset is not None and 'result' in job:
            text = value['transcript']
            if offset < 0 or offset >= len(text) or offset % PAGE_CHARS:
                raise voice.TranscriptionError('TRANSCRIPT_OFFSET_INVALID')
            end = offset + PAGE_CHARS
            if end < len(text):
                return dict(value, transcript=text[offset:end], next_offset=end)
            if offset:
                value = dict(value, transcript=text[offset:])
        with self.lock:
            if self.current.get(slot) is job:
                del self.current[slot]
            job['consumed'].set()
        if 'error' in job:
            raise voice.TranscriptionError(job['error'])
        return value


def transcribe_authorized(accounts, workers, ref, generation, jid, mid, language, check_access,
                          *, notify=None, renew=None, event_ref=None, offset=0, alias=None, all_access=None, part=None, byte_offset=0, byte_limit=CHUNK_BYTES):
    """Independently require standing media access, even on an accepted reply lane."""
    if not legacy_permissions.CHAT.fullmatch(jid):
        return dict(error_code='READ_NOT_GRANTED')
    if alias is None:
        profile = workers.profiles.get(ref)
        if not profile:
            return dict(error_code='ACCOUNT_UNAVAILABLE')
        alias = alias_for_chat(profile['token'], ref, generation, jid)
    binding = (ref, generation, alias)
    worker = workers.running.get(ref)

    def permission():
        if not worker or workers.running.get(ref) is not worker or worker.process.poll() is not None:
            raise voice.TranscriptionError('ACCOUNT_UNAVAILABLE')
        with closing(accounts.connect()) as db:
            db.execute('BEGIN')
            if (not account_is_current(db, ref, generation)
                    or legacy_permissions.blocked(db, ref, generation, 'get_media', 'chat_jid', jid)):
                raise voice.TranscriptionError('READ_NOT_GRANTED')
            broad = (all_access(db, generation) if all_access else
                     chat_permissions.account_role(db, ref, generation) in ('read', 'write'))
            if not broad and not any(chat_permissions.state(db, binding, op) == 'approved'
                                     for op in ('read', 'write')):
                raise voice.TranscriptionError('READ_NOT_GRANTED')

    def verify():
        permission()
        kind = archive_client.query(workers.storage, ref, dict(operation='attachment_visible',
                                                              jid=jid, message_id=mid))
        if not kind:
            raise voice.TranscriptionError('ATTACHMENT_UNAVAILABLE')
        if kind not in ('audio', 'document'):
            raise voice.TranscriptionError('UNSUPPORTED_AUDIO_FORMAT')
        error = check_access()
        if error:
            raise voice.TranscriptionError(error)
        permission()

    def compute(report):
        from codex_sends import WorkerTextClient
        def progress(percent):
            report(percent)
            if event_ref:
                verify()
            if notify:
                notify(percent)
        try:
            if part is not None:
                from voice_audio import prepare
                return prepare(WorkerTextClient(ref, worker.token), jid, mid)
            return voice.transcribe_stream(WorkerTextClient(ref, worker.token), jid, mid, language,
                                           progress=progress)
        except Exception:
            if notify:
                try:
                    verify()
                    notify(None)
                except Exception:
                    pass
            raise

    key = (generation, jid, mid, language)
    if part is not None:
        if not event_ref or not renew:
            return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')
        key += ('direct',)
    def read():
        verify()
        return workers.voice_jobs.read(ref, worker, (*key, event_ref), compute, offset if event_ref and part is None else None, renew, part=part, byte_offset=byte_offset, byte_limit=byte_limit)

    try:
        # Scoped invocation results live only in the in-flight job. Keep the native
        # four-hour cache for already supported archive reads.
        value = (read() if event_ref else
                 voice.cached_transcript(accounts, key, read, authorize=verify))
        verify()
        if value.get('error_code'):
            return dict(value, lease_expires=renew()) if renew and value.get('state') == 'processing' else value
        if part is not None:
            if notify and value["part_complete"]:
                notify(100 * (part + 1) // value['parts'])
                verify()
            return dict(value, lease_expires=renew())
        return dict(value, message_id=mid)
    except voice.TranscriptionError as exc:
        error = str(exc)
        result = dict(error_code=error)
        if error == 'AUDIO_TOO_LARGE':
            from worker_download import MAX_BYTES
            result['limit_bytes'] = MAX_BYTES
        if error == 'AUDIO_DURATION_UNSUPPORTED':
            result['limit_seconds'] = voice.MAX_SECONDS
        return result
