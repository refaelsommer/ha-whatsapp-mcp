"""Consent requests only. No linked-device secrets or account promotion authority."""
from contextlib import closing
from hashlib import sha256
import re
import secrets

from accounts import account_is_current
from automation_schema import tool
from translation import translate

NAME = 'prepare_account_invitation'
TTL = 900
ORIGIN = re.compile(r'https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}')
CODE = re.compile('[a-f0-9]{64}')


def request_language(text, names, fallback):
    # Match the request after the configured wake name, even on a reaction target.
    text = text.strip()
    for name in sorted((name.strip() for name in names if name.strip()),key=len,reverse=True):
        if text[:len(name)].casefold()==name.casefold() and not text[len(name):len(name)+1].isalnum():
            text = text[len(name):]
            break
    words = re.findall(r'[א-ת]+|[a-zA-Z]+',text)
    he = sum('א'<=word[0]<='ת' for word in words)
    en = sum(word.lower() not in ('whatsapp','mcp','qr') and word.isascii() for word in words)
    return fallback if he==en else ('he' if he>en else 'en')


def schema(common):
    return tool(NAME, 'Prepare one consent request for an explicit owner invitation. '
                'HA uses the verified request or owner reaction target language, falling back to the accepted start language. '
                'This returns text only. Deliver once through the approved WhatsApp route, '
                'with a verified recipient and a receipt. Acceptance does not link a phone. '
                'Never forward a device code. Never retry an uncertain delivery.',
                {**common, 'recipient_label': dict(type='string',minLength=1,maxLength=80)})


class Invitations:
    def __init__(self, accounts, origin):
        if not isinstance(origin,str) or not ORIGIN.fullmatch(origin):
            raise ValueError('Invitations require a dedicated HTTPS origin')
        self.accounts, self.origin = accounts, origin
        with closing(accounts.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS invitations (
                id TEXT PRIMARY KEY, action TEXT UNIQUE, proof TEXT UNIQUE, account TEXT,
                generation TEXT, origin TEXT, recipient TEXT, locale TEXT, state TEXT,
                created INTEGER, expires INTEGER)""")

    def prepare(self, source, generation, action, label, authorize, *, text="", names=()):
        if not label.strip() or len(label)>80 or not label.isprintable():
            raise ValueError('Invalid recipient label')
        authorize()
        code = secrets.token_hex(32)
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            from assignments import effective_owner, default_responder, RESPONDER
            from responder_context import caller
            if caller.get()!=effective_owner(db,RESPONDER,default_responder(db)):
                raise ValueError('Standby responder')
            if not account_is_current(db,source,generation):
                raise ValueError('Account changed')
            row = db.execute("""SELECT d.language FROM invocation_delivery d
                JOIN automation_runtime r ON r.key=d.automation AND r.epoch=d.epoch
                WHERE action=? AND d.state='preparing' AND r.expires>unixepoch()""",(action,)).fetchone()
            if not row or row[0] not in ('en','he'):
                raise ValueError('Fresh owner start required')
            lang = request_language(text,names,row[0])
            db.execute('DELETE FROM invitations WHERE expires < unixepoch()-86400')
            created = db.execute("""INSERT INTO invitations VALUES
                (?,?,?,?,?,?,?,?,'pending',unixepoch(),unixepoch()+?)
                ON CONFLICT(action) DO NOTHING""",
                (secrets.token_hex(16),action,sha256(code.encode()).hexdigest(),
                 source,generation,self.origin,label,lang,TTL)).rowcount
            if not created:
                return dict(state='already_prepared')
        link = f'{self.origin}/invite#{code}'
        return dict(state='prepared',language=lang,
                    text=translate('invite.message',lang,url=link,minutes=TTL//60))

    def respond(self, code, decision):
        if not isinstance(code,str) or not CODE.fullmatch(code) or decision not in ('read','accept','decline'):
            raise ValueError('Invalid invitation')
        with closing(self.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE' if decision!='read' else 'BEGIN')
            row = db.execute("""SELECT id,generation,locale,state,expires-unixepoch(),account
                FROM invitations WHERE proof=? AND origin=?""",
                (sha256(code.encode()).hexdigest(),self.origin)).fetchone()
            if not row or row[4]<=0 or not account_is_current(db,row[5],row[1]):
                return dict(state='unavailable')
            key,_,lang,state,remaining,_ = row
            if decision!='read' and state=='pending':
                state = 'accepted' if decision=='accept' else 'declined'
                db.execute('UPDATE invitations SET state=? WHERE id=?',(state,key))
            return dict(state=state,language=lang,seconds=remaining)

    def recent(self):
        with closing(self.accounts.connect()) as db:
            return db.execute("""SELECT i.id,a.name,recipient,locale,
                CASE WHEN expires<=unixepoch() AND state='pending' THEN 'expired' ELSE state END,
                created,expires FROM invitations i JOIN accounts a
                ON a.ref=i.account AND a.request_key=i.generation
                WHERE origin=? AND expires>unixepoch()-86400 AND a.ref NOT IN (SELECT ref FROM deleting)
                ORDER BY created DESC,i.rowid DESC LIMIT 100""",
                (self.origin,)).fetchall()

    def revoke(self, key):
        with closing(self.accounts.connect()) as db, db:
            return db.execute("""UPDATE invitations SET state='revoked',proof=NULL
                WHERE id=? AND origin=? AND state IN ('pending','accepted')
                AND expires>unixepoch()""",(key,self.origin)).rowcount
