"""Consume verified same-chat continuations while the original owner still holds the lane."""
from contextlib import closing, nullcontext
from invocation_provider import mark_reply_ready
from hashlib import sha256

from assignments import require_owner
from invocation_identity import require_active_owner, invocation_action_key
from invocation_text import STEER_PAGE
from tool_failures import outcome

NAME = 'invocation_steer'
MAX_ANSWER = 512


class QueueChanged(ValueError):
    """The final claim must yield to a newly queued source."""


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_steers(
        event TEXT PRIMARY KEY, parent TEXT NOT NULL, state TEXT NOT NULL,
        proof TEXT NOT NULL, receipt TEXT, deadline INTEGER NOT NULL)""")


def schema(common):
    from automation_schema import tool
    spec = tool(NAME, 'Direct owner only. Poll with original active start chat, message, executor and epoch '
        'immediately before finish and about once a minute during long work. On steer_pending apply instruction once to this task, '
        'then acknowledge with ack_event_ref. Optional short answer replies once to that question. '
        'Drain steers in arrival order ahead of waiting requests. Continue original work. No new start, lease or replay. On cancelled_by_user stop silently.',
        {**common,'pending_only':dict(type='boolean',description='Heartbeat and return only pending boolean. Use alone on the original fence. Keep tighter independent lease checks.'),
         'ack_event_ref':dict(type='string',pattern='^[0-9a-f]{32}$'),
         'answer':dict(type='string',minLength=2,maxLength=MAX_ANSWER)})
    spec['inputSchema']['required'] = list(common)
    return spec


def candidates(db, action, ref, generation, chat):
    """Snapshot eligible owner sources only. Never mutate or reorder waiting jobs."""
    rows = db.execute("""SELECT q.action,q.event_ref,e.message_id,e.kind,unixepoch(e.source_time),q.deadline
        FROM invocation_queue p JOIN invocation_queue q ON q.responder=p.responder AND q.account=p.account
        AND q.generation=p.generation AND q.chat=p.chat AND q.seq>p.seq
        JOIN invocation_event_refs e ON e.ref=q.event_ref AND e.account=q.account
        AND e.generation=q.generation AND e.chat=q.chat
        WHERE p.action=? AND p.account=? AND p.generation=? AND p.chat=? AND p.deadline>=unixepoch()
        AND NOT EXISTS(SELECT 1 FROM invocation_outbox WHERE action=p.action)
        AND e.kind='new' AND unixepoch() BETWEEN unixepoch(e.source_time) AND q.deadline
        AND NOT EXISTS(SELECT 1 FROM participant_sources WHERE account=q.account AND generation=q.generation
                       AND chat=q.chat AND message_id=e.message_id)
        AND NOT EXISTS(SELECT 1 FROM automation_actions WHERE action=q.action)
        AND NOT EXISTS(SELECT 1 FROM emptied_invocations WHERE action=q.action)
        AND NOT EXISTS(SELECT 1 FROM invocation_approval_notices WHERE action=q.action)
        AND NOT EXISTS(SELECT 1 FROM invocation_approval_events WHERE event_ref=q.event_ref)
        ORDER BY q.seq""",(action,ref,generation,chat))
    return [row for row in rows if row[0] == invocation_action_key(ref,generation,chat,row[2])]


def next_steer(rows, archive, names, chat):
    for start in range(0, len(rows), STEER_PAGE):
        page = rows[start:start+STEER_PAGE]
        data = archive(dict(operation='next_steer', jid=chat, names=names,
                            targets=[(row[2],row[4]) for row in page]))
        if data == {'index':None}:
            continue
        index = data.get('index')
        if type(index) is not int or not 0 <= index < len(page) or not data.get('instruction'):
            raise ValueError('Steering source verification unavailable')
        return start + index, data['instruction']
    return None, None


def heartbeat(db,library,key,parent,args):
    row = db.execute("""SELECT deadline FROM invocation_queue WHERE action=? AND deadline>unixepoch()
        AND NOT EXISTS(SELECT 1 FROM invocation_outbox WHERE action=?)""",(parent,parent)).fetchone()
    if not row:
        raise ValueError('Steer requires a live queued invocation')
    runtime = library.delivery_key(db,key,parent)
    library.state.call(db,'automation_lease',runtime,dict(operation='renew',
                       executor_token=args['executor_token'],epoch=args['epoch']))
    db.execute('UPDATE automation_runtime SET expires=min(expires,?) WHERE key=?',(row[0],runtime))


def close_offers(db, parent):
    # A consumed or offered child must never wake independently after a user stop.
    db.execute("""INSERT OR IGNORE INTO emptied_invocations
        SELECT q.action,q.deadline FROM invocation_queue q JOIN invocation_steers s ON s.event=q.event_ref
        WHERE s.parent=? AND s.state='offered'""",(parent,))
    db.execute("""DELETE FROM invocation_queue WHERE event_ref IN
        (SELECT event FROM invocation_steers WHERE parent=? AND state='offered')""",(parent,))
    db.execute("DELETE FROM invocation_steers WHERE parent=? AND state='offered'",(parent,))


def pending(**fields):
    return outcome(dict(state='steer_pending',automatic_retry=False,
                        next_step='Use invocation_steer on the original active lease. Incorporate and acknowledge the update before finishing. No replay.',
                        **fields), False)


def check(library, ref, generation, key, args, names, archive, session, *, finishing=False):
    """Return (tool result, transactional guard). External reads never hold the registry writer."""
    provider = session.provider
    accounts = library.accounts
    peek = args.get('pending_only',False)
    if peek and ('ack_event_ref' in args or 'answer' in args):
        raise ValueError('Use pending_only without acknowledgment or answer')
    chat = args['chat_jid']
    ack = args.get('ack_event_ref')
    answer = args.get('answer')
    if answer is not None and (not ack or not answer.startswith('🤖') or not answer[1:].strip()):
        raise ValueError('A steer answer needs a pending update and an AI prefix')

    def active(db):
        require_owner(db,key)
        return require_active_owner(db,ref,generation,key,args)

    def prior(db, parent):
        saved = db.execute('SELECT state,receipt FROM invocation_steers WHERE event=? AND parent=? AND deadline>=unixepoch()',
                           (ack,parent)).fetchone()
        if saved and saved[0] != 'offered':
            return outcome(dict(state=saved[0],receipt=saved[1],automatic_retry=False),False)

    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE' if peek else 'BEGIN')
        if finishing:
            from invocation_identity import fenced_action
            parent = fenced_action(db,ref,generation,chat,args['message_id'],args['executor_token'],args['epoch'])
        else:
            parent = active(db)
            if peek:
                heartbeat(db,library,key,parent,args)
            if ack:
                saved = prior(db,parent)
                if saved:
                    return saved, None
        rows = candidates(db,parent,ref,generation,chat)
        if rows and finishing:
            active(db)

    index, instruction = next_steer(rows, archive, names, chat)

    def guard(db):
        # A new tail cannot invalidate the current offer. A final claim must
        # compare the entire snapshot, including arrivals behind ordinary jobs.
        current = candidates(db,parent,ref,generation,chat)
        end = None if index is None else index + 1
        if current[:end] != rows[:end]:
            raise QueueChanged()

    if index is None:
        if ack:
            raise ValueError('Steer no longer pending')
        if peek:
            return outcome(dict(pending=False),False),None
        return (None,guard) if finishing else (outcome(dict(state='idle'),False),None)

    action,event,mid,kind,stamp,deadline = rows[index]
    if ack and ack != event:
        raise ValueError('Steer no longer pending')
    proof = sha256(instruction.encode()).hexdigest()
    if answer:
        provider.verify_send_scope(chat,mid)
    # Serialize with late receipt workers and concurrent acknowledgments.
    # Claim each transition durably before I/O and never hold SQLite during it.
    with session.reaction_lock(generation, chat) if not peek else nullcontext():
        with closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if active(db) != parent:
                raise ValueError('Active requesting account required')
            if ack:
                saved = prior(db,parent)
                if saved:
                    return saved,None
            guard(db)
            if peek:
                return outcome(dict(pending=True),False),None
            db.execute('DELETE FROM invocation_steers WHERE deadline<unixepoch()')
            if not ack:
                first_offer = db.execute("INSERT OR IGNORE INTO invocation_steers VALUES(?,?,'offered',?,NULL,?)",
                           (event,parent,proof,deadline)).rowcount
            else:
                state = 'uncertain' if answer else 'accepted'
                if not db.execute("""UPDATE invocation_steers SET state=? WHERE event=? AND parent=?
                            AND state='offered' AND proof=?""",(state,event,parent,proof)).rowcount:
                    raise ValueError('Steer not observed under this request')
                # Reserve before any I/O. Neither a lost result nor a stale wake may redispatch.
                db.execute('INSERT INTO emptied_invocations VALUES(?,?)',(action,deadline))
                db.execute('DELETE FROM invocation_queue WHERE action=?',(action,))
        if not ack:
            if first_offer:
                session.begin_reactions(chat, mid, action, claim=True)
            return pending(event_ref=event,instruction=instruction),None
        mark_reply_ready(provider, chat, mid, before_send=bool(answer))
    if not answer:
        return outcome(dict(state=state,automatic_retry=False),False),None
    try:
        receipt = provider.send(chat,answer,mid)
        with closing(accounts.connect()) as db, db:
            db.execute("UPDATE invocation_steers SET state='answered',receipt=? WHERE event=? AND parent=?",
                       (receipt,event,parent))
        return outcome(dict(state='answered',receipt=receipt,automatic_retry=False),False),None
    except Exception:
        return outcome(dict(state='uncertain',automatic_retry=False,next_step='Stop. Reconcile the original status reply. Never resend.'),False),None
