"""Shared page layout for full dashboard responses in both directions."""
from html import escape
import re
import secrets
from urllib.parse import urlencode

import dashboard_views as views
from runtime_config import SLOTS

# These pages host navigation and scripts signed with the response nonce.
INTERACTIVE_PAGES = frozenset(('', 'dot', 'grok', 'queues', 'approvals', 'settings')) | {
    f'setup/{ref}' for ref in SLOTS}
REVOKE_ACTION = re.compile(r'action="((?:\.\./)?(?:chat-access-revoke(?:-policy)?|named-read-revoke|named-read-stop|revoke-invoker)(?:\?[^"]*)?)"')


def document(title, theme, body_html, main_class='', *, refresh_seconds=None):
    """Build the full page. Body and theme are HTML from the dashboard renderers."""
    style = f' class="{escape(main_class, quote=True)}"' if main_class else ''
    refresh = (f'<meta http-equiv="refresh" content="{int(refresh_seconds)}">'
               if refresh_seconds is not None else '')
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'{refresh}<title>{escape(title)}</title>{theme}<main{style}>{body_html}</main></html>')


def toolbar(route, params, tr):
    refresh = ''
    if route != 'settings':
        query = urlencode(params or ({'home': 1} if not route else {}))
        refresh_url = './' + route.rsplit('/', 1)[-1]
        if query:
            refresh_url += '?' + query
        label = escape(tr("dashboard.refresh_list"))
        refresh = (f'<a class="refresh-list" href="{escape(refresh_url, quote=True)}" aria-label="{label}" title="{label}">'
                   '<svg aria-hidden="true" focusable="false" width="20" height="20" viewBox="0 0 24 24" '
                   'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                   '<path d="M20 7v5h-5M20 12a8 8 0 1 0-2.35 5.65"/></svg></a>')
    back = ''
    if route:
        home = '../' if route.startswith('setup/') else './'
        back = f'<a class="back-button" href="{home}?home=1">{tr("dashboard.all_accounts")}</a>'
    return f'<div class="page-actions">{back}{refresh}</div>'


def render(data, path, params, lang, tr, interactive, script_nonce):
    route = path.partition('?')[0].lstrip('/')
    direction = 'rtl' if lang == 'he' else 'ltr'
    data = data.replace('<html lang="en">', f'<html lang="{lang}" dir="{direction}">', 1)
    if params.get('q'):
        query = escape(urlencode({'q': params['q']}))

        def retain_filter(match):
            url = match.group(1)
            separator = '&amp;' if '?' in url else '?'
            return f'action="{url}{separator}{query}"'

        data = REVOKE_ACTION.sub(retain_filter, data)
    controls = views.controls(path, params, lang)
    if '<!--page-controls-->' in data:
        data = data.replace('<!--page-controls-->', controls, 1)
    else:
        main = data.index('>', data.index('<main')) + 1
        data = data[:main] + controls + data[main:]
    if not interactive or route not in INTERACTIVE_PAGES:
        return data, script_nonce

    script_nonce = script_nonce or secrets.token_urlsafe(16)
    scripts = []
    if route != 'settings':
        labels = f'data-now="{escape(tr("time.now"))}" data-yesterday="{escape(tr("time.yesterday"))}"'
        data = data.replace('<main', f'<main {labels}', 1)
        scripts.append(views.EVENT_TIMES)
    if route == '':
        scripts.append(views.APPROVAL_REFRESH)
    if route=='settings' or 'data-editor' in data or 'data-popup' in data or (route.startswith('setup/') and params.get('add') == '1'):
        scripts.append(views.MEMBER_DIALOG)
    if 'class="panel signal-panel"' in data:
        scripts.append(views.SIGNAL_FORMS)
    if route == 'queues':
        scripts.append(views.QUEUE_REFRESH)
    if route == 'settings':
        scripts.append(views.RESPONDER_FORM)

    actions = toolbar(route, params, tr)
    data = data.replace('<!--page-toolbar-->', actions, 1)
    footer = ''.join(f'<script nonce="{script_nonce}">{script}</script>' for script in scripts)
    footer += views.list_navigation(route, params, script_nonce)
    return data.replace('</main>', footer + '</main>', 1), script_nonce
