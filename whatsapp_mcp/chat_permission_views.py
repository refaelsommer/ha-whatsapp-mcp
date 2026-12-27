"""Render owner permission panels, delegated grants and the approval inbox."""
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from translation import translate
from urllib.parse import urlencode

import booking_review
import dashboard_views as views
import invocation_queue
import legacy_permissions
import owner_requests
import permission_directory as directory
from chat_permissions import LABELS, account_role
from dashboard_controls import post_button, scope_button, scope_switch
from dashboard_forms import permission_list_query


def account_controls(server, ref, account, generation, tr, params):
    with closing(server.accounts.connect()) as db:
        role = account_role(db,ref,generation)
        flags = owner_requests.settings(db, ref, generation)
    filters = permission_list_query(params.get('view'), params.get('q'))
    request_controls = []
    for key in owner_requests.SWITCHES:
        enabled = flags[key]
        name = 'dashboard.owner_request.' + key
        request_controls.append(scope_switch(
            tr, 'owner-request-' + key, tr(name), tr(name + '.hint'), account,
            name + ('.disable' if enabled else '.enable'), '../owner-request-permission?' + filters,
            dict(token=server.form_token, ref=ref, generation=generation, key=key, expected=int(enabled)), enabled))

    fields = dict(token=server.form_token,ref=ref,generation=generation,expected_role=role)
    action = '../account-chat-access?' + filters
    text = 'dashboard.permissions.future_chats'
    controls = []
    for choice,title in [('read','dashboard.grant_read_access_to_all_chats'),('write','dashboard.grant_read_and_write_access_to_all_chats')]:
        if role != choice and role != 'write':
            controls.append(scope_button(tr,'account-wide-'+choice,tr(title),account,text,action,dict(fields,role=choice)))
    if role != 'individual':
        controls.append(scope_button(tr,'account-wide-revoke',tr('dashboard.revoke_all_chat_access'),account,
            'dashboard.individual_chat_approvals_still_apply',action,dict(fields,role='individual'),revoke=True))
    status = tr({'individual':'dashboard.individual_chats','read':'dashboard.read_all_chats','write':'dashboard.read_and_write_all_chats'}[role])
    return (f'<section class="panel"><h2>{tr("dashboard.account_wide_chat_access")}</h2><p><bdi>{escape(account)}</bdi> · {status}</p>'
            f'<p>{tr("dashboard.permissions.account_scope")}</p>'
            f'<div class="scope-actions">{"".join(controls)}</div></section>'
            f'<section class="panel"><h2>{escape(tr("dashboard.owner_request.title"))}</h2>'
            f'<p>{escape(tr("dashboard.owner_request.scope"))}</p>{"".join(request_controls)}</section>')


def queue_and_bell(server, tr):
    count = directory.pending_count(server.accounts)
    people = views.authorized_rows(server,tr,inbox=True)
    count += len(people)
    bookings, booking_panel, lanes = booking_review.panel(server,tr)
    messages = 0
    for responder,_,_,_,total,_,account,generation,chat in invocation_queue.active_queues(server.accounts,include_identity=True):
        lanes.add(invocation_queue.lane_key(responder,account,generation,chat))
        messages += total
    counters = (f'<span class="approval-count">{len(lanes)}</span><span class="message-count">{tr("dashboard.messages")} '
                f'<b>{messages}</b></span>') if lanes else ''
    queue_link = f'<a class="open queue-link" href="queues">{tr("dashboard.queues")}{counters}</a>'
    count += bookings
    heading = tr("dashboard.approvals_and_bookings") if bookings else tr("dashboard.pending_chat_approvals")
    badge = f'<span class="approval-count">{count}</span>' if count else ''
    label = f'{heading} ({count})'
    content = panel(server,tr,pending_only=True,popup=True) if count > bookings else '' if bookings else f'<p>{tr("dashboard.approvals.empty")}</p>'
    content += ''.join(people) + booking_panel
    return (queue_link + f'<button type="button" class="open approval-bell" popovertarget="approval-inbox" title="{label}" aria-label="{label}">'
            '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">'
            '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 20a2 2 0 0 0 4 0"/></svg>'
            f'{badge}</button><section popover id="approval-inbox" aria-labelledby="inbox-title">'
            f'<div class="inbox-heading"><h2 id="inbox-title">{heading}</h2>'
            f'<button type="button" popovertarget="approval-inbox" popovertargetaction="hide" aria-label="{tr("dashboard.close")}">×</button></div>{content}</section>')


def delegated_approvals(server, source, query, tr):
    cards = []
    count = 0
    for access in directory.delegated_permissions(server.accounts, source):
        target, label = access.target, access.label
        if access.all_chats or access.target_role in ('read','write'):
            scope = 'dashboard.read_and_write_all_chats' if access.role=='write' and (access.all_chats or access.target_role=='write') else 'dashboard.read_all_chats'
            count += 1
            if views.matches(query,label,tr(scope)):
                cards.append(f'<article class="panel"><h2>{tr(scope)}</h2><p>{tr("dashboard.access_through")} <bdi>{escape(label)}</bdi></p></article>')
        for chat,operation,expiry,remaining in access.rows:
            count += 1
            title = tr(LABELS[operation])
            if not views.matches(query,chat,label,title,operation):
                continue
            detail = (f'<p>{tr("dashboard.messages_remaining")}: {remaining}</p>' if expiry else '')
            cards.append(f'<article class="panel"><h2 dir="auto">{escape(chat)}</h2>'
                f'<p>{tr("dashboard.access_through")} <bdi>{escape(label)}</bdi> · {title}</p>{detail}'
                f'<a href="../setup/{target}?list=permissions&amp;view=approved">{tr("dashboard.manage_in_target_account")}</a></article>')
    return cards,count


def panel(server, tr, selected='pending', base='?', query='', pending_only=False, popup=False, account_ref=None):
    if selected not in ('pending','approved'):
        selected = 'pending'
    rows = directory.shared_permissions(server.accounts, account_ref)
    legacy = {} if pending_only else legacy_permissions.inventory(server, account_ref)
    named_cards, named_counts = named_read_panel(server, selected, query, tr, account_ref)
    delegated, delegated_count = delegated_approvals(server,account_ref,query,tr) if account_ref else ([],0)
    suffix = "&amp;" + escape(urlencode({"q":query})) if query else ""
    tabs = ''.join(f'<a href="{base}view={state}{suffix}" aria-current="{str(selected==state).lower()}">{tr(state.capitalize())} ({sum(row[4]==state for row in rows) + named_counts[state] + (len(legacy)+delegated_count if state=="approved" else 0)})</a>'
                   for state in ('pending','approved'))
    cards = []
    previous = []
    for key, account, label, operation, status, updated in rows:
        if not views.matches(query, account, label, operation, tr(LABELS[operation])):
            continue
        if status in ('pending','approved') and status != selected:
            continue
        actions = {'pending': [('approve','dashboard.approve_this_chat'),('decline','dashboard.decline')], 'approved':[],
                   'declined':[('reconsider','dashboard.review_again')], 'revoked':[('reopen','dashboard.review_again')]}[status]
        if operation=='send_text' and status=='approved':
            actions = [('upgrade','dashboard.grant_write_permission'),*actions]
        fields = dict(grant=key, token=server.form_token)
        buttons = ''.join(post_button('chat-access-' + action, tr(title), fields) for action, title in actions)
        if status == 'pending' and operation in ('read','write'):
            title = tr('dashboard.grant_read_access_to_all_chats' if operation=='read' else 'dashboard.grant_read_and_write_access_to_all_chats')
            buttons += scope_button(tr,'grant-wide-'+key,title,account,'dashboard.permissions.future_chats',
                                    'chat-access-approve-all',dict(grant=key,token=server.form_token))
        detail = f'<p>{tr("dashboard.permissions.write_scope")}</p>' if operation=='write' else ''
        section = previous if status in ('declined','revoked') else cards
        heading = (views.permission_heading(label,account,tr(LABELS[operation]),'chat-access-revoke',key,server.form_token,tr)
                   if status=='approved' else f'<h2>{escape(label)}</h2>')
        section.append(f'<article class="panel">{heading}{views.event_time(updated,tr) if popup else ""}<p>{escape(account)} · {tr("dashboard.shared_connection_dot_and_codex")}</p>'
                     f'<strong>{tr(LABELS[operation])}</strong>{detail}<p>{tr(status.capitalize())}</p><div class="scope-actions">{buttons}</div></article>')
    if selected == 'approved':
        for key,(scope,account,label) in sorted(legacy.items(),key=lambda item:(item[1][1],item[1][2],item[1][0])):
            if not views.matches(query, account, label, scope[2], scope[3], scope[-1]):
                continue
            heading = views.permission_heading(label,account,scope[2],'chat-access-revoke-policy',key,server.form_token,tr)
            cards.append(f'<article class="panel">{heading}<p>{escape(account)} · {tr("dashboard.existing_account_policy")}</p>'
                         f'<strong>{escape(scope[2])}</strong> · {escape(scope[3])}</article>')
    cards.extend(named_cards)
    if selected == "approved":
        cards.extend(delegated)
    empty = ('dashboard.approvals.empty' if selected=='pending'
             else 'dashboard.permissions.none_approved')
    if query:
        empty = 'dashboard.no_matches'
    params = dict(view=selected,q=query)
    if account_ref:
        params['list'] = 'permissions'
    if base.startswith('?tab=reads'):
        params['tab'] = 'reads'
    search = views.search('dashboard.search_chat_permissions',params,tr)
    content = ''.join(cards) or f'<p class="permission-empty">{tr(empty)}</p>'
    if popup:
        for action in ('chat-access-approve-all','chat-access-approve','chat-access-decline','named-read-decline','named-read-approve-chat','named-read-approve','named-read-standing','named-read-revoke'):
            content = content.replace(f'action="{action}"', f'action="{action}?inbox=1"')
        return content
    if pending_only:
        return search + content
    history = (f'<details class="previous-decisions"><summary>{tr("dashboard.previous_decisions")}</summary>{"".join(previous)}</details>'
               if previous else '')
    html = (f'<section class="permission-browser"><nav class="segments" aria-label="{tr("dashboard.chat_permissions")}">{tabs}</nav>'
            f'{search}{content}{history}</section>')
    if account_ref:
        import re
        html = re.sub(r'action="((?:chat-access|named-read)-[a-z-]+)"',
                      rf'action="../\1?account={account_ref}&amp;view={selected}"',html)
    return html


def named_read_panel(server, selected=None, query="", tr=translate, account_ref=None):
    rows, standing = directory.named_reads(server.accounts, account_ref)
    def utc(v):
        return datetime.fromtimestamp(v,timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    counts = {state: sum(row[9] == state for row in rows) for state in ("pending","approved")}
    counts["approved"] += len(standing)
    blocks=[]
    for key,account,label,alias,start,end,expiry,quota,remaining,state,created in rows:
        if not views.matches(query, account,label,alias,'read',tr('dashboard.read_recent_messages')) or (selected and state != selected):
            continue
        fields = dict(grant=key, token=server.form_token)
        heading = (views.permission_heading(label,account,tr('dashboard.read_recent_messages'),'named-read-revoke',key,server.form_token,tr)
                   if state=='approved' else f'<h2>{escape(label)}</h2>')
        wide_button = (scope_button(tr,'grant-wide-'+key,tr('dashboard.grant_read_access_to_all_chats'),account,
            'dashboard.permissions.future_chats','chat-access-approve-all',dict(grant=key,token=server.form_token))
            if state=='pending' else '')
        blocks.append(f'<article class="panel">{heading}{views.event_time(created,tr)}<p>{escape(account)} · {escape(alias)}</p>'
            +(f'<p>{tr("dashboard.permissions.history_window", start=utc(start), end=utc(end), expiry=utc(expiry))}</p>' if state!='pending' else '')
            +(f'<p>{tr("dashboard.remaining_of_quota_messages_available", remaining=remaining, quota=quota)} · {escape(tr(state.capitalize()))}</p>' if state!='pending' else f'<p>{tr("dashboard.standing_read_access")}</p>')
            +(post_button('named-read-approve-chat', tr('dashboard.approve_this_chat'), fields) + wide_button if state=='pending' else '')
            +(post_button('named-read-decline', tr('dashboard.decline'), fields) if state=='pending' else '')+'</article>')
    for key,account,label,lookback,quota in standing if selected != 'pending' else []:
        if not views.matches(query, account,label,'standing read',tr('dashboard.read_recent_messages')):
            continue
        heading = views.permission_heading(label,account,tr('dashboard.standing_read_access'),'named-read-stop',key,server.form_token,tr)
        blocks.append(f'<article class="panel">{heading}<p>{escape(account)} · {tr("dashboard.permissions.standing_description")} '
            f'{tr("dashboard.permissions.lookback", lookback=lookback, quota=quota)}</p></article>')
    if selected:
        return blocks, counts
    return ''.join(blocks) or f'<p>{tr("dashboard.permissions.none_pending")}</p>'
