"""Read the default responder, switch preview and assignments in one settings snapshot."""
from contextlib import closing
from html import escape

import assignments
import context_repository
import sync_view_model
import sync_views
import snapshot_history
import dashboard_snapshots
from dashboard_controls import dismiss_button, hidden_inputs, popover_button, submit_button
from responder import ResponderStatus, switch_unavailable


def context_health_panel(accounts, tr):
    from context_health import health
    report = health(accounts)
    slot, hours = None, 0
    if report['state'] == 'ok':
        with closing(accounts.connect()) as db:
            db.execute('BEGIN')
            slot = context_repository.backup_slot(db)
            hours = context_repository.backup_hours(db, accounts.context_sync.service)
    return sync_views.health_panel(report, slot, hours, tr)


def panels(server, tr, *, expanded=(), error=None, selected=None, responder_only=False):
    with closing(server.accounts.connect()) as db:
        db.execute('BEGIN')
        status = ResponderStatus.read(db)
        enabled = bool(getattr(server.accounts,'context_sync',None))
        sync = context_repository.dashboard_state(db) if enabled else {}
        slot = context_repository.backup_slot(db) if enabled else None
        service = getattr(getattr(server.accounts,'context_sync',None),'service',None)
        hours = context_repository.backup_hours(db,service) if enabled else 0
        snapshots = dashboard_snapshots.render(snapshot_history.entries(db), snapshot_history.limit(db),
            server.form_token, tr, context_repository.controls_locked(db)) if enabled else ''
        if enabled:
            snapshots += dashboard_snapshots.alert_controls(server, tr)
        external = bool(service and 'grok' not in service.managed)
        state = assignments.inventory(db) if getattr(server, 'library', None) else None
    responder = responder_panel(status, state, server.form_token, tr, error, selected, 'responder' in expanded, enabled, sync, slot, hours, external, switch_unavailable(server.accounts), snapshots)
    if responder_only or state is None:
        return responder
    return responder + assignment_panel(state, server.form_token, tr, 'assignments' in expanded)


def responder_panel(status, state, form_token, tr, error, selected, expanded, enabled=False, sync=None, slot=None, hours=0, external=False, unavailable=None, snapshots=''):
    mode, configured, accepted = status.mode, status.configured, status.accepted
    model = sync_view_model.SyncViewModel(sync or {})
    locked = model.locked
    blocked = unavailable if not locked else None
    choices = sync_views.selector(mode if blocked else model.selection(selected,mode),locked or bool(blocked),tr)
    stamp = model.dashboard_stamp(form_token) if enabled else ''
    backup = status.review_stamp if external and accepted and mode=='grok' and not locked else None
    card = sync_views.card(model,slot,form_token,tr,hours,external,mode,backup,snapshots) if enabled else ''
    active = sync_view_model.LABELS[mode]
    alert = f'<p role="alert">{escape(tr(str(error)))}</p>' if error else ''
    impact = preview(state, tr)
    opened = " open" if error or expanded else ""
    reviewed = hidden_inputs(dict(token=form_token, reviewed=status.review_stamp))
    if configured:
        status_label = ('dashboard.accepted_and_active' if mode=='grok' and accepted else
                  'dashboard.webhook_configured' if mode=='grok' else 'dashboard.webhook_saved_inactive')
        indicator = '<span class="active-dot" aria-hidden="true"></span>' if mode=='grok' and accepted else ''
        fields = f'<p role="status">{indicator}{tr(status_label)}</p>'
        if accepted and not enabled:
            fields += f'<small dir="ltr">{escape(accepted)}</small>'
        revoke_control = (f'{popover_button("revoke-webhook", tr("dashboard.revoke"), "remove")}'
            f'<div popover id="revoke-webhook" role="dialog" aria-labelledby="revoke-webhook-title">'
            f'<h2 id="revoke-webhook-title">{tr("dashboard.revoke_grok_webhook")}</h2>'
            f'<p>{tr("dashboard.webhook.revoke_effect")}</p>'
            f'<form action="responder-revoke" method="post">{reviewed}<div class="actions">'
            f'{dismiss_button("revoke-webhook", tr("dashboard.cancel"))}'
            f'<button class="remove" name="confirm" value="yes">{tr("dashboard.confirm_revocation")}</button></div></form></div>')
    else:
        fields = (f'<label>{tr("dashboard.routine_webhook_url")}<input type="url" name="url" autocomplete="off"></label>'
                  f'<label>{tr("dashboard.webhook_bearer_key")}<input type="password" name="secret" autocomplete="new-password"></label>')
        revoke_control = ''
    if enabled and (locked or mode=='grok'):
        revoke_control = ''
    if enabled:
        opened = ' open'
    if blocked:
        reason = 'dashboard.switch.backup_only' if external else blocked
        controls = (f'<p id="switch-reason" class="sync-done" role="status">{tr(reason)}</p>'
                    + submit_button(tr('dashboard.switch_responder'), disabled_reason_id='switch-reason'))
    else:
        action = sync_views.switch_confirmation(mode,tr) if enabled else submit_button(tr('dashboard.save'))
        controls = '' if locked else f'<div class="grok-credentials">{fields}</div>{action}'
    return (f'<details id="responder-settings" class="panel responder-settings" data-sync="{stamp}" '
            f'data-phase="{model.phase}" data-locked="{int(locked)}"{opened}><summary>{tr("dashboard.whatsapp_responder")} · {active}</summary>'
            f'<div class="sync-layout"><form action="responder" method="post" class="responder-form">'
            f'{reviewed}{alert}{choices}{impact}{controls}</form>'
            f'<div class="sync-details" aria-live="polite">{card}</div></div>{revoke_control}</details>')


def assignment_panel(state, form_token, tr, expanded):
    opened = ' open' if expanded else ''
    labels = dict(dot='Dot',grok='GrokBot',default=tr('dashboard.follow_default'))
    groups = {'dot':[], 'grok':[]}
    for row in state['automations']:
        name = escape(tr('assignment.direct_title') if row.get('key') == assignments.RESPONDER else row['name'])
        reason = (f'{tr("dashboard.follows_default")} - <bdi>{labels[row["owner"]]}</bdi>'
                  if row['selection']=='default' else tr('dashboard.pinned'))
        status = '' if row['ready'] else ' · '+tr('dashboard.backup_unavailable')
        cell = reason + status
        if len(row['available'])==2:
            choices = ['default', *row['available']]
            opts = ''.join(f'<option value="{v}" {"selected" if v==row["selection"] else ""}>{labels[v]}</option>' for v in choices)
            cell = (f'<details class="assignment-editor"><summary aria-label="{tr("dashboard.change_assignment")} · {name}">{cell}</summary>'
                    f'<form class="assignment-form" action="automation-assignment" method="post">'
                    f'{hidden_inputs(dict(token=form_token, key=row["key"], revision=state["revision"]))}'
                    f'<select name="selection" aria-label="{tr("dashboard.assignment")} · {name}">{opts}</select>'
                    f'{submit_button(tr("dashboard.save"))}</form></details>')
        groups[row['owner']].append(f'<tr><th scope="row"><bdi>{name}</bdi></th><td>{cell}</td></tr>')
    sections = []
    for owner,rows in groups.items():
        default = f'<small>{tr("dashboard.default_responder")}</small>' if owner==state['default'] else ''
        title = (f'<h2 id="owner-{owner}">{labels[owner]} <span>({len(rows)})</span></h2>')
        table = (f'<table aria-labelledby="owner-{owner}"><thead><tr><th scope="col">{tr("dashboard.automation")}</th>'
                 f'<th scope="col">{tr("dashboard.assignment")}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'
                 if rows else f'<p>{tr("dashboard.no_assigned_automations")}</p>')
        sections.append(f'<section class="assignment-group"><div class="owner-heading">{title}{default}</div>{table}</section>')
    return (f'<details id="assignments"{opened} class="panel assignments"><summary>{tr("dashboard.automation_assignments")} ({len(state["automations"])})</summary>'
            + ''.join(sections) + '</details>')


def preview(state, tr):
    if state is None:
        return ''
    moving, pinned = [], []
    for row in state['automations']:
        name = escape(tr('assignment.direct_title') if row.get('key') == assignments.RESPONDER else row['name'])
        if row['selection']=='default':
            moving.append(name)
        else:
            pinned.append(name+' ('+('Dot' if row['owner']=='dot' else 'GrokBot')+')')
    def group(label,names):
        return f'<p><strong>{tr(label)}</strong> · '+', '.join(names)+'</p>' if names else ''
    return ('<details class="switch-preview"><summary>'+tr('dashboard.what_changes_when_i_switch')+'</summary>'
            +group('dashboard.moves_to_the_selected_responder',moving)+group('dashboard.stays_pinned',pinned)+'</details>')
