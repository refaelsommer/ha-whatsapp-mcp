"""Owner-bound scheduled WhatsApp changes through the live account write route."""
from contextlib import closing
from datetime import date, datetime
import json
import re
from zoneinfo import ZoneInfo

from chat_payloads import MAX_TEXT_LENGTH
from automation_schema import FENCE, KEY, tool, validate
from automation_state import digest
from invocation_provider import InvocationProvider, MESSAGE_ID

NAME = 'scheduled_post_update'
SCHEMA = tool(NAME, 'Reserve and dispatch one HA-bound scheduled change. Repeated calls return journal status.',
              {'key':KEY, 'action_key':KEY, **FENCE, 'text':{'type':'string','minLength':1,'maxLength':MAX_TEXT_LENGTH}})


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS scheduled_post_changes (
        automation TEXT, action TEXT, generation TEXT, chat TEXT, post TEXT, day TEXT, change_id TEXT, text_hash TEXT,
        PRIMARY KEY(automation,action), UNIQUE(generation,chat,day,change_id), UNIQUE(generation,chat,post,text_hash))""")


def check_policy(policy):
    if not isinstance(policy,dict):
        raise ValueError('Invalid scheduled post policy')
    for key, changes in policy.items():
        if not re.fullmatch(KEY['pattern'],key) or not isinstance(changes,dict):
            raise ValueError('Invalid scheduled post policy')
        for action, rule in changes.items():
            if (not re.fullmatch(KEY['pattern'],action) or not isinstance(rule,dict)
                    or set(rule) != {'account','generation','chat','alias','post','day','timezone','definition_sha256',
                                     'source_sha256','text_sha256','method','change_id','legacy_posts'}
                    or not all(isinstance(v,str) and v for k,v in rule.items() if k!='legacy_posts')
                    or rule['method'] not in ('edit_message','send_message')
                    or not MESSAGE_ID.fullmatch(rule['post']) or not re.fullmatch('CHAT_[0-9a-f]{32}',rule['alias'])
                    or not all(re.fullmatch('[0-9a-f]{64}',rule[k]) for k in ('definition_sha256','source_sha256','text_sha256'))
                    or not re.fullmatch(KEY['pattern'],rule['change_id']) or not isinstance(rule['legacy_posts'],dict)):
                raise ValueError('Invalid scheduled post binding')
            ZoneInfo(rule['timezone'])
            day = date.fromisoformat(rule['day'])
            for legacy, prior in rule['legacy_posts'].items():
                if not re.fullmatch(KEY['pattern'],legacy) or not isinstance(prior,dict):
                    raise ValueError('Invalid legacy occurrence binding')
                # An owner may explicitly classify one historical edit by occurrence day
                # when its provider receipt was lost. Only the private HA policy can do this.
                reviewed_day = (set(prior)=={'day','owner_reviewed_edit'} and
                                prior['owner_reviewed_edit'] is True and rule['method']=='send_message')
                verified_post = (set(prior)=={'day','post'} and isinstance(prior['post'],str)
                                 and MESSAGE_ID.fullmatch(prior['post']) and prior['post']!=rule['post'])
                if not (reviewed_day or verified_post) or date.fromisoformat(prior['day'])>=day:
                    raise ValueError('Invalid legacy occurrence binding')
    return policy


def dispatch(catalog, args):
    validate(args,SCHEMA['inputSchema'],'scheduled_post_update')
    lib = catalog.library
    key, action = args['key'],args['action_key']
    rule = lib.post_policy.get(key,{}).get(action)
    if not rule or digest(args['text'])!=rule['text_sha256']:
        raise ValueError('Scheduled post binding unavailable')
    ref, gen, chat, post = (rule[k] for k in ('account','generation','chat','post'))
    required = {'message_context','write_approved_chat'}
    endpoint = catalog.endpoints.get(ref)
    if (catalog.local_generations.get(ref)!=gen or not endpoint or not required <= endpoint.allowed_tools):
        raise ValueError('Scheduled post route unavailable')
    zone = ZoneInfo(rule['timezone'])
    occurrence = (gen, chat, post, rule['day'], rule['change_id'], rule['text_sha256'])
    with closing(lib.accounts.connect()) as db, db:
        def binding():
            row = db.execute('SELECT revision,bindings,definition FROM dot_automations WHERE key=?',(key,)).fetchone()
            current = dict(db.execute('SELECT ref,request_key FROM accounts WHERE ref NOT IN (SELECT ref FROM deleting)'))
            if (not row or digest(row[2])!=rule['definition_sha256'] or current.get(ref)!=gen
                    or json.loads(row[1]).get(ref)!=gen or not lib.visible(json.loads(row[1]),current)
                    or not db.execute('SELECT 1 FROM named_aliases WHERE account=? AND generation=? AND alias=? AND jid=?',
                                      (ref,gen,rule['alias'],chat)).fetchone()):
                raise ValueError('Scheduled post binding changed')
            # Check the fence even on receipt readback. Never renew a stale lease.
            owner = db.execute('SELECT 1 FROM automation_runtime WHERE key=? AND owner=? AND epoch=? AND expires>unixepoch()',
                               (key,digest(args['executor_token']),args['epoch'])).fetchone()
            if not owner:
                raise ValueError('Expired or stale executor')
            existing = db.execute("""SELECT a.state,a.evidence,c.generation,c.chat,c.post,c.day,c.change_id,c.text_hash
                FROM automation_actions a LEFT JOIN scheduled_post_changes c ON c.automation=a.key AND c.action=a.action
                WHERE a.key=? AND a.action=?""", (key, action)).fetchone()
            if existing:
                if existing[2:] != occurrence:
                    raise ValueError('Scheduled action belongs to another occurrence')
                return result(existing[0], json.loads(existing[1]).get('receipt'))
            if datetime.now(zone).date().isoformat()!=rule['day']:
                raise ValueError('Scheduled occurrence expired')
            return None

        prior = binding()
        if prior:
            return prior
        # Read through the native scoped worker. Never trust a caller checkpoint as provenance.
        response = endpoint.call_tool('message_context', dict(chat_jid=chat,message_id=post,before=0,after=0))
        data = response.get('structuredContent') or {}
        messages = data.get('messages') or []
        message = messages[0] if len(messages)==1 else {}
        if (response.get('isError') or data.get('chat_jid')!=chat or data.get('target_index')!=0
                or message.get('chat_jid')!=chat or message.get('id')!=post or message.get('from_me') is not True
                or message.get('forwarded') or not isinstance(message.get('text'),str)
                or digest(message['text'])!=rule['source_sha256']):
            raise ValueError('Scheduled source unverified')
        try:
            stamp = datetime.fromisoformat(str(message.get('timestamp','')).replace('Z','+00:00'))
        except ValueError:
            raise ValueError('Scheduled source date mismatch') from None
        if stamp.tzinfo is None or stamp.astimezone(zone).date().isoformat()!=rule['day']:
            raise ValueError('Scheduled source date mismatch')
        db.execute('BEGIN IMMEDIATE')
        prior = binding()
        if prior:
            return prior
        collision = db.execute('SELECT 1 FROM scheduled_post_changes WHERE generation=? AND chat=? AND ((post=? AND text_hash=?) OR (day=? AND change_id=?))',
                               (gen,chat,post,rule['text_sha256'],rule['day'],rule['change_id'])).fetchone()
        if collision:
            raise ValueError('Scheduled change already bound')
        # Unknown legacy records block. Only explicitly reviewed older uncertainties are independent.
        independent = set(rule['legacy_posts'])
        independent.difference_update(r[0] for r in db.execute(
            'SELECT action FROM scheduled_post_changes WHERE automation=?',(key,)))
        independent.update(r[0] for r in db.execute('SELECT action FROM scheduled_post_changes WHERE automation=? '
            'AND generation=? AND chat=? AND post!=? AND day<?',(key,gen,chat,post,rule['day'])))
        fence = {k:args[k] for k in FENCE}
        lib.state.call(db,'automation_action',key,dict(fence,operation='reserve',action_key=action,evidence={}),
                       independent_uncertain=independent)
        db.execute('INSERT INTO scheduled_post_changes VALUES(?,?,?,?,?,?,?,?)',
                   (key, action, *occurrence))
        # Commit possible dispatch BEFORE external I/O. A crash or lost response is never replayed.
        db.execute("UPDATE automation_actions SET state='uncertain' WHERE key=? AND action=?",(key,action))
    fields = {'text':args['text'], 'message_id' if rule['method']=='edit_message' else 'reply_to':post}
    response = endpoint.call_tool('write_approved_chat',dict(alias=rule['alias'],operation=rule['method'],arguments=fields))
    if response.get('isError'):
        return result('uncertain')
    receipt = InvocationProvider._receipt(chat,response.get('structuredContent') or {})
    if rule['method']=='edit_message' and receipt!=post:
        return result('uncertain')
    with closing(lib.accounts.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        lib.state.call(db,'automation_action',key,dict(fence,operation='complete',action_key=action,
                       evidence={'receipt':receipt}))
    return result('complete',receipt)


def result(state, receipt=None):
    value = {'state':state,'receipt':receipt}
    return {'structuredContent':value,'content':[{'type':'text','text':json.dumps(value)}]}
