"""Responder dashboards and their ingress settings actions."""
from contextlib import closing
from html import escape
import re
from urllib.parse import urlencode

import context_repository
import backup_dashboard
import chat_permission_views
from dashboard_controls import page_heading, segmented_links
import dashboard_views as views
from dashboard_layout import document
import responder
import responder_settings_views


TABS = {'history': 'dashboard.action_history', 'backups': 'dashboard.automation_backups',
        'invokers': 'dashboard.authorized_users', 'reads': 'dashboard.chat_permissions'}
PERMISSION_ACTION = re.compile(r'action="((?:chat-access-|named-read-)[a-z-]+|confirm-invoker|decline-invoker|revoke-invoker|member-rules)"')


def connection_metrics(server, origin):
    with closing(server.accounts.connect()) as db:
        status = responder.ResponderStatus.read(db)
    metrics = [('dashboard.default_responder', 'GrokBot' if status.mode == 'grok' else 'Dot')]
    if origin == 'grok':
        metrics.extend([('dashboard.webhook', 'dashboard.configured' if status.configured else 'dashboard.not_configured'),
                        ('dashboard.hosted_responder_connector', 'dashboard.configured' if getattr(server, 'grok_runtime_configured', False)
                         else 'dashboard.not_configured')])
    else:
        metrics.extend([('dashboard.shared_tunnel', server.tunnel.status() if server.tunnel else 'dashboard.disabled'),
                        ('dashboard.shared_plugin', 'dashboard.configured' if server.catalog else 'dashboard.disabled')])
    metrics.append(('dashboard.automation_library', 'dashboard.configured' if getattr(server, 'library', None) else 'dashboard.disabled'))
    return metrics


def overview(server, origin, params, tr, theme):
    name = 'GrokBot' if origin == 'grok' else 'Dot'
    tab = params.get('tab', 'history')
    if tab not in TABS:
        tab = 'history'
    navigation = segmented_links((f'?tab={key}', tr(label), key == tab) for key, label in TABS.items())
    if tab == 'reads':
        body = chat_permission_views.panel(server, tr, params.get('view'), '?tab=reads&amp;', params.get('q', ''))
    elif tab == 'invokers':
        body = views.invocation_people(server, params, tr)
    elif tab == 'history':
        body = views.history(server, params, tr)
    else:
        body = backup_dashboard.panel(server, params, tr, origin)
    if tab in ('reads', 'invokers'):
        suffix = escape(urlencode({'origin': origin, 'view': params.get('view', 'pending')}))
        body = PERMISSION_ACTION.sub(lambda match: f'action="{match[1]}?{suffix}"', body)
    metrics = ''.join(f'<div><dt>{tr(label)}</dt><dd>{tr(value)}</dd></div>'
                      for label, value in connection_metrics(server, origin))
    connection = (f'<details class="connection-details"><summary>{tr("dashboard.connection_details")}</summary>'
                  f'<dl class="metrics responder-metrics">{metrics}</dl></details>')
    content = f'{page_heading(name)}{connection}<nav class="segments">{navigation}</nav>{body}'
    return document(f'{name} · WhatsApp MCP', theme, content, 'dot-dashboard')


def update(handler, form, theme):
    revoking = handler.path == '/responder-revoke'
    fields = {'token', 'reviewed', 'confirm'} if revoking else {'token', 'reviewed', 'mode', 'url', 'secret'}
    if (form.keys() - fields or any(len(values) != 1 for values in form.values())
            or not handler.valid_form_token(form.get('token', [''])[0])):
        return handler.reply(403, handler.tr('dashboard.invalid_settings_form'))
    if revoking and form.get('confirm') != ['yes']:
        return handler.reply(403, handler.tr('dashboard.confirmation_required'))
    partial = handler.headers.get('X-Responder-Panel') == '1'
    mode = form.get('mode', [''])[0]
    try:
        # Older forms have no saved selection to compare. An empty stamp
        # requires the administrator to review the fresh settings.
        reviewed = form.get('reviewed', [''])[0]
        if revoking:
            responder.revoke(handler.server.accounts, expected=reviewed)
        else:
            responder.save(handler.server.accounts, mode, form.get('url', [''])[0],
                           form.get('secret', [''])[0], expected=reviewed)
    except responder.FormError as error:
        stale = isinstance(error, responder.SettingsChanged)
        code = 409 if stale else 400
        editor = responder_settings_views.panels(handler.server, handler.tr, error=error,
            selected=None if stale else mode, responder_only=not stale)
        if partial:
            return handler.reply(code, editor)
        title = handler.tr('dashboard.settings')
        content = f'<a class="back-button" href="settings">{title}</a>{editor}'
        return handler.reply(code, document(title, theme, content))
    if partial:
        return handler.reply(200, responder_settings_views.panels(handler.server, handler.tr, responder_only=True))
    return handler.redirect('settings?responder=open#responder-settings')


def request_backup(handler,form):
    if not handler.valid_form(form,'token','reviewed'):
        return handler.reply(403,handler.tr('dashboard.invalid_form'))
    sync = getattr(handler.server.accounts,'context_sync',None)
    if not sync:
        return handler.reply(409,handler.tr('dashboard.backup_unavailable'))
    try:
        sync.request_backup(form['reviewed'][0])
    except ValueError:
        return handler.reply(409,handler.tr('dashboard.backup_unavailable_or_settings_changed'))
    return handler.redirect('settings?responder=open#responder-settings',no_store=True)


def save_interval(handler,form):
    if not handler.valid_form(form,'token','hours','previous'):
        return handler.reply(403,handler.tr('dashboard.invalid_form'))
    if not getattr(handler.server.accounts,'context_sync',None):
        return handler.reply(409,handler.tr('dashboard.backup_unavailable'))
    try:
        context_repository.save_interval(handler.server.accounts,form['hours'][0],form['previous'][0])
    except ValueError as exc:
        return handler.reply(409,escape(handler.tr(str(exc))))
    return handler.redirect('settings?responder=open#responder-settings',no_store=True)
