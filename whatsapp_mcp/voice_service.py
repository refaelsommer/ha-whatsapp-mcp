"""Authorized voice reads. Only the calling thread can release a transcript."""
from contextlib import closing
from contextvars import copy_context
from threading import Event, Lock, Thread
from time import monotonic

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
from voice_audio import CHUNK_BYTES, chunk

WAIT_SECONDS = 10
POLL_SECONDS = 10
PAGE_CHARS = 6000
READY_SECONDS = 120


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


class VoiceJobs:
    """One bounded task per account, shared by identical polls only."""
    def __init__(self):
        self.lock = Lock()
        self.current = {}
        self.reports = {}
        self.opening = set()

    def _tracker(self, slot, source):
        now = monotonic()
        for key in [key for key, value in self.reports.items() if now >= value.expires]:
            del self.reports[key]
        return self.reports.get((slot, source))

    def whole_note_completed(self, slot, worker, generation, chat, event):
        """Only the living worker's single staged report for this invocation qualifies."""
        with self.lock:
            now = monotonic()
            return any(ref == slot and len(source) == 6 and source[:2] == (generation, chat)
                       and source[-2:] == ('staged', event) and report.source == source
                       and worker is not None and report.worker is worker and report.expires > now
                       and report.window == report.total == report.completed == 1
                       and report.extended_dot and report.gaps == 0 and bool(report.final_digest)
                       for (ref, source), report in self.reports.items())

    def recognition_complete(self, slot, worker, generation, chat, mid, event):
        """Trusted completion evidence for the exact source, never just a transfer."""
        with self.lock:
            now = monotonic()
            return any(ref == slot and len(source) == 6 and source[:3] == (generation, chat, mid)
                       and source[-2:] == ('staged', event) and report.source == source
                       and worker is not None and report.worker is worker and report.expires > now
                       and report.total == report.completed > 0 and report.gaps == 0
                       and bool(report.final_digest)
                       for (ref, source), report in self.reports.items())

    def verify_part(self, slot, worker, source, part, digest):
        with self.lock:
            tracker = self._tracker(slot, source)
            if not tracker:
                raise voice.TranscriptionError('AUDIO_REPORT_INVALID')
            tracker.verify_part(worker, source, part, digest)

    def report(self, slot, worker, source, part, digest, action, *, failure_stage=None):
        with self.lock:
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
             byte_offset=0, byte_limit=CHUNK_BYTES, staged=False, window=1):
        if (type(window) is not int or not 1 <= window <= MAX_WINDOW_PARTS
                or (window != 1 and not staged) or (staged and part is None)):
            raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
        # Sources for invocation audio are (generation, chat, media, language, mode, event).
        # A first-page poll can resume after PREPARING, but never in parallel or
        # after the cursor has advanced. Keep the claim across the unlocked wait.
        opening = part == 0 and byte_offset == 0 and isinstance(source, tuple) and len(source) == 6
        if opening:
            owner = (slot, source[0], source[-1])
            with self.lock:
                if owner in self.opening:
                    raise voice.TranscriptionError('AUDIO_RUN_ACTIVE')
                job = self.current.get(slot)
                if job and self._same_event(job['source'], source) and (
                        job['source'] != source or job['window'] != window or
                        job.get('next_part') or job.get('byte_offset')):
                    raise voice.TranscriptionError('AUDIO_RUN_ACTIVE')
                # The transfer slot is freed at the final page, before local ASR
                # reports. Changing language or mode cannot start a second job.
                for (ref, key), report in self.reports.items():
                    if ref == slot and self._same_event(key, source) and report.expires > monotonic():
                        if not report.terminal and report.processed < report.total:
                            raise voice.TranscriptionError('AUDIO_RUN_ACTIVE')
                        raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
                self.opening.add(owner)
        try:
            return self._read(slot, worker, source, compute, offset, renew, part, byte_offset,
                              byte_limit, staged, window)
        finally:
            if opening:
                with self.lock:
                    self.opening.discard(owner)

    @staticmethod
    def _same_event(key, source):
        return isinstance(key, tuple) and len(key) == 6 and (key[0], key[-1]) == (source[0], source[-1])

    def _read(self, slot, worker, source, compute, offset, renew, part, byte_offset,
              byte_limit, staged, window):
        with self.lock:
            job = self.current.get(slot)
            if job and (job['worker'] is not worker or job['source'] != source):
                raise voice.TranscriptionError('TRANSCRIPTION_BUSY')
            if part is not None and (type(part) is not int or not 0 <= part < voice.PROGRESS_PARTS
                                     or (part or byte_offset) and (not job or not job['done'].is_set())):
                raise voice.TranscriptionError('AUDIO_PART_UNAVAILABLE')
            if job and (job['window'] != window or job['staged'] != staged):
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
                           direct=part is not None, staged=staged, window=window)
                thread = Thread(target=copy_context().run, args=(self._run, slot, job, compute), daemon=True)
                thread.start()
                self.current[slot] = job
        if not job['done'].wait(WAIT_SECONDS):
            pending = dict(error_code='TRANSCRIPTION_PREPARING', state='processing',
                           retry_after_seconds=POLL_SECONDS)
            if window > 1:
                pending['window'] = window
            if not staged:
                pending['progress_percent'] = job['percent']
            return pending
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
                        tracker.extended_dot = bool(getattr(value[part], 'extended_dot', False))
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
                          progress_action=None, part_digest=None, failure_stage=None, window=1, local_notice=None, extended_dot=False, video=False):
    """Independently require standing media access, even on an accepted reply lane."""
    if video and (not event_ref or (part is None and local_notice is None)):
        return dict(error_code='UNSUPPORTED_AUDIO_FORMAT')
    if (type(window) is not int or not 1 <= window <= MAX_WINDOW_PARTS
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

    def verify():
        permission()
        kind = archive_client.query(workers.storage, ref, dict(operation='attachment_visible',
                                                              jid=jid, message_id=mid))
        if not kind:
            raise voice.TranscriptionError('ATTACHMENT_UNAVAILABLE')
        if kind not in (('video',) if video else ('audio', 'document')):
            raise voice.TranscriptionError('UNSUPPORTED_AUDIO_FORMAT')
        error = check_access()
        if error:
            raise voice.TranscriptionError(error)
        permission()

    staged = progress_action is not None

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
                    return prepare(client, jid, mid, **({"video":True} if video else {}))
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
                clips = prepare(client, jid, mid, download_progress=received, encoded=encoded,
                                whole_short=window == 1, **({"video":True} if video else {}),
                                **({"extended_dot":True} if extended_dot and window == 1 else {}))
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
        if not event_ref or not renew:
            return dict(error_code='AUDIO_SOURCE_UNAVAILABLE')
        key += ('staged' if staged else 'direct',)
    def read():
        verify()
        source = (*key, event_ref)
        if progress_action == 'preflight':
            # Only the signed notice. No media job, download, lease extension or report.
            confirmed = notify(stage='preflight') if notify else False
            return dict(state='preflight', notice_confirmed=confirmed is True)
        if progress_action == 'verify':
            workers.voice_jobs.verify_part(ref, worker, source, part, part_digest)
            return dict(state='authorized', part=part, part_sha256=part_digest)
        if staged and progress_action != 'read':
            stage, percent, total, completed, gaps = workers.voice_jobs.report(
                ref,worker,source,part,part_digest,progress_action,failure_stage=failure_stage)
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
                                       renew, part=part, byte_offset=byte_offset, byte_limit=byte_limit, staged=staged, window=window)

    try:
        if local_notice is not None:
            verify()
            result = local_notice(verify)
            verify()
            return result
        # Scoped invocation results live only in the in-flight job. Keep the native
        # four-hour cache for already supported archive reads.
        value = (read() if event_ref else
                 voice.cached_transcript(accounts, key, read, authorize=verify))
        verify()
        if progress_action in ('preflight','verify'):
            return value
        if value.get('error_code'):
            return dict(value, lease_expires=renew()) if renew and value.get('state') == 'processing' else value
        if part is not None:
            # Keep the ready notice for a large part even on a single wide page. Keep recognition
            # coverage unchanged until a verified report. Never hold the job lock here.
            if (staged and progress_action == 'read' and window == 1 and notify
                    and value['part_bytes'] > min(CHUNK_BYTES, value['byte_count'])):
                if not byte_offset or value['part_complete']:
                    notify(stage='part_ready' if value['part_complete'] else 'sending_part',
                           part=part+1, total=value['parts'], gaps=value['gaps'])
                    verify()
            if not staged and notify and value["part_complete"]:
                notify(100 * (part + 1) // value['parts'])
                verify()
            return dict(value, lease_expires=renew())
        return dict(value, message_id=mid)
    except voice.TranscriptionError as exc:
        error = str(exc)
        result = dict(error_code=error)
        if error in ('AUDIO_TOO_LARGE','VIDEO_TOO_LARGE'):
            from worker_download import MAX_BYTES
            result['limit_bytes'] = MAX_BYTES
        if error == 'AUDIO_DURATION_UNSUPPORTED':
            result['limit_seconds'] = voice.MAX_SECONDS
        return result
