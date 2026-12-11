"""Private operator decisions for account-generation-bound named archive reads."""
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from dashboard_controls import post_button
import dashboard_views as views
import secrets
import time


MAX_PENDING_REQUESTS = 64
MAX_MESSAGES = 20
MAX_HISTORY_SECONDS = 7 * 24 * 60 * 60
MAX_REQUEST_LIFETIME_SECONDS = 60 * 60
STANDING_BUDGET_SECONDS = 24 * 60 * 60


def tables(db):
    db.execute('''CREATE TABLE IF NOT EXISTS named_read_requests (
        id TEXT PRIMARY KEY, account TEXT, generation TEXT, alias TEXT, label TEXT,
        since INTEGER, until INTEGER, expires INTEGER, quota INTEGER, remaining INTEGER,
        state TEXT, created INTEGER, decided INTEGER)''')
    db.execute('CREATE TABLE IF NOT EXISTS named_read_labels (account TEXT,generation TEXT,alias TEXT,label TEXT,'
               'PRIMARY KEY(account,generation,alias))')
    db.execute('CREATE TABLE IF NOT EXISTS named_read_standing (account TEXT,generation TEXT,alias TEXT,'
               'label TEXT,lookback INTEGER,quota INTEGER,source_id TEXT,PRIMARY KEY(account,generation,alias))')
    db.execute('CREATE TABLE IF NOT EXISTS named_read_audit (id TEXT,event TEXT,at INTEGER,count INTEGER)')


def audit(db, key, event, count=0):
    db.execute('INSERT INTO named_read_audit VALUES (?,?,unixepoch(),?)',(key,event,count))


def request(accounts, ref, generation, alias, bounds):
    now = int(time.time())
    since, until, expiry, quota = (bounds[k] for k in ('since','until','expires_at','max_messages'))
    if not (0 <= since <= until <= now < expiry <= now + MAX_REQUEST_LIFETIME_SECONDS
            and until - since <= MAX_HISTORY_SECONDS and 1 <= quota <= MAX_MESSAGES):
        raise ValueError('Invalid bounded read request')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        binding = (ref,generation,alias)
        label = db.execute('SELECT l.label FROM named_read_labels l JOIN accounts a ON a.ref=l.account '
            'AND a.request_key=l.generation WHERE l.account=? AND l.generation=? AND l.alias=? '
            'AND a.ref NOT IN (SELECT ref FROM deleting)',binding).fetchone()
        if not label:
            raise ValueError('Resolve the exact chat again')
        row = db.execute('SELECT id,state,since,until,expires,quota FROM named_read_requests '
            "WHERE account=? AND generation=? AND alias=? AND expires>? AND state IN ('pending','approved')",
            (*binding,now)).fetchone()
        if row:
            if row[2:] != (since,until,expiry,quota):
                raise ValueError('An existing read request has different bounds')
            return dict(request_id=row[0],state=row[1])
        standing = db.execute('SELECT lookback,quota FROM named_read_standing WHERE account=? AND generation=? AND alias=?',binding).fetchone()
        recurring = bool(standing and now-since <= standing[0] and quota <= standing[1])
        state = 'approved' if recurring else 'pending'
        if not recurring:
            pending, = db.execute("SELECT count(*) FROM named_read_requests WHERE state='pending' AND expires>?",
                                  (now,)).fetchone()
            if pending >= MAX_PENDING_REQUESTS:
                raise ValueError('Too many pending requests')
        key=secrets.token_hex(16)
        db.execute('INSERT INTO named_read_requests VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,NULL)',
            (key,*binding,label[0],since,until,expiry,quota,quota,state,now))
        audit(db,key,'requested')
        if recurring:
            audit(db,key,'standing_approval')
        return dict(request_id=key,state=state)


def decide(accounts,key,decision):
    if decision not in ('approved','revoked','standing','stop','approve_chat','decline'):
        raise ValueError('Invalid decision')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if decision=='stop':
            binding=db.execute('SELECT account,generation,alias FROM named_read_standing WHERE source_id=?',(key,)).fetchone()
            if not binding:
                raise ValueError('Standing permission unavailable')
            db.execute('DELETE FROM named_read_standing WHERE source_id=?',(key,))
            db.execute("UPDATE named_read_requests SET state='revoked',decided=unixepoch() WHERE account=? AND generation=? AND alias=? AND state IN ('pending','approved')",binding)
            audit(db,key,'standing_revoked')
            return
        row = db.execute('SELECT r.state FROM named_read_requests r JOIN accounts a ON a.ref=r.account '
            'AND a.request_key=r.generation WHERE r.id=? AND r.expires>unixepoch() '
            'AND a.ref NOT IN (SELECT ref FROM deleting)',(key,)).fetchone()
        if not row or row[0] not in (('pending',) if decision in ('approved','standing','approve_chat','decline') else ('pending','approved')):
            raise ValueError('Request unavailable')
        if decision == 'approve_chat':
            db.execute("""INSERT INTO shared_chat_permissions(id,account,generation,alias,label,operation,state,updated)
                SELECT id,account,generation,alias,label,'read','approved',unixepoch() FROM named_read_requests WHERE id=?
                ON CONFLICT(account,generation,alias,operation) DO UPDATE SET state='approved',updated=unixepoch()""",(key,))
            db.execute('DELETE FROM named_read_requests WHERE id=?',(key,))
            audit(db,key,'approved_chat_read')
            return
        if decision == 'decline':
            db.execute('DELETE FROM named_read_requests WHERE id=?',(key,))
            audit(db,key,'declined')
            return
        if decision=='standing':
            db.execute('INSERT OR REPLACE INTO named_read_standing SELECT account,generation,alias,label,'
                       'created-since,quota,id FROM named_read_requests WHERE id=?',(key,))
        db.execute('UPDATE named_read_requests SET state=?,decided=unixepoch() WHERE id=?',
                   ('approved' if decision=='standing' else decision,key))
        audit(db,key,decision)


def active(db,ref,generation,alias):
    row = db.execute('SELECT r.id,r.since,r.until,r.expires,r.remaining FROM named_read_requests r '
        'JOIN accounts a ON a.ref=r.account AND a.request_key=r.generation WHERE r.account=? AND r.generation=? '
        "AND r.alias=? AND r.state='approved' AND r.expires>unixepoch() AND r.remaining>0 "
        'AND r.account NOT IN (SELECT ref FROM deleting)',(ref,generation,alias)).fetchone()
    if not row:
        return None
    binding=(ref,generation,alias)
    standing=db.execute('SELECT quota FROM named_read_standing WHERE account=? AND generation=? AND alias=?',binding).fetchone()
    if standing:
        used=db.execute("SELECT coalesce(sum(a.count),0) FROM named_read_audit a JOIN named_read_requests r ON r.id=a.id "
            "WHERE r.account=? AND r.generation=? AND r.alias=? AND a.event='read' AND a.at>=unixepoch()-?",
            (*binding, STANDING_BUDGET_SECONDS)).fetchone()[0]
        remaining=min(row[4],standing[0]-used)
        return (*row[:4],remaining) if remaining>0 else None
    return row


def panel(server, selected=None, query="", tr=str, account_ref=None):
    with closing(server.accounts.connect()) as db:
        tables(db)
        rows=db.execute('SELECT r.id,a.name,r.label,r.alias,r.since,r.until,r.expires,r.quota,r.remaining,r.state,r.created '
            'FROM named_read_requests r JOIN accounts a ON a.ref=r.account AND a.request_key=r.generation '
            "WHERE r.state IN ('pending','approved') AND r.expires>unixepoch() AND r.remaining>0 "
            'AND a.ref NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR a.ref=?) ORDER BY r.created DESC',(account_ref,account_ref)).fetchall()
        standing=db.execute('SELECT s.source_id,a.name,s.label,s.lookback,s.quota FROM named_read_standing s JOIN accounts a ON a.ref=s.account AND a.request_key=s.generation AND s.account NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR a.ref=?)',(account_ref,account_ref)).fetchall()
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
        from chat_permissions import scope_button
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
