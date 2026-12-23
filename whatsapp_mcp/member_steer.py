"""Continue a member's own prior turn inside the existing member message window."""
from collections import namedtuple
import json

from automation_state import digest
from invocation_steer import parse
from invocation_timing import INVOCATION_WINDOW_SECONDS
import member_contract as contract
import member_history
from member_policy import defaults


_Turn = namedtuple('_Turn', 'ref message kind state receipt grant topic rules generation expires stamp now')


def review_source(source, steer, instructions=()):
    if instructions:
        return json.dumps(dict(question=source, steer=steer, active_steers=instructions), ensure_ascii=False, sort_keys=True)
    if steer is None:
        return source
    return json.dumps(dict(question=source, steer=steer), ensure_ascii=False, sort_keys=True)


def remember(db, event, source):
    """Inside the final dispatch transaction. Only sent rows with receipts can link."""
    generation, = db.execute('SELECT generation FROM member_invocations WHERE ref=?',(event,)).fetchone()
    revision, _ = defaults(db,generation)
    db.execute("""DELETE FROM member_steer_sources WHERE event_ref IN
        (SELECT ref FROM member_invocations WHERE expires<=unixepoch())""")
    db.execute('INSERT INTO member_steer_sources VALUES(?,?,?)', (event,revision,digest(source)))


def resolve(responder, db, event, policy, source):
    names = responder.profiles.get(policy['account_ref'],{}).get('signal',{}).get('invocation_names','')
    instruction = parse(source,names.split(',')) if names else None
    if not instruction:
        return None
    # Select the immediate predecessor before checking grant, receipt, or state.
    rows = db.execute("""SELECT i.ref,i.message,i.kind,i.state,i.receipt,i.grant_id,
                i.topic_revision,i.rule_revision,i.generation,i.expires,unixepoch(i.source_time),unixepoch()
            FROM member_invocations c JOIN member_invocations i ON i.generation=c.generation
                AND i.chat=c.chat AND i.participant=c.participant AND i.rowid<=c.rowid
            WHERE c.ref=? ORDER BY i.rowid DESC LIMIT 2""",(event,)).fetchall()
    rows = [_Turn(*row) for row in rows]
    if not rows or rows[0].kind != 'new':
        return None
    missing = dict(state='no_context',instruction=instruction)
    if len(rows)!=2 or member_history.restricts_window(policy):
        return missing
    current, prior = rows
    if ((prior.grant, prior.topic, prior.rules) != (current.grant, current.topic, current.rules)
            or prior.message == current.message or prior.kind not in ('new','edit')
            or prior.expires <= prior.now or prior.stamp is None or current.stamp is None
            or not prior.now-INVOCATION_WINDOW_SECONDS <= prior.stamp <= current.stamp <= prior.now):
        return missing
    if prior.state in ('pending','preparing','dispatching'):
        # Do not mint another token, modify the parent, or acknowledge a second send.
        raise ValueError('Earlier member invocation pending')
    if prior.state != 'sent' or not prior.receipt:
        return missing
    revision, _ = defaults(db,prior.generation)
    proof = db.execute("""SELECT source_sha256 FROM member_steer_sources
        WHERE event_ref=? AND default_revision=?""",(prior.ref,revision)).fetchone()
    if not proof:
        return missing
    # Exactly the existing member window. Do not use another chat or a history fallback.
    before = responder.verify_chat_read(db,event,before=contract.MAX_CONTEXT_MESSAGES)
    matches = [row for row in before if row.get('id') == prior.message]
    if len(matches)!=1 or any(matches[0].get(k) for k in
            ('deleted','revoked','forwarded','forwarded_many_times','media_type')):
        return missing
    text = matches[0].get('text')
    if not isinstance(text,str) or len(text)>contract.MAX_CONTEXT_TEXT_CHARS or digest(text)!=proof[0]:
        return missing
    try:
        verified = responder.source(db,prior.ref)
    except ValueError:
        return missing
    if text != verified or responder.lookup(db,event) != policy:
        return missing
    return dict(state='linked',instruction=instruction,previous_source_text=text)


# Use the same lane boundary for wake selection and rule claims. A delayed
# webhook for a waiting question must not compete for the active turn's steers.
WAITING_BEHIND_ACTIVE = """i.kind='new' AND EXISTS (SELECT 1 FROM member_invocations prior
    WHERE prior.generation=i.generation AND prior.chat=i.chat AND prior.participant=i.participant
    AND prior.grant_id=i.grant_id AND prior.topic_revision=i.topic_revision
    AND prior.rule_revision=i.rule_revision AND prior.rowid<i.rowid
    AND prior.kind IN ('new','edit') AND prior.expires>unixepoch() AND prior.state='preparing')"""


class Pending(ValueError):
    """The authenticated draft must be recomputed before any final claim."""


_Candidate = namedtuple('_Candidate','ref message kind state receipt grant topic rules generation expires stamp live bot parent')
_Batch = namedtuple('_Batch', 'rows refs instructions')
EMPTY = _Batch(None, (), ())


def _successors(db, event):
    # Compare the same actor's journal again inside the final claim. Never hold
    # the registry write lock while calling the worker or reading its archive.
    rows = db.execute("""SELECT i.ref,i.message,i.kind,i.state,i.receipt,i.grant_id,
                i.topic_revision,i.rule_revision,i.generation,i.expires,unixepoch(i.source_time),
                i.expires>unixepoch(),i.wake_bot,i.steer_parent
            FROM member_invocations c JOIN member_invocations i ON i.generation=c.generation
                AND i.chat=c.chat AND i.participant=c.participant AND i.rowid>=c.rowid
            WHERE c.ref=? ORDER BY i.rowid LIMIT ?""",
            (event,contract.MAX_CONTEXT_MESSAGES+1)).fetchall()
    return [_Candidate(*row) for row in rows]


def _plain(row, text):
    return (not any(row.get(k) for k in ('deleted','revoked','forwarded','forwarded_many_times','media_type'))
            and row.get('text') == text and len(text)<=contract.MAX_CONTEXT_TEXT_CHARS)


def active(responder, db, event, policy, source):
    """Collect verified steers in arrival order without consuming waiting questions."""
    names = responder.profiles.get(policy['account_ref'],{}).get('signal',{}).get('invocation_names','')
    if not names or member_history.restricts_window(policy) or len(source)>contract.MAX_CONTEXT_TEXT_CHARS:
        return EMPTY
    rows = _successors(db,event)
    if not rows or rows[0].kind not in ('new','edit'):
        return EMPTY
    parent = rows[0]
    now, = db.execute('SELECT unixepoch()').fetchone()
    stamp = parent.stamp
    refs, instructions = [], []
    for row in rows[1:]:
        if (row.kind!='new' or row.receipt is not None or row.message==parent.message
                or (row.grant,row.topic,row.rules)!=(parent.grant,parent.topic,parent.rules)
                or not row.live or row.bot not in ('',responder.bot)
                or stamp is None or row.stamp is None or not now-INVOCATION_WINDOW_SECONDS<=stamp<=row.stamp<=now):
            break
        # A previous turn may have consumed rows after this queued question.
        # They cannot contribute to this turn or block a later instruction.
        if row.parent and row.state in ('steered','steer_closed','cancelled'):
            continue
        if row.state!='pending' or row.parent not in (None,event):
            break
        text = responder.source(db,row.ref)
        instruction = parse(text,names.split(','))
        if not instruction:
            # Retain this row in the snapshot for the transactional recheck.
            continue
        window = responder.verify_chat_read(db,row.ref,before=contract.MAX_CONTEXT_MESSAGES,include_target=True)
        matches = [m for m in window[:-1] if m.get('id')==parent.message]
        if (len(matches)!=1 or not _plain(matches[0],source)
                or not _plain(window[-1],text) or window[-1].get('reply_to')):
            break
        refs.append(row.ref)
        instructions.append(instruction)
        stamp = row.stamp
    return _Batch(rows,tuple(refs),tuple(instructions))


def check_snapshot(db, event, batch):
    if batch.rows is not None and _successors(db,event)[1:]!=batch.rows[1:]:
        raise Pending('Refresh the original member rules before finishing')


def reserve(db, event, batch):
    """Return only newly bound children so refreshed rules cannot repeat feedback."""
    check_snapshot(db,event,batch)
    if batch.rows is None:
        return ()
    added = []
    for row in batch.rows[1:]:
        if row.parent==event and row.state=='pending' and row.ref not in batch.refs:
            raise ValueError('Member steering source unavailable')
    for i,row in enumerate(batch.rows):
        if row.ref in batch.refs and row.parent is None:
            # Do not race the admission worker's initial eyes marker.
            if not db.execute("""UPDATE member_invocations SET steer_parent=?
                    WHERE ref=? AND feedback_until<=unixepoch()""",(event,row.ref)).rowcount:
                raise Pending('Member receipt still in progress')
            batch.rows[i] = row._replace(parent=event)
            added.append(row.message)
    return added


def consume(db, event, batch):
    check_snapshot(db,event,batch)
    for ref in batch.refs:
        if db.execute("""UPDATE member_invocations SET state='steered'
                WHERE ref=? AND state='pending' AND receipt IS NULL AND steer_parent=?""",(ref,event)).rowcount != 1:
            raise ValueError('Member steering changed')
    return tuple(row.message for row in batch.rows or () if row.ref in batch.refs)
