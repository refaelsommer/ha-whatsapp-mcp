"""Render the queue list and its snapshot-bound confirmation forms."""
from html import escape

from dashboard_controls import dismiss_button, hidden_inputs, list_cell, popover_button, submit_button
from sync_view_model import KIB, size_label


def _size(value):
    return f'{value} B' if value < KIB else size_label(value)


def _transfer_timing(row, tr):
    rate = row.get('bytes_per_second')
    if not rate:
        return ''
    speed = _size(max(1, round(rate)))
    remaining = row.get('remaining_seconds')
    estimate = ''
    if remaining:
        hours, rest = divmod(remaining, 3600)
        minutes, seconds = divmod(rest, 60)
        duration = f'{hours:02}:{minutes:02}:{seconds:02}'
        label = tr('dashboard.transfer.remaining', duration=duration)
        estimate = f'<span>{escape(label)}</span>'
    return (f'<div class="transfer-timing"><bdi dir="ltr">{speed}/s</bdi>'
            f'{estimate}</div>')


def _transfer(row, tr, token):
    direction = escape(tr('dashboard.transfer.' + row['direction']))
    account = escape(row['account'])
    stage = row['stage']
    status = escape(tr('dashboard.transfer_failed' if stage == 'failed' else 'dashboard.transfer.' + stage))
    current, total = row['current'], row['total']
    size = _size(current)
    percent = attributes = ''
    if total:
        size += ' / ' + _size(total)
        # Only the byte count can reach 100%. Dispatch still needs a receipt.
        percent = f'<strong class="transfer-percent" dir="ltr">{100 * current // total}%</strong>'
        attributes = f' max="{total}" value="{current}"'
    bar = (f'<progress aria-label="{direction} · {account} · {status}"{attributes}></progress>'
           if total or stage in ('preparing', 'reading', 'receiving', 'dispatching') else '')
    control = ''
    if token and row.get('cancel_id') and stage in ('receiving', 'preparing', 'reading'):
        popup = 'stop-' + row['cancel_id']
        button = _confirmation(popup, popup+'-title', tr('dashboard.transfer.cancel_'+row['direction']),
            row['account'], tr('dashboard.transfer.warning'), 'cancel-transfer',
            dict(token=token, transfer=row['cancel_id'], confirm='yes'), tr, danger=True,
            dismiss=tr('dashboard.transfer.keep'), warning=tr('dashboard.transfer.unconfirmed_cancel'))
        control = f'<div class="transfer-actions">{button}</div>'
    return (f'<li data-stage="{escape(stage)}">'
            f'<div><strong>{direction} · <bdi>{account}</bdi></strong>{percent}</div>{bar}'
            f'<div class="transfer-details"><span>{status}</span><bdi dir="ltr">{size}</bdi></div>'
            f'{_transfer_timing(row, tr)}{control}</li>')


def transfer_list(rows, tr, token=None):
    if not rows:
        return ''
    items = ''.join(_transfer(row, tr, token) for row in rows)
    return (f'<section class="queue-transfers" aria-labelledby="transfer-heading">'
            f'<h2 id="transfer-heading">{escape(tr("dashboard.transfer.title"))}</h2>'
            f'<ul>{items}</ul></section>')


def _messages_button(card, tr):
    popup = f'messages-{card.through}'
    title = tr('dashboard.messages')
    return (popover_button(popup, title, 'queue-messages-open') +
            f'<div popover id="{popup}" class="queue-messages" data-through="{card.through}" '
            f'role="dialog" aria-labelledby="{popup}-title">'
            f'<div class="queue-messages-head"><div><h2 id="{popup}-title">{escape(title)} · '
            f'<bdi>{escape(card.chat_name)}</bdi></h2><small><bdi>{escape(card.account_name)}</bdi>'
            f' · <bdi>{escape(card.responder)}</bdi></small></div>'
            f'{dismiss_button(popup, tr("dashboard.close"))}</div>'
            f'<div class="queue-messages-body" tabindex="0" role="region" aria-labelledby="{popup}-title"></div>'
            f'<div role="status" data-loading="{escape(tr("dashboard.queue.loading"))}" '
            f'data-failed="{escape(tr("dashboard.queue.load_failed"))}"></div>'
            f'<div class="actions"><button type="button" class="open" data-queue-refresh>'
            f'{escape(tr("dashboard.refresh_list"))}</button>'
            f'<button type="button" data-queue-after hidden>{escape(tr("dashboard.queue.more"))}</button></div></div>')


def queue_messages(page, tr):
    rows = []
    for message in page.messages:
        kind = tr('dashboard.queue.kind.' + message.kind)
        state = tr('dashboard.queue.status.' + message.status)
        stamp = escape(message.timestamp)
        time = f'<time class="event-time" datetime="{stamp}">{stamp}</time>' if stamp else ''
        preview = (f'<div class="queue-preview" dir="auto">{escape(message.preview)}</div>'
                   if message.preview else f'<small>{escape(tr("dashboard.queue.no_preview"))}</small>')
        rows.append(f'<li class="queue-message"><div class="queue-message-meta">'
                    f'<strong>{escape(kind)}</strong>{time}'
                    f'<span class="queue-message-status" data-state="{escape(message.status)}">{escape(state)}</span>'
                    f'</div>{preview}</li>')
    body = (f'<ol>{"".join(rows)}</ol>' if rows else
            f'<p>{escape(tr("dashboard.queue.no_messages"))}</p>')
    after = page.next_after if page.next_after is not None else ''
    return f'<div class="queue-message-page" data-through="{page.through}" data-next="{after}">{body}</div>'


def _confirmation(popup, heading, label, chat, explanation, action, fields, tr, *, danger=False, dismiss=None, warning=None):
    note = f'<p role="alert" hidden>{escape(warning)}</p>' if warning else ''
    style = 'danger' if danger else ''
    return (popover_button(popup, label, style) +
            f'<div popover id="{popup}" role="dialog" aria-labelledby="{heading}">'
            f'<h2 id="{heading}">{label} · <bdi>{escape(chat)}</bdi>?</h2><p>{explanation}</p>'
            f'<form class="actions" action="{action}" method="post">{hidden_inputs(fields)}'
            f'{dismiss_button(popup, dismiss or tr("dashboard.cancel"))} '
            f'{submit_button(label, style)}</form>{note}</div>')


def queue_list(cards, token, tr):
    rows = []
    for card in cards:
        seq = card.through
        buttons = [_messages_button(card, tr)]
        if card.resend is not None:
            source, event, version = card.resend
            buttons.append(_confirmation(f'resend-{seq}', f'resend-title-{seq}', tr('dashboard.resend_trigger'), card.chat_name,
                tr('dashboard.queue.notify_again'),
                'resend-trigger', dict(token=token, seq=source, event_ref=event, version=version), tr))
        if card.waiting:
            buttons.append(_confirmation(f'queue-{seq}', f'confirm-{seq}', tr('dashboard.empty_queue'), card.chat_name,
                f'{escape(card.account_name)} · {tr("dashboard.waiting")}: {card.waiting}',
                'empty-queue', dict(token=token, through=seq), tr))
        buttons.append(_confirmation(f'reset-{seq}', f'reset-title-{seq}', tr('dashboard.reset_queue'), card.chat_name,
            tr('dashboard.queue.discard_warning'),
            'reset-queue', dict(token=token, through=seq), tr, danger=True))
        details = (f'<small><bdi>{escape(card.account_name)}</bdi> · <bdi>{escape(card.responder)}</bdi></small>'
                   f'<dl class="queue-counts"><div><dt>{tr("dashboard.waiting")}</dt><dd>{card.waiting}</dd></div>'
                   f'<div><dt>{tr("dashboard.started_or_awaiting_reconciliation")}</dt><dd>{card.total-card.waiting}</dd></div></dl>')
        rows.append(list_cell(card.chat_name, details_html=details, actions_html=''.join(buttons)))
    return ''.join(rows) if rows else f'<p>{tr("dashboard.no_active_queues")}</p>'
