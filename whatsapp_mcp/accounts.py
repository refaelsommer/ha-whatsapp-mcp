from member_policy import FLAT, SCOPE, defaults
"""Persistent account registry for the single-app candidate."""
from contextlib import closing
from pathlib import Path
import sqlite3
import secrets

MEMBER_REQUEST_TTL = 600

SLOTS = tuple('person-' + key for key in 'abcdefghij')


class Accounts:
    def __init__(self, root, reserve_legacy=False):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.database = self.root / 'accounts.sqlite'
        self.reserve_legacy = reserve_legacy
        with closing(self.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS accounts '
                       '(ref TEXT PRIMARY KEY, name TEXT NOT NULL, request_key TEXT UNIQUE NOT NULL)')

            db.execute('CREATE TABLE IF NOT EXISTS responder(id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL,url TEXT NOT NULL,secret TEXT NOT NULL)')
            from assignments import install as install_assignments
            install_assignments(db)
            if 'accepted_id' not in {r[1] for r in db.execute('PRAGMA table_info(responder)')}:
                db.execute("ALTER TABLE responder ADD COLUMN accepted_id TEXT NOT NULL DEFAULT ''")

            db.execute('''CREATE TABLE IF NOT EXISTS account_chat_access (generation TEXT PRIMARY KEY REFERENCES accounts(request_key) ON DELETE CASCADE, role TEXT NOT NULL CHECK(role IN ('read','write')))''')
            db.execute("""CREATE TABLE IF NOT EXISTS voice_transcripts (
                generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, message TEXT NOT NULL, language TEXT NOT NULL,
                expires INTEGER NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY(generation, chat, message, language))""")
            db.execute('CREATE INDEX IF NOT EXISTS voice_transcript_expiry ON voice_transcripts(expires)')
            db.execute('CREATE TABLE IF NOT EXISTS deleting (ref TEXT PRIMARY KEY)')

            db.execute("CREATE TABLE IF NOT EXISTS account_permissions ("
                       "source TEXT REFERENCES accounts(request_key) ON DELETE CASCADE, "
                       "target TEXT REFERENCES accounts(request_key) ON DELETE CASCADE, "
                       "role TEXT NOT NULL CHECK(role IN ('read','write')), "
                       "PRIMARY KEY(source,target), CHECK(source<>target))")

            if 'chat_scope' not in {r[1] for r in db.execute('PRAGMA table_info(account_permissions)')}:
                db.execute("ALTER TABLE account_permissions ADD COLUMN chat_scope TEXT NOT NULL DEFAULT 'approved' CHECK(chat_scope IN ('all','approved'))")

            db.execute("""CREATE TABLE IF NOT EXISTS invocation_participants (
                id TEXT PRIMARY KEY, generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, participant TEXT NOT NULL, group_name TEXT NOT NULL,
                participant_name TEXT NOT NULL, UNIQUE(generation,chat,participant))""")

            if 'created_at' not in {r[1] for r in db.execute('PRAGMA table_info(invocation_participants)')}:
                db.execute('ALTER TABLE invocation_participants ADD COLUMN created_at INTEGER NOT NULL DEFAULT 0')
                db.execute('UPDATE invocation_participants SET created_at=unixepoch()')

            db.execute("""CREATE TABLE IF NOT EXISTS invocation_topics (
                generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, topics TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY(generation,chat))""")

            db.execute('CREATE TABLE IF NOT EXISTS member_defaults (generation TEXT PRIMARY KEY REFERENCES accounts(request_key) ON DELETE CASCADE, revision INTEGER NOT NULL,rules TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS flat_member_grants (grant_id TEXT PRIMARY KEY REFERENCES invocation_participants(id) ON DELETE CASCADE)')
            db.execute("""CREATE TABLE IF NOT EXISTS invocation_member_rules (
                grant_id TEXT PRIMARY KEY REFERENCES invocation_participants(id) ON DELETE CASCADE,
                revision INTEGER NOT NULL, rules TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS member_invocations (
                ref TEXT PRIMARY KEY, generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL, participant TEXT NOT NULL, grant_id TEXT NOT NULL, topic_revision INTEGER NOT NULL,
                message TEXT NOT NULL, kind TEXT NOT NULL, source_time TEXT NOT NULL, expires INTEGER NOT NULL,
                state TEXT NOT NULL DEFAULT 'pending',
                UNIQUE(generation,chat,participant,message,kind,source_time))""")
            columns = {r[1] for r in db.execute('PRAGMA table_info(member_invocations)')}
            if 'next_wake' not in columns:
                db.execute('ALTER TABLE member_invocations ADD COLUMN next_wake INTEGER NOT NULL DEFAULT 0')
            if 'wake_bot' not in columns:
                db.execute("ALTER TABLE member_invocations ADD COLUMN wake_bot TEXT NOT NULL DEFAULT ''")
            if 'receipt' not in columns:
                db.execute('ALTER TABLE member_invocations ADD COLUMN receipt TEXT')
            if 'rule_revision' not in {r[1] for r in db.execute('PRAGMA table_info(member_invocations)')}:
                db.execute('ALTER TABLE member_invocations ADD COLUMN rule_revision INTEGER NOT NULL DEFAULT 0')
            db.execute("""CREATE TABLE IF NOT EXISTS member_policy_reads (
                event_ref TEXT PRIMARY KEY REFERENCES member_invocations(ref) ON DELETE CASCADE,
                owner TEXT NOT NULL, grant_id TEXT NOT NULL, topic_revision INTEGER NOT NULL,
                rule_revision INTEGER NOT NULL, proof_hash TEXT NOT NULL)""")
            # Pin/default changes also cover saved credentials and responder switches made
            # between wakes. A prepared (unsent) job can transfer; a dispatched one cannot.
            owner_sql = """coalesce((SELECT selection FROM automation_assignments
                WHERE key='personal-whatsapp-assistant' AND selection IN ('dot','grok')),
                (SELECT mode FROM responder WHERE id=1),'dot')"""
            for table in ('responder','automation_assignments'):
                for change in ('INSERT','UPDATE','DELETE'):
                    key = 'OLD' if change=='DELETE' else 'NEW'
                    when = f"WHEN {key}.key='personal-whatsapp-assistant'" if table=='automation_assignments' else ''
                    db.execute(f"""CREATE TRIGGER IF NOT EXISTS member_handoff_{table}_{change} AFTER {change} ON {table}
                        {when} BEGIN
                        UPDATE member_invocations SET state='pending',wake_bot='',next_wake=0
                        WHERE state='preparing' AND ref IN (SELECT event_ref FROM member_policy_reads WHERE owner<>{owner_sql});
                        DELETE FROM member_policy_reads WHERE owner<>{owner_sql};
                        END""")
            db.execute('CREATE INDEX IF NOT EXISTS member_invocation_expiry ON member_invocations(expires)')

            db.execute("""CREATE TABLE IF NOT EXISTS invocation_permission_requests (
                id TEXT PRIMARY KEY,generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL,participant TEXT NOT NULL,group_name TEXT NOT NULL,participant_name TEXT NOT NULL,
                action TEXT NOT NULL,prior TEXT,expires INTEGER NOT NULL,
                UNIQUE(generation,chat,participant,action))""")

    def save_invocation_topics(self, ref, generation, chat, topics, previous):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return self._save_topics(db,ref,generation,chat,topics,previous)

    def _save_topics(self, db, ref, generation, chat, topics, previous):
        topics = topics.strip()
        if not topics or len(topics) > 2000 or type(previous) is not int or previous < 0:
            raise ValueError('Enter allowed topics (up to 2000 characters)')
        account = db.execute('SELECT request_key FROM accounts WHERE ref=? AND ref NOT IN (SELECT ref FROM deleting)',
                             (ref,)).fetchone()
        if account != (generation,):
            raise ValueError('Account changed')
        current = db.execute('SELECT revision,topics FROM invocation_topics WHERE generation=? AND chat=?',
                             (generation,chat)).fetchone()
        if (current[0] if current else 0) != previous:
            raise ValueError('Topic policy changed')
        if topics == FLAT:
            if current:
                return previous
            topics = SCOPE
        if current and current[1] == topics:
            return previous
        db.execute('INSERT OR REPLACE INTO invocation_topics VALUES(?,?,?,?)',
                   (generation,chat,topics,previous+1))
        return previous+1

    @staticmethod
    def _encode_rules(rules, flat=False):
        import json
        if (not isinstance(rules,list) or len(rules)>(33 if flat else 32) or
                any(not isinstance(rule,str) or not 1<=len(rule.strip())<=(2000 if flat else 1000) for rule in rules)):
            raise ValueError('Invalid member rules')
        return json.dumps([r.strip() for r in rules],ensure_ascii=False)

    def save_defaults(self,ref,generation,previous,rules):
        encoded = self._encode_rules(rules)
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT request_key FROM accounts WHERE ref=? AND ref NOT IN (SELECT ref FROM deleting)',(ref,)).fetchone() != (generation,):
                raise ValueError('Account changed')
            rev,old = defaults(db,generation)
            if previous != rev:
                raise ValueError('Default rules changed')
            if old != rules:
                db.execute('INSERT OR REPLACE INTO member_defaults VALUES(?,?,?)',(generation,rev+1,encoded))
                db.execute("UPDATE member_invocations SET expires=0 WHERE generation=? AND state IN ('pending','preparing')",(generation,))

    def save_member_rules(self, ref, grant_id, previous, rules, topic_edit=None):
        encoded = self._encode_rules(rules,flat=bool(topic_edit and topic_edit[0]==FLAT))
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT coalesce(r.revision,0),coalesce(r.rules,'[]'),p.generation,p.chat
                FROM invocation_participants p JOIN accounts a ON a.request_key=p.generation
                LEFT JOIN invocation_member_rules r ON r.grant_id=p.id
                WHERE p.id=? AND a.ref=? AND a.ref NOT IN (SELECT ref FROM deleting)""",(grant_id,ref)).fetchone()
            if row is None or row[0] != previous:
                raise ValueError('Authorization changed')
            if topic_edit is not None:
                self._save_topics(db,ref,row[2],row[3],*topic_edit)
            flattened = topic_edit and topic_edit[0]==FLAT and db.execute('INSERT OR IGNORE INTO flat_member_grants VALUES(?)',(grant_id,)).rowcount
            if flattened or encoded != row[1]:
                db.execute('INSERT OR REPLACE INTO invocation_member_rules VALUES(?,?,?)',
                           (grant_id,previous+1,encoded))

    def request_participant(self, ref, generation, chat, participant, group_name, participant_name, action):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT request_key FROM accounts WHERE ref=? AND ref NOT IN (SELECT ref FROM deleting)',
                          (ref,)).fetchone() != (generation,):
                raise ValueError('Account unavailable')
            existing = db.execute('SELECT id FROM invocation_participants WHERE generation=? AND chat=? AND participant=?',
                                  (generation,chat,participant)).fetchone()
            if (action == 'grant') == bool(existing):
                return 'granted' if existing else 'revoked'
            db.execute('DELETE FROM invocation_permission_requests WHERE expires<=unixepoch()')
            db.execute('INSERT OR IGNORE INTO invocation_permission_requests VALUES (?,?,?,?,?,?,?,?,unixepoch()+?)',
                       (secrets.token_hex(16),generation,chat,participant,group_name,participant_name,
                        action,existing[0] if existing else None,MEMBER_REQUEST_TTL))
            return 'awaiting_owner'

    def _grant_member(self, db, identity, rules, flat=False):
        grant = secrets.token_hex(16)
        db.execute('INSERT INTO invocation_participants VALUES (?,?,?,?,?,?,unixepoch())',(grant,*identity))
        encoded = self._encode_rules(rules,flat=flat)
        if flat:
            db.execute('INSERT INTO flat_member_grants VALUES(?)',(grant,))
        if rules:
            db.execute('INSERT INTO invocation_member_rules VALUES(?,1,?)',(grant,encoded))
        db.execute('DELETE FROM invocation_permission_requests WHERE generation=? AND chat=? AND participant=?',identity[:3])
        return grant

    def approve_member(self, ref, generation, chat, participant, group_name, participant_name, topics, revision, rules):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._save_topics(db,ref,generation,chat,topics,revision)
            if db.execute('SELECT 1 FROM invocation_participants WHERE generation=? AND chat=? AND participant=?',
                          (generation,chat,participant)).fetchone():
                raise ValueError('Member already approved')
            return self._grant_member(db,(generation,chat,participant,group_name,participant_name),rules,topics==FLAT)

    def confirm_participant(self, request, policy=None, require_review=False):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT r.generation,r.chat,r.participant,r.group_name,r.participant_name,r.action,r.prior,a.ref
                FROM invocation_permission_requests r JOIN accounts a ON a.request_key=r.generation WHERE r.id=?
                AND r.expires>unixepoch() AND a.ref NOT IN (SELECT ref FROM deleting)""",(request,)).fetchone()
            if not row:
                raise ValueError('Request expired')
            if row[5]=='grant':
                if require_review and policy is None:
                    raise ValueError('Review the policy before granting access')
                if policy is not None:
                    topics, revision, rules = policy
                    self._save_topics(db,row[7],row[0],row[1],topics,revision)
                else:
                    rules = []
                if not db.execute('SELECT 1 FROM invocation_topics WHERE generation=? AND chat=?',row[:2]).fetchone():
                    raise ValueError('Set allowed topics before approval')
                return self._grant_member(db,row[:5],rules,policy is not None and topics==FLAT)
            else:
                db.execute('DELETE FROM invocation_participants WHERE id=?',(row[6],))
            db.execute('DELETE FROM invocation_permission_requests WHERE generation=? AND chat=? AND participant=?',row[:3])

    def invocation_participants(self):
        with closing(self.connect()) as db:
            return db.execute("""SELECT p.id,a.name,p.group_name,p.participant_name FROM invocation_participants p
                JOIN accounts a ON a.request_key=p.generation WHERE a.ref NOT IN (SELECT ref FROM deleting)
                ORDER BY a.name,p.group_name,p.participant_name,p.id""").fetchall()

    def revoke_participant(self, grant_id):
        with closing(self.connect()) as db, db:
            db.execute('DELETE FROM invocation_participants WHERE id=?', (grant_id,))

    def permission_targets(self, ref):
        with closing(self.connect()) as db:
            return db.execute("""
                SELECT t.ref,t.name,s.request_key,t.request_key,CASE WHEN p.chat_scope='all' THEN p.role || '_all' ELSE coalesce(p.role,'none') END
                FROM accounts s JOIN accounts t ON t.ref<>s.ref
                LEFT JOIN account_permissions p ON p.source=s.request_key AND p.target=t.request_key
                WHERE s.ref=? AND s.ref NOT IN (SELECT ref FROM deleting)
                AND t.ref NOT IN (SELECT ref FROM deleting) ORDER BY t.ref
            """, (ref,)).fetchall()

    def set_permission(self, ref, target, generation, target_generation, role):
        if ref == target or role not in ('none','read','write','read_all','write_all'):
            raise ValueError('Invalid permission')
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for slot, key in ((ref,generation),(target,target_generation)):
                if not db.execute('SELECT 1 FROM accounts WHERE ref=? AND request_key=? '
                                  'AND ref NOT IN (SELECT ref FROM deleting)', (slot,key)).fetchone():
                    raise ValueError('Account changed')
            if role == 'none':
                db.execute('DELETE FROM account_permissions WHERE source=? AND target=?',
                           (generation,target_generation))
            else:
                db.execute('INSERT INTO account_permissions(source,target,role,chat_scope) VALUES (?,?,?,?) '
                           'ON CONFLICT(source,target) DO UPDATE SET role=excluded.role,chat_scope=excluded.chat_scope',
                           (generation,target_generation,role.split('_')[0],'all' if role.endswith('_all') else 'approved'))

    def generation(self, ref):
        with closing(self.connect()) as db:
            row = db.execute('SELECT request_key FROM accounts WHERE ref=?', (ref,)).fetchone()
            return row[0] if row else None

    def begin_delete(self, ref, generation):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not db.execute('SELECT 1 FROM accounts WHERE ref=? AND request_key=?',
                              (ref, generation)).fetchone():
                raise ValueError('Account changed')
            db.execute('INSERT OR IGNORE INTO deleting VALUES (?)', (ref,))

    def deleting(self):
        with closing(self.connect()) as db:
            return {row[0] for row in db.execute('SELECT ref FROM deleting')}

    def finish_delete(self, ref):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='named_aliases'").fetchone():
                db.execute('DELETE FROM named_aliases WHERE account=? AND account IN (SELECT ref FROM deleting)', (ref,))
            db.execute('DELETE FROM accounts WHERE ref=? AND ref IN (SELECT ref FROM deleting)', (ref,))
            db.execute('DELETE FROM deleting WHERE ref=?', (ref,))

    def connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def list(self):
        with closing(self.connect()) as db:
            return db.execute('SELECT ref, name FROM accounts ORDER BY ref').fetchall()

    def add(self, name, request_key):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 64:
            raise ValueError('Enter a display name of 1 to 64 characters')
        if not isinstance(request_key, str) or not 1 <= len(request_key) <= 128:
            raise ValueError('Invalid request key')
        name = name.strip()
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT ref, name FROM accounts WHERE request_key=?',
                                  (request_key,)).fetchone()
            if previous:
                if previous[1] != name:
                    raise ValueError('Request key already used for another name')
                return previous[0]
            used = {row[0] for row in db.execute('SELECT ref FROM accounts')}
            available = SLOTS[2:] if self.reserve_legacy else SLOTS
            ref = next((slot for slot in available if slot not in used), None)
            if ref is None:
                raise ValueError('All ten account slots are in use')
            db.execute('INSERT INTO accounts VALUES (?, ?, ?)', (ref, name, request_key))
            return ref

    def directory(self, ref):
        with closing(self.connect()) as db:
            if ref not in SLOTS or not db.execute('SELECT 1 FROM accounts WHERE ref=?', (ref,)).fetchone():
                raise ValueError('Unknown account')
        directory = self.root / ref
        directory.mkdir(mode=0o700, exist_ok=True)
        return directory
