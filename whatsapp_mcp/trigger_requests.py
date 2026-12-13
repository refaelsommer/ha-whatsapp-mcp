"""Member proposals and same-chat owner decisions. No model or history on the member path."""
from contextlib import closing
import re
import secrets

from context_repository import awaiting_activation
import member_context
from invocation_provider import InvocationProvider
from member_policy import defaults
from member_responder import MemberResponder
from translation import translate
import trigger_policy as policy


def command(text, names):
    text = text.strip()
    for name in sorted(names,key=len,reverse=True):
        name = name.strip()
        if name and text[:len(name)].casefold()==name.casefold() and text[len(name):len(name)+1] in (' ', ',', ':'):
            return text[len(name):].lstrip(' ,:').strip()
    return ''


def proposal(text, names):
    body = command(text,names)
    match = re.fullmatch(r'(?:add (?:invocation )?(name|reaction)|(?:הוסף|תוסיף) (שם(?: הפעלה)?|תגובה))\s+(.+)',body,re.I)
    if match:
        kind = 'names' if (match[1] or match[2]).lower() in ('name','שם','שם הפעלה') else 'reactions'
        return kind,match[3].strip(),'en' if match[1] else 'he'


_PENDING = """SELECT q.event,q.kind,q.value,q.code FROM trigger_requests q
    JOIN invocation_participants p ON p.generation=q.generation AND p.id=q.grant_id
    JOIN invocation_topics t ON t.generation=p.generation AND t.chat=p.chat AND t.revision=q.topic_revision
    LEFT JOIN invocation_member_rules r ON r.grant_id=p.id
    LEFT JOIN member_defaults d ON d.generation=p.generation
    WHERE q.ref=? AND q.generation=? AND p.chat=? AND q.expires>unixepoch()
    AND coalesce(r.revision,0)=q.rule_revision AND coalesce(d.revision,0)=q.default_revision"""


def submit(db,lists,ref,generation,chat,event,kind,value,lang,name):
    db.execute('DELETE FROM trigger_requests WHERE expires<=unixepoch()')
    try:
        lists.change(db,ref,generation,kind,value,True,preview=True)
        for _,k,v,_ in db.execute(_PENDING,(ref,generation,chat)):
            if k==kind and policy.key(k,v)==policy.key(k,value):
                raise policy.Declined('already_pending')
        if db.execute('SELECT count(*) FROM trigger_requests WHERE generation=?',(generation,)).fetchone()[0]>=policy.LIMIT:
            raise policy.Declined('full')
    except policy.Declined as exc:
        return policy.result('declined',lang,exc.reason)['message']
    code = secrets.token_hex(5).upper()
    db.execute("""INSERT INTO trigger_requests SELECT ref,?,?,grant_id,topic_revision,rule_revision,
        ?,?,?,unixepoch()+86400,? FROM member_invocations WHERE ref=? AND generation=? AND chat=?""",
        (ref,generation,defaults(db,generation)[0],kind,value,code,event,generation,chat))
    return translate('trigger.pending',lang,name=name,code=code,value=value)


def verify_request(db,ref,generation,chat,code,endpoint):
    # Check the original participant is still present without holding the writer lock.
    row = db.execute(_PENDING+' AND q.code=?',(ref,generation,chat,code)).fetchone()
    if row:
        mid,actor = db.execute('SELECT message,participant FROM member_invocations WHERE ref=?',(row[0],)).fetchone()
        try:
            member_context.verify_chat_read(endpoint,chat,mid,actor,0,False)
        except ValueError:
            return None
        return row[0]


def decide(db,lists,ref,generation,chat,operation,code,body,verified_event):
    verb = '(?:approve|אשר|תאשר)' if operation=='approve' else '(?:decline|דחה|תדחה)'
    if not re.fullmatch(r'[A-F0-9]{10}',code) or not re.fullmatch(verb+r'\s+'+code+r'[.!]?',body,re.I):
        raise policy.Declined('decision')
    row = db.execute(_PENDING+""" AND q.code=? AND EXISTS(SELECT 1 FROM member_invocations i
        WHERE i.ref=q.event AND i.state='sent' AND i.receipt IS NOT NULL)""",(ref,generation,chat,code)).fetchone()
    if not row or row[0]!=verified_event:
        raise policy.Declined('stale')
    event,kind,value,_ = row
    db.execute('DELETE FROM trigger_requests WHERE event=?',(event,))
    if operation=='approve':
        lists.change(db,ref,generation,kind,value,True)
    return value


class MemberCommands:
    """Intercept only explicit add commands before ordinary restricted wake delivery."""
    def __init__(self, services, catalog):
        self.services = services
        self.catalog = catalog

    def handle(self, bot, event):
        accounts = self.services.accounts
        member = MemberResponder(accounts,bot,self.catalog,self.services.member_roster.archive)
        with closing(accounts.connect()) as db:
            row = db.execute("""SELECT a.ref,i.generation,i.chat,i.message FROM member_invocations i
                JOIN accounts a ON a.request_key=i.generation WHERE i.ref=? AND i.state='pending'
                AND i.kind IN ('new','edit')""",(event,)).fetchone()
            if awaiting_activation(db):
                raise ValueError("Pending activation")
            if not row:
                return False
            ref,generation,chat,mid = row
            member.lookup(db,event)
            source = member.source(db,event)
            names = self.services.profiles[ref]['signal']['invocation_names'].split(',')
            request = proposal(source,names)
            if not request:
                return False
            member.verify_chat_read(db,event)
            provider = InvocationProvider(self.catalog.endpoints[ref])
            provider.verify_send_scope(chat,mid)
            if member.source(db,event)!=source:
                raise ValueError('Source changed')
            with db:
                db.execute('BEGIN IMMEDIATE')
                member.lookup(db,event)
                if awaiting_activation(db) or not db.execute("""UPDATE member_invocations SET state='dispatching'
                        WHERE ref=? AND state='pending' AND wake_bot=?""",(event,bot)).rowcount:
                    raise ValueError('Member command unavailable')
                text = submit(db,self.services.signal_lists,ref,generation,chat,event,*request,names[0])
            receipt = provider.send(chat,'🤖 '+text,mid)
            with db:
                db.execute("UPDATE member_invocations SET state='sent',receipt=? WHERE ref=? AND state='dispatching'",
                           (receipt,event))
            feedback = self.catalog.invocation_providers.get(ref)
            if feedback:
                feedback.reaction(chat,mid,'✅')
            return True
