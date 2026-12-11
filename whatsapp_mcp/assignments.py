"""Owner selection for managed WhatsApp jobs. Backup keys do not create a second lease."""
from contextlib import closing
from contextvars import ContextVar
from html import escape
import json

caller = ContextVar('whatsapp_responder', default='dot')
PREFIX = 'grok-routine-'
RESPONDER = 'personal-whatsapp-assistant'
RESPONDER_TITLE = 'מענה לפניות ישירות בוואטסאפ'
# Existing shared execution keys. Additional Grok wrappers are paired by exact key.
DOT_JOBS = frozenset(('bizu-project-assistant','codex-whatsapp-answer-relay','couple-moment',
    'daily-family-whatsapp-schedule','family-schedule-changes','kim-queen-daily-update',
    'morning-message-to-mummy','ortal-whatsapp-suggestions',RESPONDER,'whatsapp-event-pilot',
    'whatsapp-live-events','whatsapp-response-assistant'))


def install(db):
    db.execute('CREATE TABLE IF NOT EXISTS automation_assignments (key TEXT PRIMARY KEY, selection TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS assignment_wakes (bot TEXT PRIMARY KEY, revision INTEGER NOT NULL, delivered INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS assignment_sync(bot TEXT PRIMARY KEY,ack_revision INTEGER DEFAULT -1,next_notice INTEGER DEFAULT 0)')
    for bot in ('dot','grok'):
        db.execute('INSERT OR IGNORE INTO assignment_sync(bot) VALUES(?)',(bot,))
        db.execute('INSERT OR IGNORE INTO assignment_wakes VALUES (?,0,0)', (bot,))


def changed(db):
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
    state.update(caller=bot,unlisted_native_state='preserve')
    return state


def acknowledge(db,revision):
    bot = caller.get()
    row = db.execute('SELECT revision FROM assignment_wakes WHERE bot=?',(bot,)).fetchone()
    if type(revision) is not int or not row or revision != row[0]:
        raise ValueError('Assignment revision changed. Read the current snapshot.')
    db.execute('UPDATE assignment_sync SET ack_revision=? WHERE bot=?',(revision,bot))
    return dict(caller=bot,revision=revision,acknowledged=True)


def require_owner(db,key):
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


def panel(server,tr):
    if not getattr(server,'library',None):
        return ''
    with closing(server.accounts.connect()) as db:
        state = inventory(db)
    labels = dict(dot='Dot',grok='GrokBot',default=tr('Follow default'))
    groups = {'dot':[], 'grok':[]}
    for row in state['automations']:
        name = escape(row['name'])
        reason = (f'{tr("Follows Default")} - <bdi>{labels[row["owner"]]}</bdi>'
                  if row['selection']=='default' else tr('Pinned'))
        status = '' if row['ready'] else ' · '+tr('Backup unavailable')
        cell = reason + status
        if len(row['available'])==2:
            choices = ['default', *row['available']]
            opts = ''.join(f'<option value="{v}" {"selected" if v==row["selection"] else ""}>{labels[v]}</option>' for v in choices)
            cell = (f'<details class="assignment-editor"><summary aria-label="{tr("Change assignment")} · {name}">{cell}</summary>'
                    f'<form class="assignment-form" action="automation-assignment" method="post">'
                    f'<input type="hidden" name="token" value="{server.form_token}">'
                    f'<input type="hidden" name="key" value="{escape(row["key"],quote=True)}">'
                    f'<input type="hidden" name="revision" value="{state["revision"]}">'
                    f'<select name="selection" aria-label="{tr("Assignment")} · {name}">{opts}</select>'
                    f'<button>{tr("Save")}</button></form></details>')
        groups[row['owner']].append(f'<tr><th scope="row"><bdi>{name}</bdi></th><td>{cell}</td></tr>')
    sections = []
    for owner,rows in groups.items():
        default = f'<small>{tr("Default responder")}</small>' if owner==state['default'] else ''
        title = (f'<h2 id="owner-{owner}">{labels[owner]} <span>({len(rows)})</span></h2>')
        table = (f'<table aria-labelledby="owner-{owner}"><thead><tr><th scope="col">{tr("Automation")}</th>'
                 f'<th scope="col">{tr("Assignment")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
                 if rows else f'<p>{tr("No assigned automations.")}</p>')
        sections.append(f'<section class="assignment-group"><div class="owner-heading">{title}{default}</div>{table}</section>')
    return (f'<details id="assignments" class="panel assignments"><summary>{tr("Automation assignments")} ({len(state["automations"])})</summary>'
            + ''.join(sections) + '</details>')


def notify(accounts,profiles,stop):
    """Coalesce revisions and retry wake delivery. The API remains authoritative."""
    from http.client import HTTPException
    from responder import settings, post_webhook
    from slack_signal import SlackRejected, post_signal
    import sqlite3
    while not stop.is_set():
        try:
            with closing(accounts.connect()) as db:
                db.execute('BEGIN')
                pending = db.execute('SELECT w.bot,w.revision FROM assignment_wakes w JOIN assignment_sync s USING(bot) WHERE delivered<revision OR (revision>0 AND ack_revision<revision AND next_notice<=unixepoch())').fetchall()
                mode = default_responder(db)
                direct_owner = effective_owner(db,RESPONDER,mode)
            for bot,revision in pending:
                try:
                    role = 'active' if bot == direct_owner else 'standby'
                    assignment = dict(key=RESPONDER,owner=direct_owner,role=role)
                    if bot=='grok':
                        _,url,secret = settings(accounts)
                        if not url:
                            continue
                        post_webhook(url,secret,dict(kind='automation_assignments_changed',revision=revision,direct_replies=assignment))
                    else:
                        signal = next((p['signal'] for p in profiles.values() if p.get('signal',{}).get('webhook')
                                       or p.get('signal',{}).get('bot_token')),None)
                        if not signal:
                            continue
                        post_signal(signal.get('webhook',''),'DOT-HA-ASSIGNMENTS',signal.get('bot_token',''),signal.get('channel',''), assignment_revision=revision)
                    with closing(accounts.connect()) as db, db:
                        db.execute('UPDATE assignment_sync SET next_notice=unixepoch()+300 WHERE bot=?',(bot,))
                        db.execute('UPDATE assignment_wakes SET delivered=? WHERE bot=? AND delivered<?',(revision,bot,revision))
                except (OSError,HTTPException,ValueError,RuntimeError,SlackRejected):
                    continue
        except sqlite3.Error:
            pass
        stop.wait(15)


def preview(server,tr):
    if not getattr(server,'library',None):
        return ''
    with closing(server.accounts.connect()) as db:
        state = inventory(db)
    moving, pinned = [], []
    for row in state['automations']:
        name = escape(row['name'])
        if row['selection']=='default':
            moving.append(name)
        else:
            pinned.append(name+' ('+('Dot' if row['owner']=='dot' else 'GrokBot')+')')
    def group(label,names):
        return f'<p><strong>{tr(label)}</strong> · '+', '.join(names)+'</p>' if names else ''
    return ('<details class="switch-preview"><summary>'+tr('What changes when I switch?')+'</summary>'
            +group('Moves to the selected responder',moving)+group('Stays pinned',pinned)+'</details>')
