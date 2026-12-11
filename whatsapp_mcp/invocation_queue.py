"""Durable per-responder FIFO, shared by the native account publishers."""
from contextlib import closing
import hashlib
import json
import logging
from typing import NamedTuple, Optional, Tuple

from invocation_timing import QUEUE_REWAKE_SECONDS


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_queue (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, responder TEXT NOT NULL,
        account TEXT NOT NULL, generation TEXT NOT NULL, chat TEXT NOT NULL,
        action TEXT NOT NULL UNIQUE, event_ref TEXT NOT NULL, deadline INTEGER NOT NULL,
        next_wake INTEGER NOT NULL DEFAULT 0)""")
    if "resend_version" not in {row[1] for row in db.execute("PRAGMA table_info(invocation_queue)")}:
        db.execute("ALTER TABLE invocation_queue ADD COLUMN resend_version INTEGER NOT NULL DEFAULT 0")
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_lanes (
        lane TEXT PRIMARY KEY, responder TEXT NOT NULL, account TEXT NOT NULL,
        generation TEXT NOT NULL, chat TEXT NOT NULL, UNIQUE(responder,account,generation,chat))""")
    db.execute("CREATE TABLE IF NOT EXISTS emptied_invocations (action TEXT PRIMARY KEY, deadline INTEGER NOT NULL)")
    db.execute('CREATE INDEX IF NOT EXISTS invocation_chat_fifo ON invocation_queue(responder,account,generation,chat,seq)')
    db.execute('CREATE INDEX IF NOT EXISTS invocation_fifo ON invocation_queue(responder,seq)')


def lane_key(responder, account, generation, chat):
    identity = json.dumps([responder,account,generation,chat], separators=(',', ':'))
    # Internal namespace cannot be expressed as a public automation key.
    return ':' + hashlib.sha256(identity.encode()).hexdigest()


def grok_enabled(db):
    from assignments import default_responder, effective_owner, RESPONDER
    mode = default_responder(db)
    return effective_owner(db,RESPONDER,mode)=='grok'


def enqueue(db, responder, account, generation, chat, action, ref, deadline):
    db.execute('DELETE FROM emptied_invocations WHERE deadline < unixepoch()')
    if was_emptied(db, action):
        return
    db.execute("""INSERT INTO invocation_queue(responder,account,generation,chat,action,event_ref,deadline)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(action) DO UPDATE SET
        event_ref=excluded.event_ref, deadline=excluded.deadline, next_wake=0
        WHERE NOT EXISTS(SELECT 1 FROM automation_actions WHERE key=excluded.responder AND action=excluded.action)""",
        (responder, account, generation, chat, action, ref, deadline))


def was_emptied(db, action):
    return db.execute("SELECT 1 FROM emptied_invocations WHERE action=? AND deadline>=unixepoch()", (action,)).fetchone()


class QueueCard(NamedTuple):
    responder: str
    account_name: str
    chat_name: str
    waiting: int
    total: int
    through: int
    resend: Optional[Tuple[int, str, int]]


def _grouped_queues(db):
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'invocation_queue' not in tables:
        return None
    label = "q.chat"
    if {'named_aliases', 'named_read_labels'} <= tables:
        label = """coalesce((SELECT min(n.label) FROM named_aliases a JOIN named_read_labels n
            USING(account,generation,alias) WHERE a.account=q.account AND a.generation=q.generation
            AND a.jid=q.chat AND n.label<>a.alias),q.chat)"""
    return f"""SELECT q.responder,s.name AS account_name,{label} AS chat_name,
            count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM automation_actions a WHERE a.action=q.action)) AS waiting,
            count(*) AS total,max(q.seq) AS through,q.account,q.generation,q.chat,min(q.seq) AS first
        FROM invocation_queue q JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
        WHERE (q.deadline>=unixepoch() OR EXISTS (SELECT 1 FROM automation_actions a
            WHERE a.action=q.action AND a.state!='complete'))
        AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE a.action=q.action AND a.state='complete')
        GROUP BY q.responder,q.account,q.generation,q.chat"""


def active_queues(accounts, *, include_identity=False):
    with closing(accounts.connect()) as db:
        query = _grouped_queues(db)
        if query is None:
            return []
        columns = "responder,account_name,chat_name,waiting,total,through"
        if include_identity:
            columns += ",account,generation,chat"
        return db.execute(f"WITH groups AS ({query}) SELECT {columns} FROM groups ORDER BY first").fetchall()


def queue_cards(accounts):
    """Read counts and the eligible resend target at the same database snapshot."""
    with closing(accounts.connect()) as db:
        query = _grouped_queues(db)
        if query is None:
            return []
        rows = db.execute(f"""WITH groups AS ({query})
            SELECT g.responder,g.account_name,g.chat_name,g.waiting,g.total,g.through,
                   head.seq,head.event_ref,head.resend_version FROM groups g
            LEFT JOIN invocation_queue head ON head.seq=g.first
              AND g.account NOT IN (SELECT ref FROM deleting)
              AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE a.action=head.action)
            ORDER BY g.first""")
        return [QueueCard(*row[:6], row[6:] if row[6] is not None else None) for row in rows]


def _resend_target(db, through):
    # Use the oldest visible row of the displayed chat. An unresolved head
    # keeps later rows behind it. Never substitute a newer arrival.
    row = db.execute("""SELECT q.seq,q.event_ref,q.resend_version,
        EXISTS(SELECT 1 FROM automation_actions a WHERE a.action=q.action)
        FROM invocation_queue q JOIN invocation_queue anchor USING(responder,account,generation,chat)
        JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
        WHERE anchor.seq=? AND q.seq<=anchor.seq AND q.account NOT IN (SELECT ref FROM deleting)
        AND (q.deadline>=unixepoch() OR EXISTS(SELECT 1 FROM automation_actions a
            WHERE a.action=q.action AND a.state!='complete'))
        AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE a.action=q.action AND a.state='complete')
        ORDER BY q.seq LIMIT 1""",(through,)).fetchone()
    return row[:3] if row and not row[3] else None


def resend_target(accounts, through):
    with closing(accounts.connect()) as db:
        return _resend_target(db, through)


def resend_trigger(accounts, seq, event_ref, version):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if _resend_target(db, seq) != (seq,event_ref,version):
            return False
        # The normal publisher claims this same reference, checking assignment,
        # journal, lease, freshness and FIFO again before emitting the notice.
        db.execute('UPDATE invocation_queue SET next_wake=0,resend_version=resend_version+1 WHERE seq=?',(seq,))
        return True


def empty_queue(accounts, through):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        # The sequence identifies the displayed queue and bounds the confirmed snapshot.
        db.execute("""INSERT OR IGNORE INTO emptied_invocations
            SELECT q.action,q.deadline FROM invocation_queue q JOIN invocation_queue anchor
            USING(responder,account,generation,chat)
            WHERE anchor.seq=? AND q.seq<=anchor.seq AND q.deadline>=unixepoch()
            AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE a.action=q.action)""", (through,))
        db.execute("""DELETE FROM invocation_queue WHERE action IN
            (SELECT action FROM emptied_invocations)""")


def _terminal_reaction(terminal, *marker):
    try:
        return terminal(*marker)
    except Exception:
        # The journal already committed. A missing reaction cannot undo its
        # fence or justify dispatching again.
        logging.warning('Invocation recovery reaction unconfirmed')
        return 'unconfirmed'


def reset_queue(accounts, through, interrupted, terminal=None):
    """Discard exactly the confirmed chat snapshot and fence its existing executions."""
    markers = []
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute("""SELECT q.action,q.deadline,q.account,q.generation,q.chat,q.event_ref FROM invocation_queue q
            JOIN invocation_queue anchor USING(responder,account,generation,chat)
            JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
            WHERE anchor.seq=? AND q.seq<=anchor.seq""", (through,)).fetchall()
        for action, deadline, account, generation, chat, ref in rows:
            journal = db.execute("SELECT key,state,evidence FROM automation_actions WHERE action=?",
                                 (action,)).fetchall()
            for key, state, evidence in journal:
                if state == 'complete':
                    continue
                delivery = db.execute("""SELECT epoch,state,receipt FROM invocation_delivery
                    WHERE automation=? AND action=?""", (key,action)).fetchone()
                if not delivery:
                    raise ValueError('Missing dispatch record')
                epoch, phase, receipt = delivery
                if phase == 'finishing' and (action,epoch) not in interrupted:
                    raise ValueError('Dispatch in progress')
                prior = json.loads(evidence or '{}')
                markers.append((account,generation,chat,ref,'✅' if receipt else '❌'))
                prior['outcome'] = 'admin_queue_reset'
                if receipt:
                    prior['receipt'] = receipt
                prior['delivery'] = 'confirmed' if receipt else 'unknown'
                db.execute("UPDATE automation_actions SET state='complete',evidence=? WHERE key=? AND action=?",
                           (json.dumps(prior),key,action))
                db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE automation=? AND action=?",
                           (key,action))
                db.execute("UPDATE automation_runtime SET owner='',expires=0 WHERE key=? AND epoch=?",(key,epoch))
            db.execute('INSERT OR IGNORE INTO emptied_invocations VALUES(?,?)',(action,deadline))
            db.execute('DELETE FROM invocation_queue WHERE action=?',(action,))
    if terminal:
        for marker in markers:
            _terminal_reaction(terminal, *marker)


def retire_unreserved_ref(accounts, account, generation, event_ref):
    with closing(accounts.connect()) as db, db:
        db.execute("""DELETE FROM invocation_queue AS q
            WHERE q.account=? AND q.generation=? AND q.event_ref=?
            AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE a.action=q.action)""",
            (account, generation, event_ref))


def head(db, responder):
    # The durable action journal owns reserved/uncertain sends. Never dispatch
    # them again. Its reservation checks also prevent passing an uncertain send.
    db.execute("""DELETE FROM invocation_queue AS q WHERE responder=? AND
        (deadline<unixepoch() OR NOT EXISTS(SELECT 1 FROM accounts a WHERE
         a.ref=q.account AND a.request_key=q.generation AND a.ref NOT IN (SELECT ref FROM deleting))
         OR EXISTS(SELECT 1 FROM automation_actions a WHERE a.key=q.responder
                   AND a.action=q.action AND a.state='complete') OR EXISTS(SELECT 1 FROM invocation_lanes l JOIN automation_actions a ON a.key=l.lane WHERE l.responder=q.responder AND a.action=q.action AND a.state='complete'))""", (responder,))
    return db.execute("""SELECT account,generation,chat,action,event_ref,next_wake FROM invocation_queue
        WHERE responder=? ORDER BY seq LIMIT 1""", (responder,)).fetchone()


def cancel_expired_preparations(db, responder, only_action=None):
    """Called within the queue write transaction. A final dispatch first commits finishing."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='invocation_delivery'").fetchone():
        return
    rows = db.execute("""SELECT d.action,d.automation,d.epoch FROM invocation_delivery d
        JOIN automation_runtime r ON r.key=d.automation
        JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
        WHERE (d.automation=? OR d.automation IN (SELECT lane FROM invocation_lanes WHERE responder=?)) AND d.state IN ('starting','preparing') AND d.final_hash IS NULL
        AND NOT EXISTS(SELECT 1 FROM invocation_outbox j WHERE j.action=d.action AND j.state IN ('queued','processing'))
        AND (? IS NULL OR d.action=?) AND d.receipt IS NULL AND d.ack IS NULL AND a.state='reserved'
        AND (d.epoch<r.epoch OR (d.epoch=r.epoch AND r.expires<=unixepoch()))""", (responder,responder,only_action,only_action)).fetchall()
    for action, runtime, epoch in rows:
        # Expiry ends execution authority. Preserve reservations as delivery unknown
        # so another source can start, but a child send cannot be replayed.
        if runtime.startswith(':'):
            db.execute("""UPDATE automation_actions SET state='uncertain'
                WHERE key=? AND state='reserved' AND length(action)=68 AND substr(action,1,4)='sub.'
                AND substr(action,5) NOT GLOB '*[^0-9a-f]*'
                AND EXISTS (SELECT 1 FROM automation_runtime WHERE key=? AND epoch=? AND expires<=unixepoch())""",
                (runtime,runtime,epoch))
        db.execute("UPDATE automation_runtime SET owner='',expires=0 WHERE key=? AND epoch=? AND expires<=unixepoch()",
                   (runtime,epoch))
        db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?", (action,))
        db.execute("""UPDATE automation_actions SET state='complete',
            evidence='{"outcome":"cancelled","reason":"lease expired before final dispatch"}'
            WHERE key=? AND action=?""", (runtime, action))


def lane_work_pending(db, key):
    return db.execute("""SELECT 1 FROM invocation_lanes l JOIN automation_runtime r ON r.key=l.lane
        WHERE l.responder=? AND r.expires>unixepoch() UNION ALL
        SELECT 1 FROM invocation_lanes l JOIN automation_actions a ON a.key=l.lane
        WHERE l.responder=? AND a.state!='complete' LIMIT 1""",(key,key)).fetchone()

def use_chat_lanes(db, responder):
    # Retain per-chat checkpoints across responder changes, even after leases drain.
    return grok_enabled(db) or bool(db.execute(
        "SELECT 1 FROM invocation_lanes WHERE responder=? LIMIT 1", (responder,)).fetchone())


def next_wake(accounts, responder, account, generation):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        cancel_expired_preparations(db, responder)
        now, = db.execute('SELECT unixepoch()').fetchone()
        # Remove stale and terminal entries without removing an unresolved lane head.
        db.execute("""DELETE FROM invocation_queue AS q WHERE responder=? AND (
            NOT EXISTS(SELECT 1 FROM accounts WHERE ref=q.account AND request_key=q.generation)
            OR EXISTS(SELECT 1 FROM automation_actions a JOIN invocation_lanes l ON l.lane=a.key
                WHERE l.responder=q.responder AND a.action=q.action AND a.state='complete')
            OR (deadline<? AND NOT EXISTS(SELECT 1 FROM automation_actions a
                WHERE a.action=q.action AND a.state!='complete')))""",(responder,now))
        if use_chat_lanes(db, responder):
            for ref,gen,chat,action,event_ref in chat_heads(db,responder,now):
                if (ref,gen) == (account,generation):
                    db.execute('UPDATE invocation_queue SET next_wake=? WHERE action=?',(now + QUEUE_REWAKE_SECONDS,action))
                    return chat,event_ref
            return None
        row = head(db, responder)
        if not row or row[:2] != (account, generation):
            return None
        now, = db.execute('SELECT unixepoch()').fetchone()
        if row[5] > now or db.execute("""SELECT 1 FROM automation_runtime WHERE key=? AND expires>?
            UNION ALL SELECT 1 FROM automation_actions WHERE key=? AND state!='complete' LIMIT 1""",
            (responder,now,responder)).fetchone():
            return None
        # A crash or lost Slack acknowledgment can repeat a wake, never a reservation.
        db.execute('UPDATE invocation_queue SET next_wake=? WHERE action=?', (now + QUEUE_REWAKE_SECONDS,row[3]))
        return row[2], row[4]

# Only HA creates hashed sub-action keys inside private per-chat lanes.
# A fresh parent reply can proceed; child reservations still use the full journal barrier.
UNCERTAIN_LANE_CHILD = """a.state='uncertain' AND length(a.action)=68
    AND substr(a.action,1,4)='sub.' AND substr(a.action,5) NOT GLOB '*[^0-9a-f]*'"""


def chat_heads(db, responder, now):
    """Return the oldest fresh, unfinished source for each account-bound destination."""
    return db.execute(f"""
        WITH pending AS (
            SELECT q.*,l.lane, journal.state AS action_state, row_number() OVER (
                PARTITION BY q.account,q.generation,q.chat ORDER BY q.seq
            ) AS position
            FROM invocation_queue q LEFT JOIN invocation_lanes l ON l.responder=q.responder AND l.account=q.account AND l.generation=q.generation AND l.chat=q.chat JOIN accounts a ON a.ref=q.account AND a.request_key=q.generation
            LEFT JOIN automation_actions journal ON journal.key IN (q.responder,l.lane) AND journal.action=q.action
            WHERE q.responder=? AND q.account NOT IN (SELECT ref FROM deleting)
            AND (q.deadline>=? OR journal.state IN ('reserved','uncertain'))
            AND (journal.state IS NULL OR journal.state!='complete')
        )
        SELECT account,generation,chat,action,event_ref FROM pending
        WHERE position=1 AND next_wake<=? AND action_state IS NULL AND NOT EXISTS (SELECT 1 FROM automation_runtime r WHERE r.key IN (responder,lane) AND r.expires>?) AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE a.key IN (pending.responder,pending.lane) AND a.state!='complete' AND NOT (a.key IS pending.lane AND {UNCERTAIN_LANE_CHILD})) ORDER BY seq
    """,(responder,now,now,now)).fetchall()


def interrupted_dispatches(accounts):
    """Only dispatches already interrupted before this server started are recoverable."""
    with closing(accounts.connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='invocation_delivery'").fetchone():
            return frozenset()
        return frozenset(db.execute("SELECT action,epoch FROM invocation_delivery WHERE state='finishing' AND receipt IS NULL"))


def close_uncertain(accounts, account, event_ref, message, interrupted, terminal=None):
    result = _close_uncertain(accounts, account, event_ref, message, interrupted)
    source = result.pop('terminal_source',None)
    if source and terminal:
        result['reaction'] = _terminal_reaction(terminal, account, *source, event_ref, '❌')
    return result


def _close_uncertain(accounts, account, event_ref, message, interrupted):
    """Ingress admin abandonment after a failed final dispatch. No provider call."""
    from automation_library import invocation_action_key
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='invocation_event_refs'").fetchone():
            raise ValueError('Exact source unavailable')
        row = db.execute("""SELECT e.generation,e.chat,e.kind,e.source_time FROM invocation_event_refs e
            JOIN accounts a ON e.account=a.ref AND e.generation=a.request_key
            WHERE e.account=? AND e.ref=? AND e.message_id=?
            AND e.account NOT IN (SELECT ref FROM deleting)""",(account,event_ref,message)).fetchone()
        if not row:
            raise ValueError('Exact source unavailable')
        generation,chat,kind,stamp=row
        action=invocation_action_key(account,generation,chat,message,(kind,stamp))
        record=db.execute("""SELECT d.automation,d.epoch,d.state,d.receipt,d.final_hash,a.state,a.evidence,
            r.epoch,r.expires FROM invocation_delivery d JOIN automation_actions a
            ON a.key=d.automation AND a.action=d.action JOIN automation_runtime r ON r.key=d.automation
            WHERE d.action=?""",(action,)).fetchone()
        if not record:
            raise ValueError('Missing reservation')
        key,epoch,state,receipt,fingerprint,journal,evidence,current,expires=record
        result=dict(action=action,epoch=epoch,delivery='unknown',state='cancelled',journal='complete')
        prior=json.loads(evidence or '{}')
        if state=='cancelled' and journal=='complete' and prior.get('outcome')=='admin_cancelled_delivery_unknown':
            return dict(result,lease_expires=expires if current==epoch else 0)
        if (state in ('starting','preparing') and journal=='reserved' and not receipt and not fingerprint
                and current==epoch and not prior.get('receipt') and not db.execute(
                    'SELECT 1 FROM invocation_outbox WHERE action=?',(action,)).fetchone()):
            db.execute("UPDATE automation_runtime SET expires=0 WHERE key=? AND epoch=?",(key,epoch))
            parent = db.execute("SELECT responder FROM invocation_lanes WHERE lane=?",(key,)).fetchone()
            cancel_expired_preparations(db,parent[0] if parent else key,only_action=action)
            if db.execute("SELECT state FROM invocation_delivery WHERE action=?",(action,)).fetchone()!=('cancelled',):
                raise ValueError('Preparation cannot be closed')
            return dict(result,lease_expires=0,terminal_source=(generation,chat))
        if not (state=='interrupted' or (state=='finishing' and (action,epoch) in interrupted)):
            raise ValueError('Dispatch is not interrupted')
        if receipt or not fingerprint or journal not in ('reserved','uncertain') or prior.get('receipt'):
            raise ValueError('Action is not an uncertain final dispatch')
        # The administrator's request closes future execution, never certifies non-delivery.
        prior['outcome']='admin_cancelled_delivery_unknown'
        db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?",(action,))
        db.execute("UPDATE automation_actions SET state='complete',evidence=? WHERE key=? AND action=?",
                   (json.dumps(prior),key,action))
        db.execute("UPDATE automation_runtime SET owner='',expires=0 WHERE key=? AND epoch=?",(key,epoch))
        return dict(result,lease_expires=0,terminal_source=(generation,chat))
