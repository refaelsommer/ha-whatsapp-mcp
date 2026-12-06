"""Expose compound operations only on explicitly configured native invocation routes."""
from contextlib import closing
import json
from pathlib import Path
import re
import subprocess
import sys

from accounts import SLOTS
from automation_library import FENCE, OBJECT, REVISION, tool, validate
from cloud_catalog import AccountEndpoint
from invocation_provider import InvocationProvider
from invocation_session import InvocationSession

START, FINISH = 'invocation_start', 'invocation_finish'
ID = {'type':'string','minLength':1,'maxLength':128}
COMMON = {'chat_jid': ID, 'message_id': ID, **FENCE}
TOOLS = [
    tool(START, 'Verify a fresh owner invocation, reserve its action and begin preparing the reply.',
         {**COMMON, 'language': {'type':'string','enum':['en','he']}}),
    tool(FINISH, 'Finalize the exact reserved invocation and save its checkpoint. Supply exactly one of text (the AI-identified final response) or cancel=true.',
         {**COMMON, 'text': {'type':'string','minLength':2,'maxLength':4096},
          'checkpoint_revision': REVISION, 'checkpoint': OBJECT}),
]

# A finish either provides a final answer or explicitly cancels preparation.
finish_schema = TOOLS[1]['inputSchema']
finish_schema['required'].remove('text')
finish_schema['properties']['cancel'] = {'type':'boolean', 'enum':[True]}
# The cloud connector erases named fields when it imports a top-level union.
# call() enforces the exclusive choice before opening the archive or dispatching.


def bind(endpoint, profile, approvals, library):
    required = {START, FINISH, 'send_message', 'typing', 'message_context'}
    if not required <= endpoint.allowed_tools or not profile.get('invocation_source_events') or profile.get('cloud_write_preflight') is not True:
        raise ValueError('Missing invocation prerequisites')
    scope = profile.get('invocation_routes')
    if not isinstance(scope, dict) or not scope:
        raise ValueError('Explicit invocation routes required')
    ref = endpoint.ref
    for chat, rules in scope.items():
        if (chat not in profile.get('send_recipients', []) or not isinstance(rules,dict)
                or set(rules) != {'automation','editable','quote_required'}
                or not isinstance(rules['automation'],str) or not re.fullmatch('[a-z0-9][a-z0-9._-]{0,79}',rules['automation'])
                or any(type(rules[k]) is not bool for k in ('editable','quote_required'))
                or (rules['editable'] and 'edit_message' not in endpoint.allowed_tools)
                or (ref == 'person-b' and (rules['editable'] or not rules['quote_required']))):
            raise ValueError('Invalid invocation route')
    generation = approvals.accounts.generation(ref)
    session = InvocationSession(library, InvocationProvider(endpoint))
    uid = 63000 + SLOTS.index(ref)
    names = profile['signal']['invocation_names'].split(',')

    def call(name,args):
        if name not in (START,FINISH):
            return endpoint.call_tool(name,args)
        schema = TOOLS[0 if name == START else 1]['inputSchema']
        validate(args,schema,'invocation')
        chat, mid = args['chat_jid'],args['message_id']
        if chat not in scope or not re.fullmatch('[A-Za-z0-9_-]{1,128}',mid):
            raise ValueError('Invocation outside approved route')
        rules = scope[chat]
        target = (rules['automation'],generation,chat,mid)
        if name == FINISH:
            if ('cancel' in args) == ('text' in args):
                raise ValueError('Choose one final response or cancellation')
            if args.get('cancel') is True:
                value = session.cancel(*target,args['executor_token'],args['epoch'],
                                       args['checkpoint_revision'],args['checkpoint'])
                return {'structuredContent':value,'content':[{'type':'text','text':json.dumps(value)}]}
        with closing(approvals.accounts.connect()) as db:
            event = db.execute("SELECT kind,source_time,unixepoch(source_time) FROM invocation_sources "
                               "JOIN accounts ON accounts.ref=account AND accounts.request_key=generation "
                               "WHERE account=? AND generation=? AND chat=? AND message_id=? "
                               "AND observed BETWEEN unixepoch()-600 AND unixepoch() "
                               "AND unixepoch(source_time) BETWEEN unixepoch()-600 AND unixepoch() "
                               "AND NOT EXISTS(SELECT 1 FROM deleting WHERE ref=account) "
                               "ORDER BY unixepoch(source_time) DESC,kind ASC LIMIT 1",
                               (ref,generation,chat,mid)).fetchone()
        if not event:
            raise ValueError('Fresh invocation unavailable')
        def verify():
            response = endpoint.call_tool('message_context',dict(chat_jid=chat,message_id=mid,before=0,after=0))
            if response.get('isError'):
                return {'verified': False}
            request = dict(operation='verify_invocation',kind=event[0],source_seconds=event[2],
                           jid=chat,message_id=mid,names=names)
            proc = subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('named_archive.py').resolve())],
                                  cwd=approvals.root/'workers'/ref,user=uid,group=uid,extra_groups=[],
                                  input=json.dumps(request),capture_output=True,text=True,timeout=10,
                                  env={'PATH':'/usr/bin:/bin'})
            if proc.returncode:
                raise ValueError('Invocation archive unavailable')
            return json.loads(proc.stdout)
        if name == START:
            value = session.start(*target,event[:2],args['executor_token'],args['epoch'],args['language'],
                                  rules['editable'],rules['quote_required'],verify)
        else:
            value = session.finish(*target,args['executor_token'],args['epoch'],args['text'],
                                   args['checkpoint_revision'],args['checkpoint'],verify)
        return {'structuredContent':value,'content':[{'type':'text','text':json.dumps(value)}]}
    return AccountEndpoint(ref,endpoint.allowed_tools,lambda:[*endpoint.list_tools(),*TOOLS],call)
