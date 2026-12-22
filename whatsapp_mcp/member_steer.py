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


def review_source(source, steer):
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
