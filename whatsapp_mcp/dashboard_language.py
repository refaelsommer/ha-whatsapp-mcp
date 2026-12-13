"""English/Hebrew dashboard preferences."""
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

COOKIE_NAME = 'wa_dashboard_lang'
COOKIE_LIFETIME_SECONDS = 365 * 24 * 60 * 60


def language(handler):
    query = parse_qs(handler.path.partition('?')[2])
    requested = query.get('lang', [''])[0]
    if requested in ('en', 'he'):
        return requested
    cookie = SimpleCookie()
    try:
        cookie.load(handler.headers.get('Cookie', ''))
    except CookieError:
        pass
    return 'he' if cookie.get(COOKIE_NAME) and cookie[COOKIE_NAME].value == 'he' else 'en'


def preference_cookie(headers, language):
    prefix = headers.get('X-Forwarded-Prefix') or headers.get('X-Ingress-Path', '')
    base = prefix.rstrip('/')
    if not base.startswith('/') or not base.isascii() or not all(c.isalnum() or c in '/_-' for c in base):
        base = ''
    return f'{COOKIE_NAME}={language}; Path={base}/; Max-Age={COOKIE_LIFETIME_SECONDS}; HttpOnly; SameSite=Lax'
