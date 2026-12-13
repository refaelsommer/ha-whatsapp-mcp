"""Render one consistent handoff snapshot. Transfer credentials never enter the DOM."""
from datetime import datetime, timezone
from html import escape

from dashboard_controls import hidden_inputs

LABELS = {'dot':'Dot', 'grok':'GrokBot'}


def stamp(sync):
    return '.'.join(str(sync.get(k,'')) for k in ('sid','phase','updated','progress','bytes'))


def selector(selected, locked, tr):
    options = ''.join(
        f'<label><input type="radio" name="mode" value="{bot}" {"checked" if selected==bot else ""}>'
        f'<span>{LABELS[bot]}</span></label>' for bot in ('grok','dot'))
    return (f'<fieldset class="bot-choice" {"disabled" if locked else ""}>'
            f'<legend>{tr("Default responder")}</legend>{options}</fieldset>')


def timestamp(seconds):
    date = datetime.fromtimestamp(seconds,timezone.utc).isoformat()
    return f'<time dir="ltr" datetime="{date}">{date[:10]} {date[11:19]}&nbsp;UTC</time>'


def card(sync, slot, token, tr):
    phase = sync.get('phase')
    if slot:
        source, size, stamp, *version = slot
        unit = f'{size / 1048576:.1f} MiB' if size>=1048576 else f'{size / 1024:.1f} KiB'
        summary = (f'<span><bdi>{LABELS[source]} · {unit}</bdi></span>'
                   f'<span>{tr("Last updated")} · {timestamp(stamp)}</span>')
    else:
        summary = f'<span>{tr("No verified backup yet")}</span>'
    if slot and version and version[0]:
        summary += f'<span>{tr("Snapshot format")} · SQLite v{int(version[0])}</span>'
    body = f'<section class="db-slot"><strong>{tr("SQLite context backup")}</strong>{summary}</section>'
    if not phase:
        return body
    active = phase in ('backup','restore','verify')
    source, target = (LABELS[sync[k]] for k in ('source','target'))
    if source==target:
        if phase=='backed_up':
            return body
        if active:
            label = tr('Creating backup')
            return body + (f'<div class="sync-progress"><strong>{source} · {label}</strong>'
                           f'<progress aria-label="{label}"></progress></div>'
                           f'<form action="context-cancel" method="post">'
                           f'{hidden_inputs(dict(token=token,switch_id=sync["sid"]))}'
                           f'<button class="remove">{tr("Cancel backup")}</button></form>')
        return body + f'<p role="status">{tr("Backup stopped")} · {escape(tr(sync["reason"]))} · {timestamp(sync["updated"])}</p>'
    if active:
        step = 1 if phase=='backup' else 2
        label = tr('Creating backup' if step==1 else 'Restoring and verifying')
        maximum = sync['bytes']
        if maximum and sync['progress']==maximum:
            label = tr('Verifying backup' if step==1 else 'Checking restored database')
        if phase=='verify':
            step = 3
            label = tr('Checking responder access')
            maximum = 0
        progress = (f' max="{maximum}" value="{sync["progress"]}"' if maximum else '')
        body += (f'<div class="sync-progress"><strong><bdi dir="ltr">{source} → {target}</bdi></strong>'
                 f'<span>{step}/3 · {label}</span><progress aria-label="{label}"{progress}></progress>'
                 f'<small>{source} · {tr("Active until verification succeeds")}</small></div>'
                 f'<form action="context-cancel" method="post">'
                 f'{hidden_inputs(dict(token=token,switch_id=sync["sid"]))}'
                 f'<button class="remove">{tr("Cancel switch")}</button></form>')
    elif phase=='activating':
        body += (f'<div class="sync-progress" role="status"><strong>{target}</strong>'
                 f'<span>{tr("Context restored. Waiting for activation acknowledgment.")}</span>'
                 f'<progress aria-label="{tr("Waiting for activation")}"></progress></div>')
    elif phase=='complete':
        body += f'<p class="sync-done">{tr("Sync complete")} · {target}</p>'
    else:
        body += f'<p role="status">{escape(tr(sync["reason"]))} · {source} {tr("remains active")}</p>'
    return body + f'<small class="sync-updated">{tr("Switch update")} · {timestamp(sync["updated"])}</small>'
