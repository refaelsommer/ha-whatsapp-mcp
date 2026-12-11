"""Owner decisions for shared clients, indexed by account generation and exact chat."""
from contextlib import closing
from accounts import account_is_current
from chat_alias import alias_for_chat
from invocation_timing import INVOCATION_WINDOW_SECONDS
from html import escape
import booking_review
import invocation_queue
import secrets
import legacy_permissions
import read_requests
from dashboard_controls import hidden_inputs, post_button
import dashboard_views as views
from urllib.parse import urlencode

OPERATIONS = ('read', 'write', 'send_text')
LABELS = {'read': 'Read recent messages', 'write': 'Write', 'send_text': 'Send text messages'}


def initialize(accounts):
    with closing(accounts.connect()) as db, db:
        legacy_permissions.initialize(db)
        read_requests.tables(db)
        db.execute("""CREATE TABLE IF NOT EXISTS invocation_approval_events (
            account TEXT, generation TEXT REFERENCES accounts(request_key) ON DELETE CASCADE,
            event_ref TEXT, expires INTEGER NOT NULL, PRIMARY KEY(account,generation,event_ref))""")
        db.execute('DROP TABLE IF EXISTS dot_tokens')
        db.execute('''CREATE TABLE IF NOT EXISTS shared_chat_permissions (
            id TEXT PRIMARY KEY, account TEXT, generation TEXT REFERENCES accounts(request_key) ON DELETE CASCADE, alias TEXT, label TEXT,
            operation TEXT, state TEXT, updated INTEGER,
            UNIQUE(account,generation,alias,operation))''')


def account_role(db, ref, generation):
    row = db.execute("""SELECT g.role FROM account_chat_access g JOIN accounts a ON a.request_key=g.generation
        WHERE a.ref=? AND a.request_key=? AND NOT EXISTS(SELECT 1 FROM deleting WHERE ref=a.ref)""",
        (ref,generation)).fetchone()
    return row[0] if row else 'individual'


def set_account_role(accounts, ref, generation, role):
    if role not in ('individual','read','write'):
        raise ValueError('Invalid all-chat role')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation):
            raise ValueError('Account has changed')
        store_account_role(db, generation, role)


def store_account_role(db, generation, role):
    if role == 'individual':
        db.execute('DELETE FROM account_chat_access WHERE generation=?',(generation,))
    else:
        db.execute("""INSERT INTO account_chat_access VALUES(?,?) ON CONFLICT(generation)
            DO UPDATE SET role=excluded.role""",(generation,role))
    if role in ('read','write'):
        db.execute("DELETE FROM named_read_requests WHERE generation=? AND state='pending'",(generation,))
        db.execute("""DELETE FROM shared_chat_permissions WHERE generation=? AND state='pending'
            AND (operation='read' OR ?='write')""",(generation,role))


def approve_all_for_request(accounts, key):
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT a.ref,p.generation,p.operation FROM shared_chat_permissions p
            JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
            WHERE p.id=? AND p.state='pending' AND p.operation IN ('read','write')
            AND a.ref NOT IN (SELECT ref FROM deleting)""",(key,)).fetchone()
        if not row:
            row = db.execute("""SELECT a.ref,r.generation,'read' FROM named_read_requests r JOIN accounts a
                ON a.request_key=r.generation AND a.ref=r.account WHERE r.id=? AND r.state='pending'
                AND r.expires>unixepoch() AND a.ref NOT IN (SELECT ref FROM deleting)""",(key,)).fetchone()
        if not row:
            raise ValueError('Request unavailable')
        ref,generation,role = row
        if account_role(db,ref,generation) == 'write':
            role = 'write'
        store_account_role(db, generation, role)


def scope_button(tr, popup, label, account, text, action, fields, *, revoke=False):
    hidden = hidden_inputs(fields)
    style = 'remove' if revoke else 'open'
    return (f'<button type="button" class="{style}" popovertarget="{popup}">{label}</button>'
            f'<div popover id="{popup}" role="dialog" aria-labelledby="{popup}-title">'
            f'<h2 id="{popup}-title">{label}</h2><p><bdi>{escape(account)}</bdi> · {tr(text)}</p>'
            f'<form method="post" action="{action}">{hidden}<div class="actions">'
            f'<button type="button" class="open" popovertarget="{popup}" popovertargetaction="hide">{tr("Cancel")}</button>'
            f'<button class="{"remove" if revoke else ""}">{tr("Confirm revocation") if revoke else tr("Confirm approval")}</button>'
            '</div></form></div>')


def account_controls(server, ref, tr):
    generation = server.accounts.generation(ref)
    account = dict(server.accounts.list())[ref]
    with closing(server.accounts.connect()) as db:
        role = account_role(db,ref,generation)
    fields = dict(token=server.form_token,ref=ref,generation=generation)
    text = 'Includes current and future chats in this account.'
    controls = []
    for choice,title in [('read','Grant read access to all chats'),('write','Grant read and write access to all chats')]:
        if role != choice and role != 'write':
            controls.append(scope_button(tr,'account-wide-'+choice,tr(title),account,text,'../account-chat-access',dict(fields,role=choice)))
    if role != 'individual':
        controls.append(scope_button(tr,'account-wide-revoke',tr('Revoke all-chat access'),account,
            'Individual chat approvals still apply.','../account-chat-access',dict(fields,role='individual'),revoke=True))
    status = tr({'individual':'Individual chats','read':'Read all chats','write':'Read and write all chats'}[role])
    return (f'<section class="panel"><h2>{tr("Account-wide chat access")}</h2><p><bdi>{escape(account)}</bdi> · {status}</p>'
            f'<p>{tr("Applies to current and future chats. Cross-account use also requires delegation.")}</p>'
            f'<div class="scope-actions">{"".join(controls)}</div></section>')


def request(accounts, binding, label, operations):
    if (not isinstance(operations, list) or not 1 <= len(operations) <= 2
            or any(op not in OPERATIONS for op in operations) or len(set(operations)) != len(operations)):
        raise ValueError('Invalid permission request')
    states = {}
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, *binding[:2]):
            raise ValueError('Account has changed')
        role = account_role(db,*binding[:2])
        for op in operations:
            if role == 'write' or (role == 'read' and op == 'read'):
                states[op] = 'approved'
                continue
            db.execute("""INSERT INTO shared_chat_permissions VALUES(?,?,?,?,?,?,'pending',unixepoch())
                ON CONFLICT(account,generation,alias,operation) DO NOTHING""",
                       (secrets.token_hex(16), *binding, label, op))
            states[op] = state(db, binding, op)
    return states


def request_invocation_write(accounts, binding, label, source_seconds, event_ref=None):
    """Only the verified owner invocation path may reopen a revoked request."""
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, *binding[:2]):
            raise ValueError('Account has changed')
        if event_ref:
            db.execute('DELETE FROM invocation_approval_events WHERE expires<unixepoch()')
            if db.execute('SELECT 1 FROM invocation_approval_events WHERE account=? AND generation=? AND event_ref=?',
                          (*binding[:2],event_ref)).fetchone():
                return {'write':'already_handled'}
        if account_role(db,*binding[:2]) == 'write':
            return {'write':'approved'}
        db.execute("""INSERT INTO shared_chat_permissions VALUES(?,?,?,?,?,'write','pending',unixepoch())
            ON CONFLICT(account,generation,alias,operation) DO UPDATE SET
            state='pending', label=excluded.label, updated=unixepoch()
            WHERE shared_chat_permissions.state='revoked'
              AND shared_chat_permissions.updated < ?""",
            (secrets.token_hex(16), *binding, label, source_seconds))
        decision = state(db, binding, 'write')
        if event_ref and decision=='pending':
            db.execute('INSERT INTO invocation_approval_events VALUES(?,?,?,?)',
                       (*binding[:2],event_ref,source_seconds + INVOCATION_WINDOW_SECONDS))
            db.execute('DELETE FROM invocation_queue WHERE account=? AND generation=? AND event_ref=?',
                       (*binding[:2],event_ref))
        return {'write':decision}


def state(db, binding, op):
    row = db.execute('SELECT state FROM shared_chat_permissions WHERE account=? AND generation=? AND alias=? AND operation=?',
                     (*binding, op)).fetchone()
    return row[0] if row else None


def decide(accounts, key, action):
    transitions = {'approve': ('pending','approved'), 'decline': ('pending','declined'),
                   'revoke': ('approved','revoked'), 'reopen': ('revoked','pending'),
                   'reconsider': ('declined','pending')}
    if action == 'upgrade':
        with closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT p.account,p.generation,p.alias FROM shared_chat_permissions p
                JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
                WHERE p.id=? AND p.operation='send_text' AND p.state='approved'
                AND a.ref NOT IN (SELECT ref FROM deleting)""",(key,)).fetchone()
            if not row:
                raise ValueError('Approved text permission required')
            db.execute("DELETE FROM shared_chat_permissions WHERE account=? AND generation=? AND alias=? AND operation='write'",row)
            db.execute("UPDATE shared_chat_permissions SET operation='write',updated=unixepoch() WHERE id=?",(key,))
        return
    if action == 'decline':
        with closing(accounts.connect()) as db, db:
            if db.execute("DELETE FROM shared_chat_permissions WHERE id=? AND state='pending'", (key,)).rowcount != 1:
                raise ValueError('Request unavailable')
        return
    before, after = transitions[action]
    with closing(accounts.connect()) as db, db:
        changed = db.execute('''UPDATE shared_chat_permissions SET state=?,updated=unixepoch()
            WHERE id=? AND state=? AND EXISTS (SELECT 1 FROM accounts a WHERE a.ref=account
            AND a.request_key=generation AND a.ref NOT IN (SELECT ref FROM deleting))''',
                             (after, key, before)).rowcount
        if changed != 1:
            raise ValueError('Request unavailable')


def queue_and_bell(server, tr):
    with closing(server.accounts.connect()) as db:
        count = db.execute("""SELECT count(*) FROM (
            SELECT account,generation FROM shared_chat_permissions WHERE state='pending'
            UNION ALL SELECT account,generation FROM named_read_requests
            WHERE state='pending' AND expires>unixepoch() AND remaining>0
        ) p JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
        WHERE a.ref NOT IN (SELECT ref FROM deleting)""").fetchone()[0]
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
    with closing(server.accounts.connect()) as db:
        for target, label, _, generation, role in server.accounts.permission_targets(source):
            pair_all = role.endswith('_all')
            role = role.split('_')[0]
            if role not in ('read','write'):
                continue
            target_role = account_role(db,target,generation)
            if pair_all or target_role in ('read','write'):
                scope = 'Read and write all chats' if role=='write' and (pair_all or target_role=='write') else 'Read all chats'
                count += 1
                if views.matches(query,label,tr(scope)):
                    cards.append(f'<article class="panel"><h2>{tr(scope)}</h2><p>{tr("Access through")} <bdi>{escape(label)}</bdi></p></article>')
            rows = db.execute("""SELECT label,operation,NULL,NULL FROM shared_chat_permissions
                WHERE account=? AND generation=? AND state='approved' AND (operation='read' OR ?='write')
                UNION ALL SELECT label,'read',expires,remaining FROM named_read_requests
                WHERE account=? AND generation=? AND state='approved' AND expires>unixepoch() AND remaining>0
                UNION ALL SELECT label,'read',NULL,NULL FROM named_read_standing
                WHERE account=? AND generation=? ORDER BY 1""",
                (target,generation,role,target,generation,target,generation))
            for chat,operation,expiry,remaining in rows:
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
    with closing(server.accounts.connect()) as db:
        rows = db.execute('''SELECT p.id,a.name,p.label,p.operation,p.state,p.updated FROM shared_chat_permissions p
            JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
            WHERE a.ref NOT IN (SELECT ref FROM deleting)
            AND (? IS NULL OR a.ref=?) ORDER BY CASE state WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END, updated DESC''',(account_ref,account_ref)).fetchall()
    legacy = {} if pending_only else legacy_permissions.inventory(server, account_ref)
    named_cards, named_counts = read_requests.panel(server, selected, query, tr, account_ref)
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


def invocation_write_bindings(accounts, ref, profile):
    """Snapshot approved Write aliases eligible for the account's existing responder."""
    import hmac
    import json
    if not profile.get('invocation_routes') or not profile.get('invocation_source_events'):
        return {}
    grants = json.loads(profile['policy'])['grants']
    for tool, field in [('message_context','chat_jid'),('send_message','recipient'),('typing','chat_jid')]:
        matches = [g for g in grants if g['tool']==tool]
        if len(matches)!=1 or matches[0].get('argument_scope')!='constrained':
            return {}
        values = matches[0].get('arguments',{}).get(field)
        if not isinstance(values,list):
            return {}
    with closing(accounts.connect()) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='named_aliases'").fetchone():
            return {}
        db.execute('BEGIN')
        rows = db.execute("""SELECT p.generation,p.alias,n.jid FROM shared_chat_permissions p
            JOIN named_aliases n USING(account,generation,alias)
            JOIN accounts a ON a.ref=p.account AND a.request_key=p.generation
            WHERE p.account=? AND p.operation='write' AND p.state='approved'
              AND a.ref NOT IN (SELECT ref FROM deleting)""",(ref,)).fetchall()
        account = db.execute('SELECT request_key FROM accounts WHERE ref=?', (ref,)).fetchone()
        if account and account_role(db, ref, account[0]) == 'write':
            generation = account[0]
            rows.extend(db.execute('SELECT generation,alias,jid FROM named_aliases WHERE account=? AND generation=?',
                                   (ref,generation)))
    bindings = {}
    for generation, alias, jid in rows:
        if jid not in profile.get('invocation_routes',{}):
            expected = alias_for_chat(profile['token'], ref, generation, jid)
            if hmac.compare_digest(alias,expected):
                bindings[jid] = (ref,generation,alias)
    return bindings
