"""Account permission and invocation list panels for the ingress dashboard."""
from html import escape

import dashboard_views as views
from dashboard_controls import dismiss_button, hidden_input, hidden_inputs
from dashboard_forms import permission_list_query
from signal_lists import MAX_SIGNAL_VALUE_CHARS


def permissions_panel(ref, name, targets, token, tr, params):
    rows = []
    grants = []
    query = escape(permission_list_query(params.get('view'), params.get('q')), quote=True)
    for target, label, source_key, target_key, role in targets:
        choices = {
            'none': 'No access',
            'read_all': 'Read · All chats',
            'write': 'Write · Approved chats only',
            'write_all': 'Write · All chats',
        }
        if role == 'read':
            choices['read'] = 'Read · Approved chats only'
        if role != 'none':
            grants.append(f'<li><bdi>{escape(label)}</bdi><span class="state">{tr(choices[role])}</span></li>')
        options = ''.join(
            f'<label><input type="radio" name="role" value="{value}"'
            f'{" checked" if role == value else ""}> {tr(title)}</label>'
            for value, title in choices.items())
        rows.append(f'<form method="post" action="../permissions/{ref}/{target}?{query}" data-restore-list-scroll><fieldset>'
                    f'<legend>{escape(label)}</legend>{options}'
                    f'{hidden_inputs(dict(source=source_key, target=target_key, expected_role=role, token=token))}'
                    f'<button>{tr("Save")}</button></fieldset></form>')
    summary = ('<ul class="access-list">' + ''.join(grants) + '</ul>' if grants else
               f'<p>{tr("This account has no access to other WhatsApp accounts.")}</p>')
    action = 'Manage permissions' if grants else 'Add permissions'
    return (f'<section class="panel access-panel"><h2>{tr("Access to other accounts")}</h2>{summary}'
            f'<button popovertarget="permissions">{tr(action)}</button>'
            f'<div popover id="permissions" role="dialog" aria-labelledby="permission-title">'
            f'<h2 id="permission-title">{escape(name)} · {tr("Account permissions")}</h2>'
            f'<p>{tr("Read allows lookup. Write also allows sending and deleting as the selected account.")}</p>'
            + (''.join(rows) or tr("No other accounts.")) +
            f'{dismiss_button("permissions", tr("Close"))}</div></section>')


def signal_panel(ref, name, kind, generation, rows, params, token, tr):
    label = {'names':'Invocation name','reactions':'Invocation emoji','chats':'WhatsApp chat ID'}[kind]
    hidden = hidden_inputs(dict(token=token, generation=generation))
    items = []
    for idx, (value, alias) in enumerate(rows.items()):
        if not views.matches(params.get('q',''),value,alias):
            continue
        val = escape(value, quote=True)
        items.append(f'<li><span dir="auto">{val}<small>{escape(alias)}</small></span>'
                     f'<button popovertarget="del{idx}" class="remove">{tr("Delete")}</button>'
                     f'<div popover id="del{idx}" role="dialog" aria-label="{tr("Confirm deletion")}">'
                     f'<h2>{tr("Delete")} · {tr(label)}?</h2><p><bdi>{val}</bdi> · '
                     f'{escape(name)}?</p>'
                     f'<form method="post" action="../signals/{ref}/{kind}/delete">{hidden}'
                     f'{hidden_input("value", value)}<div class="actions">'
                     f'{dismiss_button("del"+str(idx), tr("Cancel"))}'
                     f'<button class="remove">{tr("Confirm delete")}</button></div></form></div></li>')
    return (f'<section class="panel"><div class="listhead"><h2>{tr("Invocation settings")}</h2>'
            f'<button popovertarget="add" aria-label="{tr("Add")} · {tr(label)}">＋</button></div>'
            + views.search({'names':'Search invocation names','reactions':'Search reactions','chats':'Search chat IDs or aliases'}[kind], params, tr)
            + f'<ul class="settings-list">{"".join(items)}</ul>'
            + ('' if items else '<p>'+tr('No matches.' if rows else 'No entries yet.')+'</p>')
            + f'<p>{tr("Separate emoji with commas. Changes apply automatically." if kind=="reactions" else "Changes take effect at the next app restart. Chat IDs here configure signal routing.")}</p>'
            f'<div popover id="add" role="dialog" aria-label="{tr("Add")} · {tr(label)}"><h2>{tr("Add")} · {tr(label)}</h2>'
            f'<form method="post" action="../signals/{ref}/{kind}/add">{hidden}'
            f'<label>{tr(label)}<input name="value" required maxlength="{MAX_SIGNAL_VALUE_CHARS}" autocomplete="off"></label>'
            f'<div class="actions">{dismiss_button("add", tr("Cancel"))}'
            f'<button>{tr("Add")}</button></div></form></div></section>')
