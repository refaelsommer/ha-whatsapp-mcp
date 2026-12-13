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
            f'<legend>{tr("Default responder")}</legend>{options}</fieldset>')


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
    return _confirmation('switch-confirm', tr('Switch responder'), tr('Switch to {bot}?').format(bot=LABELS[target]),
        f'{LABELS[mode]} → {LABELS[target]}', [
            tr("Home Assistant will back up the current conversation history, restore it for the new responder and verify the copy."),
            tr("Replies may pause until the new responder confirms activation. You can cancel while waiting to return to the previous responder."),
            tr("Automations that follow the default will move. Pinned automations stay where they are.")],
        tr("Cancel"), tr('Switch to {bot}').format(bot=LABELS[target]), target=target)


def cancel_confirmation(sync, token, tr):
    fields = dict(token=token,switch_id=sync['sid'])
    source, target = (LABELS[sync[k]] for k in ('source','target'))
    if source==target:
        return post_button('context-cancel',tr('Cancel backup'),fields,css_class='remove')
    action = _confirmation('cancel-confirm', tr('Cancel switch'), tr('Cancel the switch to {bot}?').format(bot=target),
        f'{target} → {source}', [
            tr('Home Assistant will stop the switch and return to {bot} with its current conversation history.').format(bot=source),
            tr('Pinned automations will stay where they are. If activation has already finished, this cancellation will have no effect.')],
        tr('Keep switching'), tr('Return to {bot}').format(bot=source))
    return f'<form action="context-cancel" method="post">{hidden_inputs(fields)}{action}</form>'


def timestamp(seconds):
    date = datetime.fromtimestamp(seconds,timezone.utc).isoformat()
    return f'<time dir="ltr" datetime="{date}">{date[:10]} {date[11:19]}&nbsp;UTC</time>'


def schedule(model, slot, token, tr, hours, external, mode):
    state = model.schedule_status(hours,external,mode,slot)
    return (f'<form class="backup-schedule" method="post" action="context-interval">'
            f'{hidden_inputs(dict(token=token,previous=hours))}'
            f'<fieldset {"disabled" if model.locked else ""}><legend>{tr("GrokBot backup schedule")}</legend>'
            f'<div class="backup-row"><label for="backup-hours">{tr("Every")}</label>'
            f'<div class="backup-value"><input id="backup-hours" name="hours" type="number" inputmode="numeric" '
            f'aria-label="{tr("Backup interval in hours")}" aria-describedby="backup-help" dir="ltr" '
            f'required min="0" max="{MAX_BACKUP_HOURS}" step="1" value="{hours}">'
            f'<span>{tr("hours")}</span></div>{submit_button(tr("Save"))}</div></fieldset>'
            f'<div class="backup-caption"><small id="backup-help">{tr("Set to 0 to turn off.")}</small>'
            f'<span class="schedule-state" data-running="{int(state=="Scheduled")}" role="status">{tr(state)}</span></div>'
            f'<small role="status" class="save-feedback" data-saved="{tr("Interval saved")}" data-failed="{tr("Reload to check the saved interval.")}"></small></form>')


def card(model, slot, token, tr, hours=0, external=False, mode='grok', backup=None):
    sync, phase = model.state, model.phase
    if slot:
        source, size, stamp, *version = slot
        unit = size_label(size)
        summary = (f'<span><bdi>{LABELS[source]} · {unit}</bdi></span>'
                   f'<span>{tr("Last updated")} · {timestamp(stamp)}</span>')
    else:
        summary = f'<span>{tr("No verified backup yet")}</span>'
    if slot and version and version[0]:
        summary += f'<span>{tr("Snapshot format")} · SQLite v{int(version[0])}</span>'
    icon = ('<svg viewBox="0 0 24 24" aria-hidden="true" width="22" height="22" fill="none" '
            'stroke="currentColor" stroke-width="1.7"><ellipse cx="12" cy="5" rx="8" ry="3"/>'
            '<path d="M4 5v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0"/></svg>')
    if backup:
        action = post_button('context-backup',tr('Back up now'),dict(token=token,reviewed=backup),
                             css_class='open')
    else:
        reason = tr(model.unavailable_reason(mode,external))
        action = (submit_button(tr('Back up now'),'open backup-unavailable',disabled_reason_id='backup-reason')
                  + f'<small id="backup-reason">{escape(reason)}</small>')
    body = (f'<section class="db-slot"><strong>{icon}{tr("SQLite context backup")}</strong>{summary}{action}'
            f'{schedule(model,slot,token,tr,hours,external,mode)}</section>')
    if not phase:
        return body
    active = model.transferring
    cancel = cancel_confirmation(sync,token,tr) if active or sync.get('recoverable') else ''
    source, target = (LABELS[sync[k]] for k in ('source','target'))
    if source==target:
        if phase=='backed_up':
            return body
        if active:
            label = tr('Creating backup')
            return body + (f'<div class="sync-progress"><strong>{source} · {label}</strong>'
                           f'<progress aria-label="{label}"></progress></div>'
                           + cancel)
        reason = tr("Backup cancelled") if phase=="cancelled" else tr("Backup stopped")+" · "+escape(tr(sync["reason"]))
        return body + f'<p class="sync-outcome" role="status">{reason}{timestamp(sync["updated"])}</p>'
    if active:
        step, message, maximum = model.progress()
        label = tr(message)
        progress = (f' max="{maximum}" value="{sync["progress"]}"' if maximum else '')
        body += (f'<div class="sync-progress"><strong><bdi dir="ltr">{source} → {target}</bdi></strong>'
                 f'<span>{step}/3 · {label}</span><progress aria-label="{label}"{progress}></progress>'
                 f'<small>{source} · {tr("Active until verification succeeds")}</small></div>'
                 + cancel)
    elif phase=='activating':
        body += (f'<div class="sync-progress" role="status"><strong>{target}</strong>'
                 f'<span>{tr("Context restored. Waiting for activation acknowledgment.")}</span>'
                 f'<progress aria-label="{tr("Waiting for activation")}"></progress></div>' + cancel)
    elif phase=='complete':
        body += f'<p class="sync-done">{tr("Sync complete")} · {target}</p>'
    else:
        body += f'<p role="status">{escape(tr(sync["reason"]))} · {source} {tr("remains active")}</p>'
    return body + f'<small class="sync-updated">{tr("Switch update")} · {timestamp(sync["updated"])}</small>'
