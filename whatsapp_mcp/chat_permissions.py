"""Owner decisions for shared clients, indexed by account generation and exact chat."""
from contextlib import closing
from accounts import account_is_current
from chat_alias import alias_for_chat
from invocation_timing import INVOCATION_WINDOW_SECONDS
import secrets
import legacy_permissions
import read_requests

OPERATIONS = ('read', 'write', 'send_text')
LABELS = {'read': 'dashboard.read_recent_messages', 'write': 'dashboard.write', 'send_text': 'dashboard.send_text_messages'}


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


def set_account_role(accounts, ref, generation, role, *, expected_role=None):
    if role not in ('individual','read','write'):
        raise ValueError('Invalid all-chat role')
    with closing(accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not account_is_current(db, ref, generation):
            raise ValueError('Account has changed')
        if expected_role is not None and account_role(db, ref, generation) != expected_role:
            raise ValueError('Account role has changed')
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


def standing_grant(db, binding, all_access=None, *, write=False, allow_text=False):
    """Return the covering grant without conflating account, chat and text-only scope.

    Call inside the caller's current account/fence checks. A route callback also
    accounts for delegation. Do not cache decisions across worker operations.
    """
    ref, generation, alias = binding
    if all_access is None:
        role = account_role(db, ref, generation)
        wide = role == 'write' or (role == 'read' and not write)
    else:
        wide = all_access(db, generation, True) if write else all_access(db, generation)
    if wide:
        return 'account'
    roles = {row[0] for row in db.execute(
        "SELECT operation FROM shared_chat_permissions WHERE account=? AND generation=? AND alias=? AND state='approved'",
        (ref, generation, alias))}
    if 'write' in roles:
        return 'write'
    if not write and 'read' in roles:
        return 'read'
    if write and allow_text and 'send_text' in roles:
        return 'send_text'
    return None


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


def require_invocation_write(accounts, binding, chat):
    """A worker route is a snapshot. Recheck the exact alias and live grant."""
    ref, generation, alias = binding
    with closing(accounts.connect()) as db:
        db.execute('BEGIN')
        if (not account_is_current(db, ref, generation)
                or not db.execute('SELECT 1 FROM named_aliases WHERE account=? AND generation=? AND alias=? AND jid=?',
                                  (*binding, chat)).fetchone()
                or (account_role(db, ref, generation) != 'write' and state(db, binding, 'write') != 'approved')):
            raise ValueError('Shared Write permission required')


def _owner_route_candidates(db, ref, generation):
    """Warm the oldest pending work first, then recent owner actions. Never expand a directory scan."""
    from runtime_config import MAX_DYNAMIC_OWNER_CHATS
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    sources = []
    if 'invocation_queue' in tables:
        sources.append("""SELECT chat,0 AS priority,min(seq) AS rank FROM invocation_queue
            WHERE account=:ref AND generation=:gen AND deadline>unixepoch() GROUP BY chat""")
    if {'dashboard_action_sources','dashboard_action_history'} <= tables:
        sources.append("""SELECT s.chat,1 AS priority,-max(h.id) AS rank
            FROM dashboard_action_history h JOIN dashboard_action_sources s
              ON s.key=h.key AND s.action=h.action
            WHERE s.account=:ref AND s.generation=:gen GROUP BY s.chat""")
    if not sources:
        return []
    # Joining by the nominated chat avoids expanding every unrelated registered alias.
    return db.execute(f"""WITH work AS ({" UNION ALL ".join(sources)})
        SELECT n.generation,n.alias,n.jid FROM work w JOIN named_aliases n ON n.jid=w.chat
        WHERE n.account=:ref AND n.generation=:gen
        GROUP BY n.jid,n.alias ORDER BY min(w.priority),min(CASE WHEN w.priority=0 THEN w.rank END),
            min(w.rank),n.jid LIMIT :maximum""",
        dict(ref=ref,gen=generation,maximum=MAX_DYNAMIC_OWNER_CHATS)).fetchall()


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
            rows.extend(_owner_route_candidates(db, ref, account[0]))
    bindings = {}
    for generation, alias, jid in rows:
        if jid not in profile.get('invocation_routes',{}):
            expected = alias_for_chat(profile['token'], ref, generation, jid)
            if hmac.compare_digest(alias,expected):
                bindings[jid] = (ref,generation,alias)
    return bindings
