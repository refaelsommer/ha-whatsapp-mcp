"""Expose explicitly bound account tools through a single MCP catalog."""
import runtime_config
from contextvars import ContextVar
from contextlib import closing
from copy import deepcopy
import json
from dataclasses import dataclass
import re
from typing import Callable

from accounts import SLOTS
from automation_schema import TOOLS as AUTOMATION_TOOLS, validate


@dataclass(frozen=True)
class AccountEndpoint:
    """Trusted server-side account grant and its scoped MCP transport.

    The transport must independently enforce its account policy on every call.
    Never bind the unrestricted worker MCP here.
    """
    ref: str
    allowed_tools: frozenset
    list_tools: Callable
    call_tool: Callable


ACCOUNT_LIST = {
    'name': 'list_accounts',
    'description': 'List account references, dashboard display names and routing prefixes for local accounts bound to this shared plugin.',
    'inputSchema': {'type': 'object', 'properties': {}, 'additionalProperties': False},
    'annotations': {'readOnlyHint': True},
}


# Owner-selected restore trial. Future records require a separate opt-in.
GROK_RESTORE_KEYS = frozenset("""
bizu-project-assistant codex-whatsapp-answer-relay couple-moment daily-family-whatsapp-schedule
family-schedule-changes kim-queen-daily-update morning-message-to-mummy ortal-whatsapp-suggestions
personal-whatsapp-assistant whatsapp-event-pilot whatsapp-live-events whatsapp-response-assistant
""".split())


class DiscoveryCatalog:
    """Hosted rehearsal principal with bounded, read-only restore access."""
    def __init__(self, catalog, responders=None):
        self.catalog = catalog
        self.responders = responders or {}

    def list_tools(self):
        summary = next(tool for tool in AUTOMATION_TOOLS if tool['name']=='automation_list')
        tools = deepcopy([ACCOUNT_LIST, summary])
        tools[1]['inputSchema']['properties'] = {}
        tools[1]['description'] += ' Pass scope=whatsapp for read-only binding, trigger and dependency inventory.'
        tools[1]['inputSchema']['properties']['scope'] = {'type':'string','enum':['whatsapp']}
        restore = deepcopy(next(t for t in AUTOMATION_TOOLS if t['name']=='automation_get'))
        restore.update(description='Read the saved instructions, scopes, triggers and HA responder assignment for an enabled trial record. Restore paused.', annotations={'readOnlyHint':True})
        restore['inputSchema']['properties'].pop('if_revision_matches',None)
        tools.append(restore)
        tools.append(deepcopy(next(t for t in AUTOMATION_TOOLS if t['name']=='automation_revision')))
        return tools

    def call_tool(self, name, arguments):
        if name in ('automation_get','automation_revision'):
            if (not isinstance(arguments,dict) or set(arguments) != {'key'}
                    or not isinstance(arguments['key'],str) or arguments['key'] not in GROK_RESTORE_KEYS):
                raise ValueError('Trial record unavailable')
            saved = json.loads(self.catalog.library.call('automation_get',arguments)['content'][0]['text'])
            doc = saved['definition']
            if not doc['intended_enabled'] or not (doc['accounts'] or any(
                    d['capability'].strip().lower().split('.')[0]=='whatsapp' for d in doc['dependencies'])):
                raise ValueError('Trial record unavailable')
            if name == 'automation_revision':
                metadata = self.catalog.library.call(name,arguments)
                from automation_state import AUTOMATION_RECORD_BYTES, digest, encode
                if (metadata['structuredContent']['revision'] != saved['revision'] or
                        metadata['structuredContent']['definition_sha256'] != digest(encode(doc,AUTOMATION_RECORD_BYTES))):
                    raise ValueError('Trial record unavailable')
                return metadata
            native = doc['extensions'].get('dot',{})
            native = native if isinstance(native,dict) else {}
            saved['definition'] = {field:doc[field] for field in (
                'schema_version','name','instructions','accounts','routes','triggers','dependencies','intended_enabled')}
            saved['saved_trigger_details'] = {field:native[field] for field in (
                'native_subscription_details','native_subscription_id','source_schedule','timezone','timing_mode')
                if field in native}
            saved['ha_invocation_responders'] = {ref:sorted(self.responders.get(ref,())) for ref in doc['accounts']}
            return {'content':[{'type':'text','text':json.dumps(saved,ensure_ascii=False)}]}
        if name == 'automation_list' and arguments == {'scope':'whatsapp'}:
            return self.catalog.library.whatsapp_inventory(self.catalog.name)
        if arguments != {} or name not in ('list_accounts','automation_list'):
            raise ValueError('Discovery operation unavailable')
        result = self.catalog.call_tool(name, {})
        if name=='automation_list':
            value = json.loads(result['content'][0]['text'])
            return {'content':[{'type':'text','text':json.dumps({'automations':value['automations']})}]}
        return result


# Server-only context scoped to a single verified paired dispatch.
requesting_only = ContextVar('requesting_only', default=False)
cross_account_call = ContextVar('cross_account_call', default=False)
all_chats_binding = ContextVar('all_chats_binding', default=None)

DELEGATED_READS = ('list_chats', 'search_messages', 'list_messages')


# Only chat operations can be delegated. Management and invocation ownership stay local.
CHAT_READS = frozenset("""
resolve_chat_by_name named_chat_read_status list_chats list_messages search_messages recent_messages
fetch_older_messages message_context group_info search_contacts contact_info get_profile_picture get_approved_chat_profile_picture check_number
resolve_chat_reference get_media get_approved_chat_media transcribe_message message_reactions poll_results rank_outgoing_chats list_active_chats
""".split())
CHAT_WRITES = frozenset("""
write_approved_chat send_approved_chat_text send_message send_media send_poll send_contact send_location
edit_message delete_message react forward_message typing drive_begin drive_begin_with_progress
drive_report_upload drive_commit drive_status edit_transfer_notice
""".split())


def delegated_tool(original):
    from scoped_invocation import COMMON
    fields = {**COMMON, 'target_account': {'type':'string', 'enum':list(SLOTS)},
              'limit': {'type':'integer', 'minimum':1, 'maximum':50}}
    if original != 'list_chats':
        fields['target_chat'] = {'type':'string', 'minLength':1, 'maxLength':128}
    if original == 'search_messages':
        fields['query'] = {'type':'string', 'minLength':1, 'maxLength':256}
    return dict(name='delegated_' + original,
                description='Use the active requesting invocation to read an owner-authorized target account. Both accounts enforce their current scope.',
                inputSchema=dict(type='object', properties=fields, required=list(fields), additionalProperties=False),
                annotations={'readOnlyHint':True})


CHAT_REQUESTS = frozenset({'request_chat_permissions'})


def compact_message(row):
    return {field:row[field] for field in ('chat_jid','id','sender','sender_name','timestamp','from_me','media_type','text','reply_to')
            if field in row}


class CloudCatalog:
    def __init__(self, endpoints, accounts=None, local_refs=()):
        self.accounts = accounts
        self.local_generations = {}
        self.library = None
        self.routes = {}
        self.endpoints = {}
        for endpoint in endpoints:
            if endpoint.ref not in SLOTS or endpoint.ref in self.endpoints:
                raise ValueError('Invalid or duplicate account binding')
            self.endpoints[endpoint.ref] = endpoint
            for tool in endpoint.allowed_tools:
                if not isinstance(tool, str) or not re.fullmatch('[a-z][a-z0-9_]{0,49}', tool):
                    raise ValueError('Invalid tool binding')
                self.routes[self.name(endpoint.ref, tool)] = endpoint, tool

        if accounts is not None:
            self.local_generations = {ref: accounts.generation(ref) for ref in local_refs if ref in self.endpoints}

        self.delegated = {}
        for ref in self.local_generations:
            if 'account_permissions' not in self.endpoints[ref].allowed_tools:
                continue
            for op in DELEGATED_READS:
                if any(other != ref and op in self.endpoints[other].allowed_tools for other in self.local_generations):
                    self.delegated[self.name(ref, 'delegated_' + op)] = ref, op

        self.cross_routes = {}
        for source in self.local_generations:
            if 'account_permissions' not in self.endpoints[source].allowed_tools:
                continue
            for target in self.local_generations:
                if source == target:
                    continue
                for op in sorted(self.endpoints[target].allowed_tools & (CHAT_READS | CHAT_WRITES | CHAT_REQUESTS)):
                    prefix = source.replace('-', '_') + '_on_' + target.replace('-', '_')
                    self.cross_routes[prefix + '__' + op] = source, target, op

    def cross_call(self, source, target, op, args):
        from scoped_invocation import COMMON
        fields = {**COMMON, 'target_arguments': {'type':'object'}}
        validate(args, dict(type='object',properties=fields,required=list(fields),additionalProperties=False),
                 'delegated operation')
        source_args = {key:args[key] for key in COMMON}
        payload = args['target_arguments']
        if 'target_account' in payload:
            raise ValueError('Conflicting account selector')

        def authorize():
            if any(self.local_generations[ref] != self.accounts.generation(ref)
                   or ref in self.accounts.deleting() for ref in (source,target)):
                raise ValueError('Delegated operation unavailable')
            result = self.endpoints[source].call_tool('account_permissions',source_args)
            value = result.get('structuredContent',{})
            read_request = (
                op == 'request_chat_permissions' and payload.get('operations') == ['read'])
            roles = ('read','write') if op in CHAT_READS or read_request else ('write',)
            if (result.get('isError') or value.get('requesting_account') != source or not any(
                    row.get('account_ref') == target and row.get('granted') is True and row.get('role') in roles
                    for row in value.get('accounts',[]))):
                raise ValueError('Delegated operation unavailable')

            return next(row.get('chat_scope','approved') for row in value['accounts'] if row['account_ref']==target)

        scope = authorize()
        cross_token = cross_account_call.set(True)
        token = all_chats_binding.set((source,target,self.local_generations[source],self.local_generations[target]) if scope=='all' else None)
        try:
            result = self.call_tool(self.name(target,op),payload)
        finally:
            all_chats_binding.reset(token)
            cross_account_call.reset(cross_token)
        if op in CHAT_READS and authorize() != scope:
            raise ValueError('Account permission changed')
        return self.permission_guidance(result,self.name(source+'_on_'+target,''),op,payload,target,True)

    def delegated_read(self, ref, op, args):
        validate(args, delegated_tool(op)['inputSchema'], 'delegated read')
        target = args['target_account']
        dest = self.endpoints.get(target)
        generation = self.local_generations.get(target)
        if ref == target or not generation or op not in dest.allowed_tools:
            raise ValueError('Delegated read unavailable')
        source_args = {k:args[k] for k in ('chat_jid','message_id','executor_token','epoch')}

        def authorize():
            result = self.endpoints[ref].call_tool('account_permissions',source_args)
            rows = result.get('structuredContent', {})
            if (result.get('isError') or rows.get('requesting_account') != ref
                    or not any(row['account_ref']==target and row.get('granted') is True and row['role'] in ('read','write')
                               for row in rows.get('accounts',[]))
                    or generation != self.accounts.generation(target) or target in self.accounts.deleting()):
                raise ValueError('Delegated read unavailable')

        authorize()
        query = {'limit':args['limit']}
        if 'target_chat' in args:
            query['chat_jid'] = args['target_chat']
        if 'query' in args:
            query['query'] = args['query']
        result = self.call_tool(self.name(target,op),query)
        authorize()
        return self.permission_guidance(result,self.name(ref+'_on_'+target,''),op,query,target,True)

    def list_accounts(self):
        with closing(self.accounts.connect()) as db:
            rows = db.execute('SELECT ref, name, request_key FROM accounts WHERE ref NOT IN '
                              '(SELECT ref FROM deleting) ORDER BY ref')
            entries = [dict(account_ref=ref, display_name=name, tool_prefix=self.name(ref, ''))
                       for ref, name, generation in rows if self.local_generations.get(ref) == generation]
        result = {'accounts': entries}
        return {'structuredContent': result, 'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}]}

    @staticmethod
    def name(ref, tool):
        return ref.replace('-', '_') + '__' + tool

    def list_tools(self):
        from scoped_invocation import COMMON
        result = []
        schemas = {}
        for ref, endpoint in self.endpoints.items():
            seen = set()
            for entry in endpoint.list_tools():
                original = entry['name']
                if original not in endpoint.allowed_tools:
                    continue
                if original in seen:
                    raise ValueError('Ambiguous upstream catalog')
                seen.add(original)
                schemas[ref,original] = entry
                exposed = deepcopy(entry)
                exposed['name'] = self.name(ref, original)
                exposed['description'] = f'Account {ref}. ' + entry.get('description', '')
                if original == 'message_context':
                    exposed['inputSchema']['properties']['compact'] = {'type':'boolean','description':'Return minimal message fields.'}
                result.append(exposed)
        for name,(source,target,op) in self.cross_routes.items():
            entry = schemas.get((target,op))
            if entry is None:
                continue
            fields = {**deepcopy(COMMON), 'target_arguments':deepcopy(entry['inputSchema'])}
            result.append(dict(name=name,description=f"During an owner invocation on {source}, use {op} on {target}. "
                               "Outer fields identify the requesting invocation. Target arguments follow the target tool schema. " +
                               entry.get('description', ''),
                               inputSchema=dict(type='object',properties=fields,required=list(fields),additionalProperties=False),
                               annotations={'readOnlyHint':op in CHAT_READS}))
        if self.accounts is not None:
            result.append(deepcopy(ACCOUNT_LIST))
        for ref, op in self.delegated.values():
            schema = delegated_tool(op)
            schema['name'] = self.name(ref, schema['name'])
            result.append(schema)
        if hasattr(self,'owner_requests'):
            from owner_requests import schema
            import request_resume
            result.append(schema())
            if runtime_config.GROUP_WRITES_ENABLED:
                result.append(request_resume.schema())
        if hasattr(self,'paired_phones'):
            from account_inventory import paired_tools
            result.extend(paired_tools(enrollment=getattr(self,'paired_enrollment',False), triggers=getattr(self,'trigger_edits',False)))
        if self.library:
            result.extend(deepcopy(AUTOMATION_TOOLS))
            if hasattr(self,'context_sync'):
                from context_sync import TOOLS
                result.extend(deepcopy(TOOLS))
                history = getattr(self.context_sync,'service',None)
                if history and history.dot_start_context and history.catalog is self:
                    from context_service import search_schema
                    result.append(search_schema())
            if self.library.post_policy:
                from schedule_dispatch import SCHEMA
                result.append(deepcopy(SCHEMA))
        return result

    def call_tool(self, name, arguments):
        if name == 'resume_request' and hasattr(self,'owner_requests'):
            import request_resume
            return request_resume.resume(self.owner_requests,arguments)
        if name == 'owner_chat_request' and hasattr(self,'owner_requests'):
            return self.owner_requests.call(arguments)
        if isinstance(name,str) and hasattr(self,'paired_phones') and name.startswith('paired_phone__'):
            from account_inventory import dispatch_paired
            return dispatch_paired(self,name,arguments)
        if isinstance(name,str) and hasattr(self,'context_sync') and name.startswith('context_db_'):
            from context_sync import SCHEMAS
            if name=='context_db_search' and self.context_sync.service:
                value = self.context_sync.service.search(self,arguments)
                return dict(structuredContent=value,content=[dict(type='text',text=json.dumps(value))])
            if name in SCHEMAS:
                value = self.context_sync.call(name,arguments)
                return dict(structuredContent=value,content=[dict(type='text',text=json.dumps(value))])
        if isinstance(name,str) and name in self.cross_routes:
            return self.cross_call(*self.cross_routes[name],arguments)
        if isinstance(name,str) and name in self.delegated:
            return self.delegated_read(*self.delegated[name], arguments)
        if self.accounts is not None and name == ACCOUNT_LIST['name']:
            if arguments != {}:
                raise ValueError('list_accounts takes no arguments')
            return self.list_accounts()
        if self.library and self.library.post_policy and name == 'scheduled_post_update':
            from schedule_dispatch import dispatch
            return dispatch(self,arguments)
        if self.library and any(t['name'] == name for t in AUTOMATION_TOOLS):
            return self.library.call(name, arguments)
        if not isinstance(name, str) or name not in self.routes or not isinstance(arguments, dict):
            raise ValueError('Unknown or unauthorized account operation')
        endpoint, original = self.routes[name]
        # The tool name fixes the account before any user arguments reach the
        # transport. A body-supplied account selector cannot change the binding.
        if 'account' in arguments or 'account_ref' in arguments:
            raise ValueError('Conflicting account selector')
        try:
            compact = original=='message_context' and 'compact' in arguments
            if compact:
                arguments = arguments.copy()
                compact = arguments.pop('compact')
                if type(compact) != bool:
                    raise ValueError('Invalid compact option')
            reply = endpoint.call_tool(original, arguments)
            if compact and not reply.get('isError'):
                data = reply.get('structuredContent') or {}
                if 'messages' in data:
                    value = {field:data[field] for field in ('chat_jid','target_index') if field in data}
                    value['messages'] = [compact_message(row) for row in data['messages']]
                    reply = dict(structuredContent=value,content=[dict(type='text',text=json.dumps(value))])
        except ValueError as exc:
            codes = {'Shared Write permission required':'WRITE_NOT_GRANTED','Shared text permission required':'TEXT_NOT_GRANTED'}
            diagnostics = {
                'Invalid poll': 'Supply a question, 2–12 distinct nonblank options and an optional boolean multiple.',
                'Invalid media base64': 'The data field must contain valid base64.',
                'Expected JPEG or PNG': 'Supply JPEG or PNG image bytes. If you include mime_type, it must match those bytes.',
                'Invalid inline filename': 'Use a display filename without path separators or control characters.',
                'Invalid inline media': 'Check inline data and metadata. For any file up to 2 GB use staged write_approved_chat send_media kind=document.',
                'Unexpected chat operation fields': 'Use the exact field names in the account operation schema.',
                'This route requires an AI-identified quoted reply': 'Supply reply_to and begin the reply text with 🤖.',
            }
            if str(exc) == 'This account operation was revoked for this chat':
                from tool_failures import failure
                return failure('OPERATION_REVOKED', 'This chat operation was explicitly revoked.',
                               chat_permission='denied', next_step='Stop. Ask the owner to review this exact operation.')
            if str(exc) in diagnostics:
                value = {'error_code':'INVALID_ARGUMENT','detail':diagnostics[str(exc)]}
                return {'isError':True,'structuredContent':value,'content':[{'type':'text','text':json.dumps(value)}]}
            if str(exc) not in codes:
                raise
            reply = {'isError':True,'structuredContent':{'error_code':codes[str(exc)]}}
        return self.permission_guidance(reply,self.name(endpoint.ref,''),original,arguments,endpoint.ref,False)

    def permission_guidance(self,reply,prefix,op,args,target,paired):
        if not isinstance(reply,dict):
            return reply
        data = reply.get('structuredContent',{})
        if not isinstance(data,dict):
            return reply
        roles = {'READ_NOT_GRANTED':'read','WRITE_NOT_GRANTED':'write','TEXT_NOT_GRANTED':'write'}
        role = roles.get(data.get('error_code'))
        alias = args.get('alias',args.get('chat_jid'))
        # Annotate the actual direct operation. No extra lookup or reusable authorization.
        # Keep native schemas, binary blocks and transfer/receipt state machines intact.
        direct = not paired and (op in ('send_approved_chat_text', 'write_approved_chat') or
            (op == 'list_messages' and isinstance(alias, str) and alias.startswith('CHAT_')))
        annotated = False
        if direct and role:
            data = dict(data, chat_permission='denied')
            data.setdefault('reason', 'Current chat access does not permit this '+role+' operation.')
        elif (direct and data and not reply.get('isError') and not data.get('error_code')
              and not data.get('state') and data.get('status') in (None, '', 'sent', 'delivered', 'read', 'played')
              and (isinstance(data.get('messages'),list) or data.get('id') or data.get('message_id')
                   or (args.get('operation') == 'typing' and type(data.get('on')) is bool))):
            data = dict(data, chat_permission='allowed')
            annotated = True
        request_tool = prefix+'request_chat_permissions'
        if role and isinstance(alias,str) and re.fullmatch(r'CHAT_[0-9a-f]{32}',alias) and (
                request_tool in self.cross_routes if paired else request_tool in self.routes):
            fields = {'alias':alias,'operations':[role]}
            steps = dict(tool=request_tool, arguments={'target_arguments':fields} if paired else fields,
                         instruction='Submit this request for the requested task. '+(
                         'Reuse the four outer fields from the original active invocation. ' if paired else '')+
                         'Wait for the returned state before telling the user a request exists.')
        elif op=='request_chat_permissions' and isinstance(data.get('operations'),dict) and 'pending' in data['operations'].values():
            steps = dict(target_account=target,instruction='Tell the user: Open WhatsApp MCP in Home Assistant, tap the bell, and choose Approve this chat. The owner can instead grant the displayed operation for all current and future chats on the named account. Only the owner chooses that broader scope. Check the grant again after approval.')
        elif direct and role:
            steps = 'Stop. Verify the current account, exact chat and operation with the owner.'
        elif annotated:
            from chat_payloads import result
            return {**reply, **result(data)}
        else:
            return reply
        value = dict(data,next_step=steps)
        return dict(reply,structuredContent=value,content=[{'type':'text','text':json.dumps(value,ensure_ascii=False)}])

class RequestingAccountCatalog:
    """A credential-bound invocation interface with no privileged account routes."""
    def __init__(self, catalog, ref, generation):
        if not generation or catalog.local_generations.get(ref) != generation:
            raise ValueError('Invalid requesting account binding')
        self.catalog = catalog
        self.ref = ref
        self.generation = generation
        prefix = catalog.name(ref, '')
        self.allowed = {prefix + tool for tool in ('account_permissions','invocation_start','invocation_finish','invocation_finish_status')
                        if prefix + tool in catalog.routes}
        self.allowed.update(name for name,(source,_,_) in catalog.cross_routes.items() if source == ref)
        self.allowed.update(name for name,(source,_) in catalog.delegated.items() if source == ref)

    def active(self):
        accounts = self.catalog.accounts
        return accounts.generation(self.ref) == self.generation and self.ref not in accounts.deleting()

    def list_tools(self):
        if not self.active():
            return []
        return [tool for tool in self.catalog.list_tools() if tool['name'] in self.allowed]

    def call_tool(self, name, args):
        if not isinstance(name,str) or name not in self.allowed or not self.active():
            raise ValueError('Unknown or unauthorized account operation')
        token = requesting_only.set(True)
        try:
            return self.catalog.call_tool(name,args)
        finally:
            requesting_only.reset(token)
