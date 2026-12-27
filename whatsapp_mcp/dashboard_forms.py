"""Ingress form parsing and exact-field validation at the HTTP boundary."""
import hmac
from urllib.parse import parse_qs, urlencode

MAX_POLICY_FORM_BYTES = 500_000
MAX_RESPONDER_FORM_BYTES = 32 * 1024
MAX_STANDARD_FORM_BYTES = 2 * 1024
MAX_POLICY_FIELDS = 8
MAX_STANDARD_FIELDS = 4
MAX_ACCOUNT_ROLE_FIELDS = 5
MAX_RESPONDER_FIELDS = 5

POLICY_ROUTES = frozenset(('/member-defaults', '/member-rules', '/confirm-invoker', '/add-invoker'))
RESPONDER_ROUTES = frozenset(('/responder', '/responder-revoke'))


def permission_list_query(view, search):
    params = {'view': 'approved' if view == 'approved' else 'pending'}
    if search:
        params['q'] = search
    return urlencode(params)


def read_form(path, headers, stream):
    policy = path in POLICY_ROUTES
    limit = MAX_STANDARD_FORM_BYTES
    if policy:
        limit = MAX_POLICY_FORM_BYTES
    elif path in RESPONDER_ROUTES:
        limit = MAX_RESPONDER_FORM_BYTES
    size = int(headers.get('Content-Length', '0'))
    if not 0 < size <= limit or headers.get_content_type() != 'application/x-www-form-urlencoded':
        raise ValueError('Invalid form')
    raw = stream.read(size)
    if len(raw) != size:
        raise ValueError('Incomplete form')
    fields = MAX_POLICY_FIELDS if policy else MAX_STANDARD_FIELDS
    if path in ('/account-chat-access', '/owner-request-permission') or path.startswith('/permissions/'):
        fields = MAX_ACCOUNT_ROLE_FIELDS
    elif path in RESPONDER_ROUTES:
        fields = MAX_RESPONDER_FIELDS
    return parse_qs(raw.decode(), strict_parsing=True, keep_blank_values=policy, max_num_fields=fields)


def single_fields(form, *fields):
    return form.keys() == set(fields) and all(len(values) == 1 for values in form.values())


def authenticated_fields(form, token, *fields):
    return (single_fields(form, 'token', *fields)
            and hmac.compare_digest(form['token'][0].encode(), token.encode()))
