"""Registry operations for SQLite handoff. Callers own the transaction unless given accounts."""
from contextlib import closing
import secrets

import snapshot_history

from runtime_config import CONTEXT_PHASE_SECONDS, MAX_BACKUP_HOURS

ACTIVE = ('backup','restore','verify')


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS context_switch(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, target TEXT, phase TEXT,
        updated INTEGER, deadline INTEGER, notified INTEGER, ticket TEXT, transferred INTEGER,
        bytes INTEGER, digest TEXT, revision INTEGER, reason TEXT, progress INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_schedule(
        id INTEGER PRIMARY KEY CHECK(id=1), hours INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_backup_clock(
        id INTEGER PRIMARY KEY CHECK(id=1), last_attempt INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_backup_requests(
        request_id TEXT PRIMARY KEY, sid TEXT UNIQUE, created INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_prior_slot(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, bytes INTEGER, digest TEXT, updated INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_recovery(
        id INTEGER PRIMARY KEY CHECK(id=1), switch_id TEXT UNIQUE, prior_sid TEXT, prior_policy TEXT, prior_anchor TEXT, source_sid TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_slot(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT, source TEXT, bytes INTEGER, digest TEXT, updated INTEGER)""")


    db.execute("""CREATE TABLE IF NOT EXISTS context_evidence(
        sid TEXT PRIMARY KEY, version INTEGER, canary_digest TEXT, staged_digest TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_managed_verification(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT NOT NULL, staged_digest TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_grok_readback(
        id INTEGER PRIMARY KEY CHECK(id=1), sid TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_host_selection(
        bot TEXT PRIMARY KEY,sid TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS context_active(bot TEXT PRIMARY KEY,sid TEXT,policy TEXT)""")
    snapshot_history.install(db)


def current(db):
    row = db.execute('SELECT sid,source,target,phase,updated,deadline,bytes,digest,reason,progress FROM context_switch').fetchone()
    if not row:
        return {}
    version = db.execute('SELECT version FROM context_evidence WHERE sid=?',(row[0],)).fetchone()
    return dict(zip('sid source target phase updated deadline bytes digest reason progress'.split(),row),
                schema_version=version[0] if version else None)


def busy(db):
    return current(db).get('phase') in ACTIVE


def awaiting_activation(db):
    """Preserve the handoff until the target acknowledges its new assignment."""
    return db.execute("""SELECT 1 FROM context_switch c
        LEFT JOIN assignment_sync a ON a.bot=c.target
        WHERE c.phase='complete' AND coalesce(a.ack_revision,-1)<=c.revision""").fetchone() is not None


def verification_evidence(db, sid):
    row = db.execute("""SELECT v.staged_digest FROM context_managed_verification v
        JOIN context_switch c USING(sid) WHERE c.sid=? AND c.phase='complete' AND c.target IN ('dot','grok')""",
        (sid,)).fetchone()
    if row:
        return dict(verification='ha_managed', staged_sha256=row[0])
    # Only an opted-in Grok restore writes a Grok staged digest. Keep this
    # evidence across restart so pending activation cannot downgrade its ack.
    row = db.execute('''SELECT staged_digest FROM context_evidence JOIN context_switch USING(sid) JOIN context_grok_readback USING(sid)
        WHERE sid=? AND source='dot' AND target='grok' AND phase IN ('verify','complete')
        AND staged_digest IS NOT NULL''',(sid,)).fetchone()
    return dict(verification='grok_mcp', staged_sha256=row[0]) if row else {}


def activation_reference(db, bot):
    """Only the incoming controller needs this reference to verify the restore."""
    row = db.execute("""SELECT c.sid,c.source,c.target,c.revision,c.digest,c.bytes
        FROM context_switch c LEFT JOIN assignment_sync a ON a.bot=c.target
        WHERE c.phase='complete' AND c.target=? AND coalesce(a.ack_revision,-1)<=c.revision""",
        (bot,)).fetchone()
    if row:
        return dict(zip(('switch_id','source','target','source_revision','sha256','bytes'),row), **verification_evidence(db,row[0]))
    return None


def dashboard_state(db):
    state = current(db)
    if state.get('phase')=='complete' and awaiting_activation(db):
        state['phase'] = 'activating'
        if db.execute('SELECT 1 FROM context_recovery WHERE switch_id=?',(state['sid'],)).fetchone():
            state['recoverable'] = True
    return state


def is_locked(phase):
    return phase in ACTIVE or phase=='activating'


def controls_locked(db):
    return is_locked(dashboard_state(db).get('phase'))


def backup_hours(db,service):
    row = db.execute('SELECT hours FROM context_schedule WHERE id=1').fetchone()
    return row[0] if row else getattr(service,'backup_hours',0)


def save_interval(accounts,hours,previous):
    if not hours.isascii() or not hours.isdecimal() or not 0 <= int(hours) <= MAX_BACKUP_HOURS:
        raise ValueError('Invalid backup interval')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        service = getattr(accounts.context_sync,'service',None)
        if str(backup_hours(db,service))!=previous or controls_locked(db):
            raise ValueError('Backup settings changed')
        db.execute('INSERT OR REPLACE INTO context_schedule VALUES(1,?)',(int(hours),))


def backup_slot(db):
    return db.execute('''SELECT source,bytes,updated,version FROM context_slot
                         LEFT JOIN context_evidence USING(sid)''').fetchone()


def stop(db, reason, phase='failed'):
    db.execute("UPDATE context_switch SET phase=?,reason=?,updated=unixepoch(),ticket=NULL WHERE phase IN ('backup','restore','verify')",
               (phase,reason))


def remember_selection(db,bot,sid):
    db.execute("""INSERT OR REPLACE INTO context_recovery
        SELECT 1,?,a.sid,a.policy,h.sid,
               (SELECT sid FROM context_active WHERE bot=(SELECT source FROM context_switch)) FROM (SELECT ? AS bot)
        LEFT JOIN context_active a USING(bot) LEFT JOIN context_host_selection h USING(bot)""",(sid,bot))


def rollback_pending(db,state,service):
    from assignments import changed, default_responder, effective_owner, RESPONDER
    sid,source,target = (state[k] for k in ('sid','source','target'))
    prior = db.execute("""SELECT r.prior_sid,r.prior_policy,r.prior_anchor,r.source_sid FROM context_recovery r
        JOIN context_switch c ON c.sid=r.switch_id
        JOIN context_host_selection h ON h.bot=c.target AND h.sid=c.sid
        JOIN context_active a ON a.bot=c.target AND a.sid=c.sid
        WHERE c.sid=? AND c.revision+1=(SELECT max(revision) FROM assignment_wakes)""",(sid,)).fetchone()
    if (not prior or not service or not service.managed_return or default_responder(db)!=target
            or effective_owner(db,RESPONDER,source)!=source):
        raise ValueError('Recovery binding changed')
    # The source never moved. Only initial external Grok has no HA selection.
    path = service.path(db,source)
    if (path.name if path else None)!=prior[3] or (not path and source!='grok'):
        raise ValueError('Source unavailable')
    db.execute('DELETE FROM context_host_selection WHERE bot=?',(target,))
    db.execute('DELETE FROM context_active WHERE bot=?',(target,))
    if prior[0]:
        db.execute('INSERT INTO context_active VALUES(?,?,?)',(target,*prior[:2]))
    if prior[2]:
        db.execute('INSERT INTO context_host_selection VALUES(?,?)',(target,prior[2]))
    service.path(db,target)
    db.execute('UPDATE responder SET mode=? WHERE id=1',(source,))
    db.execute("""UPDATE context_switch SET phase='cancelled',reason='Cancelled',updated=unixepoch(),ticket=NULL""")
    db.execute('DELETE FROM context_recovery')
    changed(db)


def cancel(accounts,sid):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        state = dashboard_state(db)
        if state.get('sid')==sid and state.get('recoverable'):
            return rollback_pending(db,state,accounts.context_sync.service)
        if not busy(db) or state.get('sid') != sid:
            raise ValueError('Switch changed')
        stop(db,'Cancelled','cancelled')


def request_pending(db):
    return db.execute("""SELECT 1 FROM invocation_delivery d JOIN automation_runtime r ON d.automation=r.key
                     WHERE r.epoch=d.epoch AND r.expires>unixepoch()
                     UNION ALL SELECT 1 FROM deleting
                     UNION ALL SELECT 1 FROM invocation_queue WHERE deadline>unixepoch()
                     UNION ALL SELECT 1 FROM member_invocations WHERE expires>unixepoch()
                     AND state IN ('pending','preparing','dispatching') LIMIT 1""").fetchone() is not None


def start(db,source,target,revision):
    if controls_locked(db):
        raise ValueError('Switch already in progress')
    from assignments import RESPONDER, effective_owner
    if effective_owner(db,RESPONDER,source)!=source or effective_owner(db,RESPONDER,target)!=target:
        from responder import FormError
        raise FormError('Direct responder is pinned. No assignments changed.')
    if request_pending(db):
        from responder import FormError
        raise FormError('Wait for active requests to finish.')
    db.execute("""INSERT OR REPLACE INTO context_switch VALUES
        (1,?,?,?,'backup',unixepoch(),unixepoch()+?,0,NULL,0,0,'',?,'',0)""",
        (secrets.token_hex(32),source,target,CONTEXT_PHASE_SECONDS,revision))
