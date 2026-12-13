"""Ingress-only views and confirmation flow for automation backups."""
from html import escape
from translation import translate
import re
import sqlite3
from urllib.parse import urlencode

from automation_schema import KEY
from backup_repository import BackupConflict, BackupUnavailable, STALE_CONFIRMATION
from dashboard_controls import list_cell, segmented_links
import dashboard_confirmations as confirmations
from dashboard_forms import single_fields
import dashboard_views as views


def panel(server, params=None, tr=translate, origin='dot'):
    title = "dashboard.shared_automation_backups"
    params = params or {}
    if not getattr(server,'library',None):
        return f'<section class="panel"><h2>{tr(title)}</h2><p>{tr("dashboard.library_disabled")}</p></section>'
    try:
        rows = server.backups.list()
    except sqlite3.Error:
        return f'<section class="panel"><h2>{tr(title)}</h2><p>{tr("dashboard.backup_library_unavailable")}</p></section>'
    items = []
    selected = 'other' if params.get('list') == 'other' else 'whatsapp'
    params = dict(params, tab='backups', list=selected)
    counts = {'whatsapp': sum(row.is_whatsapp for row in rows)}
    counts['other'] = len(rows) - counts['whatsapp']
    tabs = segmented_links([
        ('?' + urlencode(dict(params, list=value)), f'{tr(label)} ({counts[value]})', value == selected)
        for value, label in [('whatsapp', 'WhatsApp MCP'), ('other', 'dashboard.other_automations')]
    ])
    for row in rows:
        if bool(row.is_whatsapp) != (selected == 'whatsapp'):
            continue
        if not views.matches(params.get('q',''),row.key,row.name,row.description):
            continue
        health = (f'{row.pending} {tr("dashboard.action_s_need_reconciliation")}' if row.pending else
                  'dashboard.checkpoint_saved' if row.checkpoint else 'dashboard.awaiting_checkpoint')
        description = f'<p dir="auto">{escape(row.description)}</p>' if row.description else ''
        details = (f'{description}<span class="ref"><bdi>{escape(row.key)}</bdi> · {tr("dashboard.definition")} v{row.revision} · {tr("dashboard.checkpoint")} v{row.checkpoint}</span>'
                   f'<span class="ref">{tr("dashboard.last_change")}: {escape(str(row.updated or tr("dashboard.date_unavailable")))}</span>')
        items.append(list_cell(row.name, details_html=details, status_html=f'<span class="state">{tr(health)}</span>',
                               actions_html=f'<a href="backup-delete/{row.key}?origin={origin}">{tr("dashboard.review_deletion")}</a>'))
    return (f'<section class="panel"><h2>{tr(title)}</h2>'
            '<nav class="segments" aria-label="'+tr('dashboard.automation_categories')+'">'+tabs+'</nav>' + views.search('dashboard.search_automations',params,tr)
            + (''.join(items) or '<p>'+tr('dashboard.no_matches' if counts[selected] else 'dashboard.no_backups_in_this_category')+'</p>') + '</section>')


def deletion(handler, key, form, theme, origin='dot'):
    tr = handler.tr
    if not getattr(handler.server,'library',None) or not re.fullmatch(KEY['pattern'],key):
        return handler.reply(404,handler.tr('dashboard.backup_unavailable'))
    try:
        backup = handler.server.backups.review(key)
        stage = 'review'
        deadline = confirmations.deadline_after(confirmations.BACKUP_DELETE_SECONDS)
        if form is not None:
            if not single_fields(form, 'stage', 'ticket'):
                return handler.reply(403,handler.tr('dashboard.invalid_confirmation'))
            stage, ticket = form['stage'][0], form['ticket'][0]
            deadline = confirmations.verified_deadline(handler.server.form_token, ticket, key, backup.version, stage, 'automation')
            if stage not in ('review','final') or deadline is None:
                return handler.reply(409,handler.tr(STALE_CONFIRMATION))
            if stage == 'final':
                handler.server.backups.delete(key, backup.version, deadline)
                return handler.redirect(f'../{origin}?tab=backups')
            stage = 'final'
    except BackupUnavailable as exc:
        return handler.reply(404, escape(handler.tr(str(exc))))
    except BackupConflict as exc:
        return handler.reply(409, escape(handler.tr(str(exc))))
    ticket = confirmations.sign(handler.server.form_token, key, backup.version, stage, 'automation', deadline)
    final = stage == 'final'
    title = tr('dashboard.final_confirmation' if final else 'dashboard.delete_backup')
    details = [tr('dashboard.backup.delete_warning')]
    return handler.reply(200, confirmations.page(theme, title, backup.name, details, f'../{origin}?tab=backups',
        tr('dashboard.cancel_and_return'), f'../backup-delete/{key}?origin={origin}', dict(stage=stage, ticket=ticket),
        tr('dashboard.permanently_delete_backup' if final else 'dashboard.continue_to_final_confirmation')))
