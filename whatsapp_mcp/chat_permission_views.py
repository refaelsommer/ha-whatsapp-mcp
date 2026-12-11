"""Render owner permission panels, delegated grants and the approval inbox."""
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from urllib.parse import urlencode

import booking_review
import dashboard_views as views
import invocation_queue
import legacy_permissions
import permission_directory as directory
from chat_permissions import LABELS, account_role
from dashboard_controls import post_button, scope_button


def account_controls(server, ref, account, generation, tr, params):
    with closing(server.accounts.connect()) as db:
        role = account_role(db,ref,generation)
    fields = dict(token=server.form_token,ref=ref,generation=generation,expected_role=role)
    return_params = {'view': 'approved' if params.get('view') == 'approved' else 'pending'}
    if params.get('q'):
        return_params['q'] = params['q']
    action = '../account-chat-access?' + urlencode(return_params)
    text = 'Includes current and future chats in this account.'
    controls = []
    for choice,title in [('read','Grant read access to all chats'),('write','Grant read and write access to all chats')]:
        if role != choice and role != 'write':
            controls.append(scope_button(tr,'account-wide-'+choice,tr(title),account,text,action,dict(fields,role=choice)))
    if role != 'individual':
        controls.append(scope_button(tr,'account-wide-revoke',tr('Revoke all-chat access'),account,
            'Individual chat approvals still apply.',action,dict(fields,role='individual'),revoke=True))
    status = tr({'individual':'Individual chats','read':'Read all chats','write':'Read and write all chats'}[role])
    return (f'<section class="panel"><h2>{tr("Account-wide chat access")}</h2><p><bdi>{escape(account)}</bdi> · {status}</p>'
            f'<p>{tr("Applies to current and future chats. Cross-account use also requires delegation.")}</p>'
            f'<div class="scope-actions">{"".join(controls)}</div></section>')


def queue_and_bell(server, tr):
    count = directory.pending_count(server.accounts)
    people = views.authorized_rows(server,tr,inbox=True)
    count += len(people)
    bookings, booking_panel, lanes = booking_review.panel(server,tr)
    messages = 0
    for responder,_,_,_,total,_,account,generation,chat in invocation_queue.active_queues(server.accounts,include_identity=True):
        lanes.add(invocation_queue.lane_key(responder,account,generation,chat))
        messages += total
    counters = (f'<span class="approval-count">{len(lanes)}</span><span class="message-count">{tr("Messages")} '
                f'<b>{messages}</b></span>') if lanes else ''
    queue_link = f'<a class="open queue-link" href="queues">{tr("Queues")}{counters}</a>'
    count += bookings
    heading = tr("Approvals and bookings") if bookings else tr("Pending chat approvals")
    badge = f'<span class="approval-count">{count}</span>' if count else ''
    label = f'{heading} ({count})'
    content = panel(server,tr,pending_only=True,popup=True) if count > bookings else '' if bookings else f'<p>{tr("No requests are waiting for your approval.")}</p>'
    content += ''.join(people) + booking_panel
    return (queue_link + f'<button type="button" class="open approval-bell" popovertarget="approval-inbox" title="{label}" aria-label="{label}">'
            '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8">'
            '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 20a2 2 0 0 0 4 0"/></svg>'
            f'{badge}</button><section popover id="approval-inbox" aria-labelledby="inbox-title">'
            f'<div class="inbox-heading"><h2 id="inbox-title">{heading}</h2>'
            f'<button type="button" popovertarget="approval-inbox" popovertargetaction="hide" aria-label="{tr("Close")}">×</button></div>{content}</section>')


def delegated_approvals(server, source, query, tr):
    cards = []
    count = 0
    for access in directory.delegated_permissions(server.accounts, source):
        target, label = access.target, access.label
        if access.all_chats or access.target_role in ('read','write'):
            scope = 'Read and write all chats' if access.role=='write' and (access.all_chats or access.target_role=='write') else 'Read all chats'
            count += 1
            if views.matches(query,label,tr(scope)):
                cards.append(f'<article class="panel"><h2>{tr(scope)}</h2><p>{tr("Access through")} <bdi>{escape(label)}</bdi></p></article>')
        for chat,operation,expiry,remaining in access.rows:
            count += 1
            title = tr(LABELS[operation])
            if not views.matches(query,chat,label,title,operation):
                continue
            detail = (f'<p>{tr("Messages remaining")}: {remaining}</p>' if expiry else '')
            cards.append(f'<article class="panel"><h2 dir="auto">{escape(chat)}</h2>'
                f'<p>{tr("Access through")} <bdi>{escape(label)}</bdi> · {title}</p>{detail}'
                f'<a href="../setup/{target}?list=permissions&amp;view=approved">{tr("Manage in target account")}</a></article>')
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
        actions = {'pending': [('approve','Approve this chat'),('decline','Decline')], 'approved':[],
                   'declined':[('reconsider','Review again')], 'revoked':[('reopen','Review again')]}[status]
        if operation=='send_text' and status=='approved':
            actions = [('upgrade','Grant Write permission'),*actions]
        fields = dict(grant=key, token=server.form_token)
        buttons = ''.join(post_button('chat-access-' + action, tr(title), fields) for action, title in actions)
        if status == 'pending' and operation in ('read','write'):
            title = tr('Grant read access to all chats' if operation=='read' else 'Grant read and write access to all chats')
            buttons += scope_button(tr,'grant-wide-'+key,title,account,'Includes current and future chats in this account.',
                                    'chat-access-approve-all',dict(grant=key,token=server.form_token))
        detail = f'<p>{tr("Includes messages, reactions and other supported chat writes, including edits and deletions where allowed.")}</p>' if operation=='write' else ''
        section = previous if status in ('declined','revoked') else cards
        heading = (views.permission_heading(label,account,tr(LABELS[operation]),'chat-access-revoke',key,server.form_token,tr)
                   if status=='approved' else f'<h2>{escape(label)}</h2>')
        section.append(f'<article class="panel">{heading}{views.event_time(updated,tr) if popup else ""}<p>{escape(account)} · {tr("Shared connection · Dot and Codex")}</p>'
                     f'<strong>{tr(LABELS[operation])}</strong>{detail}<p>{tr(status.capitalize())}</p><div class="scope-actions">{buttons}</div></article>')
    if selected == 'approved':
        for key,(scope,account,label) in sorted(legacy.items(),key=lambda item:(item[1][1],item[1][2],item[1][0])):
            if not views.matches(query, account, label, scope[2], scope[3], scope[-1]):
                continue
            heading = views.permission_heading(label,account,scope[2],'chat-access-revoke-policy',key,server.form_token,tr)
            cards.append(f'<article class="panel">{heading}<p>{escape(account)} · {tr("Existing account policy")}</p>'
                         f'<strong>{escape(scope[2])}</strong> · {escape(scope[3])}</article>')
    cards.extend(named_cards)
    if selected == "approved":
        cards.extend(delegated)
    empty = ('No requests are waiting for your approval.' if selected=='pending'
             else 'No shared chat permissions have been approved here yet.')
    if query:
        empty = 'No matches.'
    params = dict(view=selected,q=query)
    if account_ref:
        params['list'] = 'permissions'
    if base.startswith('?tab=reads'):
        params['tab'] = 'reads'
    search = views.search('Search chat permissions',params,tr)
    content = ''.join(cards) or f'<p class="permission-empty">{tr(empty)}</p>'
    if popup:
        for action in ('chat-access-approve-all','chat-access-approve','chat-access-decline','named-read-decline','named-read-approve-chat','named-read-approve','named-read-standing','named-read-revoke'):
            content = content.replace(f'action="{action}"', f'action="{action}?inbox=1"')
        return content
    if pending_only:
        return search + content
    history = (f'<details class="previous-decisions"><summary>{tr("Previous decisions")}</summary>{"".join(previous)}</details>'
               if previous else '')
    html = (f'<section class="permission-browser"><nav class="segments" aria-label="{tr("Chat permissions")}">{tabs}</nav>'
            f'{search}{content}{history}</section>')
    if account_ref:
        import re
        html = re.sub(r'action="((?:chat-access|named-read)-[a-z-]+)"',
                      rf'action="../\1?account={account_ref}&amp;view={selected}"',html)
    return html


def named_read_panel(server, selected=None, query="", tr=str, account_ref=None):
    rows, standing = directory.named_reads(server.accounts, account_ref)
    def utc(v):
        return datetime.fromtimestamp(v,timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    counts = {state: sum(row[9] == state for row in rows) for state in ("pending","approved")}
    counts["approved"] += len(standing)
    blocks=[]
    for key,account,label,alias,start,end,expiry,quota,remaining,state,created in rows:
        if not views.matches(query, account,label,alias,'read',tr('Read recent messages')) or (selected and state != selected):
            continue
        fields = dict(grant=key, token=server.form_token)
        heading = (views.permission_heading(label,account,tr('Read recent messages'),'named-read-revoke',key,server.form_token,tr)
                   if state=='approved' else f'<h2>{escape(label)}</h2>')
        wide_button = (scope_button(tr,'grant-wide-'+key,tr('Grant read access to all chats'),account,
            'Includes current and future chats in this account.','chat-access-approve-all',dict(grant=key,token=server.form_token))
            if state=='pending' else '')
        blocks.append(f'<article class="panel">{heading}{views.event_time(created,tr)}<p>{escape(account)} · {escape(alias)}</p>'
            +(f'<p>History from {utc(start)} through {utc(end)}. Expires {utc(expiry)}.</p>' if state!='pending' else '')
            +(f'<p>{remaining} of {quota} messages available · {escape(state)}</p>' if state!='pending' else f'<p>{tr("Standing read access")}</p>')
            +(post_button('named-read-approve-chat', tr('Approve this chat'), fields) + wide_button if state=='pending' else '')
            +(post_button('named-read-decline', tr('Decline'), fields) if state=='pending' else '')+'</article>')
    for key,account,label,lookback,quota in standing if selected != 'pending' else []:
        if not views.matches(query, account,label,'standing read',tr('Read recent messages')):
            continue
        heading = views.permission_heading(label,account,tr('Standing read access'),'named-read-stop',key,server.form_token,tr)
        blocks.append(f'<article class="panel">{heading}<p>{escape(account)} · Standing read access for the shared connection. '
            f'Lookback {lookback} seconds · {quota} messages per rolling 24 hours</p></article>')
    if selected:
        return blocks, counts
    return ''.join(blocks) or '<p>No pending or active named-chat read requests.</p>'
