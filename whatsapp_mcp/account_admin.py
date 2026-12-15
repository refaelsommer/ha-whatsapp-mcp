"""Ingress form handlers for account setup, chat approval and removal."""
import json
import subprocess
from html import escape

from accounts import RetiredAccountRequest
import dashboard_confirmations as confirmations
from dashboard_forms import single_fields


def create(handler, form):
    label_field = 'display_label' if 'display_label' in form else 'name'
    if not handler.valid_form(form, 'request', label_field):
        return handler.reply(403, handler.tr('dashboard.reload_the_dashboard_and_try_again'))
    label = ' '.join(form[label_field][0].splitlines())
    try:
        ref = handler.server.accounts.add(label, form['request'][0])
    except RetiredAccountRequest:
        return handler.reply(409, handler.tr('dashboard.account.removed'))
    except ValueError:
        return handler.reply(400, handler.tr('dashboard.account.add_failed'))
    return handler.redirect('setup/' + ref, no_store=True)


def edit_signals(handler, form):
    popup = handler.headers.get('Accept') == 'application/json'

    def failure(status, message):
        if popup:
            return handler.reply(status, json.dumps({'error': message}), 'application/json')
        return handler.reply(status, escape(message))

    parts = handler.path.strip('/').split('/')
    if (len(parts) != 4 or parts[2] not in ('names', 'reactions', 'chats') or parts[3] not in ('add', 'delete')
            or not handler.valid_form(form, 'value', 'generation')):
        return failure(403, handler.tr('dashboard.invalid_list_request'))
    _, ref, kind, action = parts
    try:
        handler.server.signal_lists.edit(ref, form['generation'][0], kind, form['value'][0], action == 'add')
    except ValueError as error:
        return failure(400, handler.tr(str(error)))
    if popup:
        return handler.reply(200, json.dumps({'saved': True}), 'application/json')
    return handler.redirect(f'../../../setup/{ref}?list={kind}')


def issue_approval(handler, form, theme):
    ref = handler.path.removeprefix('/approve/')
    if (ref not in getattr(handler.server, 'approval_routes', set())
            or not handler.valid_form(form, 'generation', 'alias', 'jid')):
        return handler.reply(403, handler.tr('dashboard.invalid_approval_request'))
    try:
        receipt = handler.server.workers.approvals.issue(ref, form['generation'][0],
            form['alias'][0].strip(), form['jid'][0].strip())
    except (ValueError, OSError):
        return handler.reply(400, handler.tr('dashboard.the_alias_and_chat_id_must_match_this'))
    return handler.reply(200, f'<meta name="viewport" content="width=device-width,initial-scale=1">{theme}'
        f'<main class="detail"><section class="panel"><h1>{handler.tr("dashboard.approval_reference")}</h1><p>{handler.tr("dashboard.give_this_reference_privately_to_dot")}</p><code>{escape(receipt)}</code>'
        f'<p><a class="back-button" href="../setup/{ref}">{handler.tr("dashboard.return_to_account")}</a></p></section></main>')


def delete(handler, form):
    ref = handler.path.removeprefix('/delete/')
    if not single_fields(form, 'stage', 'mode', 'ticket'):
        return handler.reply(403, handler.tr('dashboard.invalid_confirmation'))
    stage, mode, ticket = (form[key][0] for key in ('stage', 'mode', 'ticket'))
    identity = handler.server.accounts.dashboard_identity(ref)
    if identity is None or stage not in ('review', 'confirm') or mode != 'full':
        return handler.reply(403, handler.tr('dashboard.account.confirmation_expired'))
    name, generation = identity
    expires = confirmations.verified_deadline(handler.server.form_token, ticket, ref, generation, stage, mode)
    if expires is None or not handler.server.workers.removable(ref):
        return handler.reply(403, handler.tr('dashboard.account.confirmation_expired'))
    if stage == 'review':
        ticket = confirmations.sign(handler.server.form_token, ref, generation, 'confirm', mode, expires)
        return handler.delete_page(ref, name, 'confirm', ticket)
    try:
        handler.server.workers.remove(ref, generation, False)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return handler.reply(409, handler.tr('dashboard.account.delete_uncertain'))
    return handler.redirect('../', no_store=True)
