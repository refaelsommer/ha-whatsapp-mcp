"""View model and HTML for the ingress account list."""
from contextlib import closing
from dataclasses import dataclass
from html import escape
import secrets

from accounts import MAX_ACCOUNT_NAME_CHARS, SLOTS
from assignments import default_responder
from dashboard_controls import account_status, hidden_input, list_cell, page_heading, submit_button
from dashboard_layout import document
import dashboard_views as views


@dataclass(frozen=True)
class AccountRow:
    ref: str
    name: str
    state: str


@dataclass(frozen=True)
class AccountOverview:
    rows: tuple[AccountRow, ...]
    total: int
    can_add: bool
    default: str

    @classmethod
    def load(cls, accounts, sessions, query, tr):
        registered = accounts.list()
        states = sessions.health_by_account(ref for ref, _ in registered)
        rows = tuple(AccountRow(ref, name, states[ref]) for ref, name in registered
                     if views.matches(query, ref, name, states[ref], tr(states[ref])))
        used_slots = {ref for ref, _ in registered}
        can_add = any(ref not in used_slots for ref in accounts.allocatable_slots)
        with closing(accounts.connect()) as db:
            return cls(rows, len(registered), can_add, default_responder(db))


def account_row(row, tr):
    name = escape(row.name, quote=True)
    initial = row.name.strip()[:1]
    if not initial.isalnum():
        initial = row.ref[-1]
    avatar = (f'<span class="account-initial tone-{SLOTS.index(row.ref) % 3}" '
              f'aria-hidden="true">{escape(initial)}</span>')
    return list_cell(row.name, leading_html=avatar, details_html=f'<bdi class="ref">{row.ref}</bdi>',
                     status_html=account_status(row.state, tr),
                     actions_html=f'<a class="open" href="setup/{row.ref}" aria-label="{tr("dashboard.view_account")}: {name}"><span>{tr("dashboard.view_account")}</span></a>')


def page(overview, params, tr, theme, form_token, tunnel_status, queue_and_bell):
    rows = ''.join(account_row(row, tr) for row in overview.rows)
    form = ''
    if overview.can_add:
        form = f'''<details class="add-account"{' open' if not overview.total else ''}><summary>{tr("dashboard.add_account")}</summary><form class="add" method="post" action="accounts" autocomplete="off"><label>{tr("dashboard.display_label")}
<textarea name="display_label" rows="1" cols="24" maxlength="{MAX_ACCOUNT_NAME_CHARS}" required autocomplete="off" placeholder="{tr("dashboard.e_g_personal")}"></textarea></label>{hidden_input("token", form_token)}
{hidden_input("request", secrets.token_hex(16))}{submit_button(tr("dashboard.add_account"))}</form></details>'''
    default_label = (f'<small>{tr("dashboard.default_responder")}</small>'
                     f'<span class="compact-default" aria-hidden="true">{tr("dashboard.default_short")}</span>')
    responders = ''.join(
        f'<a class="responder-link" href="{key}"><bdi>{name}</bdi>'
        + (default_label if key == overview.default else '') + '</a>'
        for key, name in [('dot', 'Dot'), ('grok', 'GrokBot')])
    title = tr("dashboard.whatsapp_accounts")
    content = f'''{page_heading(title, home=True)}<nav class="dashboard-toolbar" aria-label="{tr("dashboard.dashboard_navigation")}">{responders}{queue_and_bell}</nav>
<section class="panel directory"><div class="section-heading"><h2>{tr("dashboard.accounts")} <small aria-label="{tr("dashboard.account_slots")}"><bdi dir="ltr">{overview.total} / {len(SLOTS)}</bdi></small></h2><!--page-toolbar--></div>
{views.search('dashboard.search_accounts',params,tr,compact=True)}{rows or '<p>'+tr('dashboard.no_matches' if overview.total else 'dashboard.no_accounts_added_yet')+'</p>'}{form}</section>
<dl class="connection-summary"><dt>{tr("dashboard.shared_tunnel")}</dt><dd>{tr(tunnel_status)}</dd></dl>'''
    return document(title, theme, content, 'accounts-page')
