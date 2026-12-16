"""Render one consistent handoff snapshot. Transfer credentials never enter the DOM."""
from datetime import datetime, timezone
from html import escape

from dashboard_controls import post_button, hidden_inputs, submit_button
from runtime_config import MAX_BACKUP_HOURS
from sync_view_model import LABELS, size_label


def selector(selected, locked, tr):
    options = ''.join(
        f'<label><input type="radio" name="mode" value="{bot}" {"checked" if selected==bot else ""}>'
        f'<span>{LABELS[bot]}</span></label>' for bot in ('grok','dot'))
    return (f'<fieldset class="bot-choice" {"disabled" if locked else ""}>'
            f'<legend>{tr("dashboard.default_responder")}</legend>{options}</fieldset>')


def _confirmation(key, action, heading, badge, paragraphs, dismiss, confirm, *, target=None):
    choice = f' data-target="{target}"' if target else ''
    style = ' disabled' if target else ' class="remove"'
    body = ''.join(f'<p>{escape(message)}</p>' for message in paragraphs)
    return (f'<button type="button" data-popup="{key}" aria-haspopup="dialog"{style}>{escape(action)}</button>'
            f'<dialog id="{key}" class="switch-confirm"{choice} aria-labelledby="{key}-title">'
            f'<small dir="ltr">{escape(badge)}</small><h2 id="{key}-title">{escape(heading)}</h2>{body}'
            f'<div class="actions"><button class="open" type="button" data-dismiss autofocus>{escape(dismiss)}</button>'
            f'{submit_button(confirm,"" if target else "remove")}</div></dialog>')


def switch_confirmation(mode, tr):
    target = 'dot' if mode=='grok' else 'grok'
    return _confirmation('switch-confirm', tr('dashboard.switch_responder'), tr('switch.confirm_title', bot=LABELS[target]),
        f'{LABELS[mode]} → {LABELS[target]}', [
            tr("dashboard.switch.copy_history"),
            tr("dashboard.switch.activation_pause"),
            tr("dashboard.switch.pin_effect")],
        tr("dashboard.cancel"), tr('switch.confirm_action', bot=LABELS[target]), target=target)


def cancel_confirmation(sync, token, tr):
    fields = dict(token=token,switch_id=sync['sid'])
    source, target = (LABELS[sync[k]] for k in ('source','target'))
    if source==target:
        return post_button('context-cancel',tr('dashboard.cancel_backup'),fields,css_class='remove')
    action = _confirmation('cancel-confirm', tr('dashboard.cancel_switch'), tr('switch.cancel_title', bot=target),
        f'{target} → {source}', [
            tr('dashboard.switch.rollback', bot=source),
            tr('dashboard.switch.cancel_limits')],
        tr('dashboard.keep_switching'), tr('switch.cancel_action', bot=source))
    return f'<form action="context-cancel" method="post">{hidden_inputs(fields)}{action}</form>'


def timestamp(seconds):
    date = datetime.fromtimestamp(seconds,timezone.utc).isoformat()
    return f'<time dir="ltr" datetime="{date}">{date[:10]} {date[11:19]}&nbsp;UTC</time>'


def health_panel(report, slot, hours, tr):
    from context_handoff import LIMIT

    def label(key):
        return escape(tr('dashboard.db.' + key))

    state = report['state']
    if state != 'ok':
        return f'<div class="db-report"><div class="db-state" data-state="{state}">{label(state)}</div></div>'

    def metric(key, value):
        return f'<div><dt>{label(key)}</dt><dd><bdi dir="ltr">{value}</bdi></dd></div>'

    size = report['bytes']
    elapsed = report['elapsed_ms']
    stats = (metric('size', size_label(size)) + metric('messages', f'{report["messages"]:,}')
             + metric('users', f'{report["users"]:,}') + metric('replies', f'{report["replies"]:,}')
             + metric('chats', f'{report["chats"]:,}') + metric('recent', f'{report["recent"]:,}'))
    notes = []
    if size >= LIMIT:
        notes.append(label('capacity'))
    if report['bot'] == 'grok' and hours and slot and report['checked'] > slot[2] + hours * 3600:
        notes.append(label('overdue'))
    if not slot:
        notes.append(label('no_snapshot'))
    comparison = ''
    if slot and slot[0] == report['bot']:
        delta = size - slot[1]
        sign = '+' if delta > 0 else '−' if delta < 0 else ''
        comparison = f'<span>{label("difference")} <bdi dir="ltr">{sign}{size_label(abs(delta))}</bdi></span>'
    latest = timestamp(report['latest']) if report['latest'] is not None else label('empty')
    warnings = ''.join(f'<div class="db-state" data-state="warning">{note}</div>' for note in notes)
    return (f'<div class="db-report"><div class="db-state" data-state="ok">{label("ok")}'
            f' · <bdi dir="ltr">{elapsed:.1f} ms</bdi></div>{warnings}'
            f'<dl class="db-metrics">{stats}</dl><small>{label("counts")}</small>{comparison}'
            f'<span>{label("latest")} · {latest}</span>'
            f'<small>{label("checked")} · {timestamp(report["checked"])}</small></div>')


def schedule(model, slot, token, tr, hours, external, mode):
    state = model.schedule_status(hours,external,mode,slot)
    return (f'<form class="backup-schedule" method="post" action="context-interval">'
            f'{hidden_inputs(dict(token=token,previous=hours))}'
            f'<fieldset {"disabled" if model.locked else ""}><legend>{tr("dashboard.grokbot_backup_schedule")}</legend>'
            f'<div class="backup-row"><label for="backup-hours">{tr("dashboard.every")}</label>'
            f'<div class="backup-value"><input id="backup-hours" name="hours" type="number" inputmode="numeric" '
            f'aria-label="{tr("dashboard.backup_interval_in_hours")}" aria-describedby="backup-help" dir="ltr" '
            f'required min="0" max="{MAX_BACKUP_HOURS}" step="1" value="{hours}">'
            f'<span>{tr("dashboard.hours")}</span></div>{submit_button(tr("dashboard.save"))}</div></fieldset>'
            f'<div class="backup-caption"><small id="backup-help">{tr("dashboard.set_to_0_to_turn_off")}</small>'
            f'<span class="schedule-state" data-running="{int(state=="dashboard.scheduled")}" role="status">{tr(state)}</span></div>'
            f'<small role="status" class="save-feedback" data-saved="{tr("dashboard.interval_saved")}" data-failed="{tr("dashboard.reload_to_check_the_saved_interval")}"></small></form>')


def card(model, slot, token, tr, hours=0, external=False, mode='grok', backup=None, snapshots=''):
    sync, phase = model.state, model.phase
    if slot:
        source, size, stamp, *version = slot
        unit = size_label(size)
        summary = (f'<span><bdi>{LABELS[source]} · {unit}</bdi></span>'
                   f'<span>{tr("dashboard.last_updated")} · {timestamp(stamp)}</span>')
    else:
        summary = f'<span>{tr("dashboard.no_verified_backup_yet")}</span>'
    if slot and version and version[0]:
        summary += f'<span>{tr("dashboard.snapshot_format")} · SQLite v{int(version[0])}</span>'
    icon = ('<svg viewBox="0 0 24 24" aria-hidden="true" width="22" height="22" fill="none" '
            'stroke="currentColor" stroke-width="1.7"><ellipse cx="12" cy="5" rx="8" ry="3"/>'
            '<path d="M4 5v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0"/></svg>')
    if backup:
        action = post_button('context-backup',tr('dashboard.back_up_now'),dict(token=token,reviewed=backup),
                             css_class='open')
    else:
        reason = tr(model.unavailable_reason(mode,external))
        action = (submit_button(tr('dashboard.back_up_now'),'open backup-unavailable',disabled_reason_id='backup-reason')
                  + f'<small id="backup-reason">{escape(reason)}</small>')
    body = (f'<section class="db-slot"><strong>{icon}{escape(tr("dashboard.db.title"))}</strong>'
            f'<div class="db-live" data-error="{escape(tr("dashboard.db.error"))}">'
            f'{escape(tr("dashboard.db.loading"))}</div>'
            f'<strong class="db-snapshot">{escape(tr("dashboard.db.snapshot"))}</strong>{summary}{action}'
            f'{schedule(model,slot,token,tr,hours,external,mode)}{snapshots}</section>')
    if not phase:
        return body
    active = model.transferring
    cancel = cancel_confirmation(sync,token,tr) if active or sync.get('recoverable') else ''
    source, target = (LABELS[sync[k]] for k in ('source','target'))
    if source==target:
        if phase=='backed_up':
            return body
        if active:
            label = tr('dashboard.creating_backup')
            return body + (f'<div class="sync-progress"><strong>{source} · {label}</strong>'
                           f'<progress aria-label="{label}"></progress></div>'
                           + cancel)
        reason = tr("dashboard.backup_cancelled") if phase=="cancelled" else tr("dashboard.backup_stopped")+" · "+escape(tr(sync["reason"]))
        return body + f'<p class="sync-outcome" role="status">{reason}{timestamp(sync["updated"])}</p>'
    if active:
        step, message, maximum = model.progress()
        label = tr(message)
        progress = (f' max="{maximum}" value="{sync["progress"]}"' if maximum else '')
        body += (f'<div class="sync-progress"><strong><bdi dir="ltr">{source} → {target}</bdi></strong>'
                 f'<span>{step}/3 · {label}</span><progress aria-label="{label}"{progress}></progress>'
                 f'<small>{source} · {tr("dashboard.active_until_verification_succeeds")}</small></div>'
                 + cancel)
    elif phase=='activating':
        body += (f'<div class="sync-progress" role="status"><strong>{target}</strong>'
                 f'<span>{tr("dashboard.switch.awaiting_ack")}</span>'
                 f'<progress aria-label="{tr("dashboard.waiting_for_activation")}"></progress></div>' + cancel)
    elif phase=='complete':
        body += f'<p class="sync-done">{tr("dashboard.sync_complete")} · {target}</p>'
    else:
        body += f'<p role="status">{escape(tr(sync["reason"]))} · {source} {tr("dashboard.remains_active")}</p>'
    return body + f'<small class="sync-updated">{tr("dashboard.switch_update")} · {timestamp(sync["updated"])}</small>'
