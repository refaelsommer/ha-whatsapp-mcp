"""Map ingress permission decisions to their account or archive service."""
import chat_permissions
import legacy_permissions
import owner_requests
import read_requests
from runtime_config import SLOTS
from dashboard_forms import permission_list_query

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


def update_owner_request(handler, form, query):
    if (not handler.valid_form(form, 'ref', 'generation', 'key', 'expected')
            or form['ref'][0] not in SLOTS or form['key'][0] not in owner_requests.SWITCHES
            or form['expected'][0] not in ('0', '1')):
        return handler.reply(403, handler.tr('dashboard.invalid_permission_change'))
    ref = form['ref'][0]
    expected = form['expected'][0] == '1'
    try:
        owner_requests.set_permission(handler.server.accounts, ref, form['generation'][0],
                                      form['key'][0], not expected, expected=expected)
    except ValueError:
        return handler.reply(409, handler.tr('dashboard.owner_request.stale'))
    return _return_to_permissions(handler, ref, query)


def update_account_role(handler, form, query):
    conflict = 'dashboard.account.stale_role'
    if handler.valid_form(form, 'ref', 'generation', 'role'):
        # An old dashboard tab has no record of the role reviewed.
        return handler.reply(409, handler.tr(conflict))
    if not handler.valid_form(form, 'ref', 'generation', 'role', 'expected_role'):
        return handler.reply(403,handler.tr('dashboard.invalid_permission_change'))
    ref = form['ref'][0]
    try:
        chat_permissions.set_account_role(handler.server.accounts, ref, form['generation'][0],
                                          form['role'][0], expected_role=form['expected_role'][0])
    except ValueError:
        return handler.reply(409, handler.tr(conflict))
    return _return_to_permissions(handler, ref, query)


def update_delegation(handler, form, query):
    parts = handler.path.split('/')
    if len(parts) != 4 or parts[2] not in SLOTS or parts[3] not in SLOTS:
        return handler.reply(403, handler.tr('dashboard.invalid_permission_request'))
    conflict = handler.tr('dashboard.account.stale_role')
    if handler.valid_form(form, 'source', 'target', 'role'):
        return handler.reply(409, conflict)
    if not handler.valid_form(form, 'source', 'target', 'role', 'expected_role'):
        return handler.reply(403, handler.tr('dashboard.invalid_permission_request'))
    source, target = parts[2:]
    try:
        handler.server.accounts.set_permission(
            source, target, form['source'][0], form['target'][0], form['role'][0],
            expected_role=form['expected_role'][0])
    except ValueError:
        return handler.reply(409, conflict)
    return _return_to_permissions(handler, source, query, prefix='../../')


def _return_to_permissions(handler, ref, query, *, prefix=''):
    filters = permission_list_query(query.get('view', ['pending'])[0], query.get('q', [''])[0][:160])
    return handler.redirect(f'{prefix}setup/{ref}?list=permissions&{filters}')
