"""Portable Dot definitions, scoped to the current shared routes and account generations."""
from invocation_queue import lane_work_pending, was_emptied
from invocation_timing import INVOCATION_WINDOW_SECONDS
from contextlib import closing
import json
from automation_snapshot import snapshot_result
from automation_state import AUTOMATION_RECORD_BYTES, StateStore, digest, encode
import re


KEY = {'type': 'string', 'pattern': '^[a-z0-9][a-z0-9._-]{0,79}$'}
TEXT = {'type': 'string', 'minLength': 1}
OBJECT = {'type': 'object'}
def records(properties, required, description):
    return {'type': 'array', 'items': {'type': 'object', 'properties': properties,
            'required': required, 'additionalProperties': True, 'description': description}}

TRIGGERS = records({}, [], 'Free-form trigger descriptor. For schedules store kind, ical, timezone, timing_mode and catch_up; preserve native event fields for event triggers.')
DEPENDENCIES = records({'capability': TEXT, 'required': {'type': 'boolean'}},
                       ['capability','required'], 'Additional setup and on_missing metadata are accepted.')
ROUTES = records({'account_ref': TEXT}, ['account_ref'], 'Use a slot declared in accounts. Additional scope, approval and fallback metadata are accepted.')

REVISION = {'type': 'integer', 'minimum': 0}
DEFINITION = {'type': 'object', 'additionalProperties': False, 'properties': {
    'schema_version': {'type':'integer', 'enum':[1]}, 'name': dict(TEXT, maxLength=160), 'instructions': TEXT,
    'triggers': TRIGGERS, 'dependencies': DEPENDENCIES, 'routes': ROUTES, 'extensions': dict(OBJECT, additionalProperties=True, description='Open metadata object for agent-specific fields and logical credential references.'),
    'intended_enabled': {'type':'boolean'},
    'accounts': {'type':'array', 'items':{'type':'string'}, 'uniqueItems':True,
                 'minItems':0, 'maxItems':10, 'description':'WhatsApp account bindings. Use [] for a connector-only automation with no WhatsApp routes.'}}}
DEFINITION['required'] = list(DEFINITION['properties'])
DEFINITION['properties']['description'] = dict(TEXT, maxLength=320, description='Short plain-language summary of the trigger and purpose.')
FENCE = {'executor_token': {'type':'string', 'minLength':32}, 'epoch': REVISION}


def tool(name, description, properties):
    return {'name': name, 'description': description,
            'inputSchema': {'type': 'object', 'additionalProperties': False,
                            'properties': properties, 'required': list(properties)}}


REVISION_TOOL = tool('automation_revision', 'Check the current saved rules revision and SHA-256 digests without downloading instructions.', {'key': KEY})
REVISION_TOOL['annotations'] = {'readOnlyHint': True}
REVISION_TOOL['outputSchema'] = {
    'type': 'object', 'additionalProperties': False,
    'required': ['key','revision','instructions_sha256','definition_sha256','updated_at'],
    'properties': {'key': KEY, 'revision': REVISION,
                   'instructions_sha256': {'type':'string','pattern':'^[0-9a-f]{64}$'},
                   'definition_sha256': {'type':'string','pattern':'^[0-9a-f]{64}$'},
                   'updated_at': {'type':['string','null'], 'description':'UTC definition save time, null for legacy definitions until their next change.'}}}


TOOLS = [
    REVISION_TOOL,
    tool('automation_assignment_ack','Acknowledge the current assignment revision after native state readback. Scoped to the authenticated responder.',{'revision':REVISION}),
    tool('automation_assignments', 'Read the active responder, pins, available backups and canonical execution keys. Check ownership before scheduled work.', {}),
    tool('automation_list', 'Discover saved Dot automations for this shared connection.', {}),
    tool('automation_get', 'Download one saved automation for review or disabled restore.', {'key': KEY}),
    tool('automation_save', 'Create with revision zero or update with last read revision. Store portable non-secret metadata only.', {'key':KEY,'revision':REVISION,'definition':DEFINITION}),
    tool('checkpoint_get', 'Read durable execution checkpoint and unresolved actions.', {'key':KEY}),
    tool('checkpoint_save', 'Save verified checkpoint with current lease and checkpoint revision.', {'key':KEY,**FENCE,'revision':REVISION,'checkpoint':OBJECT}),
    tool('automation_lease', 'Claim, renew or release one automation. Generate a private random executor token of at least 32 characters per executor. Never export it.', {'key':KEY,**FENCE,'operation':{'type':'string','enum':['claim','renew','release']}}),
    tool('automation_action', 'Reserve a stable action before sending; only a newly reserved action may proceed. Record completion or reconcile an uncertain outcome.', {'key':KEY,**FENCE,'action_key':KEY,'operation':{'type':'string','enum':['reserve','complete','uncertain']},'evidence':OBJECT}),
    tool('automation_backup', 'Export a consistent single-automation snapshot with independent definition and checkpoint digests, plus action history. Never executes a task.', {'key':KEY}),
    tool('automation_restore', 'Validate a saved snapshot for disabled agent-side reconstruction. Reports capability gaps and pending actions; grants no permissions or execution lease.', {'key':KEY,'definition_sha256':TEXT,'checkpoint_sha256':TEXT,'available_capabilities':{'type':'array','items':TEXT}}),
]


for entry in TOOLS:
    options = entry['inputSchema']['properties']
    if entry['name'] == 'automation_get':
        options['if_revision_matches'] = REVISION
    if entry['name'] == 'automation_list':
        options.update(keys={'type':'array','items':KEY,'minItems':1,'maxItems':100,'uniqueItems':True},
                       summary={'type':'boolean'})


class DefinitionError(ValueError):
    """Only schema-owned field names and numeric indices may enter this diagnostic."""


def validate(value, schema, path):
    kind = schema['type']
    types = {'object': dict, 'array': list, 'boolean': bool, 'integer': int, 'string': str}
    if type(value) is not types[kind]:
        raise DefinitionError(f'{path}: expected {kind}')
    if 'enum' in schema and value not in schema['enum']:
        raise DefinitionError(f'{path}: unsupported version')
    if kind == 'object':
        properties = schema.get('properties', {})
        for field in schema.get('required', []):
            if field not in value:
                raise DefinitionError(f'{path}.{field}: missing required field')
        if schema.get('additionalProperties') is False and value.keys() - properties.keys():
            raise DefinitionError(f'{path}: unexpected field; store extra metadata in extensions')
        for field, subschema in properties.items():
            if field in value:
                validate(value[field], subschema, f'{path}.{field}')
    elif kind == 'array':
        if not schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', len(value)):
            raise DefinitionError(f'{path}: invalid item count')
        for index, item in enumerate(value):
            validate(item, schema['items'], f'{path}[{index}]')
        if schema.get('uniqueItems') and len(set(value)) != len(value):
            raise DefinitionError(f'{path}: duplicate item')
    elif kind == 'string':
        if schema.get('minLength') and not value.strip():
            raise DefinitionError(f'{path}: expected nonblank text')
        if len(value) > schema.get('maxLength', len(value)):
            raise DefinitionError(f'{path}: text too long')


def invocation_action_key(ref, generation, chat, source_id, event=None):
    identity = [ref,generation,chat,source_id]
    if event and event[0] in ('edit','reaction'):
        identity.extend(event)
    return 'invoke.' + digest(json.dumps(identity, separators=(',', ':')))


def fenced_action(db, ref, generation, chat, source_id, token, epoch):
    base = invocation_action_key(ref,generation,chat,source_id)
    row = db.execute('SELECT action FROM invocation_edit_fences WHERE source=? AND owner=? AND epoch=?',
                     (base,digest(token),epoch)).fetchone()
    return row[0] if row else base


class AutomationLibrary:
    def __init__(self, accounts, routes, *, calendar_policy=None, post_policy=None):
        self.accounts = accounts
        self.routes = frozenset(routes)
        self.calendar_policy = {}
        for key, policy in (calendar_policy or {}).items():
            if (not re.fullmatch(KEY['pattern'], key) or not isinstance(policy, dict)
                    or set(policy) != {'definition_sha256','reminders','independent_uncertain_edits'}
                    or not re.fullmatch('[0-9a-f]{64}', str(policy['definition_sha256']))):
                raise ValueError('Invalid scheduled calendar policy')
            for field in ('reminders','independent_uncertain_edits'):
                if (not isinstance(policy[field], list) or not 1 <= len(policy[field]) <= 100
                        or not all(isinstance(k,str) and re.fullmatch(KEY['pattern'],k) for k in policy[field])):
                    raise ValueError('Invalid scheduled calendar action keys')
            if set(policy['reminders']).intersection(policy['independent_uncertain_edits']):
                raise ValueError('Overlapping scheduled calendar actions')
            self.calendar_policy[key] = policy
        import schedule_dispatch
        self.post_policy = schedule_dispatch.check_policy({} if post_policy is None else post_policy)
        self.state = StateStore()
        with closing(accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self.state.create_tables(db)
            from invocation_outbox import install as install_outbox
            install_outbox(db)
            schedule_dispatch.install(db)
            from invocation_queue import install as install_queue
            install_queue(db)
            db.execute("""CREATE TABLE IF NOT EXISTS invocation_edit_fences (
                source TEXT, owner TEXT, epoch INTEGER, action TEXT UNIQUE, PRIMARY KEY(source,owner,epoch))""")
            db.execute('CREATE TABLE IF NOT EXISTS dot_automations '
                       '(key TEXT PRIMARY KEY, revision INTEGER, bindings TEXT, definition TEXT)')

            db.execute("""CREATE TABLE IF NOT EXISTS automation_digests (
                key TEXT PRIMARY KEY, revision INTEGER NOT NULL, instructions TEXT NOT NULL,
                definition TEXT NOT NULL, updated_at TEXT)""")
            for key, revision, definition in db.execute("""SELECT d.key,d.revision,d.definition
                    FROM dot_automations d LEFT JOIN automation_digests h USING(key)
                    WHERE h.revision IS NULL OR h.revision!=d.revision"""):
                db.execute('INSERT OR REPLACE INTO automation_digests VALUES(?,?,?,?,NULL)',
                           (key,revision,digest(json.loads(definition)['instructions']),digest(definition)))
            db.execute("""CREATE TRIGGER IF NOT EXISTS remove_automation_digests AFTER DELETE ON dot_automations
                          BEGIN DELETE FROM automation_digests WHERE key=OLD.key; END""")
            from backup_repository import install
            install(db)

    def visible(self, bindings, current):
        return all(ref in self.routes and current.get(ref) == generation
                   for ref, generation in bindings.items())

    def whatsapp_inventory(self, tool_name):
        """Project saved metadata in one snapshot, checking current account generations."""
        items = []
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN')
            current = dict(db.execute('SELECT ref,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting)'))
            rows = db.execute("""SELECT d.key,d.revision,d.bindings,d.definition,COALESCE(r.revision,0)
                                 FROM dot_automations d LEFT JOIN automation_runtime r USING(key) ORDER BY d.key""")
            for key, revision, bindings, definition, checkpoint_revision in rows:
                bindings = json.loads(bindings)
                if not self.visible(bindings, current):
                    continue
                doc = json.loads(definition)
                dependencies = [{'capability': dep['capability'], 'required': dep['required']}
                                for dep in doc['dependencies']]
                capabilities = [dep['capability'].strip().lower() for dep in dependencies]
                if not bindings and not any(c == 'whatsapp' or c.startswith('whatsapp.') for c in capabilities):
                    continue
                triggers = [{field: trigger.get(field) if isinstance(trigger.get(field), str) else None
                             for field in ('kind','connector_ref','event_type','subscription_id','ical','timezone')}
                            for trigger in doc['triggers']]
                role = doc['extensions'].get('designated_invocation_responder')
                items.append(dict(key=key, name=doc['name'], revision=revision,
                                  accounts=[dict(account_ref=ref, tool_prefix=tool_name(ref,'')) for ref in sorted(bindings)],
                                  intended_enabled=doc['intended_enabled'], dependencies=dependencies, triggers=triggers,
                                  designated_invocation_responder=role if type(role) is bool else None,
                                  checkpoint_revision=checkpoint_revision))
        return {'content':[{'type':'text','text':json.dumps({'automations':items}, ensure_ascii=False)}]}

    def reserve_verified_invocation(self, key, ref, generation, chat, source_id, executor_token, epoch, *, source_event=None):
        """Internal only. The caller must have verified the source, freshness and scope."""
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            current = dict(db.execute('SELECT ref,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting)'))
            row = db.execute('SELECT revision,bindings,definition FROM dot_automations WHERE key=?', (key,)).fetchone()
            if not row:
                raise ValueError('Unavailable automation')
            bindings = json.loads(row[1])
            if ref not in bindings or bindings[ref] != generation or not self.visible(bindings, current):
                raise ValueError('Unavailable invocation account')
            from assignments import require_owner
            require_owner(db,key)
            if source_event is not None:
                kind, stamp = source_event
                found = db.execute(
                    "SELECT 1 FROM invocation_sources WHERE account=? AND generation=? AND chat=? AND message_id=? "
                    f"AND kind=? AND source_time=? AND observed BETWEEN unixepoch()-{INVOCATION_WINDOW_SECONDS} AND unixepoch() "
                    f"AND unixepoch(source_time) BETWEEN unixepoch()-{INVOCATION_WINDOW_SECONDS} AND unixepoch()",
                    (ref, generation, chat, source_id, kind, stamp)).fetchone()
                if found is None:
                    raise ValueError('Fresh invocation source unavailable')
            action_key = invocation_action_key(ref, generation, chat, source_id, source_event)
            from invocation_queue import UNCERTAIN_LANE_CHILD, use_chat_lanes, head, lane_key
            if was_emptied(db, action_key):
                raise ValueError('Invocation cleared from queue')
            parent = key
            if use_chat_lanes(db, parent):
                key = lane_key(parent,ref,generation,chat)
                db.execute('INSERT OR IGNORE INTO invocation_lanes VALUES(?,?,?,?,?)',(key,parent,ref,generation,chat))
                # Drain pre-upgrade global work before entering independent leases.
                if db.execute("""SELECT 1 FROM automation_runtime WHERE key=? AND expires>unixepoch()
                    UNION ALL SELECT 1 FROM automation_actions WHERE key=? AND state!='complete'""",(parent,parent)).fetchone():
                    raise ValueError('Previous responder execution outstanding')
                first = db.execute("""SELECT q.account,q.generation,q.chat,q.action FROM invocation_queue q
                    LEFT JOIN automation_actions a ON a.key IN (?,?) AND a.action=q.action
                    WHERE q.responder=? AND q.account=? AND q.generation=? AND q.chat=?
                    AND (q.deadline>=unixepoch() OR a.state IS NOT NULL)
                    AND (a.state IS NULL OR a.state!='complete') ORDER BY q.seq LIMIT 1""",
                    (parent,key,parent,ref,generation,chat)).fetchone()
                if db.execute('SELECT 1 FROM automation_actions WHERE key=? AND action=?',(parent,action_key)).fetchone():
                    raise ValueError('Invocation already journaled')
                if db.execute('SELECT 1 FROM automation_actions WHERE key=? AND action=?',(key,action_key)).fetchone():
                    raise ValueError('Invocation already journaled')
                db.execute("""INSERT OR IGNORE INTO automation_runtime(key,revision,checkpoint)
                    SELECT ?,revision,checkpoint FROM automation_runtime WHERE key=?""",(key,parent))
            else:
                if db.execute("""SELECT 1 FROM invocation_lanes l JOIN automation_actions a ON a.key=l.lane
                    WHERE l.responder=? AND a.action=?""",(key,action_key)).fetchone():
                    raise ValueError('Invocation already journaled')
                first = head(db, key)
            if first and first[3] != action_key:
                raise ValueError('Earlier invocation queued')
            fence = dict(executor_token=executor_token, epoch=epoch)
            if key != parent and db.execute('SELECT 1 FROM automation_runtime WHERE key!=? AND owner=? AND expires>unixepoch()',
                                            (key,digest(executor_token))).fetchone():
                raise ValueError('Use a unique invocation executor')
            lease = self.state.call(db, 'automation_lease', key,
                                    dict(fence, operation='renew' if epoch else 'claim'))
            fence['epoch'] = lease['epoch']
            independent = ()
            if key != parent:
                independent = {item[0] for item in db.execute(
                    f"SELECT a.action FROM automation_actions a WHERE a.key=? AND {UNCERTAIN_LANE_CHILD}", (key,))}
            action = self.state.call(db, 'automation_action', key,
                                     dict(fence, operation='reserve', action_key=action_key, evidence={}),
                                     independent_uncertain=independent)
            if source_event and source_event[0] in ('edit','reaction') and action['may_execute']:
                db.execute('INSERT INTO invocation_edit_fences VALUES(?,?,?,?)',
                           (invocation_action_key(ref,generation,chat,source_id),digest(executor_token),lease['epoch'],action_key))
            result = dict(lease=lease, action_key=action_key, runtime_key=key, **action)
            rev, data = db.execute('SELECT revision,checkpoint FROM automation_runtime WHERE key=?',(key,)).fetchone()
            result.update(checkpoint_revision=rev, checkpoint=json.loads(data))
            return result

    @staticmethod
    def delivery_key(db, key, action):
        row = db.execute("""SELECT key FROM automation_actions WHERE action=? AND
            (key=? OR key IN (SELECT lane FROM invocation_lanes WHERE responder=?))""",
            (action,key,key)).fetchone()
        if not row:
            raise ValueError('Invocation delivery unavailable')
        return row[0]

    def finish_invocation_action(self, key, ref, generation, chat, source_id, executor_token, epoch,
                                 evidence, checkpoint_revision, checkpoint, release=False):
        """Commit a confirmed outcome and its checkpoint together under the active lease."""
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT revision,bindings,definition FROM dot_automations WHERE key=?', (key,)).fetchone()
            current = dict(db.execute('SELECT ref,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting)'))
            if not row:
                raise ValueError('Unavailable automation')
            bindings = json.loads(row[1])
            if ref not in bindings or bindings[ref] != generation or not self.visible(bindings, current):
                raise ValueError('Unavailable invocation account')
            action_key = fenced_action(db,ref,generation,chat,source_id,executor_token,epoch)
            key = self.delivery_key(db,key,action_key)
            fence = dict(executor_token=executor_token, epoch=epoch)
            action = self.state.call(db, 'automation_action', key,
                                     dict(fence, operation='complete', action_key=action_key, evidence=evidence))
            saved = self.state.call(db, 'checkpoint_save', key,
                                    dict(fence, revision=checkpoint_revision, checkpoint=checkpoint))
            result = dict(action_state=action['state'], checkpoint_revision=saved['revision'])
            if release:
                self.state.call(db,'automation_lease',key,dict(fence,operation='release'))
                result['lease_released'] = True
            return result

    def call(self, name, args):
        fields = next(t['inputSchema']['required'] for t in TOOLS if t['name'] == name)
        if name in ('automation_get','automation_list'):
            validate(args,next(t['inputSchema'] for t in TOOLS if t['name']==name),name)
            if any(not re.fullmatch(KEY['pattern'],k) for k in args.get('keys',[])):
                raise ValueError('Invalid automation key')
        elif not isinstance(args, dict) or set(fields) != set(args):
            raise ValueError('Invalid automation arguments')
        key = args.get('key', '')
        if 'key' in args and (not isinstance(key, str) or not re.fullmatch(KEY['pattern'], key)):
            raise ValueError('Invalid automation key')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE' if name in ('automation_assignment_ack','automation_save','checkpoint_save','automation_lease','automation_action') else 'BEGIN')
            current = dict(db.execute('SELECT ref,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting)'))
            if name == 'automation_assignments':
                from assignments import snapshot
                result = snapshot(db,self.routes)
            elif name == 'automation_assignment_ack':
                from assignments import acknowledge
                result = acknowledge(db,args['revision'])
            elif name == 'automation_revision':
                row = db.execute("""SELECT d.bindings,d.revision,h.instructions,h.definition,h.updated_at
                    FROM dot_automations d JOIN automation_digests h USING(key,revision)
                    WHERE d.key=?""", (key,)).fetchone()
                if not row or not self.visible(json.loads(row[0]),current):
                    raise ValueError('Unavailable automation')
                result = dict(key=key,revision=row[1],instructions_sha256=row[2],definition_sha256=row[3],updated_at=row[4])
                return {'structuredContent':result,'content':[{'type':'text','text':json.dumps(result)}]}
            elif name == 'automation_list':
                keys = args.get('keys',[])
                where = ' WHERE key IN ('+','.join('?' for _ in keys)+')' if keys else ''
                select = 'key,revision,bindings' if args.get('summary') else (
                    "key,revision,bindings,json_extract(definition,'$.name'),json_extract(definition,'$.description')")
                items = []
                for k,rev,bindings,*details in db.execute('SELECT '+select+' FROM dot_automations'+where+' ORDER BY key',keys):
                    if self.visible(json.loads(bindings),current):
                        item = dict(key=k,revision=rev)
                        if details:
                            item['name'] = details[0]
                            if details[1]:
                                item['description'] = details[1]
                        items.append(item)
                result = {'automations':items}
                if not args:
                    from assignments import snapshot
                    result['assignment_snapshot'] = snapshot(db,self.routes)
            else:
                if name=='automation_get' and 'if_revision_matches' in args:
                    row = db.execute('SELECT revision,bindings,CASE WHEN revision!=? THEN definition END '
                                     'FROM dot_automations WHERE key=?',(args['if_revision_matches'],key)).fetchone()
                else:
                    row = db.execute('SELECT revision,bindings,definition FROM dot_automations WHERE key=?', (key,)).fetchone()
                if not row and name != 'automation_save':
                    raise ValueError('Unavailable automation')
                if row and not self.visible(json.loads(row[1]), current):
                    raise ValueError('Unavailable automation')
                if name == 'automation_get':
                    result = dict(key=key,revision=row[0])
                    if args.get('if_revision_matches') == row[0]:
                        result['unchanged'] = True
                    else:
                        result['definition'] = json.loads(row[2])
                elif name in ('automation_backup', 'automation_restore', 'checkpoint_get'):
                    result = snapshot_result(db, name, key, args, row)
                elif name != 'automation_save':
                    runtime = key
                    invocation_parent = None
                    if name=='automation_action' or (name=='automation_lease' and args['operation'] in ('renew','release')):
                        matches = db.execute("""SELECT r.key FROM invocation_lanes l JOIN automation_runtime r ON r.key=l.lane
                            WHERE l.responder=? AND r.owner=? AND r.epoch=?""",
                            (key,digest(args['executor_token']),args['epoch'])).fetchall()
                        if len(matches)>1:
                            raise ValueError('Ambiguous executor')
                        if matches:
                            runtime = matches[0][0]
                        if name=='automation_action' and db.execute(
                                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='invocation_delivery'").fetchone():
                            parents = db.execute("SELECT action FROM invocation_delivery WHERE automation=? "
                                "AND epoch=? AND state='preparing'",(runtime,args['epoch'])).fetchall()
                            if len(parents)>1 or (matches and not parents):
                                raise ValueError('Active invocation required')
                            if parents:
                                invocation_parent = parents[0][0]
                                validate(args['action_key'],KEY,'action_key')
                                if args['action_key']==invocation_parent:
                                    raise ValueError('Invocation action managed by finish')
                                args = dict(args, action_key='sub.'+digest(invocation_parent+'|'+args['action_key']))
                    if name=='automation_lease' and args['operation']=='claim':
                        from assignments import require_owner
                        require_owner(db,key)
                    if name=='automation_lease' and args['operation']=='claim' and lane_work_pending(db,key):
                        raise ValueError('Invocation lease active')
                    if name == 'automation_action' and (args['action_key'] in self.post_policy.get(key,{}) or
                            db.execute('SELECT 1 FROM scheduled_post_changes WHERE automation=? AND action=?',
                                       (key,args['action_key'])).fetchone()):
                        raise ValueError('Use scheduled_post_update')
                    independent = ()
                    policy = self.calendar_policy.get(key)
                    if (policy and name == 'automation_action' and args['operation'] == 'reserve'
                            and runtime == key and invocation_parent is None
                            and args['action_key'] in policy['reminders']
                            and digest(row[2]) == policy['definition_sha256']):
                        independent = policy['independent_uncertain_edits']
                    result = self.state.call(db, name, runtime, args, invocation_parent=invocation_parent,
                                             independent_uncertain=independent)
                else:
                    result = self.save(db, key, args, row, current)
        return {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}]}

    def save(self, db, key, args, row, current):
        doc, revision = args['definition'], args['revision']
        if type(revision) is not int or revision < 0:
            raise DefinitionError('revision: expected nonnegative integer')
        validate(doc, DEFINITION, 'definition')
        refs = doc['accounts']
        for index, ref in enumerate(refs):
            if ref not in self.routes or ref not in current:
                raise DefinitionError(f'definition.accounts[{index}]: unavailable account slot')
        for index, route in enumerate(doc['routes']):
            if route['account_ref'] not in refs:
                raise DefinitionError(f'definition.routes[{index}].account_ref: outside declared accounts')
        bindings = json.dumps({r: current[r] for r in refs}, sort_keys=True)
        encoded = encode(doc, AUTOMATION_RECORD_BYTES)
        expected = row[0] if row else 0
        if row and row[1:] == (bindings, encoded) and revision in (expected, expected - 1):
            return {'key': key, 'revision': expected}
        if row and bindings != row[1]:
            raise ValueError('Account binding is immutable; use a new key')
        if revision != expected or (not row and db.execute('SELECT count(*) FROM dot_automations').fetchone()[0] >= 512):
            raise ValueError('Revision conflict or library full')
        db.execute('INSERT OR REPLACE INTO dot_automations VALUES (?,?,?,?)', (key, expected + 1, bindings, encoded))
        db.execute("""INSERT OR REPLACE INTO automation_digests VALUES(?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
                   (key,expected+1,digest(doc['instructions']),digest(encoded)))
        return {'key': key, 'revision': expected + 1}
