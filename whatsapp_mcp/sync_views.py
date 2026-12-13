"""Render one consistent handoff snapshot. Transfer credentials never enter the DOM."""
from datetime import datetime, timezone
from html import escape

from dashboard_controls import post_button
from sync_view_model import LABELS, size_label


def selector(selected, locked, tr):
    options = ''.join(
        f'<label><input type="radio" name="mode" value="{bot}" {"checked" if selected==bot else ""}>'
        f'<span>{LABELS[bot]}</span></label>' for bot in ('grok','dot'))
    return (f'<fieldset class="bot-choice" {"disabled" if locked else ""}>'
            f'<legend>{tr("Default responder")}</legend>{options}</fieldset>')


def timestamp(seconds):
    date = datetime.fromtimestamp(seconds,timezone.utc).isoformat()
    return f'<time dir="ltr" datetime="{date}">{date[:10]} {date[11:19]}&nbsp;UTC</time>'


def card(model, slot, token, tr):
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
    body = f'<section class="db-slot"><strong>{tr("SQLite context backup")}</strong>{summary}</section>'
    if not phase:
        return body
    active = model.transferring
    cancel = post_button('context-cancel',tr('Cancel backup' if sync['source']==sync['target'] else 'Cancel switch'),
                         dict(token=token,switch_id=sync['sid']),css_class='remove') if active else ''
    source, target = (LABELS[sync[k]] for k in ('source','target'))
    if source==target:
        if phase=='backed_up':
            return body
        if active:
            label = tr('Creating backup')
            return body + (f'<div class="sync-progress"><strong>{source} · {label}</strong>'
                           f'<progress aria-label="{label}"></progress></div>'
                           + cancel)
        return body + f'<p role="status">{tr("Backup stopped")} · {escape(tr(sync["reason"]))} · {timestamp(sync["updated"])}</p>'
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
                 f'<progress aria-label="{tr("Waiting for activation")}"></progress></div>')
    elif phase=='complete':
        body += f'<p class="sync-done">{tr("Sync complete")} · {target}</p>'
    else:
        body += f'<p role="status">{escape(tr(sync["reason"]))} · {source} {tr("remains active")}</p>'
    return body + f'<small class="sync-updated">{tr("Switch update")} · {timestamp(sync["updated"])}</small>'
