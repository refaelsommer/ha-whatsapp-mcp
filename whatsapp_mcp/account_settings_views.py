"""Account permission and invocation list panels for the ingress dashboard."""
from html import escape

import dashboard_views as views
from dashboard_controls import dismiss_button, hidden_input, hidden_inputs, list_cell, submit_button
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
                    f'{submit_button(tr("Save"))}</fieldset></form>')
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


# Tab titles, actions and entry guidance stay together in both navigation and forms.
SIGNAL_TITLES = {'names': 'Invocation Names', 'reactions': 'Invocation reactions',
                 'chats': 'Verified WhatsApp chat IDs'}
_SIGNAL_FIELDS = {
    'names': ('Invocation name', 'Add name', 'Search invocation names', 'Enter one invocation name.'),
    'reactions': ('Invocation emoji', 'Add emoji', 'Search reactions',
                  'Separate emoji with commas. 👀, 🤔, ✅ and ❌ are reserved for progress.'),
    'chats': ('WhatsApp chat ID', 'Add chat ID', 'Search chat IDs or aliases',
              'Enter the verified WhatsApp chat ID.'),
}


def signal_panel(ref, name, kind, generation, rows, params, token, tr):
    label, add_title, search_title, entry_hint = _SIGNAL_FIELDS[kind]
    hidden = hidden_inputs(dict(token=token, generation=generation))
    items = []
    for idx, (value, alias) in enumerate(rows.items()):
        if not views.matches(params.get('q', ''), value, alias):
            continue
        popup = f'del{idx}'
        delete = (f'<button popovertarget="{popup}" class="remove">{tr("Delete")}</button>'
                  f'<div popover id="{popup}" role="dialog" aria-labelledby="{popup}-title">'
                  f'<h2 id="{popup}-title">{tr("Delete")} · {tr(label)}?</h2>'
                  f'<p><bdi>{escape(value)}</bdi> · <bdi>{escape(name)}</bdi></p>'
                  f'<form method="post" action="../signals/{ref}/{kind}/delete">{hidden}'
                  f'{hidden_input("value", value)}<div class="actions">'
                  f'{dismiss_button(popup, tr("Cancel"))}'
                  f'{submit_button(tr("Confirm delete"), "remove")}</div></form></div>')
        details = f'<small><bdi>{escape(alias)}</bdi></small>' if alias else ''
        items.append(list_cell(value, details_html=details, actions_html=delete))
    timing = ('Changes apply automatically.' if kind == 'reactions' else
              'Changes take effect at the next app restart.')
    direction = 'ltr' if kind == 'chats' else 'auto'
    empty = tr('No matches.' if rows else 'No entries yet.')
    return (f'<section class="panel signal-panel"><div class="section-heading"><h2>{tr(SIGNAL_TITLES[kind])}</h2>'
            f'<button popovertarget="add">{tr(add_title)}</button></div>'
            f'<p class="note">{tr(timing)}</p>'
            + views.search(search_title, params, tr)
            + (''.join(items) or f'<p class="permission-empty">{empty}</p>')
            + f'<div popover id="add" role="dialog" aria-labelledby="signal-add-title"><h2 id="signal-add-title">{tr(add_title)}</h2>'
            f'<form method="post" action="../signals/{ref}/{kind}/add">{hidden}'
            f'<label>{tr(label)}<input name="value" required maxlength="{MAX_SIGNAL_VALUE_CHARS}" '
            f'autocomplete="off" dir="{direction}" aria-describedby="signal-format"></label>'
            f'<small id="signal-format">{tr(entry_hint)}</small>'
            f'<div class="actions">{dismiss_button("add", tr("Cancel"))}'
            f'{submit_button(tr("Add"))}</div></form></div></section>')
