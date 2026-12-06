"""Durable per-responder FIFO, shared by the native account publishers."""
from contextlib import closing


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS invocation_queue (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, responder TEXT NOT NULL,
        account TEXT NOT NULL, generation TEXT NOT NULL, chat TEXT NOT NULL,
        action TEXT NOT NULL UNIQUE, event_ref TEXT NOT NULL, deadline INTEGER NOT NULL,
        next_wake INTEGER NOT NULL DEFAULT 0)""")
    db.execute('CREATE INDEX IF NOT EXISTS invocation_fifo ON invocation_queue(responder,seq)')


def enqueue(db, responder, account, generation, chat, action, ref, deadline):
    db.execute("""INSERT INTO invocation_queue(responder,account,generation,chat,action,event_ref,deadline)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT(action) DO UPDATE SET
        event_ref=excluded.event_ref, deadline=excluded.deadline, next_wake=0
        WHERE NOT EXISTS(SELECT 1 FROM automation_actions WHERE key=excluded.responder AND action=excluded.action)""",
        (responder, account, generation, chat, action, ref, deadline))


def head(db, responder):
    # The durable action journal owns reserved/uncertain sends. Never dispatch
    # them again. Its reservation checks also prevent passing an uncertain send.
    db.execute("""DELETE FROM invocation_queue AS q WHERE responder=? AND
        (deadline<unixepoch() OR NOT EXISTS(SELECT 1 FROM accounts a WHERE
         a.ref=q.account AND a.request_key=q.generation AND a.ref NOT IN (SELECT ref FROM deleting))
         OR EXISTS(SELECT 1 FROM automation_actions a WHERE a.key=q.responder
                   AND a.action=q.action AND a.state='complete'))""", (responder,))
    return db.execute("""SELECT account,generation,chat,action,event_ref,next_wake FROM invocation_queue
        WHERE responder=? ORDER BY seq LIMIT 1""", (responder,)).fetchone()


def cancel_expired_preparations(db, responder):
    """Called within the queue write transaction. A final dispatch first commits finishing."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='invocation_delivery'").fetchone():
        return
    rows = db.execute("""SELECT d.action FROM invocation_delivery d
        JOIN automation_runtime r ON r.key=d.automation
        JOIN automation_actions a ON a.key=d.automation AND a.action=d.action
        WHERE d.automation=? AND d.state='preparing' AND d.final_hash IS NULL
        AND d.receipt IS NULL AND d.ack IS NULL AND a.state='reserved'
        AND (d.epoch<r.epoch OR (d.epoch=r.epoch AND r.expires<=unixepoch()))""", (responder,)).fetchall()
    for (action,) in rows:
        db.execute("UPDATE invocation_delivery SET state='cancelled' WHERE action=?", (action,))
        db.execute("""UPDATE automation_actions SET state='complete',
            evidence='{"outcome":"cancelled","reason":"lease expired before final dispatch"}'
            WHERE key=? AND action=?""", (responder, action))


def next_wake(accounts, responder, account, generation):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        cancel_expired_preparations(db, responder)
        row = head(db, responder)
        if not row or row[:2] != (account, generation):
            return None
        now, = db.execute('SELECT unixepoch()').fetchone()
        if row[5] > now or db.execute("""SELECT 1 FROM automation_runtime WHERE key=? AND expires>?
            UNION ALL SELECT 1 FROM automation_actions WHERE key=? AND state!='complete' LIMIT 1""",
            (responder,now,responder)).fetchone():
            return None
        # A crash or lost Slack acknowledgment can repeat a wake, never a reservation.
        db.execute('UPDATE invocation_queue SET next_wake=? WHERE action=?', (now+45,row[3]))
        return row[2], row[4]
