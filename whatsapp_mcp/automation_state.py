"""Private registry transactions for agent-neutral backup and fenced checkpoints."""
from invocation_timing import CHAT_LEASE_SECONDS, INVOCATION_WINDOW_SECONDS
import hashlib
import hmac
import json
import re
import time


AUTOMATION_RECORD_BYTES = 256 * 1024


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def encode(obj, limit):
    if not isinstance(obj, dict):
        raise ValueError('Expected object')
    text = json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False)
    if re.search(r'https://hooks\.slack\.com/services/|xox[baprs]-[A-Za-z0-9-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY-----', text):
        raise ValueError('Use a private HA credential binding')
    if len(text.encode()) > limit:
        raise ValueError('Record too large')
    return text


class StateStore:
    def create_tables(self, db):
        db.execute('CREATE TABLE IF NOT EXISTS automation_runtime '
                   '(key TEXT PRIMARY KEY, revision INTEGER DEFAULT 0, checkpoint TEXT DEFAULT "{}", '
                   'epoch INTEGER DEFAULT 0, owner TEXT DEFAULT "", expires INTEGER DEFAULT 0)')
        db.execute('CREATE TABLE IF NOT EXISTS automation_actions '
                   '(key TEXT, action TEXT, state TEXT, evidence TEXT, PRIMARY KEY(key,action))')

        db.execute("CREATE TABLE IF NOT EXISTS invocation_booking_times (key TEXT,action TEXT,created INTEGER,PRIMARY KEY(key,action))")
        db.execute("""CREATE TRIGGER IF NOT EXISTS booking_time_insert AFTER INSERT ON automation_actions
            WHEN NEW.action LIKE 'sub.%' BEGIN
            INSERT OR REPLACE INTO invocation_booking_times VALUES(NEW.key,NEW.action,unixepoch()); END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS booking_time_delete AFTER DELETE ON automation_actions
            BEGIN DELETE FROM invocation_booking_times WHERE key=OLD.key AND action=OLD.action; END""")

    def call(self, db, name, key, args, definition_row, *, invocation_parent=None, independent_uncertain=()):
        read = name in ('automation_backup','automation_restore','checkpoint_get')
        if not read:
            db.execute('INSERT OR IGNORE INTO automation_runtime(key) VALUES (?)', (key,))
        state = db.execute('SELECT revision,checkpoint,epoch,owner,expires FROM automation_runtime WHERE key=?',
                           (key,)).fetchone() or (0,'{}',0,'',0)
        rev, checkpoint, epoch, owner, expires = state
        if read:
            actions = [dict(action_key=a,state=s,evidence=json.loads(e)) for a,s,e in db.execute(
                'SELECT action,state,evidence FROM automation_actions WHERE key=? ORDER BY action', (key,))]
            snapshot = dict(checkpoint_revision=rev, checkpoint=json.loads(checkpoint), actions=actions)
            lanes = {}
            for lane, revision, data in db.execute('SELECT l.lane,r.revision,r.checkpoint FROM invocation_lanes l '
                    'JOIN automation_runtime r ON r.key=l.lane WHERE l.responder=? ORDER BY l.lane',(key,)):
                entries = [dict(action_key=a,state=s,evidence=json.loads(e)) for a,s,e in db.execute(
                    'SELECT action,state,evidence FROM automation_actions WHERE key=? ORDER BY action',(lane,))]
                lanes[lane] = dict(checkpoint_revision=revision,checkpoint=json.loads(data),actions=entries)
            if lanes:
                snapshot['invocation_lanes'] = lanes
            if name == 'checkpoint_get':
                return snapshot
            checksum = digest(json.dumps(snapshot, sort_keys=True, ensure_ascii=False))
            definition = json.loads(definition_row[2])
            result = dict(key=key, definition_revision=definition_row[0], definition_sha256=digest(definition_row[2]),
                          checkpoint_sha256=checksum)
            if name == 'automation_backup':
                return dict(result,definition=definition,**snapshot)
            if (result['definition_sha256'] != args['definition_sha256'] or checksum != args['checkpoint_sha256']):
                raise ValueError('Snapshot changed')
            capabilities = args['available_capabilities']
            if not isinstance(capabilities,list) or not all(isinstance(c,str) for c in capabilities):
                raise ValueError('Invalid capabilities')
            return dict(result, restore_enabled=False, owner_setup_required=['scheduler and subscriptions','connector grants'],
                        missing_required=[d['capability'] for d in definition['dependencies'] if d['required'] and d['capability'] not in capabilities],
                        missing_optional=[d['capability'] for d in definition['dependencies'] if not d['required'] and d['capability'] not in capabilities],
                        unresolved_actions=[a['action_key'] for a in actions + [x for lane in lanes.values() for x in lane['actions']] if a['state']!='complete'],
                        checkpoint_verification=snapshot['checkpoint'].get('verification','unknown'))
        token = args['executor_token']
        if not isinstance(token,str) or not re.fullmatch('[A-Za-z0-9_-]{32,128}', token) or type(args['epoch']) is not int:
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
        if not isinstance(action,str) or not re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}',action):
            raise ValueError('Invalid action key')
        evidence = encode(args['evidence'],2048)
        existing = db.execute('SELECT state,evidence FROM automation_actions WHERE key=? AND action=?',(key,action)).fetchone()
        if operation == 'reserve':
            if existing:
                return dict(may_execute=False,state=existing[0])
            blockers = db.execute("SELECT action,state FROM automation_actions WHERE key=? AND state!='complete' AND action IS NOT ?",
                                  (key,invocation_parent))
            if any(state != 'uncertain' or other not in independent_uncertain for other,state in blockers):
                raise ValueError('Reconcile outstanding action first')
            db.execute('INSERT INTO automation_actions VALUES (?,?,?,?)',(key,action,'reserved',evidence))
            return dict(may_execute=True,state='reserved')
        if operation not in ('complete','uncertain') or not existing or not args['evidence']:
            raise ValueError('Action and evidence required')
        if existing[0]=='complete' and existing != ('complete',evidence):
            raise ValueError('Completed action is immutable')
        db.execute('UPDATE automation_actions SET state=?,evidence=? WHERE key=? AND action=?',
                   (operation,evidence,key,action))
        return dict(may_execute=False,state=operation)
