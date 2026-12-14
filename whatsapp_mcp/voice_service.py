"""Authorized voice reads. Only the calling thread can release a transcript."""
from contextlib import closing
from contextvars import copy_context
from dataclasses import dataclass
import json
from threading import Event, Lock, Thread, Timer
from time import monotonic, time

from invocation_timing import CHAT_LEASE_SECONDS
from voice_stages import MAX_WINDOW_PARTS, Recognition
from voice_pipeline import MeasuredProgress
from drive_jobs import PROGRESS_INCREMENT_PERCENT

from accounts import account_is_current
import archive_client
from chat_alias import alias_for_chat
import chat_permissions
import legacy_permissions
import voice_transcription as voice
from voice_audio import CHUNK_BYTES, WHOLE_MAX_SECONDS, chunk
from voice_outcome import STAGE as VOICE_FAILURES
from voice_window import VOICE_WINDOW_SECONDS

WAIT_SECONDS = 10
POLL_SECONDS = 10
# The request itself waits on the job event. Avoid another ten-second gap
# between those waits on the parallel private-audio route.
WINDOW_POLL_SECONDS = 1
PAGE_CHARS = 6000
READY_SECONDS = 120
MAX_NOTE_EVENTS_PER_ACCOUNT = 64


# Measure from the end of the last edit so slow writes cannot queue more writes.
PREPARATION_EDIT_INTERVAL_SECONDS = 3.0


class PreparationNotices:
    """Per-job sampling of intermediate edits only. No delayed sends or cached grants."""
    def __init__(self, verify, notify):
        self.verify = verify
        self.notify = notify
        self.next_edit = {}

    def __call__(self, event):
        self.verify()
        if not self.notify:
            return
        stage = event.stage
        if stage not in ('download', 'split'):
            raise ValueError('Unexpected preparation stage')
        if 0 < event.measured < event.total and monotonic() < self.next_edit.get(stage, 0):
            return
        part, total = (event.measured, event.total) if stage == 'split' else (None, None)
        self.notify(event.percent, stage=stage, part=part, total=total, gaps=0)
        if event.measured:
            self.next_edit[stage] = monotonic() + PREPARATION_EDIT_INTERVAL_SECONDS


@dataclass
class _Note:
    """One early reservation. Keep only a bounded tombstone after release."""
    source: tuple
    scope: tuple
    deadline: float
    forget: float
    error: str = ''
    cancelled: bool = False

    def check(self):
        if self.error:
            raise voice.TranscriptionError(self.error)
        if monotonic() >= self.deadline or time() >= self.scope[2]:
            raise voice.TranscriptionError('AUDIO_SOURCE_UNAVAILABLE')


class VoiceJobs:
    """One bounded task per account, shared by identical polls only."""
    def __init__(self):
        self.lock = Lock()
        self.current = {}
        self.reports = {}
        self.notes = {}
        self.preparing = set()

    def _discard(self, slot, note, error):
        # Called under lock. Never release a late result or another event's job.
        note.error = note.error or error
        job = self.current.get(slot)
        if job and job.get('note') is note:
            del self.current[slot]
            job.pop('result', None)
            job['error'] = note.error
            job['done'].set()
            job['consumed'].set()
        self.reports.pop((slot, note.source), None)

    def _expire(self, slot, note):
        with self.lock:
            if self.notes.get((slot, note.source[-1])) is note:
                self._discard(slot, note, 'AUDIO_SOURCE_UNAVAILABLE')

    def _note(self, slot, source, scope):
        # Look up by event first so dropping the selector or changing the
        # selected source cannot turn an accepted job into a fresh download.
        note = self.notes.get((slot, source[-1])) if self.notes and source else None
        if note is None and scope is None:
            return None
        if (not note or not scope or source != note.source or scope[:2] != note.scope[:2]
                or time() >= scope[2]):
            raise voice.TranscriptionError('AUDIO_SOURCE_UNAVAILABLE')
        note.check()
        return note

    def check_note(self, slot, source, scope):
        with self.lock:
            self._note(slot, source, scope)

    def revoke_note(self, slot, source, scope, error):
        with self.lock:
            note = self.notes.get((slot, source[-1]))
            if note and note.source == source and note.scope[:2] == scope[:2]:
                self._discard(slot, note, error)

    def prepare_note(self, slot, worker, source, scope, compute, claim, *, cancel=False):
        """Reserve the existing single account slot. No wait, media return or renewal."""
        with self.lock:
            now = monotonic()
            key = slot, source[-1]
            for prior, record in list(self.notes.items()):
                if record.forget <= now:
                    self._discard(prior[0], record, 'AUDIO_SOURCE_UNAVAILABLE')
                    del self.notes[prior]
            job = self.current.get(slot)
            if key in self.notes or cancel:
                note = self.notes.get(key)
                if cancel and note and note.cancelled and note.source == source and note.scope[:2] == scope[:2]:
                    return dict(state='note_cancelled')
                note = self._note(slot, source, scope)
                if cancel:
                    tracker = self._tracker(slot, source)
                    if tracker and tracker.processed == tracker.total:
                        raise voice.TranscriptionError('AUDIO_REPORT_INVALID')
                    note.cancelled = True
                    self._discard(slot, note, 'AUDIO_PART_UNAVAILABLE')
                    return dict(state='note_cancelled')
                if not job or job.get('note') is not note or job['worker'] is not worker:
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                if job['claiming']:
                    raise voice.TranscriptionError('TRANSCRIPTION_BUSY')
                return dict(state='note_accepted')
            if (job or slot in self.preparing or self._tracker(slot, source)
                    or sum(k[0] == slot for k in self.notes) >= MAX_NOTE_EVENTS_PER_ACCOUNT):
                raise voice.TranscriptionError('TRANSCRIPTION_BUSY')
            remaining = min(CHAT_LEASE_SECONDS, scope[2] - time())
            if remaining <= 0 or any(k[0] == slot and n.scope[0] == scope[0] for k, n in self.notes.items()):
                raise voice.TranscriptionError('AUDIO_SOURCE_UNAVAILABLE')
            note = _Note(source, scope, now + remaining, now + VOICE_WINDOW_SECONDS)
            self.notes[key] = note
            self.preparing.add(slot)
            job = self.current[slot] = dict(worker=worker, source=source, done=Event(), consumed=Event(),
                                            staged=True, window=1, whole=True, note=note, claiming=True)
        # Commit admission under the existing preflight receipt before any
        # retrieval. No registry lock across the account or journal checks.
        expiry = None
        try:
            if claim() is not True:
                raise voice.TranscriptionError('AUDIO_SOURCE_UNAVAILABLE')
            with self.lock:
                note.check()
                expiry = Timer(note.deadline - monotonic(), self._expire, (slot, note))
                expiry.daemon = True
                expiry.start()
                job['claiming'] = False
                Thread(target=copy_context().run, args=(self._prepare, slot, job, compute), daemon=True).start()
        except Exception:
            if expiry:
                expiry.cancel()
            with self.lock:
                self.preparing.discard(slot)
                self._discard(slot, note, 'AUDIO_SOURCE_UNAVAILABLE')
            raise voice.TranscriptionError('AUDIO_SOURCE_UNAVAILABLE') from None
        return dict(state='note_accepted')

    def _prepare(self, slot, job, compute):
        note = job['note']
        try:
            clips = compute(note)
            with self.lock:
                note.check()
                if self.current.get(slot) is job:
                    job['result'] = clips
                    job['done'].set()
        except Exception as exc:
            with self.lock:
                error = str(exc) if isinstance(exc, voice.TranscriptionError) else None
                self._discard(slot, note, error if error in VOICE_FAILURES else 'TRANSCRIPTION_FAILED')
        finally:
            with self.lock:
                self.preparing.discard(slot)

    def _tracker(self, slot, source):
        now = monotonic()
        for key in [key for key, value in self.reports.items() if now >= value.expires]:
            del self.reports[key]
        return self.reports.get((slot, source))

    def verify_part(self, slot, worker, source, part, digest, *, note_scope=None):
        with self.lock:
            self._note(slot, source, note_scope)
            tracker = self._tracker(slot, source)
            if not tracker:
                raise voice.TranscriptionError('AUDIO_REPORT_INVALID')
            tracker.verify_part(worker, source, part, digest)

    def report(self, slot, worker, source, part, digest, action, *, failure_stage=None, note_scope=None):
        with self.lock:
            self._note(slot, source, note_scope)
            tracker = self._tracker(slot, source)
            if not tracker:
                raise voice.TranscriptionError('AUDIO_REPORT_INVALID')
            result = tracker.report(worker,source,part,digest,action,failure_stage=failure_stage)
            job = self.current.get(slot)
            if job and job['source'] == source and job['worker'] is worker:
                if action == 'stopped':
                    del self.current[slot]
                    job['consumed'].set()
                else:
                    job['idle_deadline'] = tracker.expires
            return (*result, tracker.total, tracker.completed, tracker.gaps)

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

    def read(self, slot, worker, source, compute, offset=None, renew=None, *, part=None,
             byte_offset=0, byte_limit=CHUNK_BYTES, staged=False, window=1, whole=False, note_scope=None):
        if (type(window) is not int or not 1 <= window <= MAX_WINDOW_PARTS
                or type(whole) is not bool or (whole and (not staged or part != 0 or window != 1))
                or (window != 1 and not staged) or (staged and part is None)):
            raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
        with self.lock:
            note = self._note(slot, source, note_scope)
            job = self.current.get(slot)
            if note and (not job or job.get('note') is not note or job['claiming'] or not whole):
                raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
            if not job and slot in self.preparing:
                raise voice.TranscriptionError('TRANSCRIPTION_BUSY')
            if job and (job['worker'] is not worker or job['source'] != source):
                raise voice.TranscriptionError('TRANSCRIPTION_BUSY')
            if part is not None and (type(part) is not int or not 0 <= part < voice.PROGRESS_PARTS
                                     or (part or byte_offset) and (not job or not job['done'].is_set())):
                raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
            if job and (job['window'] != window or job['staged'] != staged or job['whole'] != whole):
                raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
            if staged:
                tracker = self._tracker(slot, source)
                if tracker:
                    if (not job or tracker.worker is not worker or tracker.window != window
                            or not tracker.can_release(part)):
                        raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                elif part or byte_offset:
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                if job and (part != job.get('next_part', 0) or byte_offset != job.get('byte_offset', 0)):
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
            if offset is not None and (type(offset) is not int or offset < 0 or offset % PAGE_CHARS):
                raise voice.TranscriptionError('TRANSCRIPT_OFFSET_INVALID')
            if offset and (not job or not job['done'].is_set() or
                           offset >= len(job.get('result', {}).get('transcript', ''))):
                raise voice.TranscriptionError('TRANSCRIPT_PAGE_EXPIRED')
            if renew:
                renew()
            if not job:
                job = dict(worker=worker, source=source, done=Event(), consumed=Event(), percent=0,
                           direct=part is not None, staged=staged, window=window, whole=whole)
                thread = Thread(target=copy_context().run, args=(self._run, slot, job, compute), daemon=True)
                thread.start()
                self.current[slot] = job
        if not job['done'].wait(WAIT_SECONDS):
            if note:
                note.check()
            pending = dict(error_code='TRANSCRIPTION_PREPARING', state='processing',
                           retry_after_seconds=POLL_SECONDS)
            if window > 1:
                pending['window'] = window
            if window > 1 or whole:
                pending['retry_after_seconds'] = WINDOW_POLL_SECONDS
            if not staged:
                pending['progress_percent'] = job['percent']
            return pending
        if note:
            note.check()
        value = job.get('result')
        if part is not None and 'result' in job:
            with self.lock:
                if (self.current.get(slot) is not job or part != job.get('next_part', 0)
                        or part >= len(value)):
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                if byte_offset != job.get('byte_offset',0):
                    raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                result = dict(chunk(value[part],byte_offset,byte_limit), part=part, parts=len(value))
                # After a wait, revalidate under the lock before moving either cursor.
                if staged:
                    tracker = self._tracker(slot, source)
                    if tracker is None:
                        if part or byte_offset:
                            raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                        tracker = Recognition(worker, source, len(value), window=window)
                        self.reports[slot, source] = tracker
                    tracker.released(part, result['part_sha256'], result['part_complete'])
                    result['gaps'] = tracker.gaps
                    if window > 1:
                        result['window'] = window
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
                          *, notify=None, renew=None, event_ref=None, offset=0, alias=None, all_access=None, part=None, byte_offset=0, byte_limit=CHUNK_BYTES,
                          progress_action=None, part_digest=None, failure_stage=None, window=1, checked_media=None,
                          whole=False, note_scope=None):
    """Independently require standing media access, even on an accepted reply lane."""
    control = progress_action in ('prepare_note', 'cancel_note')
    if control or note_scope is not None:
        if (type(note_scope) is not tuple or len(note_scope) != 3
                or not isinstance(note_scope[0], str) or not note_scope[0]
                or type(note_scope[1]) is not int or note_scope[1] <= 0
                or type(note_scope[2]) is not int or not time() < note_scope[2] <= time() + CHAT_LEASE_SECONDS + 1
                or not event_ref or not checked_media or type(part) is not int or part != 0 or window != 1
                or not (control or (progress_action == 'read' and whole)
                        or progress_action in ('verify', 'recognized'))):
            return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')
    if (type(window) is not int or not 1 <= window <= MAX_WINDOW_PARTS
            or type(whole) is not bool or (whole and (progress_action != 'read' or part != 0 or window != 1))
            or window != 1 and (progress_action != 'read' or part is None)):
        return dict(error_code='AUDIO_PART_UNAVAILABLE')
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

    staged = progress_action is not None
    combined = bool(event_ref) and staged and part is not None and checked_media is not None

    def verify():
        permission()
        if combined:
            # Each call rechecks this exact invocation and its selected attachment together.
            kind, error = checked_media()
            if error:
                raise voice.TranscriptionError(error)
        else:
            kind = archive_client.query(workers.storage, ref, dict(operation='attachment_visible',
                                                                  jid=jid, message_id=mid))
        if not kind or (note_scope and kind != 'audio'):
            raise voice.TranscriptionError('ATTACHMENT_UNAVAILABLE')
        if kind not in ('audio', 'document'):
            raise voice.TranscriptionError('UNSUPPORTED_AUDIO_FORMAT')
        if not combined:
            error = check_access()
            if error:
                raise voice.TranscriptionError(error)
        permission()

    def announce(stage, percent=None, *, part_number=None, total=None, gaps=0):
        verify()
        if notify:
            notify(percent,stage=stage,part=part_number,total=total,gaps=gaps)

    def measured(event: MeasuredProgress):
        if event.stage == 'download':
            announce(event.stage, event.percent)
        else:
            announce(event.stage, event.percent, part_number=event.measured,
                     total=event.total, gaps=event.gaps)

    def prepare_note(note):
        from codex_sends import WorkerTextClient
        from voice_audio import prepare_whole

        def check(stage=None):
            note.check()
            verify()
            note.check()
            if stage and notify:
                notify(stage=stage)
                note.check()

        callbacks = 0
        downloaded = None

        def received(count, total):
            nonlocal callbacks, downloaded
            before = monotonic()
            if count == total:
                downloaded = before - started - callbacks
            check('note_download' if count == 0 else 'note_prepare' if count == total else None)
            callbacks += monotonic() - before

        check()
        started = monotonic()
        clips = prepare_whole(WorkerTextClient(ref, worker.token), jid, mid, download_progress=received)
        elapsed = monotonic() - started
        if downloaded is not None:
            def ms(value):
                return max(0, min(CHAT_LEASE_SECONDS * 1000, round(1000 * value)))
            print(json.dumps(dict(event='voice_note_timing', download_ms=ms(downloaded),
                                  prepare_ms=ms(elapsed - callbacks - downloaded),
                                  callback_ms=ms(callbacks))), flush=True)
        check('note_ready')
        check()
        return clips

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
                client = WorkerTextClient(ref, worker.token)
                if not staged:
                    return prepare(client, jid, mid)
                if whole:
                    # Keep the confirmed preflight notice until recognition is reported.
                    # A complete transfer does not establish a running recognizer.
                    from voice_audio import prepare_whole
                    return prepare_whole(client, jid, mid, download_progress=lambda count, total: verify())
                announce('start')
                preparation_notice = PreparationNotices(verify, notify)
                last = -1
                def received(count, total):
                    nonlocal last
                    event = MeasuredProgress('download', count, total)
                    step = event.percent - event.percent % PROGRESS_INCREMENT_PERCENT
                    if step > last:
                        last = step
                        preparation_notice(event)
                    if count == total:
                        announce('prepare')
                def encoded(count, total):
                    preparation_notice(MeasuredProgress('split', count, total))
                clips = prepare(client, jid, mid, download_progress=received, encoded=encoded)
                measured(MeasuredProgress('recognition', 0, len(clips)))
                return clips
            return voice.transcribe_stream(WorkerTextClient(ref, worker.token), jid, mid, language,
                                           progress=progress, authorize=lambda: verify() is None)
        except Exception:
            if notify:
                try:
                    verify()
                    if staged:
                        notify(None, stage='stop')
                    else:
                        notify(None)
                except Exception:
                    pass
            raise

    key = (generation, jid, mid, language)
    if part is not None:
        if not event_ref or (not renew and not control):
            return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')
        key += ('staged' if staged else 'direct',)
    source = (*key, event_ref)

    def read():
        verify()
        if control:
            return workers.voice_jobs.prepare_note(ref, worker, source, note_scope, prepare_note,
                                                   lambda: notify and notify(stage='note_claim'),
                                                   cancel=progress_action == 'cancel_note')
        if progress_action == 'preflight':
            # Only the signed notice. No media job, download, lease extension or report.
            confirmed = notify(stage='preflight') if notify else False
            return dict(state='preflight', notice_confirmed=confirmed is True)
        if progress_action == 'verify':
            workers.voice_jobs.verify_part(ref, worker, source, part, part_digest, note_scope=note_scope)
            return dict(state='authorized', part=part, part_sha256=part_digest)
        if staged and progress_action != 'read':
            stage, percent, total, completed, gaps = workers.voice_jobs.report(
                ref,worker,source,part,part_digest,progress_action,failure_stage=failure_stage,
                note_scope=note_scope)
            if stage == 'stop' and failure_stage:
                stage = 'stop_' + failure_stage
            if stage == 'recognition':
                measured(MeasuredProgress(stage, completed + gaps, total, gaps))
            else:
                announce(stage, percent, part_number=part+1, total=total, gaps=gaps)
            result = dict(state='reported', stage=stage, progress_percent=percent,
                          completed=completed, gaps=gaps, part=part, part_sha256=part_digest)
            if progress_action == 'gap':
                result['failure_stage'] = failure_stage
            return result
        return workers.voice_jobs.read(ref, worker, source, compute, offset if event_ref and part is None else None,
                                       renew, part=part, byte_offset=byte_offset, byte_limit=byte_limit,
                                       staged=staged, window=window, whole=whole, note_scope=note_scope)

    try:
        # Scoped invocation results live only in the in-flight job. Keep the native
        # four-hour cache for already supported archive reads.
        value = (read() if event_ref else
                 voice.cached_transcript(accounts, key, read, authorize=verify))
        verify()
        if note_scope and not control:
            workers.voice_jobs.check_note(ref, source, note_scope)
        if control or progress_action in ('preflight','verify'):
            return value
        if value.get('error_code'):
            if not renew or value.get('state') != 'processing':
                return value
            pending = dict(value, lease_expires=renew())
            if note_scope:
                workers.voice_jobs.check_note(ref, source, note_scope)
            return pending
        if part is not None:
            # Keep the ready notice for a large part even on a single wide page. Keep recognition
            # coverage unchanged until a verified report. Never hold the job lock here.
            if (staged and progress_action == 'read' and not whole and window == 1 and notify
                    and value['part_bytes'] > min(CHUNK_BYTES, value['byte_count'])):
                if not byte_offset or value['part_complete']:
                    notify(stage='part_ready' if value['part_complete'] else 'sending_part',
                           part=part+1, total=value['parts'], gaps=value['gaps'])
                    verify()
            if not staged and notify and value["part_complete"]:
                notify(100 * (part + 1) // value['parts'])
                verify()
            result = dict(value, lease_expires=renew())
            if note_scope:
                # Renewal checks the owner action but not the standing media
                # grant or original quote. Both must still match at release.
                verify()
                workers.voice_jobs.check_note(ref, source, note_scope)
            return result
        return dict(value, message_id=mid)
    except voice.TranscriptionError as exc:
        error = str(exc)
        if note_scope and error in ('READ_NOT_GRANTED', 'AUDIO_SOURCE_UNAVAILABLE',
                                    'ATTACHMENT_UNAVAILABLE', 'ACCOUNT_UNAVAILABLE'):
            workers.voice_jobs.revoke_note(ref, source, note_scope, error)
        result = dict(error_code=error)
        if error == 'AUDIO_TOO_LARGE':
            from worker_download import MAX_BYTES
            result['limit_bytes'] = MAX_BYTES
        if error == 'AUDIO_DURATION_UNSUPPORTED':
            result['limit_seconds'] = WHOLE_MAX_SECONDS if whole or control else voice.MAX_SECONDS
        return result
