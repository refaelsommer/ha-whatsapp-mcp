"""Ingress-only management of saved automation records."""
from contextlib import closing
from html import escape
import sqlite3
import time

from automation_library import KEY
import re


def install(db):
    db.execute("CREATE TABLE IF NOT EXISTS backup_changes(key TEXT PRIMARY KEY, version TEXT, updated TEXT)")
    for table in ('dot_automations', 'automation_actions', 'automation_runtime'):
        updates = 'UPDATE OF revision' if table == 'automation_runtime' else 'UPDATE'
        operations = [updates] if table == 'automation_runtime' else ['INSERT', updates]
        for operation in operations:
            name = 'stamp_' + table + '_' + operation.split()[0]
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {name} AFTER {operation} ON {table}
                BEGIN INSERT OR REPLACE INTO backup_changes VALUES
                (NEW.key,lower(hex(randomblob(16))),strftime('%Y-%m-%d %H:%M:%S UTC','now')); END""")


QUERY = """SELECT d.key, json_extract(d.definition,'$.name'), json_extract(d.definition,'$.description'), d.revision, c.updated,
    COALESCE(c.version,'legacy'), COALESCE(r.revision,0), COALESCE(r.expires,0),
    (SELECT count(*) FROM automation_actions a WHERE a.key=d.key AND a.state!='complete')
    FROM dot_automations d LEFT JOIN backup_changes c USING(key) LEFT JOIN automation_runtime r USING(key)"""


def panel(server):
    if not getattr(server,'library',None):
        return '<section class="panel"><h2>Dot automation backups</h2><p>Library disabled.</p></section>'
    try:
        with closing(server.accounts.connect()) as db:
            rows = db.execute(QUERY + ' ORDER BY c.updated DESC,d.key').fetchall()
    except sqlite3.Error:
        return '<section class="panel"><h2>Dot automation backups</h2><p>Backup library unavailable.</p></section>'
    items = []
    for key,name,summary,revision,updated,_,checkpoint,expires,pending in rows:
        health = (f'{pending} action(s) need reconciliation' if pending else
                  'Checkpoint saved' if checkpoint else 'Awaiting checkpoint')
        description = f'<p dir="auto">{escape(summary)}</p>' if summary else ''
        items.append(f'<article class="account"><div><strong>{escape(name)}</strong>{description}'
                     f'<span class="ref">{escape(key)} · Definition v{revision} · Checkpoint v{checkpoint}</span>'
                     f'<span class="ref">Last change: {updated or "Date unavailable"}</span></div>'
                     f'<span class="state">{health}</span><a href="backup-delete/{key}">Review deletion</a></article>')
    return ('<section class="panel"><h2>Dot automation backups</h2>'
            f'<p>{len(rows)} saved in the MCP library</p>' + ''.join(items) + '</section>')


def deletion(handler, key, form, theme):
    if not getattr(handler.server,'library',None) or not re.fullmatch(KEY['pattern'],key):
        return handler.reply(404,'Backup unavailable')
    with closing(handler.server.accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE' if form is not None else 'BEGIN')
        row = db.execute(QUERY + ' WHERE d.key=?',(key,)).fetchone()
        if not row:
            return handler.reply(404,'Backup unavailable')
        _, name, _, _, _, version, _, expires, pending = row
        if pending or expires > time.time():
            return handler.reply(409,'Reconcile outstanding actions and release the active executor before deleting.')
        stage = 'review'
        deadline = int(time.time()) + 300
        if form is not None:
            if set(form) != {'stage','ticket'} or any(len(v)!=1 for v in form.values()):
                return handler.reply(403,'Invalid confirmation')
            stage, ticket = form['stage'][0], form['ticket'][0]
            deadline = int(ticket.split('.')[0])
            expected = handler.delete_ticket(key,version,stage,'automation',deadline)
            import hmac
            if stage not in ('review','final') or deadline < time.time() or not hmac.compare_digest(expected.encode(),ticket.encode()):
                return handler.reply(409,'Confirmation expired or backup changed. Review the backup again.')
            if stage == 'final':
                for table in ('automation_actions','automation_runtime','backup_changes','dot_automations'):
                    db.execute(f'DELETE FROM {table} WHERE key=?',(key,))
                db.commit()
                handler.send_response(303)
                handler.send_header('Location','../')
                handler.end_headers()
                return
            stage = 'final'
        ticket = handler.delete_ticket(key,version,stage,'automation',deadline)
        label = 'Permanently delete backup' if stage=='final' else 'Continue to final confirmation'
        handler.reply(200,f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Delete backup</title>{theme}<main><a href="../">Cancel and return</a><section class="panel danger"><h1>Danger zone</h1><h2>{escape(name)}</h2><p>Deleting this backup permanently removes its MCP definition, checkpoint and duplicate-send history. The automation in Dot may still run. Stop its scheduler before deletion. Recovery requires an earlier HA backup.</p><form method="post"><input type="hidden" name="stage" value="{stage}"><input type="hidden" name="ticket" value="{ticket}"><button>{label}</button></form></section></main></html>')
