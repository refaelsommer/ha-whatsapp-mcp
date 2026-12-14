"""One private, receipt-bound progress notice per verified owner audio request."""
from contextlib import closing
from hashlib import sha256
import json
import re

import voice_stages as stages
from accounts import account_is_current
from drive_jobs import PROGRESS_INCREMENT_PERCENT, valid_receipt
from scoped_progress import edit_notice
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
        row = db.execute('SELECT step,receipt,reserved FROM voice_notices WHERE job=? AND generation=?',
                         (job,generation)).fetchone()
        if row is None:
            if step >= 100 and step not in (stages.PREFLIGHT, stages.START):
                # Short clips or early failures only need the final invocation reply.
                return
            db.execute('INSERT INTO voice_notices VALUES (?,?,NULL,?,1,unixepoch())', (job,generation,step))
            return (None,)
        previous, receipt, reserved = row
        if (reserved or previous >= step or not valid_receipt(receipt)
                or (previous < stages.PREFLIGHT and (previous >= 100 or step >= stages.PREFLIGHT))):
            return
        db.execute('UPDATE voice_notices SET reserved=1,step=?,updated=unixepoch() WHERE job=?', (step,job))
        return (receipt,)


def _job(ref, generation, chat, source_id, event_ref):
    binding = json.dumps(['voice',ref,generation,chat,source_id,event_ref],separators=(',',':'))
    return 'media_' + sha256(binding.encode()).hexdigest()[:32]


def note_claimed(db, ref, generation, chat, source_id, event_ref):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_notices'").fetchone():
        return False
    return db.execute('SELECT 1 FROM voice_notices WHERE job=? AND generation=? AND step>=?',
                      (_job(ref,generation,chat,source_id,event_ref),generation,stages.NOTE_BASE)).fetchone() == (1,)


def _claim_note(accounts, ref, generation, job):
    """Advance only this confirmed preflight. No network operation under the lock."""
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation) or not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_notices'").fetchone():
            return False
        row = db.execute('SELECT receipt FROM voice_notices WHERE job=? AND generation=? AND step=? AND reserved=0',
                         (job, generation, stages.PREFLIGHT)).fetchone()
        if not row or not valid_receipt(row[0]):
            return False
        db.execute('UPDATE voice_notices SET step=?,updated=unixepoch() WHERE job=?',
                   (stages.NOTE_BASE + stages.START, job))
        return True


def make_voice_progress(accounts, provider, ref, generation, chat, source_id, event_ref, language, check_access, *,
                        direct=False, early_note=False):
    """Internal invocation callback only. Standalone archive reads never opt in."""
    if (not callable(check_access) or not valid_receipt(source_id)
            or not isinstance(event_ref,str) or not re.fullmatch('[0-9a-f]{32}',event_ref)
            or language not in ('en','he') or provider.endpoint.ref != ref
            or 'send_message' not in provider.endpoint.allowed_tools
            or not isinstance(provider.reaction_key,str) or not re.fullmatch('[0-9a-f]{64}',provider.reaction_key)):
        trace_notice('ineligible')
        return None
    job = _job(ref, generation, chat, source_id, event_ref)

    def notify(percent=None, *, stage=None, part=None, total=None, gaps=0):
        if stage is not None:
            if not direct or (stage == 'download' and percent == 0):
                return
            if stage == 'note_claim':
                return early_note and check_access() is None and _claim_note(accounts, ref, generation, job)
            step, key, coverage = stages.notice(stage, percent, part, total, gaps=gaps)
            if gaps and stage == 'translate':
                key = 'voice.stage.translate_partial'
            if early_note:
                step += stages.NOTE_BASE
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

    def dispatch(step, key, percent, *, part=None, total=None, gaps=0):
        outcome = 'reservation_failed'
        try:
            reservation = _reserve(accounts, ref, generation, job, step)
            if not reservation:
                return
            receipt, = reservation
            completed = (part or 0) - gaps
            text = translate(key, language, percent=percent, part=part or 1, total=total,
                             completed=completed, gaps=gaps)
            if gaps and step == stages.STOP:
                text = translate('voice.stage.stopped_partial', language, status=text,
                                 completed=completed-1, gaps=gaps)
            outcome = 'scope_unverified'
            provider.verify_send_scope(chat, source_id)
            if check_access() is not None:
                trace_notice('access_lost')
                return
            outcome = 'edit_unconfirmed' if receipt else 'send_unconfirmed'
            if receipt:
                edit_notice(provider.endpoint, provider.reaction_key, job, chat, source_id, receipt, text)
            else:
                receipt = provider.send(chat, text, source_id)
                if not valid_receipt(receipt):
                    trace_notice(outcome)
                    return
                trace_notice('preflight_receipt' if step == stages.PREFLIGHT else 'initial_receipt')
            outcome = 'journal_unconfirmed'
            with closing(accounts.connect()) as db, db:
                db.execute('UPDATE voice_notices SET receipt=?,reserved=0 WHERE job=? AND generation=? AND step=?',
                           (receipt,job,generation,step))
            return True
        except Exception:
            trace_notice(outcome)
            # Never resend a notice or fail a transcript because the notice was uncertain.
            return
    return notify
