"""Account permission and invocation list panels for the ingress dashboard."""
from html import escape

import dashboard_views as views
from dashboard_controls import dismiss_button, hidden_input, hidden_inputs, list_cell, popover_button, submit_button
from dashboard_forms import permission_list_query
from signal_lists import MAX_SIGNAL_VALUE_CHARS


def permissions_panel(ref, name, targets, token, tr, params):
    rows = []
    grants = []
    query = escape(permission_list_query(params.get('view'), params.get('q')), quote=True)
    for target, label, source_key, target_key, role in targets:
        choices = {
            'none': 'dashboard.no_access',
            'read_all': 'dashboard.read_all_chats_detail',
            'write': 'dashboard.write_approved_chats_only',
            'write_all': 'dashboard.write_all_chats',
        }
        if role == 'read':
            choices['read'] = 'dashboard.read_approved_chats_only'
        if role != 'none':
            grants.append(f'<li><bdi>{escape(label)}</bdi><span class="state">{tr(choices[role])}</span></li>')
        options = ''.join(
            f'<label><input type="radio" name="role" value="{value}"'
            f'{" checked" if role == value else ""}> {tr(title)}</label>'
            for value, title in choices.items())
        rows.append(f'<form method="post" action="../permissions/{ref}/{target}?{query}" data-restore-list-scroll><fieldset>'
                    f'<legend>{escape(label)}</legend>{options}'
                    f'{hidden_inputs(dict(source=source_key, target=target_key, expected_role=role, token=token))}'
                    f'{submit_button(tr("dashboard.save"))}</fieldset></form>')
    summary = ('<ul class="access-list">' + ''.join(grants) + '</ul>' if grants else
               f'<p>{tr("dashboard.permissions.no_cross_account")}</p>')
    action = 'dashboard.manage_permissions' if grants else 'dashboard.add_permissions'
    return (f'<section class="panel access-panel"><h2>{tr("dashboard.access_to_other_accounts")}</h2>{summary}'
            f'{popover_button("permissions", tr(action))}'
            f'<div popover id="permissions" role="dialog" aria-labelledby="permission-title">'
            f'<h2 id="permission-title">{escape(name)} · {tr("dashboard.account_permissions")}</h2>'
            f'<p>{tr("dashboard.permissions.role_help")}</p>'
            + (''.join(rows) or tr("dashboard.no_other_accounts")) +
            f'{dismiss_button("permissions", tr("dashboard.close"))}</div></section>')


# Tab titles, actions and entry guidance stay together in both navigation and forms.
SIGNAL_TITLES = {'names': 'dashboard.invocation_names', 'reactions': 'dashboard.invocation_reactions',
                 'chats': 'dashboard.verified_whatsapp_chat_ids'}
_SIGNAL_FIELDS = {
    'names': ('dashboard.invocation_name', 'dashboard.add_name', 'dashboard.search_invocation_names', 'dashboard.enter_one_invocation_name'),
    'reactions': ('dashboard.invocation_emoji', 'dashboard.add_emoji', 'dashboard.search_reactions',
                  'dashboard.signals.emoji_help'),
    'chats': ('dashboard.whatsapp_chat_id', 'dashboard.add_chat_id', 'dashboard.search_chat_ids_or_aliases',
              'dashboard.enter_the_verified_whatsapp_chat_id'),
}


def signal_panel(ref, name, kind, generation, rows, params, token, tr):
    label, add_title, search_title, entry_hint = _SIGNAL_FIELDS[kind]
    hidden = hidden_inputs(dict(token=token, generation=generation))
    feedback = (f'<p class="form-failure" role="alert" tabindex="-1" hidden '
                f'data-failed="{escape(tr("dashboard.signals.save_failed"))}"></p>')
    items = []
    for idx, (value, alias) in enumerate(rows.items()):
        if not views.matches(params.get('q', ''), value, alias):
            continue
        popup = f'del{idx}'
        delete = (f'{popover_button(popup, tr("dashboard.delete"), "remove")}'
                  f'<div popover id="{popup}" role="dialog" aria-labelledby="{popup}-title">'
                  f'<h2 id="{popup}-title">{tr("dashboard.delete")} · {tr(label)}?</h2>'
                  f'<p><bdi>{escape(value)}</bdi> · <bdi>{escape(name)}</bdi></p>'
                  f'<form method="post" action="../signals/{ref}/{kind}/delete">{hidden}'
                  f'{hidden_input("value", value)}{feedback}<div class="actions">'
                  f'{dismiss_button(popup, tr("dashboard.cancel"))}'
                  f'{submit_button(tr("dashboard.confirm_delete"), "remove")}</div></form></div>')
        details = f'<small><bdi>{escape(alias)}</bdi></small>' if alias else ''
        items.append(list_cell(value, details_html=details, actions_html=delete))
    timing = ('dashboard.changes_apply_automatically' if kind in ('names', 'reactions') else
              'dashboard.signals.restart')
    limits = r' minlength="3" pattern="(?:[^\p{L}]*\p{L}){3}.*"' if kind=='names' else ''
    direction = 'ltr' if kind == 'chats' else 'auto'
    empty = tr('dashboard.no_matches' if rows else 'dashboard.no_entries_yet')
    return (f'<section class="panel signal-panel"><div class="section-heading"><h2>{tr(SIGNAL_TITLES[kind])}</h2>'
            f'{popover_button("add", tr(add_title))}</div>'
            f'<p class="note">{tr(timing)}</p>'
            + views.search(search_title, params, tr)
            + (''.join(items) or f'<p class="permission-empty">{empty}</p>')
            + f'<div popover id="add" role="dialog" aria-labelledby="signal-add-title"><h2 id="signal-add-title">{tr(add_title)}</h2>'
            f'<form method="post" action="../signals/{ref}/{kind}/add">{hidden}'
            f'<label>{tr(label)}<input name="value" required{limits} maxlength="{MAX_SIGNAL_VALUE_CHARS}" '
            f'autocomplete="off" dir="{direction}" aria-describedby="signal-format"></label>'
            f'<small id="signal-format">{tr(entry_hint)}</small>{feedback}'
            f'<div class="actions">{dismiss_button("add", tr("dashboard.cancel"))}'
            f'{submit_button(tr("dashboard.add"))}</div></form></div></section>')
