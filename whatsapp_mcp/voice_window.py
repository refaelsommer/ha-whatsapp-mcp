"""Extend only an admitted voice action. Never admit a late wake or revive a lease."""
from contextlib import closing

from automation_state import digest
from invocation_identity import fenced_action, require_active_owner
from invocation_timing import CHAT_LEASE_SECONDS, INVOCATION_WINDOW_SECONDS

VOICE_WINDOW_SECONDS = 60 * 60


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS voice_windows (
        action TEXT PRIMARY KEY, event_ref TEXT UNIQUE NOT NULL, deadline INTEGER NOT NULL)""")


def renew(accounts, ref, generation, key, args):
    """Each authorized read renews the same running chat lease, up to one hour from source."""
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        action = require_active_owner(db, ref, generation, key, args)
        row = db.execute("""SELECT unixepoch(e.source_time),unixepoch(),d.automation,w.event_ref
            FROM invocation_event_refs e JOIN invocation_delivery d ON d.action=?
            LEFT JOIN voice_windows w ON w.action=d.action
            WHERE e.ref=? AND e.account=? AND e.generation=? AND e.chat=? AND e.message_id=?
            AND d.audio_binding IS NOT NULL""",
            (action,args['event_ref'],ref,generation,args['chat_jid'],args['message_id'])).fetchone()
        if not row:
            raise ValueError('Missing audio reservation')
        source, now, runtime, event = row
        deadline = source + VOICE_WINDOW_SECONDS
        if (now >= deadline or source > now or (event and event != args['event_ref'])
                or (not event and now > source + INVOCATION_WINDOW_SECONDS)):
            raise ValueError('Voice session expired')
        db.execute('DELETE FROM voice_windows WHERE deadline<=?', (now,))
        db.execute('INSERT OR IGNORE INTO voice_windows VALUES (?,?,?)',(action,args['event_ref'],deadline))
        if not db.execute("""UPDATE automation_runtime SET expires=min(?,max(expires,?))
                             WHERE key=? AND epoch=? AND expires>?""",
                          (deadline,now+CHAT_LEASE_SECONDS,runtime,args['epoch'],now)).rowcount:
            raise ValueError('Lease lost')
        return db.execute('SELECT expires FROM automation_runtime WHERE key=?',(runtime,)).fetchone()[0]


def window(db, ref, generation, chat, mid, args):
    if args:
        action = fenced_action(db,ref,generation,chat,mid,args['executor_token'],args['epoch'])
        if db.execute("""SELECT 1 FROM voice_windows w JOIN invocation_delivery d ON d.action=w.action
            JOIN automation_runtime r ON r.key=d.automation AND r.epoch=d.epoch
            WHERE w.action=? AND d.epoch=? AND d.state='preparing' AND w.deadline>unixepoch()
            AND r.expires>unixepoch() AND r.owner=?""",(action,args['epoch'],digest(args['executor_token']))).fetchone():
            return VOICE_WINDOW_SECONDS
    return INVOCATION_WINDOW_SECONDS


def prune_sources(db, now):
    """Keep just the two existing source references for an active long recording."""
    cutoff = now - INVOCATION_WINDOW_SECONDS
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='voice_windows'").fetchone():
        db.execute('DELETE FROM voice_windows WHERE deadline<=?',(now,))
        db.execute("""DELETE FROM invocation_sources AS s WHERE observed<? AND NOT EXISTS (
            SELECT 1 FROM voice_windows w JOIN invocation_event_refs e ON e.ref=w.event_ref
            WHERE (s.account,s.generation,s.chat,s.message_id,s.kind,s.source_time)=
                  (e.account,e.generation,e.chat,e.message_id,e.kind,e.source_time))""",(cutoff,))
        db.execute('DELETE FROM invocation_event_refs WHERE observed<? AND ref NOT IN (SELECT event_ref FROM voice_windows)',(cutoff,))
    else:
        db.execute('DELETE FROM invocation_sources WHERE observed<?',(cutoff,))
        db.execute('DELETE FROM invocation_event_refs WHERE observed<?',(cutoff,))
