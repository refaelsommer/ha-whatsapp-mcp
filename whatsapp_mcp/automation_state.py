"""Fenced runtime mutations and record encoding for the private automation registry."""
from automation_schema import ACTION_EVIDENCE_BYTES, AUTOMATION_RECORD_BYTES, EXECUTOR, RecordLimitError, valid_key
from invocation_timing import CHAT_LEASE_SECONDS, INVOCATION_WINDOW_SECONDS
import hashlib
import hmac
import json
import re
import time


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def encode(obj, limit):
    if not isinstance(obj, dict):
        raise ValueError('Expected object')
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)
    if re.search(r'https://hooks\.slack\.com/services/|xox[baprs]-[A-Za-z0-9-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY-----', text):
        raise ValueError('Use a private HA credential binding')
    size = len(text.encode())
    if size > limit:
        raise RecordLimitError(limit, size)
    return text


class StateStore:
    def create_tables(self, db):
        db.execute('CREATE TABLE IF NOT EXISTS automation_runtime '
                   '(key TEXT PRIMARY KEY, revision INTEGER DEFAULT 0, checkpoint TEXT DEFAULT "{}", '
                   'epoch INTEGER DEFAULT 0, owner TEXT DEFAULT "", expires INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE IF NOT EXISTS automation_actions '
                   '(key TEXT, action TEXT, state TEXT, evidence TEXT, PRIMARY KEY(key,action))')

        # Keep the original executor across asynchronous finish, reconciliation,
        # restart and reassignment without changing the portable journal shape.
        db.execute('''CREATE TABLE IF NOT EXISTS action_executors (
            key TEXT, action TEXT, bot TEXT NOT NULL CHECK(bot IN ('dot','grok')),
            PRIMARY KEY(key,action), FOREIGN KEY(key,action)
            REFERENCES automation_actions(key,action) ON DELETE CASCADE) WITHOUT ROWID''')
        db.execute("CREATE TABLE IF NOT EXISTS invocation_booking_times (key TEXT,action TEXT,created INTEGER,PRIMARY KEY(key,action))")
        db.execute("""CREATE TRIGGER IF NOT EXISTS booking_time_insert AFTER INSERT ON automation_actions
            WHEN NEW.action LIKE 'sub.%' BEGIN
            INSERT OR REPLACE INTO invocation_booking_times VALUES(NEW.key,NEW.action,unixepoch()); END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS booking_time_delete AFTER DELETE ON automation_actions
            BEGIN DELETE FROM invocation_booking_times WHERE key=OLD.key AND action=OLD.action; END""")

    def call(self, db, name, key, args, *, invocation_parent=None, independent_uncertain=()):
        db.execute('INSERT OR IGNORE INTO automation_runtime(key) VALUES (?)', (key,))
        state = db.execute('SELECT revision,checkpoint,epoch,owner,expires FROM automation_runtime WHERE key=?',
                           (key,)).fetchone() or (0,'{}',0,'',0)
        rev, checkpoint, epoch, owner, expires = state
        token = args['executor_token']
        if not isinstance(token,str) or not re.fullmatch(EXECUTOR['pattern'], token) or type(args['epoch']) is not int:
            raise ValueError('Invalid executor')
        fingerprint = digest(token)
        now = int(time.time())
        owns = expires > now and hmac.compare_digest(fingerprint,owner)
        operation = args.get('operation')
        lease_seconds = CHAT_LEASE_SECONDS if key.startswith(':') else INVOCATION_WINDOW_SECONDS
        if name == 'automation_lease' and operation == 'claim':
            if not owns:
                if expires > now or args['epoch'] != 0:
                    raise ValueError('Lease unavailable')
                epoch += 1
            expires = now + lease_seconds
            db.execute('UPDATE automation_runtime SET epoch=?,owner=?,expires=? WHERE key=?',
                       (epoch,fingerprint,expires,key))
            return dict(epoch=epoch,expires=expires)
        if not owns or args['epoch'] != epoch:
            raise ValueError('Expired or stale executor')
        if name == 'automation_lease':
            if operation not in ('renew','release'):
                raise ValueError('Unknown lease operation')
            expires = now + lease_seconds if operation == 'renew' else 0
            db.execute('UPDATE automation_runtime SET expires=? WHERE key=?',(expires,key))
            return dict(epoch=epoch,expires=expires)
        if name == 'checkpoint_save':
            requested = args['revision']
            encoded = encode(args['checkpoint'], AUTOMATION_RECORD_BYTES)
            if type(requested) is not int or requested < 0:
                raise ValueError('Invalid revision')
            if encoded == checkpoint and requested in (rev,rev-1):
                return dict(revision=rev)
            if requested != rev:
                raise ValueError('Checkpoint changed')
            db.execute('UPDATE automation_runtime SET revision=?,checkpoint=? WHERE key=?',(rev+1,encoded,key))
            return dict(revision=rev+1)
        action = args['action_key']
        if not valid_key(action):
            raise ValueError('Invalid action key')
        evidence = encode(args['evidence'], ACTION_EVIDENCE_BYTES)
        existing = db.execute('SELECT state,evidence FROM automation_actions WHERE key=? AND action=?',(key,action)).fetchone()
        if operation == 'reserve':
            if existing:
                return dict(may_execute=False,state=existing[0])
            blockers = db.execute("SELECT action,state FROM automation_actions WHERE key=? AND state!='complete' AND action IS NOT ?",
                                  (key,invocation_parent))
            if any(state != 'uncertain' or other not in independent_uncertain for other,state in blockers):
                raise ValueError('Reconcile outstanding action first')
            db.execute('INSERT INTO automation_actions VALUES (?,?,?,?)',(key,action,'reserved',evidence))
            from responder_context import caller
            # Ignore the legacy implicit Dot default for unattributed local work.
            bot = caller.get(None)
            if bot in ('dot', 'grok'):
                db.execute('INSERT INTO action_executors VALUES(?,?,?)',(key,action,bot))
            return dict(may_execute=True,state='reserved')
        if operation not in ('complete','uncertain') or not existing or not args['evidence']:
            raise ValueError('Action and evidence required')
        if existing[0]=='complete' and existing != ('complete',evidence):
            raise ValueError('Completed action is immutable')
        db.execute('UPDATE automation_actions SET state=?,evidence=? WHERE key=? AND action=?',
                   (operation,evidence,key,action))
        return dict(may_execute=False,state=operation)
