"""View model and HTML for the ingress account list."""
from contextlib import closing
from dataclasses import dataclass
from html import escape
import secrets

from accounts import MAX_ACCOUNT_NAME_CHARS, SLOTS
from assignments import default_responder
from dashboard_controls import hidden_input, list_cell, page_heading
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
    style = 'state online' if row.state == 'Logged in' else 'state'
    name = escape(row.name, quote=True)
    return list_cell(row.name, details_html=f'<bdi class="ref">{row.ref}</bdi>',
                     status_html=f'<span class="{style}">{tr(row.state)}</span>',
                     actions_html=f'<a class="open" href="setup/{row.ref}" aria-label="{tr("View account")}: {name}">{tr("View account")}</a>')


def page(overview, params, tr, theme, form_token, tunnel_status, queue_and_bell):
    rows = ''.join(account_row(row, tr) for row in overview.rows)
    form = ''
    if overview.can_add:
        form = f'''<details class="add-account"{' open' if not overview.total else ''}><summary>{tr("Add account")}</summary><form class="add" method="post" action="accounts" autocomplete="off"><label>{tr("Display label")}
<textarea name="display_label" rows="1" cols="24" maxlength="{MAX_ACCOUNT_NAME_CHARS}" required autocomplete="off" placeholder="{tr("e.g. Personal")}"></textarea></label>{hidden_input("token", form_token)}
{hidden_input("request", secrets.token_hex(16))}<button>{tr("Add account")}</button></form></details>'''
    responders = ''.join(
        f'<a class="responder-link" href="{key}"><bdi>{name}</bdi>'
        + (f'<small>{tr("Default responder")}</small>' if key == overview.default else '') + '</a>'
        for key, name in [('dot', 'Dot'), ('grok', 'GrokBot')])
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr("WhatsApp accounts")}</title>
{theme}<main class="accounts-page">{page_heading(tr("WhatsApp accounts"), home=True)}<nav class="dashboard-toolbar" aria-label="{tr("Dashboard navigation")}">{responders}{queue_and_bell}</nav>
<section class="panel directory"><div class="section-heading"><h2>{tr("Accounts")} <small aria-label="{tr("Account slots")}"><bdi dir="ltr">{overview.total} / {len(SLOTS)}</bdi></small></h2><!--page-toolbar--></div>
{views.search('Search accounts',params,tr)}{rows or '<p>'+tr('No matches.' if overview.total else 'No accounts added yet.')+'</p>'}{form}</section>
<dl class="connection-summary"><dt>{tr("Shared tunnel")}</dt><dd>{tr(tunnel_status)}</dd></dl></main></html>'''
