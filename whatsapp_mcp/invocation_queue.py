"""Durable per-responder FIFO, shared by the native account publishers."""
from contextlib import closing
import hashlib
import json
import logging
import sqlite3
import subprocess
import time
from typing import NamedTuple, Optional, Tuple

from invocation_identity import LANE_CHILD_ACTION, QUEUE_ACTION_MATCH, UNCERTAIN_LANE_CHILD, invocation_action_key
from invocation_timing import MAX_WAKE_WAIT_TRACES, OWNER_TRANSIENT_RETRY_SECONDS, QUEUE_REWAKE_SECONDS


def install(db):
    import live_steer
    live_steer.install(db)
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_queue (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, responder TEXT NOT NULL,
        account TEXT NOT NULL, generation TEXT NOT NULL, chat TEXT NOT NULL,
        action TEXT NOT NULL UNIQUE, event_ref TEXT NOT NULL, deadline INTEGER NOT NULL,
        next_wake INTEGER NOT NULL DEFAULT 0)""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(invocation_queue)")}
    for column in ('resend_version', 'wake_attempt', 'queued_ms'):
        if column not in columns:
            db.execute(f"ALTER TABLE invocation_queue ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_lanes (
        lane TEXT PRIMARY KEY, responder TEXT NOT NULL, account TEXT NOT NULL,
        generation TEXT NOT NULL, chat TEXT NOT NULL, UNIQUE(responder,account,generation,chat))""")
    db.execute("CREATE TABLE IF NOT EXISTS emptied_invocations (action TEXT PRIMARY KEY, deadline INTEGER NOT NULL)")
    # Queue resets and expired leases must never be reported as emoji removals.
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_user_stops (
        action TEXT PRIMARY KEY, owner TEXT, epoch INTEGER, deadline INTEGER NOT NULL)""")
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
    db.execute(f"""INSERT INTO invocation_queue AS q(responder,account,generation,chat,action,event_ref,deadline,queued_ms)
        VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(action) DO UPDATE SET
        event_ref=excluded.event_ref, deadline=excluded.deadline, next_wake=0,
        queued_ms=excluded.queued_ms, wake_attempt=0
        WHERE q.event_ref!=excluded.event_ref AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})""",
        (responder, account, generation, chat, action, ref, deadline, time.time_ns() // 1_000_000))


def was_emptied(db, action):
    return db.execute("SELECT 1 FROM emptied_invocations WHERE action=? AND deadline>=unixepoch()", (action,)).fetchone()


def user_stopped(db, action, *, token=None, epoch=None):
    from automation_state import digest
    row = db.execute("SELECT owner,epoch FROM invocation_user_stops WHERE action=? AND deadline>=unixepoch()",
                     (action,)).fetchone()
    return bool(row and (token is None or row == (digest(token), epoch)))


class QueueCard(NamedTuple):
    responder: str
    account_name: str
    chat_name: str
    waiting: int
    total: int
    through: int
    resend: Optional[Tuple[int, str, int]]


_ACTIVE_QUEUE_ROW = f"""(q.deadline>=unixepoch() OR EXISTS (SELECT 1 FROM automation_actions a
            WHERE {QUEUE_ACTION_MATCH} AND a.state!='complete'))
        AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH} AND a.state='complete')"""
QUEUE_PAGE_SIZE = 25


class QueueMessage(NamedTuple):
    seq: int
    kind: str
    status: str
    timestamp: str
    preview: str


class QueuePage(NamedTuple):
    messages: Tuple[QueueMessage, ...]
    next_after: Optional[int]
    through: int


def _message_snapshot(accounts, through, after, workers):
    """Resolve only the active rows of the displayed queue, up to its snapshot bound."""
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'invocation_queue' not in tables:
            return [], None
        anchor = db.execute(f"""SELECT q.responder,q.account,q.generation,q.chat
            FROM invocation_queue q JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
            WHERE q.seq=? AND q.account NOT IN (SELECT ref FROM deleting) AND {_ACTIVE_QUEUE_ROW}""",
            (through,)).fetchone()
        if not anchor:
            return [], None
        _, ref, generation, chat = anchor
        event_fields, event_join = 'NULL,NULL,NULL,NULL', ''
        if 'invocation_event_refs' in tables:
            event_fields = "e.kind,e.source_time,e.message_id,CAST(strftime('%s',substr(e.source_time,1,19)||'Z') AS INTEGER)"
            event_join = """LEFT JOIN invocation_event_refs e ON e.ref=q.event_ref
                AND e.account=q.account AND e.generation=q.generation AND e.chat=q.chat"""
        rows = db.execute(f"""SELECT q.seq,q.action,q.event_ref,{event_fields},
            CASE WHEN count(a.key)>1 THEN 'uncertain'
                 WHEN a.state IS NULL THEN 'waiting'
                 WHEN a.state!='reserved' OR d.state IN ('interrupted','confirmed','cancelled') THEN 'uncertain'
                 WHEN d.state='finishing' THEN 'dispatching'
                 WHEN o.state IN ('queued','processing') THEN o.state
                 WHEN d.state IN ('starting','preparing') THEN d.state
                 ELSE 'reserved' END
            FROM invocation_queue q {event_join}
            LEFT JOIN automation_actions a ON {QUEUE_ACTION_MATCH}
            LEFT JOIN invocation_delivery d ON d.action=q.action AND d.automation=a.key
            LEFT JOIN invocation_outbox o ON o.action=q.action AND o.runtime=a.key AND o.epoch=d.epoch
                AND o.account=q.account AND o.generation=q.generation AND o.chat=q.chat
            WHERE q.responder=? AND q.account=? AND q.generation=? AND q.chat=?
                AND q.seq>? AND q.seq<=? AND {_ACTIVE_QUEUE_ROW}
            GROUP BY q.seq ORDER BY q.seq LIMIT ?""", (*anchor,after,through,QUEUE_PAGE_SIZE+1)).fetchall()
        worker = preview_worker(db, tables, workers, ref, generation, chat)
        return rows, (ref,generation,chat,worker) if worker else None


def preview_worker(db, tables, workers, ref, generation, chat):
    """Run the same current worker and Read checks before and after dashboard archive access."""
    import chat_permissions
    import legacy_permissions
    from chat_alias import alias_for_chat
    from accounts import account_is_current
    worker = getattr(workers,'running',{}).get(ref)
    token = getattr(workers,'profiles',{}).get(ref,{}).get('token')
    if (not worker or not token or worker.process.poll() is not None
            or not {'shared_chat_permissions','revoked_legacy_scopes'} <= tables
            or not account_is_current(db, ref, generation)
            or legacy_permissions.blocked(db,ref,generation,'message_context','chat_jid',chat)):
        return None
    binding = (ref,generation,alias_for_chat(token,ref,generation,chat))
    return worker if chat_permissions.standing_grant(db,binding) else None


def queue_messages(accounts, through, after=0, *, workers=None):
    """Fetch a bounded page without consuming events, advancing the queue or storing text."""
    from archive_client import query
    rows, access = _message_snapshot(accounts,through,after,workers)
    previews = {}
    if access:
        ref,generation,chat,worker = access
        targets = [[seq,mid,kind,seconds] for seq,action,_,kind,stamp,mid,seconds,_ in rows[:QUEUE_PAGE_SIZE]
                   if kind in ('new','edit') and mid and seconds is not None
                   and invocation_action_key(ref,generation,chat,mid,(kind,stamp)) == action]
        if targets:
            try:
                values = query(workers.storage,ref,dict(operation='queue_previews',jid=chat,targets=targets))
            except (OSError,ValueError,subprocess.SubprocessError):
                values = {}
            # Never hold the journal transaction during archive I/O. Drop stale previews.
            current, check = _message_snapshot(accounts,through,after,workers)
            if (check and check[:3]==access[:3] and check[3] is worker and isinstance(values,dict)):
                previews = {row[0]:values.get(str(row[0])) for row in rows if row in current}
            rows = current
    messages = []
    for seq,_,_,kind,stamp,_,_,status in rows[:QUEUE_PAGE_SIZE]:
        preview = previews.get(seq)
        if kind not in ('new','edit','reaction'):
            kind, stamp = 'unknown', ''
        messages.append(QueueMessage(seq,kind,status,stamp or '',
                                     preview if isinstance(preview,str) else ''))
    return QueuePage(tuple(messages), messages[-1].seq if len(rows)>QUEUE_PAGE_SIZE else None, through)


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
            count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})) AS waiting,
            count(*) AS total,max(q.seq) AS through,q.account,q.generation,q.chat,min(q.seq) AS first
        FROM invocation_queue q JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
        WHERE {_ACTIVE_QUEUE_ROW}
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
                   q.seq,q.event_ref,q.resend_version FROM groups g
            LEFT JOIN invocation_queue q ON q.seq=g.first
              AND g.account NOT IN (SELECT ref FROM deleting)
              AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})
            ORDER BY g.first""")
        return [QueueCard(*row[:6], row[6:] if row[6] is not None else None) for row in rows]


def _resend_target(db, through):
    # Use the oldest visible row of the displayed chat. An unresolved head
    # keeps later rows behind it. Never substitute a newer arrival.
    row = db.execute(f"""SELECT q.seq,q.event_ref,q.resend_version,
        EXISTS(SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})
        FROM invocation_queue q JOIN invocation_queue anchor USING(responder,account,generation,chat)
        JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
        WHERE anchor.seq=? AND q.seq<=anchor.seq AND q.account NOT IN (SELECT ref FROM deleting)
        AND (q.deadline>=unixepoch() OR EXISTS(SELECT 1 FROM automation_actions a
            WHERE {QUEUE_ACTION_MATCH} AND a.state!='complete'))
        AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH} AND a.state='complete')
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
        db.execute(f"""INSERT OR IGNORE INTO emptied_invocations
            SELECT q.action,q.deadline FROM invocation_queue q JOIN invocation_queue anchor
            USING(responder,account,generation,chat)
            WHERE anchor.seq=? AND q.seq<=anchor.seq AND q.deadline>=unixepoch()
            AND NOT EXISTS (SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})""", (through,))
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


def _retire_executor(db, key, epoch, *, expired_only=False):
    """Fence this executor and preserve any unresolved child delivery under its lane."""
    expiry = ' AND expires<=unixepoch()' if expired_only else ''
    released = db.execute("UPDATE automation_runtime SET owner='',expires=0 WHERE key=? AND epoch=?" + expiry,
                          (key, epoch)).rowcount
    if released and key.startswith(':'):
        db.execute("""UPDATE automation_actions AS a SET state='uncertain'
            WHERE a.key=? AND a.state='reserved' AND """ + LANE_CHILD_ACTION, (key,))


def cancel_before_dispatch(db, action, deadline):
    """Atomically fence one exact owner action. Caller holds BEGIN IMMEDIATE."""
    delivery = db.execute('SELECT automation,epoch,state,final_hash,receipt FROM invocation_delivery '
                          'WHERE action=?', (action,)).fetchone()
    owner = epoch = None
    if delivery:
        key, epoch, phase, fingerprint, receipt = delivery
        if phase not in ('starting', 'preparing') or fingerprint is not None or receipt is not None:
            return False
        if not db.execute("""UPDATE automation_actions SET state='complete',
            evidence='{"outcome":"cancelled","reason":"reaction_removed"}'
            WHERE key=? AND action=? AND state='reserved' AND evidence='{}'""", (key,action)).rowcount:
            return False
        db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?", (action,))
        db.execute("""UPDATE invocation_outbox SET state='cancelled',payload=NULL,finished_at=unixepoch()
            WHERE action=? AND runtime=? AND epoch=? AND state IN ('queued','processing') AND receipt IS NULL""",
            (action,key,epoch))
        holder = db.execute('SELECT owner FROM automation_runtime WHERE key=? AND epoch=?', (key,epoch)).fetchone()
        owner = holder[0] if holder else None
        _retire_executor(db, key, epoch)
    elif db.execute('SELECT 1 FROM automation_actions WHERE action=?', (action,)).fetchone():
        return False
    from live_steer import close_offers
    close_offers(db,action)
    db.execute('DELETE FROM invocation_user_stops WHERE deadline < unixepoch()')
    db.execute('INSERT OR REPLACE INTO invocation_user_stops VALUES(?,?,?,?)', (action,owner,epoch,deadline))
    db.execute('INSERT OR REPLACE INTO emptied_invocations VALUES(?,?)', (action,deadline))
    db.execute('DELETE FROM invocation_queue WHERE action=?', (action,))
    return True


def reset_queue(accounts, through, interrupted, terminal=None):
    """Discard exactly the confirmed chat snapshot and fence its existing executions."""
    markers = []
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute("""SELECT q.seq,q.action,q.deadline,q.account,q.generation,q.chat,q.event_ref FROM invocation_queue q
            JOIN invocation_queue anchor USING(responder,account,generation,chat)
            JOIN accounts s ON s.ref=q.account AND s.request_key=q.generation
            WHERE anchor.seq=? AND q.seq<=anchor.seq""", (through,)).fetchall()
        for seq, action, deadline, account, generation, chat, ref in rows:
            journal = db.execute(f"""SELECT a.key,a.state,a.evidence FROM invocation_queue q
                JOIN automation_actions a ON {QUEUE_ACTION_MATCH} WHERE q.seq=?""", (seq,)).fetchall()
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
                _retire_executor(db, key, epoch)
            db.execute('INSERT OR IGNORE INTO emptied_invocations VALUES(?,?)',(action,deadline))
            db.execute('DELETE FROM invocation_queue WHERE action=?',(action,))
    if terminal:
        for marker in markers:
            _terminal_reaction(terminal, *marker)


def retire_unreserved_ref(accounts, account, generation, event_ref):
    with closing(accounts.connect()) as db, db:
        db.execute(f"""DELETE FROM invocation_queue AS q
            WHERE q.account=? AND q.generation=? AND q.event_ref=?
            AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})""",
            (account, generation, event_ref))


def _prune_queue(db, responder):
    # An expired source may still be the administrator's only handle on an uncertain delivery.
    db.execute(f"""DELETE FROM invocation_queue AS q WHERE q.responder=? AND (
        NOT EXISTS (SELECT 1 FROM accounts s WHERE s.ref=q.account AND s.request_key=q.generation
                    AND s.ref NOT IN (SELECT ref FROM deleting))
        OR EXISTS (SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH} AND a.state='complete')
        OR (q.deadline<unixepoch() AND NOT EXISTS (
            SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH} AND a.state!='complete')))""", (responder,))


def head(db, responder):
    _prune_queue(db, responder)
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
        _retire_executor(db, runtime, epoch, expired_only=True)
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


def trace_wake(event_ref, stage, **fields):
    if not isinstance(event_ref, str) or not event_ref:
        return
    try:
        print(json.dumps(dict(event='owner_dispatch', event_hash=hashlib.sha256(event_ref.encode()).hexdigest()[:16],
                              stage=stage, at_ms=time.time_ns() // 1_000_000, **fields)), flush=True)
    except (OSError, ValueError):
        pass


def _schedule(db, action, now, ticket):
    # The timer recovers an unacknowledged attempt, never an accepted POST.
    db.execute('UPDATE invocation_queue SET next_wake=?,wake_attempt=wake_attempt+1 WHERE action=?',
               (now + QUEUE_REWAKE_SECONDS, action))
    if ticket is not None:
        seq, version, attempt, queued, due = db.execute(
            'SELECT seq,resend_version,wake_attempt,queued_ms,next_wake FROM invocation_queue WHERE action=?',
            (action,)).fetchone()
        ticket.update(seq=seq, version=version, attempt=attempt, queued_ms=queued or None, due=due)


def accept_wake(accounts, responder, account, generation, event_ref, *, ticket):
    return _finish_attempt(accounts, responder, account, generation, event_ref, ticket, None)


def retry_transient(accounts, responder, account, generation, event_ref, *, ticket):
    attempt = ticket['attempt']
    if 1 <= attempt <= len(OWNER_TRANSIENT_RETRY_SECONDS):
        delay = OWNER_TRANSIENT_RETRY_SECONDS[attempt-1]
        if _finish_attempt(accounts, responder, account, generation, event_ref, ticket, delay):
            trace_wake(event_ref, 'retry_scheduled', delay_seconds=delay)


def _finish_attempt(accounts, responder, account, generation, event_ref, ticket, delay):
    """Only adjust the matching timer. Every retry still passes normal admission."""
    with closing(accounts.connect()) as db, db:
        return db.execute(f"""UPDATE invocation_queue AS q SET next_wake=CASE WHEN ? IS NULL THEN deadline+1 ELSE min(next_wake, unixepoch()+?) END
            WHERE responder=? AND account=? AND generation=? AND event_ref=?
            AND seq=? AND resend_version=? AND wake_attempt=? AND next_wake=?
            AND deadline>=unixepoch()
            AND NOT EXISTS(SELECT 1 FROM automation_actions a WHERE {QUEUE_ACTION_MATCH})""",
            (delay, delay, responder, account, generation, event_ref, ticket['seq'], ticket['version'],
             ticket['attempt'], ticket['due'])).rowcount == 1


def log_wait_changes(previous, current):
    """One bounded, process-local sample per change, outside the queue transaction."""
    now = time.monotonic_ns()
    for ref, (reason, since) in list(previous.items()):
        if current.get(ref) != reason:
            trace_wake(ref, 'wait_ended', reason=reason, observed_ms=(now-since)//1_000_000)
            del previous[ref]
    for ref, reason in current.items():
        if ref not in previous:
            previous[ref] = reason, now
            trace_wake(ref, 'waiting', reason=reason)


def next_wake(accounts, responder, account, generation, *, ticket=None):
    from context_repository import awaiting_activation
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        cancel_expired_preparations(db, responder)
        # Preserve the original deadline and wake budget until native activation.
        if awaiting_activation(db):
            if ticket is not None:
                ticket['waits'] = {ref: 'activation' for ref, in db.execute(
                    'SELECT event_ref FROM invocation_queue WHERE responder=? AND account=? AND generation=? ORDER BY seq LIMIT ?',
                    (responder, account, generation, MAX_WAKE_WAIT_TRACES))}
            return None
        now, = db.execute('SELECT unixepoch()').fetchone()
        if use_chat_lanes(db, responder):
            _prune_queue(db, responder)
            heads = chat_heads(db, responder, now, scope=(account, generation), ticket=ticket)
            if not heads:
                return None
            _, _, chat, action, event_ref = heads[0]
            _schedule(db, action, now, ticket)
            return chat, event_ref
        row = head(db, responder)
        if not row or row[:2] != (account, generation):
            return None
        now, = db.execute('SELECT unixepoch()').fetchone()
        if row[5] > now or db.execute("""SELECT 1 FROM automation_runtime WHERE key=? AND expires>?
            UNION ALL SELECT 1 FROM automation_actions WHERE key=? AND state!='complete' LIMIT 1""",
            (responder,now,responder)).fetchone():
            return None
        # A crash or lost Slack acknowledgment can repeat a wake, never a reservation.
        _schedule(db, row[3], now, ticket)
        return row[2], row[4]

def chat_heads(db, responder, now, *, scope=None, ticket=None):
    """Return the oldest fresh, unfinished source for each account-bound destination."""
    rows = db.execute(f"""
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
        SELECT account,generation,chat,action,event_ref, CASE
            WHEN position!=1 THEN 'predecessor'
            WHEN action_state IS NOT NULL THEN 'journal'
            WHEN next_wake>? THEN CASE WHEN next_wake>deadline THEN 'awaiting_claim' ELSE 'timer' END
            WHEN EXISTS (SELECT 1 FROM automation_runtime r WHERE r.key IN (responder,lane) AND r.expires>?) THEN 'lease'
            WHEN EXISTS (SELECT 1 FROM automation_actions a WHERE a.key IN (pending.responder,pending.lane)
                AND a.state!='complete' AND NOT (a.key IS pending.lane AND {UNCERTAIN_LANE_CHILD})) THEN 'unresolved_action'
        END FROM pending ORDER BY seq
    """,(responder,now,now,now))
    eligible, waits = [], {}
    for row in rows:
        if scope is not None and row[:2] != scope:
            continue
        if row[5] is None:
            eligible.append(row[:5])
        elif len(waits) < MAX_WAKE_WAIT_TRACES:
            waits[row[4]] = row[5]
    if ticket is not None:
        ticket['waits'] = waits
    return eligible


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
        _retire_executor(db, key, epoch)
        return dict(result,lease_expires=0,terminal_source=(generation,chat))
