"""Owner selection for managed WhatsApp jobs. Backup keys do not create a second lease."""
from contextlib import closing
import json

from responder_context import caller
from translation import translate

RESPONDERS = ('dot', 'grok')
ASSIGNMENT_POLL_SECONDS = 15
ASSIGNMENT_REMINDER_SECONDS = 5 * 60
PREFIX = 'grok-routine-'
RESPONDER = 'personal-whatsapp-assistant'
RESPONDER_TITLE = translate('assignment.direct_title', 'he')
# Existing shared execution keys. Additional Grok wrappers are paired by exact key.
DOT_JOBS = frozenset(('bizu-project-assistant','codex-whatsapp-answer-relay','couple-moment',
    'daily-family-whatsapp-schedule','family-schedule-changes','kim-queen-daily-update',
    'morning-message-to-mummy','ortal-whatsapp-suggestions',RESPONDER,'whatsapp-event-pilot',
    'whatsapp-live-events','whatsapp-response-assistant'))


def install(db):
    import account_inventory
    account_inventory.install(db)
    db.execute('CREATE TABLE IF NOT EXISTS automation_assignments (key TEXT PRIMARY KEY, selection TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS assignment_wakes (bot TEXT PRIMARY KEY, revision INTEGER NOT NULL, delivered INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS assignment_sync(bot TEXT PRIMARY KEY,ack_revision INTEGER DEFAULT -1,next_notice INTEGER DEFAULT 0)')
    for bot in RESPONDERS:
        db.execute('INSERT OR IGNORE INTO assignment_sync(bot) VALUES(?)',(bot,))
        db.execute('INSERT OR IGNORE INTO assignment_wakes VALUES (?,0,0)', (bot,))


def changed(db, recipient=None):
    # Both responders must see the same revision in a context handoff, even
    # when only the active one needs a wake. Never synthesize a standby ACK.
    if recipient is None:
        db.execute('DELETE FROM assignment_notice_skip')
    else:
        db.execute("""INSERT OR REPLACE INTO assignment_notice_skip(bot,revision)
            SELECT w.bot,w.revision+1 FROM assignment_wakes w
            JOIN assignment_sync s USING(bot) LEFT JOIN assignment_notice_skip p USING(bot)
            WHERE w.bot<>? AND (w.revision=0 OR s.ack_revision=w.revision OR p.revision=w.revision)""",
            (recipient,))
    db.execute('UPDATE assignment_wakes SET revision=revision+1')


def default_responder(db):
    return (db.execute('SELECT mode FROM responder WHERE id=1').fetchone() or ('dot',))[0]


def effective_owner(db,key,default):
    pin = db.execute('SELECT selection FROM automation_assignments WHERE key=?',(key,)).fetchone()
    return pin[0] if pin and pin[0] in ('dot','grok') else default


def inventory(db,visible_routes=None):
    default = default_responder(db)
    current = dict(db.execute('SELECT ref,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting)'))
    saved = {key:name for key,name,bindings in db.execute("SELECT key,json_extract(definition,'$.name'),bindings FROM dot_automations")
             if all(current.get(ref)==gen and (visible_routes is None or ref in visible_routes)
                    for ref,gen in json.loads(bindings).items())}
    pins = dict(db.execute('SELECT key,selection FROM automation_assignments'))
    items = []
    for key in sorted(DOT_JOBS | {k[len(PREFIX):] for k in saved if k.startswith(PREFIX)}):
        bots = [bot for bot, record in [('dot',key),('grok',PREFIX+key)] if record in saved]
        if not bots:
            continue
        selection = pins.get(key,'default' if len(bots)==2 or key==RESPONDER else bots[0])
        owner = default if selection=='default' else selection
        items.append(dict(key=key,execution_key=key if key in saved else PREFIX+key,
                          name=RESPONDER_TITLE if key==RESPONDER else saved.get(key) or saved[PREFIX+key],available=bots,selection=selection,
                          owner=owner,ready=owner in bots or key==RESPONDER))
    return dict(default=default,revision=db.execute('SELECT max(revision) FROM assignment_wakes').fetchone()[0],automations=items)


def snapshot(db, routes):
    state = inventory(db,routes)
    bot = caller.get()
    for row in state['automations']:
        pinned = row['selection'] != 'default'
        row['pinned'] = pinned
        if pinned or bot not in row['available']:
            row['desired_native_state'] = 'preserve'
        elif row['owner'] != bot:
            row['desired_native_state'] = 'paused'
        else:
            definition = db.execute("SELECT json_extract(definition,'$.intended_enabled') FROM dot_automations WHERE key=?",
                                    (row['execution_key'],)).fetchone()
            row['desired_native_state'] = 'enabled' if row['key']==RESPONDER or (definition and definition[0]) else 'paused'
    import account_inventory
    owner = effective_owner(db,RESPONDER,state['default'])
    if bot == owner or bot == state['default']:
        state.update(account_inventory.read(db,routes))
    elif bot=='grok' and db.execute("""SELECT 1 FROM context_grok_readback JOIN context_switch USING(sid)
            WHERE source='dot' AND target='grok' AND phase IN ('restore','verify')
            AND deadline>unixepoch() AND revision=?""",(state['revision'],)).fetchone():
        # Supply only the generation map needed to validate the private job.
        state['accounts'] = [{k:entry[k] for k in ('account_ref','generation_stamp','scope')}
                             for entry in account_inventory.read(db,routes)['accounts']]
    from context_repository import activation_reference
    activation = activation_reference(db,bot)
    if activation:
        state['pending_context_activation'] = activation
    # A later backup replaces context_switch. Keep writer ownership discoverable
    # from the committed selection even when the original job is no longer current.
    if bot==owner==state['default']:
        selection = db.execute('''SELECT h.sid,a.sid FROM context_host_selection h
            LEFT JOIN context_active a USING(bot) WHERE h.bot=?''',(bot,)).fetchone()
        if selection:
            sid,active = selection
            if not sid or sid!=active or (activation and activation['switch_id']!=sid):
                raise ValueError('Managed context binding changed')
            state['context_binding'] = dict(storage='ha_managed',switch_id=sid,
                                            state='pending' if activation else 'active')
    state.update(caller=bot,unlisted_native_state='preserve',direct_responder=owner)
    return state


def acknowledge(db,revision,switch_id=None,selected_sha256=None,*,verified_selection=False):
    bot = caller.get()
    row = db.execute('SELECT revision FROM assignment_wakes WHERE bot=?',(bot,)).fetchone()
    if type(revision) is not int or not row or revision != row[0]:
        raise ValueError('Assignment revision changed. Read the current snapshot.')
    from context_repository import activation_reference
    pending = activation_reference(db,bot)
    if switch_id != (pending['switch_id'] if pending else None):
        raise ValueError('Read the current assignment and verify context activation.')
    if pending and db.execute('SELECT 1 FROM context_host_selection WHERE bot=? AND sid=?',
                              (bot,switch_id)).fetchone():
        if (not verified_selection or pending.get('verification')!='ha_managed'
                or revision!=pending['source_revision']+1 or default_responder(db)!=bot
                or effective_owner(db,RESPONDER,bot)!=bot):
            raise ValueError('Managed selection proof missing')
    if pending and pending.get('verification')=='grok_mcp':
        if (bot!='grok' or selected_sha256!=pending['staged_sha256']
                or revision!=pending['source_revision']+1 or default_responder(db)!=bot
                or effective_owner(db,RESPONDER,bot)!=bot):
            raise ValueError('Grok selected database readback required')
    elif selected_sha256 is not None:
        raise ValueError('Unexpected selection digest')
    db.execute('UPDATE assignment_sync SET ack_revision=? WHERE bot=?',(revision,bot))
    return dict(caller=bot,revision=revision,acknowledged=True)


def require_owner(db,key):
    if key.startswith('owner-phone-person-') and len(key) == len('owner-phone-person-a'):
        if caller.get() != effective_owner(db,RESPONDER,default_responder(db)):
            raise ValueError('Assigned responder required')
    canonical = key.removeprefix(PREFIX)
    row = next((r for r in inventory(db)['automations'] if r['key']==canonical), None)
    if row and (row['execution_key']!=key or row['owner']!=caller.get() or not row['ready']):
        raise Standby(row)


class Standby(ValueError):
    def __init__(self,row):
        self.row = row
        super().__init__('Automation assigned to another responder or execution key')


def select(accounts,key,value,revision):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        import context_repository
        if context_repository.controls_locked(db):
            raise ValueError('Switch in progress')
        state = inventory(db)
        row = next((r for r in state['automations'] if r['key']==key),None)
        if not row or revision!=str(state['revision']):
            raise ValueError('Assignments changed. Refresh and try again.')
        if value not in row['available']+(['default'] if len(row['available'])==2 else []):
            raise ValueError('Assignment unavailable')
        if key==RESPONDER and value=='grok' and not db.execute(
                "SELECT 1 FROM responder WHERE id=1 AND url!='' AND secret!='' AND accepted_id!=''").fetchone():
            raise ValueError('Configure the GrokBot webhook before assigning direct replies.')
        if value!=row['selection']:
            db.execute('INSERT OR REPLACE INTO automation_assignments VALUES (?,?)',(key,value))
            changed(db)


def _notify_current(accounts, bot, profiles):
    from assignment_notices import publish
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        pending = db.execute("""SELECT revision FROM assignment_wakes JOIN assignment_sync USING(bot)
            WHERE bot=? AND revision>0 AND ack_revision<revision
              AND NOT EXISTS(SELECT 1 FROM assignment_notice_skip p WHERE p.bot=assignment_wakes.bot
                             AND p.revision=assignment_wakes.revision)
              AND (delivered<revision OR next_notice<=unixepoch())""", (bot,)).fetchone()
        if not pending:
            return
        revision, = pending
        owner = effective_owner(db, RESPONDER, default_responder(db))
        webhook = db.execute('SELECT url,secret FROM responder WHERE id=1').fetchone() if bot=='grok' else None
    assignment = dict(key=RESPONDER, owner=owner, role='active' if bot==owner else 'standby')
    if publish(bot, revision, assignment, profiles, webhook):
        with closing(accounts.connect()) as db, db:
            updated = db.execute("""UPDATE assignment_wakes SET delivered=?
                WHERE bot=? AND revision=?""", (revision, bot, revision)).rowcount
            if updated:
                db.execute('UPDATE assignment_sync SET next_notice=unixepoch()+? WHERE bot=?',
                           (ASSIGNMENT_REMINDER_SECONDS, bot))


def notify(accounts,profiles,stop,services=None,catalog=None):
    """Re-read each destination before its wake. Never hold SQLite across network I/O."""
    from http.client import HTTPException
    from slack_signal import SlackRejected
    import sqlite3
    import account_inventory
    while not stop.is_set():
        if services is not None and catalog is not None:
            try:
                account_inventory.refresh(services,catalog)
            except (OSError, HTTPException, ValueError, RuntimeError, sqlite3.Error):
                # A failed poll cannot suppress a pending assignment notice.
                pass
        for bot in RESPONDERS:
            try:
                _notify_current(accounts, bot, profiles)
            except (OSError, HTTPException, ValueError, RuntimeError, SlackRejected, sqlite3.Error):
                continue
        stop.wait(ASSIGNMENT_POLL_SECONDS)
