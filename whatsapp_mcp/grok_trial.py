"""Separate bearer principal for the Person A self-chat responder trial."""
from invocation_timing import INVOCATION_WINDOW_SECONDS
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
from threading import Lock
from assignments import RESPONDER as KEY
from responder_context import grok_request

START = 'person_a__invocation_start'
FINISH = 'person_a__invocation_finish'


class GrokTrial:
    def __init__(self, catalog, self_chat, generation):
        self.catalog = catalog
        self.chat = self_chat
        self.generation = generation
        self.lock = Lock()
        self.active = None

    def list_tools(self):
        entries = []
        for entry in self.catalog.list_tools():
            name = entry['name']
            if name not in (START, FINISH, 'checkpoint_get', 'automation_lease', 'automation_get', 'automation_revision'):
                continue
            entry = deepcopy(entry)
            props = entry['inputSchema']['properties']
            if 'key' in props:
                props['key']['enum'] = [KEY]
            if name == 'automation_get':
                props.pop('if_revision_matches',None)
            if name == FINISH:
                props.pop('queued',None)
            if name == 'automation_lease':
                props['operation']['enum'] = ['release']
            if name == START:
                entry['description'] += ' A newly accepted SELF start returns source_text from the verified invocation.'
                for field in ('executor_token','message_id','chat_jid'):
                    props.pop(field)
                props['epoch']['enum'] = [0]
                entry['inputSchema']['required'].append('event_ref')
            entries.append(entry)
        return entries

    def call_tool(self, name, args):
        if not isinstance(args,dict) or self.catalog.accounts.generation('person-a') != self.generation:
            raise ValueError('Trial unavailable')
        with self.lock:
            if name in ('checkpoint_get','automation_get','automation_revision') and args == {'key':KEY}:
                return self.catalog.call_tool(name,args)
            if name == START and set(args)=={'event_ref','epoch','language'} and type(args['epoch']) is int and args['epoch']==0:
                if not isinstance(args['event_ref'], str):
                    raise ValueError('Trial source unavailable')
                with closing(self.catalog.accounts.connect()) as db:
                    from invocation_queue import grok_enabled
                    match = grok_enabled(db) and db.execute(f"""SELECT 1 FROM invocation_event_refs e
                        WHERE e.ref=? AND e.account='person-a' AND e.generation=?
                        AND e.chat=? AND e.observed BETWEEN unixepoch()-{INVOCATION_WINDOW_SECONDS} AND unixepoch()""",
                        (args['event_ref'],self.generation,self.chat)).fetchone()
                if not match:
                    raise ValueError('Trial source unavailable')
                with grok_request(source=True):
                    result = self.catalog.call_tool(name,args)
                value = result.get('structuredContent',{})
                if value.get('executor_token') and value.get('chat_jid')==self.chat:
                    self.active = (sha256(value['executor_token'].encode()).digest(),value['epoch'],value['message_id'])
                return result
            token = args.get('executor_token')
            if not self.active or not isinstance(token,str) or (sha256(token.encode()).digest(),args.get('epoch')) != self.active[:2]:
                raise ValueError('Trial executor unavailable')
            if name == FINISH and 'queued' not in args and args.get('chat_jid')==self.chat and args.get('message_id')==self.active[2]:
                return self.catalog.call_tool(name,args)
            if name=='automation_lease' and args.get('key')==KEY and args.get('operation')=='release':
                result = self.catalog.call_tool(name,args)
                self.active = None
                return result
            raise ValueError('Trial operation unavailable')
