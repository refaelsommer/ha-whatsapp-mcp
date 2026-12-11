"""Render the queue list and its snapshot-bound confirmation forms."""
from html import escape

from dashboard_controls import hidden_inputs


def _confirmation(popup, heading, label, chat, explanation, action, fields, tr, *, danger=False):
    style = ' class="danger"' if danger else ''
    return (f'<button{style} popovertarget="{popup}">{label}</button>'
            f'<div popover id="{popup}" role="dialog" aria-labelledby="{heading}">'
            f'<h2 id="{heading}">{label} · <bdi>{escape(chat)}</bdi>?</h2><p>{explanation}</p>'
            f'<form class="actions" action="{action}" method="post">{hidden_inputs(fields)}'
            f'<button class="open" type="button" popovertarget="{popup}" popovertargetaction="hide">{tr("Cancel")}</button> '
            f'<button{style}>{label}</button></form></div>')


def queue_list(cards, token, tr):
    rows = []
    for card in cards:
        seq = card.through
        buttons = []
        if card.resend is not None:
            source, event, version = card.resend
            buttons.append(_confirmation(f'resend-{seq}', f'resend-title-{seq}', tr('Resend trigger'), card.chat_name,
                tr('Notify the assigned responder again for the oldest waiting request in this chat?'),
                'resend-trigger', dict(token=token, seq=source, event_ref=event, version=version), tr))
        if card.waiting:
            buttons.append(_confirmation(f'queue-{seq}', f'confirm-{seq}', tr('Empty queue'), card.chat_name,
                f'{escape(card.account_name)} · {tr("Waiting")}: {card.waiting}',
                'empty-queue', dict(token=token, through=seq), tr))
        buttons.append(_confirmation(f'reset-{seq}', f'reset-title-{seq}', tr('Reset queue'), card.chat_name,
            tr('Discard waiting requests and close outstanding invocations in this chat? This cannot be undone.'),
            'reset-queue', dict(token=token, through=seq), tr, danger=True))
        rows.append(f'<li><div><strong><bdi>{escape(card.chat_name)}</bdi></strong>'
                    f'<p>{escape(card.account_name)} · {escape(card.responder)}</p>'
                    f'<p>{tr("Waiting")}: {card.waiting} · {tr("Started or awaiting reconciliation")}: '
                    f'{card.total-card.waiting}</p></div>{"".join(buttons)}</li>')
    return '<ul class="settings-list">' + ''.join(rows) + '</ul>' if rows else f'<p>{tr("No active queues.")}</p>'
