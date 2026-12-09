"""Persistent account registry for the single-app candidate."""
from contextlib import closing
from pathlib import Path
import sqlite3
import secrets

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

            db.execute("""CREATE TABLE IF NOT EXISTS invocation_permission_requests (
                id TEXT PRIMARY KEY,generation TEXT NOT NULL REFERENCES accounts(request_key) ON DELETE CASCADE,
                chat TEXT NOT NULL,participant TEXT NOT NULL,group_name TEXT NOT NULL,participant_name TEXT NOT NULL,
                action TEXT NOT NULL,prior TEXT,expires INTEGER NOT NULL,
                UNIQUE(generation,chat,participant,action))""")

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
            db.execute('INSERT OR IGNORE INTO invocation_permission_requests VALUES (?,?,?,?,?,?,?,?,unixepoch()+600)',
                       (secrets.token_hex(16),generation,chat,participant,group_name,participant_name,
                        action,existing[0] if existing else None))
            return 'awaiting_owner'

    def confirm_participant(self, request):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""SELECT r.generation,r.chat,r.participant,r.group_name,r.participant_name,r.action,r.prior
                FROM invocation_permission_requests r JOIN accounts a ON a.request_key=r.generation WHERE r.id=?
                AND r.expires>unixepoch() AND a.ref NOT IN (SELECT ref FROM deleting)""",(request,)).fetchone()
            if not row:
                raise ValueError('Request expired')
            if row[5]=='grant':
                db.execute('INSERT OR IGNORE INTO invocation_participants VALUES (?,?,?,?,?,?,unixepoch())',
                           (secrets.token_hex(16),*row[:5]))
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
