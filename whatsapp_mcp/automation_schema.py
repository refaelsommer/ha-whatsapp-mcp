"""Portable automation definitions, published tool schemas and argument checks."""
import re

from runtime_config import SLOTS


# Storage and hosted discovery must agree, including multibyte owner data.
AUTOMATION_RECORD_BYTES = 256 * 1024
ACTION_EVIDENCE_BYTES = 2048
MAX_STORED_COUNTER = (1 << 63) - 1
EXECUTOR = dict(type='string', minLength=32, maxLength=128, pattern=r'^[A-Za-z0-9_-]{32,128}$')


def record_limit(limit):
    return (f'At most {limit} UTF-8 bytes for this entire object serialized as sorted JSON '
            'with default Python separators and ensure_ascii=False. Preserve complete state and receipts.')


KEY = {'type': 'string', 'pattern': '^[a-z0-9][a-z0-9._-]{0,79}$'}
TEXT = {'type': 'string', 'minLength': 1}
OBJECT = {'type': 'object', 'description': record_limit(AUTOMATION_RECORD_BYTES)}
def records(properties, required, description):
    return {'type': 'array', 'items': {'type': 'object', 'properties': properties,
            'required': required, 'additionalProperties': True, 'description': description}}

TRIGGERS = records({}, [], 'Free-form trigger descriptor. For schedules store kind, ical, timezone, timing_mode and catch_up; preserve native event fields for event triggers.')
DEPENDENCIES = records({'capability': TEXT, 'required': {'type': 'boolean'}},
                       ['capability','required'], 'Additional setup and on_missing metadata are accepted.')
ROUTES = records({'account_ref': TEXT}, ['account_ref'], 'Use a slot declared in accounts. Additional scope, approval and fallback metadata are accepted.')

REVISION = {'type': 'integer', 'minimum': 0, 'maximum': MAX_STORED_COUNTER}
DEFINITION = {'type': 'object', 'description':record_limit(AUTOMATION_RECORD_BYTES), 'additionalProperties': False, 'properties': {
    'schema_version': {'type':'integer', 'enum':[1]}, 'name': dict(TEXT, maxLength=160), 'instructions': TEXT,
    'triggers': TRIGGERS, 'dependencies': DEPENDENCIES, 'routes': ROUTES, 'extensions': dict(OBJECT, additionalProperties=True, description='Open metadata object for agent-specific fields and logical credential references.'),
    'intended_enabled': {'type':'boolean'},
    'accounts': {'type':'array', 'items':{'type':'string'}, 'uniqueItems':True,
                 'minItems':0, 'maxItems':len(SLOTS), 'description':'WhatsApp account bindings. Use [] for a connector-only automation with no WhatsApp routes.'}}}
DEFINITION['required'] = list(DEFINITION['properties'])
DEFINITION['properties']['description'] = dict(TEXT, maxLength=320, description='Short plain-language summary of the trigger and purpose.')
FENCE = {'executor_token': EXECUTOR, 'epoch': REVISION}


def tool(name, description, properties):
    return {'name': name, 'description': description,
            'inputSchema': {'type': 'object', 'additionalProperties': False,
                            'properties': properties, 'required': list(properties)}}


REVISION_TOOL = tool('automation_revision', 'Check the current saved rules revision and SHA-256 digests without downloading instructions.', {'key': KEY})
REVISION_TOOL['annotations'] = {'readOnlyHint': True}
REVISION_RECORD = {
    'type': 'object', 'additionalProperties': False,
    'required': ['key','revision','instructions_sha256','definition_sha256','updated_at'],
    'properties': {'key': KEY, 'revision': REVISION,
                   'instructions_sha256': {'type':'string','pattern':'^[0-9a-f]{64}$'},
                   'definition_sha256': {'type':'string','pattern':'^[0-9a-f]{64}$'},
                   'updated_at': {'type':['string','null'], 'description':'UTC definition save time, null for legacy definitions until their next change.'}}}


# A scoped miss is a successful lookup, so strict hosts validate it too.
REVISION_TOOL['outputSchema'] = {'type':'object', 'oneOf':[REVISION_RECORD, {
    'type':'object', 'additionalProperties':False, 'required':['state','found','reason'],
    'properties':{'state':{'const':'not_found'}, 'found':{'const':False}, 'reason':TEXT}
}]}

TOOLS = [
    REVISION_TOOL,
    tool('automation_assignment_ack','Acknowledge the current assignment revision after native state readback. Scoped to the authenticated responder.',{'revision':REVISION}),
    tool('automation_assignments', 'Read the active responder, pins, available backups and canonical execution keys. Check ownership before scheduled work.', {}),
    tool('automation_list', 'Discover saved Dot automations for this shared connection.', {}),
    tool('automation_get', 'Download one saved automation for review or disabled restore.', {'key': KEY}),
    tool('automation_save', 'Create with revision zero or update with last read revision. Store portable non-secret metadata only.', {'key':KEY,'revision':REVISION,'definition':DEFINITION}),
    tool('checkpoint_get', 'Read durable execution checkpoint and unresolved actions. On found=false stop and preserve state. Never treat not_found as an empty checkpoint.', {'key':KEY}),
    tool('checkpoint_save', 'Save verified checkpoint with current lease and checkpoint revision.', {'key':KEY,**FENCE,'revision':REVISION,'checkpoint':OBJECT}),
    tool('automation_lease', 'Claim, renew or release one automation. Generate a private random executor token of 32–128 URL-safe characters per executor. Never export it.', {'key':KEY,**FENCE,'operation':{'type':'string','enum':['claim','renew','release']}}),
    tool('automation_action', 'Reserve a stable action before sending; only a newly reserved action may proceed. Record completion or reconcile an uncertain outcome.', {'key':KEY,**FENCE,'action_key':KEY,'operation':{'type':'string','enum':['reserve','complete','uncertain']},'evidence':dict(type='object',description=record_limit(ACTION_EVIDENCE_BYTES))}),
    tool('automation_backup', 'Export a consistent single-automation snapshot with independent definition and checkpoint digests, plus action history. Never executes a task.', {'key':KEY}),
    tool('automation_restore', 'Validate a saved snapshot for disabled agent-side reconstruction. Reports capability gaps and pending actions; grants no permissions or execution lease.', {'key':KEY,'definition_sha256':TEXT,'checkpoint_sha256':TEXT,'available_capabilities':{'type':'array','items':TEXT}}),
]


for entry in TOOLS:
    options = entry['inputSchema']['properties']
    if entry['name'] == 'automation_assignment_ack':
        options['selected_sha256'] = dict(type='string',pattern='^[0-9a-f]{64}$',
            description='Only for grok_mcp activation, digest reopened from the selected database.')
        options['switch_id'] = dict(type='string',pattern='^[0-9a-f]{64}$',
            description='Required only for pending_context_activation after verified native activation.')
    if entry['name'] == 'automation_get':
        options['if_revision_matches'] = REVISION
    if entry['name'] == 'automation_list':
        options.update(keys={'type':'array','items':KEY,'minItems':1,'maxItems':100,'uniqueItems':True},
                       summary={'type':'boolean'})


class DefinitionError(ValueError):
    """Only schema-owned field names and numeric indices may enter this diagnostic."""


class RecordLimitError(DefinitionError):
    """Size-only diagnostic. The record itself may contain private material."""

    def __init__(self, limit_bytes, actual_bytes):
        self.limit_bytes, self.actual_bytes = limit_bytes, actual_bytes
        super().__init__(f'Record too large. Encoded JSON uses {actual_bytes} UTF-8 bytes. '
                         f'The maximum is {limit_bytes} bytes.')


def validate(value, schema, path):
    kind = schema['type']
    types = {'object': dict, 'array': list, 'boolean': bool, 'integer': int, 'string': str}
    if type(value) is not types[kind]:
        raise DefinitionError(f'{path}: expected {kind}')
    if 'enum' in schema and value not in schema['enum']:
        reason = 'unsupported version' if path.endswith('.schema_version') else 'unsupported value'
        raise DefinitionError(f'{path}: {reason}')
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

INPUT_SCHEMAS = {item['name']: item['inputSchema'] for item in TOOLS}


def valid_key(value):
    return isinstance(value, str) and re.fullmatch(KEY['pattern'], value) is not None


def validate_library_arguments(name, args):
    schema = INPUT_SCHEMAS.get(name)
    if schema is None or not isinstance(args, dict):
        raise ValueError('Invalid automation arguments')
    properties = schema['properties']
    if args.keys() - properties.keys() or set(schema['required']) - args.keys():
        raise ValueError('Invalid automation arguments')
    for field, value in args.items():
        validate(value, properties[field], field)
        if field == 'executor_token' and not re.fullmatch(EXECUTOR['pattern'], value):
            raise DefinitionError('executor_token: expected 32–128 ASCII letters, digits, underscores or hyphens')
        if field in ('revision', 'epoch', 'if_revision_matches') and not 0 <= value <= MAX_STORED_COUNTER:
            raise DefinitionError(f'{field}: expected nonnegative stored counter')
    keys = [args[field] for field in ('key', 'action_key') if field in args]
    keys.extend(args.get('keys', []))
    if any(not valid_key(key) for key in keys):
        raise ValueError('Invalid automation key')
