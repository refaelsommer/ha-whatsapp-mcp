"""One current receipt-bound progress notice per verified owner audio request."""
from contextlib import closing
from hashlib import sha256
import json
import re

import voice_stages as stages
from keyed_locks import KeyedLocks

DELIVERY_LOCKS = KeyedLocks()
LOCAL_START = 1000
LOCAL_TRANSCRIBE = LOCAL_START + 101
LOCAL_FINAL = LOCAL_TRANSCRIBE + 101
# Distinct durable values make exact terminal repeats idempotent. Never renumber.
LOCAL_DONE = LOCAL_FINAL + 1
LOCAL_CANCELLED = LOCAL_FINAL + 2
FAILURE_STEPS = {
    'PROCESSING_FAILED': LOCAL_FINAL + 3,
    'ASR_BUSY': LOCAL_FINAL + 4,
    'ASR_TIMEOUT': LOCAL_FINAL + 5,
    'NO_AUDIO_STREAM': LOCAL_FINAL + 6,
    'AUDIO_REPORT_INVALID': LOCAL_FINAL + 7,
    'DOWNLOAD_FAILED': LOCAL_FINAL + 8,
    'DECODE_FAILED': LOCAL_FINAL + 9,
    'RECOGNITION_FAILED': LOCAL_FINAL + 10,
}
EDIT_INTERVAL_SECONDS = 3
EDIT_WINDOW_SECONDS = 15 * 60
from accounts import account_is_current
from drive_jobs import PROGRESS_INCREMENT_PERCENT, valid_receipt
from scoped_progress import edit_notice, EditWindowClosed
from translation import translate


# Outlives the entire invocation, including any late progress callbacks.
NOTICE_RETENTION_SECONDS = 24 * 60 * 60
STOPPED = 101


def trace_notice(outcome):
    # Only fixed categories, never response text, identities, event references or receipts.
    print(json.dumps(dict(event='voice_notice', outcome=outcome)), flush=True)


def _reserve(accounts, ref, generation, job, step):
    """Reserve before any write. Leave an uncertain operation reserved forever on this event."""
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation):
            return
        db.execute("""CREATE TABLE IF NOT EXISTS voice_notices (
            job TEXT PRIMARY KEY, generation TEXT REFERENCES accounts(request_key) ON DELETE CASCADE,
            receipt TEXT, step INTEGER NOT NULL, reserved INTEGER NOT NULL, updated INTEGER NOT NULL)""")
        db.execute('DELETE FROM voice_notices WHERE updated < unixepoch()-?', (NOTICE_RETENTION_SECONDS,))
        # Separate table preserves the original journal layout for rollback.
        db.execute('''CREATE TABLE IF NOT EXISTS voice_notice_clock (
            job TEXT PRIMARY KEY REFERENCES voice_notices(job) ON DELETE CASCADE,
            sent INTEGER NOT NULL)''')
        row = db.execute('SELECT step,receipt,reserved,unixepoch()-updated FROM voice_notices WHERE job=? AND generation=?',
                         (job,generation)).fetchone()
        if row is None:
            if step > LOCAL_START:
                return 'invalid'
            if step >= 100 and step not in (stages.PREFLIGHT, stages.START, LOCAL_START):
                # Short clips or early failures only need the final invocation reply.
                return
            db.execute('INSERT INTO voice_notices VALUES (?,?,NULL,?,1,unixepoch())', (job,generation,step))
            return (None,)
        previous, receipt, reserved, age = row
        if step > LOCAL_FINAL:
            if reserved or not valid_receipt(receipt):
                return 'uncertain'
            if previous == step:
                return 'duplicate'
            if not stages.PREFLIGHT <= previous < LOCAL_FINAL:
                return 'invalid'
            if step == LOCAL_DONE and previous not in (LOCAL_TRANSCRIBE+100, stages.RECOGNIZE+100, stages.TRANSLATE):
                return 'invalid'
        elif step >= LOCAL_START:
            if reserved or not valid_receipt(receipt):
                return 'uncertain'
            if previous < LOCAL_START or step < previous or previous >= LOCAL_FINAL:
                return 'invalid'
            if step == previous:
                return 'duplicate'
            if previous < LOCAL_TRANSCRIBE <= step and step != LOCAL_FINAL:
                if previous != LOCAL_START+100 or step != LOCAL_TRANSCRIBE:
                    return 'invalid'
            if age < EDIT_INTERVAL_SECONDS and step not in (LOCAL_START+100, LOCAL_TRANSCRIBE,
                                                            LOCAL_TRANSCRIBE+100, LOCAL_FINAL):
                return 'throttled'
        if (reserved or previous >= step or not valid_receipt(receipt)
                or (previous < stages.PREFLIGHT and (previous >= 100 or step >= stages.PREFLIGHT))):
            return
        db.execute('UPDATE voice_notices SET reserved=1,step=?,updated=unixepoch() WHERE job=?', (step,job))
        if step >= LOCAL_START and db.execute(
                'SELECT 1 FROM voice_notice_clock WHERE job=? AND unixepoch()-sent>=?',
                (job, EDIT_WINDOW_SECONDS)).fetchone():
            return (None,)
        return (receipt,)


def notice_job(ref, generation, chat, source_id, event_ref):
    binding = json.dumps(['voice',ref,generation,chat,source_id,event_ref],separators=(',',':'))
    return 'media_' + sha256(binding.encode()).hexdigest()[:32]


def make_voice_progress(accounts, provider, ref, generation, chat, source_id, event_ref, language, check_access, *, direct=False):
    """Internal invocation callback only. Standalone archive reads never opt in."""
    if (not callable(check_access) or not valid_receipt(source_id)
            or not isinstance(event_ref,str) or not re.fullmatch('[0-9a-f]{32}',event_ref)
            or language not in ('en','he') or provider.endpoint.ref != ref
            or 'send_message' not in provider.endpoint.allowed_tools
            or not isinstance(provider.reaction_key,str) or not re.fullmatch('[0-9a-f]{64}',provider.reaction_key)):
        trace_notice('ineligible')
        return None
    job = notice_job(ref, generation, chat, source_id, event_ref)

    def notify(percent=None, *, stage=None, part=None, total=None, gaps=0, local_stage=None, verify=None, reason=None):
        if local_stage is not None:
            key = 'voice.local.' + local_stage
            if local_stage in ('done','cancelled','failed'):
                if percent is not None or (reason is not None and reason not in FAILURE_STEPS):
                    return dict(error_code='AUDIO_PROGRESS_INVALID')
                if local_stage == 'failed':
                    code = reason or 'PROCESSING_FAILED'
                    key += '.' + code.lower()
                    step = FAILURE_STEPS[code]
                elif reason is None:
                    step = LOCAL_DONE if local_stage == 'done' else LOCAL_CANCELLED
                else:
                    return dict(error_code='AUDIO_PROGRESS_INVALID')
            elif (local_stage in ('downloading','transcribing') and reason is None
                  and type(percent) is int and 0 <= percent <= 100 and percent % PROGRESS_INCREMENT_PERCENT == 0):
                step = (LOCAL_START if local_stage == 'downloading' else LOCAL_TRANSCRIBE) + percent
            else:
                return dict(error_code='AUDIO_PROGRESS_INVALID')
            result = dispatch(step, key, percent, verify=verify)
            if result is True:
                return dict(ok=True, state='updated')
            if result in ('duplicate', 'throttled'):
                return dict(ok=True, state=result)
            return dict(error_code='AUDIO_PROGRESS_INVALID' if result == 'invalid' else 'AUDIO_NOTICE_UNCONFIRMED')
        if stage is not None:
            if not direct or (stage == 'download' and percent == 0):
                return
            step, key, coverage = stages.notice(stage, percent, part, total, gaps=gaps)
            if gaps and stage == 'translate':
                key = 'voice.stage.translate_partial'
            return dispatch(step, key, coverage, part=part, total=total, gaps=gaps)
        if percent is not None and (type(percent) is not int or not 0 <= percent <= 100):
            return
        step = STOPPED if percent is None else percent - percent % PROGRESS_INCREMENT_PERCENT
        if step == 0:
            return
        key = 'voice.stopped' if step == STOPPED else 'voice.complete' if step == 100 else 'voice.progress'
        if direct:
            key = key.replace('voice.', 'voice.transfer.')
        dispatch(step, key, step)

    def dispatch(step, key, percent, *, part=None, total=None, gaps=0, verify=None):
        outcome = 'reservation_failed'
        try:
            reservation = _reserve(accounts, ref, generation, job, step)
            if not reservation or isinstance(reservation, str):
                return reservation
            receipt, = reservation
            completed = (part or 0) - gaps
            text = translate(key, language, percent=percent, part=part or 1, total=total,
                             completed=completed, gaps=gaps)
            if gaps and step == stages.STOP:
                text = translate('voice.stage.stopped_partial', language, status=text,
                                 completed=completed-1, gaps=gaps)
            outcome = 'scope_unverified'
            provider.verify_send_scope(chat, source_id)
            if verify:
                verify()
            elif check_access() is not None:
                trace_notice('access_lost')
                return
            outcome = 'edit_unconfirmed' if receipt else 'send_unconfirmed'
            if receipt:
                try:
                    edit_notice(provider.endpoint, provider.reaction_key, job, chat, source_id, receipt, text)
                except EditWindowClosed:
                    if step < LOCAL_START or not verify:
                        raise
                    provider.verify_send_scope(chat, source_id)
                    verify()
                    receipt = None
            sending = not receipt
            if sending:
                receipt = provider.send(chat, text, source_id)
                if not valid_receipt(receipt):
                    trace_notice(outcome)
                    return
                trace_notice('preflight_receipt' if step == stages.PREFLIGHT else 'initial_receipt')
            outcome = 'journal_unconfirmed'
            with closing(accounts.connect()) as db, db:
                if sending and step >= LOCAL_START:
                    db.execute('INSERT OR REPLACE INTO voice_notice_clock VALUES (?,unixepoch())', (job,))
                db.execute('UPDATE voice_notices SET receipt=?,reserved=0 WHERE job=? AND generation=? AND step=?',
                           (receipt,job,generation,step))
            return True
        except Exception:
            trace_notice(outcome)
            # Never resend a notice or fail a transcript because the notice was uncertain.
            return
    return notify


def finalize_local(accounts, provider, generation, chat, source, action, event, epoch, token):
    """Close only a confirmed local progress notice before releasing the finish lease."""
    if not event or not getattr(provider,'reaction_key',None):
        return
    try:
        ref = provider.endpoint.ref
        with closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT e.ref, d.language FROM invocation_event_refs e
                JOIN invocation_delivery d ON d.action=?
                JOIN automation_runtime r ON r.key=d.automation AND r.epoch=d.epoch
                WHERE e.account=? AND e.generation=? AND e.chat=? AND e.message_id=?
                  AND e.kind=? AND e.source_time=? AND d.audio_binding IS NOT NULL
                  AND d.state='confirmed' AND d.epoch=? AND r.owner=? AND r.expires>unixepoch()""",
                (action,ref,generation,chat,source,*event,epoch,sha256(token.encode()).hexdigest())).fetchone()
            if not row or not account_is_current(db,ref,generation):
                return
            job = notice_job(ref,generation,chat,source,row[0])
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_notices'").fetchone():
                return
            notice = db.execute("""SELECT receipt FROM voice_notices WHERE job=? AND generation=?
                AND step>=? AND step<? AND reserved=0""",(job,generation,LOCAL_START,LOCAL_FINAL)).fetchone()
            if not notice or not valid_receipt(notice[0]):
                return
            db.execute('UPDATE voice_notices SET step=?,reserved=1,updated=unixepoch() WHERE job=?',
                       (LOCAL_FINAL,job))
        provider.verify_send_scope(chat,source)
        edit_notice(provider.endpoint,provider.reaction_key,job,chat,source,notice[0],
                    translate('voice.local.ended',row[1]))
        with closing(accounts.connect()) as db, db:
            db.execute('UPDATE voice_notices SET reserved=0 WHERE job=? AND step=?',(job,LOCAL_FINAL))
    except Exception:
        # A notice failure never reopens an already confirmed reply.
        trace_notice('final_edit_unconfirmed')
