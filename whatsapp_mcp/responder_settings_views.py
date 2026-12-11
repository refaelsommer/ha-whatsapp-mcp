"""Read the default responder, switch preview and assignments in one settings snapshot."""
from contextlib import closing
from html import escape

import assignments
from dashboard_controls import dismiss_button, hidden_inputs, submit_button
from responder import ResponderStatus


def panels(server, tr, *, expanded=(), error=None, selected=None, responder_only=False):
    with closing(server.accounts.connect()) as db:
        db.execute('BEGIN')
        status = ResponderStatus.read(db)
        state = assignments.inventory(db) if getattr(server, 'library', None) else None
    responder = responder_panel(status, state, server.form_token, tr, error, selected, 'responder' in expanded)
    if responder_only or state is None:
        return responder
    return responder + assignment_panel(state, server.form_token, tr, 'assignments' in expanded)


def responder_panel(status, state, form_token, tr, error, selected, expanded):
    mode, configured, accepted = status.mode, status.configured, status.accepted
    choices = ''.join(f'<label><input type="radio" name="mode" value="{value}" {"checked" if (selected or mode)==value else ""}> {name}</label>'
                      for value,name in [('dot','Dot · Slack'),('grok','GrokBot · Webhook')])
    active = 'GrokBot' if mode == 'grok' else 'Dot'
    alert = f'<p role="alert">{escape(tr(str(error)))}</p>' if error else ''
    impact = preview(state, tr)
    opened = " open" if error or expanded else ""
    reviewed = hidden_inputs(dict(token=form_token, reviewed=status.review_stamp))
    if configured:
        status_label = ('Accepted and active' if mode=='grok' and accepted else
                  'Webhook configured' if mode=='grok' else 'Webhook saved · inactive')
        indicator = '<span class="active-dot" aria-hidden="true"></span>' if mode=='grok' and accepted else ''
        fields = f'<p role="status">{indicator}{tr(status_label)}</p>'
        if accepted:
            fields += f'<small dir="ltr">{escape(accepted)}</small>'
        revoke_control = (f'<button type="button" class="remove" popovertarget="revoke-webhook">{tr("Revoke")}</button>'
            f'<div popover id="revoke-webhook" role="dialog" aria-labelledby="revoke-webhook-title">'
            f'<h2 id="revoke-webhook-title">{tr("Revoke Grok webhook?")}</h2>'
            f'<p>{tr("Home Assistant will remove the saved credentials and route future triggers to Dot.")}</p>'
            f'<form action="responder-revoke" method="post">{reviewed}<div class="actions">'
            f'{dismiss_button("revoke-webhook", tr("Cancel"))}'
            f'<button class="remove" name="confirm" value="yes">{tr("Confirm revocation")}</button></div></form></div>')
    else:
        fields = (f'<label>{tr("Routine webhook URL")}<input type="url" name="url" autocomplete="off"></label>'
                  f'<label>{tr("Webhook bearer key")}<input type="password" name="secret" autocomplete="new-password"></label>')
        revoke_control = ''
    return (f'<details id="responder-settings" class="panel responder-settings"{opened}><summary>{tr("WhatsApp responder")} · {active}</summary>'
            f'<form action="responder" method="post" class="responder-form">{reviewed}{alert}<div class="page-actions">{choices}</div>{impact}'
            f'<div class="grok-credentials">{fields}</div>{submit_button(tr("Save"))}</form>{revoke_control}</details>')


def assignment_panel(state, form_token, tr, expanded):
    opened = ' open' if expanded else ''
    labels = dict(dot='Dot',grok='GrokBot',default=tr('Follow default'))
    groups = {'dot':[], 'grok':[]}
    for row in state['automations']:
        name = escape(row['name'])
        reason = (f'{tr("Follows Default")} - <bdi>{labels[row["owner"]]}</bdi>'
                  if row['selection']=='default' else tr('Pinned'))
        status = '' if row['ready'] else ' · '+tr('Backup unavailable')
        cell = reason + status
        if len(row['available'])==2:
            choices = ['default', *row['available']]
            opts = ''.join(f'<option value="{v}" {"selected" if v==row["selection"] else ""}>{labels[v]}</option>' for v in choices)
            cell = (f'<details class="assignment-editor"><summary aria-label="{tr("Change assignment")} · {name}">{cell}</summary>'
                    f'<form class="assignment-form" action="automation-assignment" method="post">'
                    f'{hidden_inputs(dict(token=form_token, key=row["key"], revision=state["revision"]))}'
                    f'<select name="selection" aria-label="{tr("Assignment")} · {name}">{opts}</select>'
                    f'{submit_button(tr("Save"))}</form></details>')
        groups[row['owner']].append(f'<tr><th scope="row"><bdi>{name}</bdi></th><td>{cell}</td></tr>')
    sections = []
    for owner,rows in groups.items():
        default = f'<small>{tr("Default responder")}</small>' if owner==state['default'] else ''
        title = (f'<h2 id="owner-{owner}">{labels[owner]} <span>({len(rows)})</span></h2>')
        table = (f'<table aria-labelledby="owner-{owner}"><thead><tr><th scope="col">{tr("Automation")}</th>'
                 f'<th scope="col">{tr("Assignment")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
                 if rows else f'<p>{tr("No assigned automations.")}</p>')
        sections.append(f'<section class="assignment-group"><div class="owner-heading">{title}{default}</div>{table}</section>')
    return (f'<details id="assignments"{opened} class="panel assignments"><summary>{tr("Automation assignments")} ({len(state["automations"])})</summary>'
            + ''.join(sections) + '</details>')


def preview(state, tr):
    if state is None:
        return ''
    moving, pinned = [], []
    for row in state['automations']:
        name = escape(row['name'])
        if row['selection']=='default':
            moving.append(name)
        else:
            pinned.append(name+' ('+('Dot' if row['owner']=='dot' else 'GrokBot')+')')
    def group(label,names):
        return f'<p><strong>{tr(label)}</strong> · '+', '.join(names)+'</p>' if names else ''
    return ('<details class="switch-preview"><summary>'+tr('What changes when I switch?')+'</summary>'
            +group('Moves to the selected responder',moving)+group('Stays pinned',pinned)+'</details>')
