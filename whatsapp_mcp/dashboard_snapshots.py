"""Admin-only snapshot controls. No storage paths, transfer IDs or contents in HTML."""
from contextlib import closing
from html import escape
import hmac
import sqlite3

from dashboard_controls import hidden_inputs, submit_button
import context_repository
import snapshot_history
import snapshot_restore
from sync_view_model import LABELS, size_label
from sync_views import timestamp

RETENTION = '/context-retention'
PREVIEW = '/context-preview'
RESTORE = '/context-restore'
TEST = '/context-alert-test'
PROBE = '/context-alert-probe'
FIELDS = {TEST: (), PROBE: (), RETENTION: ('limit', 'previous'), PREVIEW: ('choice',),
          RESTORE: ('choice', 'review', 'confirm')}


def _choice(token, entry):
    return hmac.digest(token.encode(), ('snapshot:' + entry['sid']).encode(), 'sha256').hex()


def _resolve(server, choice):
    with closing(server.accounts.connect()) as db:
        for entry in snapshot_history.entries(db):
            if hmac.compare_digest(choice.encode(), _choice(server.form_token, entry).encode()):
                return entry['sid']
    raise ValueError('Unknown snapshot')


def render(entries, limit, token, tr, locked=False, notice=None):
    def label(key, **values):
        return escape(tr('dashboard.snap.' + key, **values))

    disabled = ' disabled' if locked else ''
    rows = []
    for entry in entries:
        who = LABELS[entry['source']]
        title = label('safety') if entry['safety'] else who
        fields = hidden_inputs(dict(token=token, choice=_choice(token, entry)))
        action = (f'<form method="post" action="context-preview">{fields}'
                  f'<button type="submit" aria-haspopup="dialog"{disabled}>{label("review")}</button></form>')
        if not entry['policy']:
            action = f'<small>{label("legacy")}</small>'
        rows.append(f'<li><div><bdi>{title} · {size_label(entry["bytes"])}</bdi>'
                    f'{timestamp(entry["updated"])}</div>{action}</li>')
    history = (f'<details class="snapshot-history"><summary>{label("history", count=len(rows))}</summary>'
               f'<ul>{"".join(rows)}</ul></details>') if rows else ''
    note = label(notice) if notice else ''
    return (f'<section class="snapshot-tools" data-error="{label("uncertain")}" data-failed="{label("failed")}">'
            f'<form method="post" action="context-retention">'
            f'{hidden_inputs(dict(token=token, previous=limit))}'
            f'<label for="snapshot-limit">{label("limit")}</label>'
            f'<div class="backup-row"><input type="number" id="snapshot-limit" name="limit" required '
            f'inputmode="numeric" min="1" max="{snapshot_history.MAX_SNAPSHOTS}" value="{limit}" '
            f'aria-describedby="snapshot-help"{disabled}>'
            f'<button type="submit"{disabled}>{escape(tr("dashboard.save"))}</button></div>'
            f'<small id="snapshot-help">{label("help", maximum=snapshot_history.MAX_SNAPSHOTS)}</small></form>'
            f'<div class="snapshot-notice" role="status">{note}</div>{history}</section>')


def preview_dialog(data, token, choice, tr):
    def label(key, **values):
        return escape(tr('dashboard.snap.' + key, **values))

    fields = hidden_inputs(dict(token=token, choice=choice, review=data['review']))
    source = LABELS[data['source']]
    metrics = ''.join(
        f'<tr><th scope="row">{label(key)}</th><td>{data["current_"+key]:,}</td>'
        f'<td>{data["snapshot_"+key]:,}</td></tr>' for key in ('messages','chats'))
    return (f'<dialog class="switch-confirm restore-review" aria-labelledby="restore-heading">'
            f'<h2 id="restore-heading">{label("heading")}</h2>'
            f'<div><bdi>{source} · {size_label(data["bytes"])}</bdi><br>{timestamp(data["updated"])}</div>'
            f'<table><thead><tr><th>{label("context")}</th><th>{label("now")}</th>'
            f'<th>{label("after")}</th></tr></thead><tbody>{metrics}</tbody></table>'
            f'<p>{label("impact", added=data["added"], removed=data["removed"])}</p>'
            f'<p>{label("scope")}</p><p>{label("undo")}</p>'
            f'<form action="context-restore" method="post">{fields}'
            f'<label><input type="checkbox" name="confirm" value="yes" required>{label("confirm")}</label>'
            f'<div class="actions"><button type="button" class="open" data-dismiss autofocus>'
            f'{escape(tr("dashboard.cancel"))}</button>{submit_button(tr("dashboard.snap.restore"),"remove")}</div>'
            f'</form></dialog>')


def alert_controls(server, tr):
    enabled = getattr(getattr(server, 'context_alerts', None), 'enabled', False)
    hint = tr('dashboard.snap.alerts' if enabled else 'dashboard.snap.disabled')
    disabled = '' if enabled else ' disabled'
    return (f'<section class="alert-tools" data-error="{escape(tr("dashboard.snap.alert_error"))}">'
            f'<strong>{escape(tr("dashboard.snap.alert_title"))}</strong><small>{escape(hint)}</small>'
            f'<form method="post" action="context-alert-test">{hidden_inputs(dict(token=server.form_token))}'
            f'<button type="submit"{disabled}>{escape(tr("dashboard.snap.test"))}</button></form>'
            f'<div class="snapshot-notice" role="status"></div></section>')


def update(handler, form):
    path, server, tr = handler.path, handler.server, handler.tr
    if not handler.valid_form(form, *FIELDS[path]):
        return handler.reply(403, tr('dashboard.invalid_form'))
    if not getattr(server.accounts, 'context_sync', None):
        return handler.reply(409, tr('dashboard.backup_unavailable'))
    try:
        if path in (TEST, PROBE):
            alerts = getattr(server, 'context_alerts', None)
            accepted = alerts and alerts.enabled and (alerts.send_test() if path == TEST else alerts.send_probe())
            return handler.reply(200 if accepted else 503,
                                 tr('dashboard.snap.sent' if accepted else 'dashboard.snap.alert_error'), 'text/plain')
        if path == RETENTION:
            snapshot_history.save_limit(server.accounts, form['limit'][0], form['previous'][0])
            notice = 'saved'
        else:
            choice = form['choice'][0]
            sid = _resolve(server, choice)
            if path == PREVIEW:
                data = snapshot_restore.preview(server.accounts, sid, server.form_token)
                return handler.reply(200, preview_dialog(data, server.form_token, choice, tr))
            if form['confirm'] != ['yes']:
                return handler.reply(403, tr('dashboard.invalid_form'))
            snapshot_restore.restore(server.accounts, sid, server.form_token, form['review'][0])
            notice = 'restored'
    except (ValueError, OSError, sqlite3.Error):
        return handler.reply(409, tr('dashboard.snap.failed'))
    try:
        with closing(server.accounts.connect()) as db:
            db.execute('BEGIN')
            body = render(snapshot_history.entries(db), snapshot_history.limit(db), server.form_token, tr,
                          context_repository.controls_locked(db), notice)
        return handler.reply(200, body)
    except (ValueError, OSError, sqlite3.Error):
        return handler.reply(503, tr('dashboard.snap.uncertain'))
