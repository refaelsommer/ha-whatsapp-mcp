"""Ingress-only views and confirmation flow for automation backups."""
from html import escape
import re
import sqlite3
from urllib.parse import urlencode

from automation_library import KEY
from backup_repository import BackupConflict, BackupUnavailable, STALE_CONFIRMATION
from dashboard_controls import list_cell, segmented_links
import dashboard_confirmations as confirmations
from dashboard_forms import single_fields
import dashboard_views as views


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
        details = (f'{description}<span class="ref"><bdi>{escape(row.key)}</bdi> · {tr("Definition")} v{row.revision} · {tr("Checkpoint")} v{row.checkpoint}</span>'
                   f'<span class="ref">{tr("Last change")}: {escape(str(row.updated or tr("Date unavailable")))}</span>')
        items.append(list_cell(row.name, details_html=details, status_html=f'<span class="state">{tr(health)}</span>',
                               actions_html=f'<a href="backup-delete/{row.key}?origin={origin}">{tr("Review deletion")}</a>'))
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
        deadline = confirmations.deadline_after(confirmations.BACKUP_DELETE_SECONDS)
        if form is not None:
            if not single_fields(form, 'stage', 'ticket'):
                return handler.reply(403,'Invalid confirmation')
            stage, ticket = form['stage'][0], form['ticket'][0]
            deadline = confirmations.verified_deadline(handler.server.form_token, ticket, key, backup.version, stage, 'automation')
            if stage not in ('review','final') or deadline is None:
                return handler.reply(409,STALE_CONFIRMATION)
            if stage == 'final':
                handler.server.backups.delete(key, backup.version, deadline)
                return handler.redirect(f'../{origin}?tab=backups')
            stage = 'final'
    except BackupUnavailable as exc:
        return handler.reply(404, str(exc))
    except BackupConflict as exc:
        return handler.reply(409, str(exc))
    ticket = confirmations.sign(handler.server.form_token, key, backup.version, stage, 'automation', deadline)
    final = stage == 'final'
    title = tr('Final confirmation' if final else 'Delete backup')
    details = [tr('Deleting this backup permanently removes its MCP definition, checkpoint and duplicate-send history. The native automation may still run. Stop its scheduler before deletion. Recovery requires an earlier HA backup.')]
    return handler.reply(200, confirmations.page(theme, title, backup.name, details, f'../{origin}?tab=backups',
        tr('Cancel and return'), f'../backup-delete/{key}?origin={origin}', dict(stage=stage, ticket=ticket),
        tr('Permanently delete backup' if final else 'Continue to final confirmation')))
