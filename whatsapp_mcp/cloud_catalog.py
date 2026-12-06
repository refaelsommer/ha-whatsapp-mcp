"""Expose explicitly bound account tools through a single MCP catalog."""
from contextlib import closing
from copy import deepcopy
import json
from dataclasses import dataclass
import re
from typing import Callable

from accounts import SLOTS
from automation_library import TOOLS as AUTOMATION_TOOLS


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
        tools[1]['description'] += ' Pass scope=whatsapp for read-only binding, trigger and dependency inventory.'
        tools[1]['inputSchema']['properties']['scope'] = {'type':'string','enum':['whatsapp']}
        restore = deepcopy(next(t for t in AUTOMATION_TOOLS if t['name']=='automation_get'))
        restore.update(description='Read the saved instructions, scopes, triggers and HA responder assignment for an enabled trial record. Restore paused.', annotations={'readOnlyHint':True})
        tools.append(restore)
        return tools

    def call_tool(self, name, arguments):
        if name == 'automation_get':
            if (not isinstance(arguments,dict) or set(arguments) != {'key'}
                    or not isinstance(arguments['key'],str) or arguments['key'] not in GROK_RESTORE_KEYS):
                raise ValueError('Trial record unavailable')
            saved = json.loads(self.catalog.library.call(name,arguments)['content'][0]['text'])
            doc = saved['definition']
            if not doc['intended_enabled'] or not (doc['accounts'] or any(
                    d['capability'].strip().lower().split('.')[0]=='whatsapp' for d in doc['dependencies'])):
                raise ValueError('Trial record unavailable')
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
        return self.catalog.call_tool(name, {})


DELEGATED_READS = ('list_chats', 'search_messages', 'list_messages')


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

    def delegated_read(self, ref, op, args):
        from automation_library import validate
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
                    or not any(row['account_ref']==target and row['role'] in ('read','write')
                               for row in rows.get('accounts',[]))
                    or generation != self.accounts.generation(target) or target in self.accounts.deleting()):
                raise ValueError('Delegated read unavailable')

        authorize()
        query = {'limit':args['limit']}
        if 'target_chat' in args:
            query['chat_jid'] = args['target_chat']
        if 'query' in args:
            query['query'] = args['query']
        result = dest.call_tool(op, query)
        authorize()
        return result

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
        result = []
        for ref, endpoint in self.endpoints.items():
            seen = set()
            for entry in endpoint.list_tools():
                original = entry['name']
                if original not in endpoint.allowed_tools:
                    continue
                if original in seen:
                    raise ValueError('Ambiguous upstream catalog')
                seen.add(original)
                exposed = deepcopy(entry)
                exposed['name'] = self.name(ref, original)
                exposed['description'] = f'Account {ref}. ' + entry.get('description', '')
                result.append(exposed)
        if self.accounts is not None:
            result.append(deepcopy(ACCOUNT_LIST))
        for ref, op in self.delegated.values():
            schema = delegated_tool(op)
            schema['name'] = self.name(ref, schema['name'])
            result.append(schema)
        if self.library:
            result.extend(deepcopy(AUTOMATION_TOOLS))
        return result

    def call_tool(self, name, arguments):
        if isinstance(name,str) and name in self.delegated:
            return self.delegated_read(*self.delegated[name], arguments)
        if self.accounts is not None and name == ACCOUNT_LIST['name']:
            if arguments != {}:
                raise ValueError('list_accounts takes no arguments')
            return self.list_accounts()
        if self.library and any(t['name'] == name for t in AUTOMATION_TOOLS):
            return self.library.call(name, arguments)
        if not isinstance(name, str) or name not in self.routes or not isinstance(arguments, dict):
            raise ValueError('Unknown or unauthorized account operation')
        endpoint, original = self.routes[name]
        # The tool name fixes the account before any user arguments reach the
        # transport. A body-supplied account selector cannot change the binding.
        if 'account' in arguments or 'account_ref' in arguments:
            raise ValueError('Conflicting account selector')
        return endpoint.call_tool(original, arguments)

class RequestingAccountCatalog:
    """A credential-bound invocation interface with no privileged account routes."""
    def __init__(self, catalog, ref, generation):
        if not generation or catalog.local_generations.get(ref) != generation:
            raise ValueError('Invalid requesting account binding')
        self.catalog = catalog
        self.ref = ref
        self.generation = generation
        prefix = catalog.name(ref, '')
        self.allowed = {prefix + tool for tool in ('account_permissions','invocation_start','invocation_finish')
                        if prefix + tool in catalog.routes}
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
        return self.catalog.call_tool(name,args)
