"""Persistent account registry for the single-app candidate."""
from contextlib import closing
from pathlib import Path
from hashlib import sha256
import json
import sqlite3
import secrets

from member_policy import FLAT, MAX_TOPIC_CHARS, SCOPE, defaults, normalize_rules
from registry_schema import install as install_registry_schema
from runtime_config import LEGACY_SLOTS, SLOTS

MEMBER_REQUEST_TTL = 600
MAX_ACCOUNT_NAME_CHARS = 64
MAX_ACCOUNT_REQUEST_KEY_CHARS = 128


class RetiredAccountRequest(ValueError):
    pass


def account_is_current(db, ref, generation):
    return db.execute('SELECT 1 FROM accounts WHERE ref=? AND request_key=? '
                      'AND ref NOT IN (SELECT ref FROM deleting)', (ref, generation)).fetchone() is not None


def permission_targets(db, ref, generation=None, *, target=None):
    return db.execute("""
        SELECT t.ref,t.name,s.request_key,t.request_key,CASE WHEN p.chat_scope='all' THEN p.role || '_all' ELSE coalesce(p.role,'none') END
        FROM accounts s JOIN accounts t ON t.ref<>s.ref
        LEFT JOIN account_permissions p ON p.source=s.request_key AND p.target=t.request_key
        WHERE s.ref=? AND (? IS NULL OR s.request_key=?) AND s.ref NOT IN (SELECT ref FROM deleting)
        AND t.ref NOT IN (SELECT ref FROM deleting) AND (? IS NULL OR t.ref=?) ORDER BY t.ref
    """, (ref,generation,generation,target,target)).fetchall()


class Accounts:
    def __init__(self, root, reserve_legacy=False):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.database = self.root / 'accounts.sqlite'
        self.reserve_legacy = reserve_legacy
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            install_registry_schema(db)

    def save_invocation_topics(self, ref, generation, chat, topics, previous):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            return self._save_topics(db,ref,generation,chat,topics,previous)

    def _save_topics(self, db, ref, generation, chat, topics, previous):
        topics = topics.strip()
        if not topics or len(topics) > MAX_TOPIC_CHARS or type(previous) is not int or previous < 0:
            raise ValueError(f'Enter allowed topics (up to {MAX_TOPIC_CHARS} characters)')
        if not account_is_current(db, ref, generation):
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

    def save_defaults(self,ref,generation,previous,rules):
        normalized = normalize_rules(rules)
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if not account_is_current(db, ref, generation):
                raise ValueError('Account changed')
            rev,old = defaults(db,generation)
            if previous != rev:
                raise ValueError('Default rules changed')
            if old != normalized:
                encoded = json.dumps(normalized, ensure_ascii=False)
                db.execute('INSERT OR REPLACE INTO member_defaults VALUES(?,?,?)',(generation,rev+1,encoded))
                db.execute("UPDATE member_invocations SET expires=0 WHERE generation=? AND state IN ('pending','preparing')",(generation,))

    def save_member_rules(self, ref, grant_id, previous, rules, topic_edit=None):
        normalized = normalize_rules(rules, flat=bool(topic_edit and topic_edit[0] == FLAT))
        encoded = json.dumps(normalized, ensure_ascii=False)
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
            if not account_is_current(db, ref, generation):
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
        encoded = json.dumps(normalize_rules(rules, flat=flat), ensure_ascii=False)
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

    def decline_participant_request(self, request_id):
        with closing(self.connect()) as db, db:
            return db.execute('''DELETE FROM invocation_permission_requests WHERE id=? AND expires>unixepoch()
                AND generation IN (SELECT request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting))''',
                              (request_id,)).rowcount == 1

    def revoke_participant(self, grant_id):
        with closing(self.connect()) as db, db:
            return db.execute('''DELETE FROM invocation_participants WHERE id=?
                AND generation IN (SELECT request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting))''',
                              (grant_id,)).rowcount == 1

    def permission_targets(self, ref, generation=None):
        with closing(self.connect()) as db:
            return permission_targets(db, ref, generation)

    def dashboard_identity(self, ref):
        with closing(self.connect()) as db:
            return db.execute('SELECT name,request_key FROM accounts WHERE ref=? '
                              'AND ref NOT IN (SELECT ref FROM deleting)', (ref,)).fetchone()

    def set_permission(self, ref, target, generation, target_generation, role, *, expected_role=None):
        if not target or ref == target or role not in ('none','read','write','read_all','write_all'):
            raise ValueError('Invalid permission')
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            rows = permission_targets(db, ref, generation, target=target)
            if not rows or rows[0][2:4] != (generation, target_generation):
                raise ValueError('Account changed')
            if expected_role is not None and rows[0][4] != expected_role:
                raise ValueError('Delegated role changed')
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
            removed = db.execute('SELECT request_key FROM accounts JOIN deleting USING(ref) WHERE ref=?',
                                 (ref,)).fetchone()
            if removed:
                digest = sha256(removed[0].encode()).digest()
                db.execute('INSERT OR IGNORE INTO retired_account_requests VALUES (?)', (digest,))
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

    @property
    def allocatable_slots(self):
        if self.reserve_legacy:
            return tuple(ref for ref in SLOTS if ref not in LEGACY_SLOTS)
        return SLOTS

    def add(self, name, request_key):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_ACCOUNT_NAME_CHARS:
            raise ValueError(f'Enter a display name of 1 to {MAX_ACCOUNT_NAME_CHARS} characters')
        if not isinstance(request_key, str) or not 1 <= len(request_key) <= MAX_ACCOUNT_REQUEST_KEY_CHARS:
            raise ValueError('Invalid request key')
        name = name.strip()
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM retired_account_requests WHERE digest=?',
                          (sha256(request_key.encode()).digest(),)).fetchone():
                raise RetiredAccountRequest('Account creation request has been retired')
            previous = db.execute('SELECT a.ref, a.name, d.ref FROM accounts a LEFT JOIN deleting d USING(ref) WHERE a.request_key=?',
                                  (request_key,)).fetchone()
            if previous:
                if previous[2] is not None:
                    raise RetiredAccountRequest('Account is being removed')
                if previous[1] != name:
                    raise ValueError('Request key already used for another name')
                return previous[0]
            used = {row[0] for row in db.execute('SELECT ref FROM accounts')}
            available = self.allocatable_slots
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
