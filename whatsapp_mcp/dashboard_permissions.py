"""Map ingress permission decisions to their account or archive service."""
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
