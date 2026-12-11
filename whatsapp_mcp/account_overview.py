"""View model and HTML for the ingress account list."""
from dataclasses import dataclass
from html import escape
import secrets

from accounts import MAX_ACCOUNT_NAME_CHARS, SLOTS
from dashboard_controls import hidden_input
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

    @classmethod
    def load(cls, accounts, sessions, query, tr):
        registered = accounts.list()
        states = sessions.health_by_account(ref for ref, _ in registered)
        rows = tuple(AccountRow(ref, name, states[ref]) for ref, name in registered
                     if views.matches(query, ref, name, states[ref], tr(states[ref])))
        used_slots = {ref for ref, _ in registered}
        can_add = any(ref not in used_slots for ref in accounts.allocatable_slots)
        return cls(rows, len(registered), can_add)


def account_row(row, tr):
    style = 'state online' if row.state == 'Logged in' else 'state'
    name = escape(row.name, quote=True)
    return (f'<article class="account"><div><strong>{name}</strong>'
            f'<span class="ref">{row.ref}</span></div><span class="{style}">{tr(row.state)}</span>'
            f'<a class="open" href="setup/{row.ref}" aria-label="View account: {name}">{tr("View account")}</a></article>')


def page(overview, params, tr, theme, form_token, tunnel_status, queue_and_bell):
    rows = ''.join(account_row(row, tr) for row in overview.rows)
    form = ''
    if overview.can_add:
        form = f'''<section class="panel"><h2>{tr("Add account")}</h2><form class="add" method="post" action="accounts" autocomplete="off"><label>{tr("Display label")}
<textarea name="display_label" rows="1" cols="24" maxlength="{MAX_ACCOUNT_NAME_CHARS}" required autocomplete="off" placeholder="{tr("e.g. Personal")}"></textarea></label>{hidden_input("token", form_token)}
{hidden_input("request", secrets.token_hex(16))}<button>＋ {tr("Add account")}</button></form></section>'''
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{tr("WhatsApp accounts")}</title>
{theme}<main><header class="accounts-heading"><img src="icon.png" alt="" width="52" height="52"><h1>{tr("WhatsApp accounts")}</h1></header><nav class="dashboard-toolbar" aria-label="{tr("Dashboard navigation")}"><a class="open" href="dot">Dot</a><a class="open" href="grok">GrokBot</a>{queue_and_bell}</nav>
<dl class="metrics"><div><dt>{tr("Dashboard")}</dt><dd>{tr("Running")}</dd></div><div><dt>{tr("Shared tunnel")}</dt><dd>{tr(tunnel_status)}</dd></div><div><dt>{tr("Account slots")}</dt><dd>{overview.total} / {len(SLOTS)}</dd></div></dl>
<section class="panel"><h2>{tr("Accounts")}</h2><!--accounts-refresh-->{views.search('Search accounts',params,tr)}{rows or '<p>'+tr('No matches.' if overview.total else 'No accounts added yet.')+'</p>'}</section>{form}</main></html>'''
