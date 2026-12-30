"""Shared accessible HTML controls for ingress pages."""
from html import escape

from runtime_config import installed_version


def page_heading(title, *, home=False, show_version=False):
    style = 'accounts-heading' if home else 'page-heading'
    logo = '<img src="icon.png" alt="" width="48" height="48">' if home else ''
    version = (f'<bdi class="installed-version" dir="ltr">v{installed_version()}</bdi>'
               if home or show_version else '')
    return (f'<header class="{style}">{logo}<h1>{escape(title)}{version}</h1><!--page-controls--></header>'
            + ('' if home else '<!--page-toolbar-->'))


def account_status(state, tr):
    style = 'state online' if state == 'Logged in' else 'state'
    return f'<span class="{style}">{escape(tr(state))}</span>'


def list_cell(title, *, leading_html='', details_html='', status_html='', actions_html='', footer_html=''):
    """A titled result with optional metadata, state and controls in reading order."""
    body = f'<div class="cell-body"><strong><bdi>{escape(title)}</bdi></strong>{details_html}</div>'
    status = f'<div class="cell-state">{status_html}</div>' if status_html else ''
    actions = f'<div class="cell-actions">{actions_html}</div>' if actions_html else ''
    return f'<article class="list-cell">{leading_html}{body}{status}{actions}{footer_html}</article>'


def hidden_input(name, value):
    return f'<input type="hidden" name="{escape(name, quote=True)}" value="{escape(str(value), quote=True)}">'


def hidden_inputs(fields):
    return ''.join(hidden_input(name, value) for name, value in fields.items())


def submit_button(label, css_class='', *, disabled_reason_id=None):
    style = f' class="{escape(css_class, quote=True)}"' if css_class else ''
    disabled = (f' disabled aria-describedby="{escape(disabled_reason_id, quote=True)}"'
                if disabled_reason_id else '')
    return f'<button{style}{disabled}>{escape(label)}</button>'


def popover_button(popup, label, css_class='', *, dismiss=False):
    style = f' class="{escape(css_class, quote=True)}"' if css_class else ''
    action = ' popovertargetaction="hide"' if dismiss else ''
    return f'<button type="button"{style} popovertarget="{escape(popup, quote=True)}"{action}>{escape(label)}</button>'


def dismiss_button(popup, label):
    return popover_button(popup, label, 'open', dismiss=True)


def post_button(action, label, fields, *, editor_html='', css_class=''):
    return (f'<form method="post" action="{escape(action, quote=True)}">{hidden_inputs(fields)}{editor_html}'
            f'{submit_button(label, css_class)}</form>')


def search(label, params, tr, *, compact=False, filters_html=''):
    q = params.get('q','')
    hidden = hidden_inputs({k: params[k] for k in ('tab', 'list', 'view') if k in params})
    caption = escape(tr(label))
    hint = ''
    if compact:
        hint = f' placeholder="{caption}"'
        caption = (f'<span class="search-caption">{caption}</span>'
                   '<svg class="search-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" '
                   'stroke="currentColor" stroke-width="2" stroke-linecap="round">'
                   '<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>')
    return (f'<form role="search" class="filter" method="get">{hidden}<label>{caption}'
            f'<input type="search" name="q" maxlength="160" dir="auto" value="{escape(q,quote=True)}"{hint}></label>{filters_html}</form>')


def segmented_links(entries):
    return ''.join(
        f'<a href="{escape(url, quote=True)}" aria-current="{str(active).lower()}">{escape(label)}</a>'
        for url, label, active in entries
    )


def scope_button(tr, popup, label, account, text, action, fields, *, revoke=False):
    return (popover_button(popup, label, 'remove' if revoke else 'open') +
            _scope_dialog(tr, popup, label, account, text, action, fields, revoke))


def scope_switch(tr, popup, label, description, account, text, action, fields, enabled):
    uid = escape(popup, quote=True)
    return (f'<div class="scope-switch"><div><strong id="{uid}-label">{escape(label)}</strong>'
            f'<small id="{uid}-hint">{escape(description)}</small></div>'
            f'<button type="button" role="switch" aria-checked="{str(enabled).lower()}" '
            f'aria-labelledby="{uid}-label" aria-describedby="{uid}-hint" popovertarget="{uid}"></button>'
            + _scope_dialog(tr, popup, label, account, text, action, fields, enabled) + '</div>')


def _scope_dialog(tr, popup, label, account, text, action, fields, revoke):
    hidden = hidden_inputs(fields)
    popup_id = escape(popup, quote=True)
    return (f'<div popover id="{popup_id}" role="dialog" aria-labelledby="{popup_id}-title">'
            f'<h2 id="{popup_id}-title">{escape(label)}</h2><p><bdi>{escape(account)}</bdi> · {escape(tr(text))}</p>'
            f'<form method="post" action="{escape(action, quote=True)}">{hidden}<div class="actions">'
            f'{dismiss_button(popup, tr("dashboard.cancel"))}'
            f'{submit_button(tr("dashboard.confirm_revocation" if revoke else "dashboard.confirm_approval"), "remove" if revoke else "")}'
            '</div></form></div>')


def backup_setting(tr, field, name, value, minimum, maximum, hint, label, locked):
    disabled = ' disabled' if locked else ''
    return (f'<div class="backup-row"><label for="{field}">{escape(tr(label))}</label>'
            f'<input type="number" id="{field}" name="{name}" inputmode="numeric" dir="ltr" '
            f'required min="{minimum}" max="{maximum}" step="1" value="{value}" '
            f'aria-describedby="{hint}"{disabled}>'
            f'<button type="submit"{disabled}>{escape(tr("dashboard.save"))}</button></div>')
