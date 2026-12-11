"""Model and views for the dashboard's account setup and settings page."""
from contextlib import closing
from dataclasses import dataclass
from html import escape
from urllib.parse import urlencode

import account_settings_views
import assignments
import chat_permission_views
import dashboard_views as views
import member_picker
from dashboard_controls import account_status, page_heading, segmented_links
from runtime_config import SLOTS

PAIRING_PAGE_REFRESH_SECONDS = 5
SIGNAL_TABS = tuple(account_settings_views.SIGNAL_TITLES.items())
ACCOUNT_TABS = (('permissions', 'Chat permissions'), ('users', 'Authorized Users'))


@dataclass(frozen=True)
class AccountDetail:
    ref: str
    name: str
    generation: str
    state: str
    tabs: tuple
    selected: str

    @classmethod
    def load(cls, accounts, sessions, signal_lists, ref, selected):
        if ref not in SLOTS:
            return None
        identity = accounts.dashboard_identity(ref)
        if identity is None:
            return None
        tabs = ACCOUNT_TABS
        if signal_lists and ref in signal_lists.base:
            tabs = SIGNAL_TABS + tabs
        selected = next((key for key, _ in tabs if key == selected), tabs[0][0])
        return cls(ref, *identity, sessions.health(ref), tabs, selected)

    def session_info(self, tr):
        if self.state == 'Logged in':
            return ''
        if self.state == 'Awaiting QR scan':
            version = escape(urlencode({'generation': self.generation}), quote=True)
            return (f'<p>{tr("On your phone, open WhatsApp → Linked devices → Link a device.")}</p>'
                    f'<img class="qr" src="../pair/{self.ref}?{version}" alt="WhatsApp pairing QR code">')
        text = ('WhatsApp has ended the pairing session.' if self.state == 'Signed out' else
                'Waiting for WhatsApp. This page checks again automatically.')
        return f'<p>{tr(text)}</p>'


def _members(server, model, params, tr):
    pending = params.get('view', 'pending') != 'approved'
    nav = segmented_links((f'?list=users&view={view}', tr(title), active)
                          for view, title, active in [('pending','Pending',pending),('approved','Approved',not pending)])
    cards = views.authorized_rows(server, tr, model.ref, pending)
    with closing(server.accounts.connect()) as db:
        owner = assignments.effective_owner(db, assignments.RESPONDER, assignments.default_responder(db))
    status = ''
    if owner not in server.member_wake_bots:
        notice = tr('Member replies are awaiting a dedicated responder connection.')
        status = f'<p class="note" role="status">{notice} <bdi>{"GrokBot" if owner=="grok" else "Dot"}</bdi></p>'
    elif not server.member_review_configured:
        status = f'<p class="note" role="status">{tr("Free-text member replies are awaiting policy review setup.")}</p>'
    picker = member_picker.picker(server, model.ref, model.generation, params, tr)
    return (f'<section class="panel"><h2>{tr("Authorized Users")}</h2>{status}{picker}<nav class="segments">{nav}</nav>'
            + (''.join(cards) or f'<p>{tr("No matches.")}</p>') + '</section>')


def _settings(server, model, params, tr):
    ref, gen = model.ref, model.generation
    if model.selected == 'users':
        return _members(server, model, params, tr)
    if model.selected == 'permissions':
        controls = ''
        if model.state == 'Logged in':
            targets = server.accounts.permission_targets(ref, gen)
            controls = account_settings_views.permissions_panel(ref, model.name, targets, server.form_token, tr, params)
        controls += chat_permission_views.account_controls(server, ref, model.name, gen, tr, params)
        return controls + chat_permission_views.panel(server, tr, params.get('view'), '?list=permissions&amp;',
                                                      params.get('q', ''), account_ref=ref)
    rows = server.signal_lists.saved_values(ref, gen, model.selected)
    if rows is None:
        return None
    return account_settings_views.signal_panel(ref, model.name, model.selected, gen, rows, params, server.form_token, tr)


def page(server, model, params, tr, theme):
    settings = _settings(server, model, params, tr)
    if settings is None:
        return None
    tabs = segmented_links((f'?list={key}', tr(label), key == model.selected) for key, label in model.tabs)
    content = (f'<div class="account-identity"><bdi class="ref">{escape(model.ref)}</bdi>'
               f'{account_status(model.state, tr)}</div>{model.session_info(tr)}'
               f'<div class="account-workspace"><nav class="segments account-tabs" aria-label="{tr("Settings")}">{tabs}</nav>'
               f'<div class="account-content">{settings}</div></div>')
    if server.workers.removable(model.ref):
        content += (f'<section class="panel danger"><h2>{tr("Danger zone")}</h2><a href="../delete/{model.ref}">{tr("Delete account")}</a>'
                    f'<p>{tr("Permanently remove this account and its local data from this app.")}</p></section>')
    refresh = '' if model.state == 'Logged in' else f'<meta http-equiv="refresh" content="{PAIRING_PAGE_REFRESH_SECONDS}">'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{refresh}
<title>{escape(model.name)} · WhatsApp accounts</title>{theme}<main class="account-detail">
{page_heading(model.name)}{content}</main></html>'''
