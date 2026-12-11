"""Map ingress permission decisions to their account or archive service."""
from urllib.parse import urlencode

import chat_permissions
import legacy_permissions
import read_requests

CHAT_DECISIONS = {
    '/chat-access-approve': 'approve',
    '/chat-access-decline': 'decline',
    '/chat-access-revoke': 'revoke',
    '/chat-access-reopen': 'reopen',
    '/chat-access-reconsider': 'reconsider',
    '/chat-access-upgrade': 'upgrade',
}
ARCHIVE_DECISIONS = {
    '/named-read-approve': 'approved',
    '/named-read-approve-chat': 'approve_chat',
    '/named-read-decline': 'decline',
    '/named-read-revoke': 'revoked',
    '/named-read-standing': 'standing',
    '/named-read-stop': 'stop',
}
DECISION_PATHS = CHAT_DECISIONS.keys() | ARCHIVE_DECISIONS.keys() | {
    '/chat-access-approve-all', '/chat-access-revoke-policy',
}


def apply_decision(server, path, grant):
    if path in CHAT_DECISIONS:
        chat_permissions.decide(server.accounts, grant, CHAT_DECISIONS[path])
    elif path in ARCHIVE_DECISIONS:
        read_requests.decide(server.accounts, grant, ARCHIVE_DECISIONS[path])
    elif path == '/chat-access-approve-all':
        chat_permissions.approve_all_for_request(server.accounts, grant)
    elif path == '/chat-access-revoke-policy':
        legacy_permissions.revoke(server, grant)
    else:
        raise ValueError('Unknown permission decision')


def update_account_role(handler, form, query):
    conflict = 'Account or role changed. Reload the dashboard.'
    if handler.valid_form(form, 'ref', 'generation', 'role'):
        # An old dashboard tab has no record of the role reviewed.
        return handler.reply(409, handler.tr(conflict))
    if not handler.valid_form(form, 'ref', 'generation', 'role', 'expected_role'):
        return handler.reply(403,'Invalid permission change')
    ref = form['ref'][0]
    try:
        chat_permissions.set_account_role(handler.server.accounts, ref, form['generation'][0],
                                          form['role'][0], expected_role=form['expected_role'][0])
    except ValueError:
        return handler.reply(409, handler.tr(conflict))
    back = {'list':'permissions','view':query.get('view', ['pending'])[0]}
    if query.get('q'):
        back['q'] = query['q'][0][:160]
    return handler.redirect(f'setup/{ref}?' + urlencode(back))
