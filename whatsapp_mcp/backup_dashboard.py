"""Ingress-only views and confirmation flow for automation backups."""
from html import escape
import hmac
import re
import sqlite3
import time
from urllib.parse import urlencode

from automation_library import KEY
from backup_repository import BackupConflict, BackupUnavailable, STALE_CONFIRMATION
from dashboard_controls import segmented_links
import dashboard_views as views

CONFIRMATION_SECONDS = 5 * 60


def panel(server, params=None, tr=str, origin='dot'):
    title = "Shared automation backups"
    params = params or {}
    if not getattr(server,'library',None):
        return f'<section class="panel"><h2>{tr(title)}</h2><p>{tr("Library disabled.")}</p></section>'
    try:
        rows = server.backups.list()
    except sqlite3.Error:
        return f'<section class="panel"><h2>{tr(title)}</h2><p>{tr("Backup library unavailable.")}</p></section>'
    items = []
    selected = 'other' if params.get('list') == 'other' else 'whatsapp'
    params = dict(params, tab='backups', list=selected)
    counts = {'whatsapp': sum(row.is_whatsapp for row in rows)}
    counts['other'] = len(rows) - counts['whatsapp']
    tabs = segmented_links([
        ('?' + urlencode(dict(params, list=value)), f'{tr(label)} ({counts[value]})', value == selected)
        for value, label in [('whatsapp', 'WhatsApp MCP'), ('other', 'Other Automations')]
    ])
    for row in rows:
        if bool(row.is_whatsapp) != (selected == 'whatsapp'):
            continue
        if not views.matches(params.get('q',''),row.key,row.name,row.description):
            continue
        health = (f'{row.pending} {tr("action(s) need reconciliation")}' if row.pending else
                  'Checkpoint saved' if row.checkpoint else 'Awaiting checkpoint')
        description = f'<p dir="auto">{escape(row.description)}</p>' if row.description else ''
        items.append(f'<article class="account"><div><strong>{escape(row.name)}</strong>{description}'
                     f'<span class="ref">{escape(row.key)} · {tr("Definition")} v{row.revision} · {tr("Checkpoint")} v{row.checkpoint}</span>'
                     f'<span class="ref">{tr("Last change")}: {row.updated or tr("Date unavailable")}</span></div>'
                     f'<span class="state">{tr(health)}</span><a href="backup-delete/{row.key}?origin={origin}">{tr("Review deletion")}</a></article>')
    return (f'<section class="panel"><h2>{tr(title)}</h2>'
            '<nav class="segments" aria-label="'+tr('Automation categories')+'">'+tabs+'</nav>' + views.search('Search automations',params,tr)
            + (''.join(items) or '<p>'+tr('No matches.' if counts[selected] else 'No backups in this category.')+'</p>') + '</section>')


def deletion(handler, key, form, theme, origin='dot'):
    tr = handler.tr
    if not getattr(handler.server,'library',None) or not re.fullmatch(KEY['pattern'],key):
        return handler.reply(404,'Backup unavailable')
    try:
        backup = handler.server.backups.review(key)
        stage = 'review'
        deadline = int(time.time()) + CONFIRMATION_SECONDS
        if form is not None:
            if set(form) != {'stage','ticket'} or any(len(v)!=1 for v in form.values()):
                return handler.reply(403,'Invalid confirmation')
            stage, ticket = form['stage'][0], form['ticket'][0]
            deadline = int(ticket.split('.')[0])
            expected = handler.delete_ticket(key,backup.version,stage,'automation',deadline)
            if stage not in ('review','final') or deadline < time.time() or not hmac.compare_digest(expected.encode(),ticket.encode()):
                return handler.reply(409,STALE_CONFIRMATION)
            if stage == 'final':
                handler.server.backups.delete(key, backup.version, deadline)
                handler.send_response(303)
                handler.send_header('Location',f'../{origin}?tab=backups')
                handler.end_headers()
                return
            stage = 'final'
    except BackupUnavailable as exc:
        return handler.reply(404, str(exc))
    except BackupConflict as exc:
        return handler.reply(409, str(exc))
    ticket = handler.delete_ticket(key,backup.version,stage,'automation',deadline)
    label = 'Permanently delete backup' if stage=='final' else 'Continue to final confirmation'
    handler.reply(200,f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr("Delete backup")}</title>{theme}<main><a class="back-button" href="../{origin}?tab=backups">{tr("Cancel and return")}</a><section class="panel danger"><h1>{tr("Danger zone")}</h1><h2>{escape(backup.name)}</h2><p>{tr("Deleting this backup permanently removes its MCP definition, checkpoint and duplicate-send history. The native automation may still run. Stop its scheduler before deletion. Recovery requires an earlier HA backup.")}</p><form method="post"><input type="hidden" name="stage" value="{stage}"><input type="hidden" name="ticket" value="{ticket}"><button>{tr(label)}</button></form></section></main></html>')
