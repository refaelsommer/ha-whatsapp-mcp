"""Durable invocation delivery state, owned by the shared app."""
from contextlib import closing
from hashlib import sha256
import time

from automation_library import invocation_action_key
from invocation_provider import THINKING


class InvocationSession:
    def __init__(self, library, provider):
        self.library = library
        self.provider = provider
        self.ref = provider.endpoint.ref
        with closing(library.accounts.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS invocation_delivery (
                action TEXT PRIMARY KEY, automation TEXT, epoch INTEGER, state TEXT,
                ack TEXT, quote TEXT, final_hash TEXT, receipt TEXT)""")

    def start(self, key, generation, chat, source_id, event, token, epoch, language,
              editable, quote_required, verify):
        if language not in THINKING:
            raise ValueError('Unsupported invocation language')
        # verify is the trusted account-local scope/archive check, never a tool argument.
        verified = verify()
        if not verified['verified']:
            raise ValueError('Unverified invocation')
        result = self.library.reserve_verified_invocation(
            key, self.ref, generation, chat, source_id, token, epoch, source_event=event)
        action = result['action_key']
        epoch = result['lease']['epoch']
        with closing(self.library.accounts.connect()) as db, db:
            quote = source_id if quote_required or verified['later_message'] else None
            inserted = result['may_execute'] and db.execute(
                "INSERT OR IGNORE INTO invocation_delivery(action,automation,epoch,state,quote) VALUES(?,?,?,'starting',?)",
                (action,key,epoch,quote)).rowcount
            if not inserted:
                row = db.execute('SELECT state,ack FROM invocation_delivery WHERE action=? AND automation=? AND epoch=?',
                                 (action,key,epoch)).fetchone()
                return dict(action=action,epoch=epoch,state=row[0] if row else 'reconcile',ack=row[1] if row else None)
        try:
            self.provider.typing(chat, True)
            ack = self.provider.acknowledge(chat, language, quote) if editable else None
            with closing(self.library.accounts.connect()) as db, db:
                db.execute("UPDATE invocation_delivery SET state='preparing',ack=? WHERE action=?", (ack,action))
            return dict(action=action,epoch=epoch,state='preparing',ack=ack,accepted_at_ms=time.time_ns()//1000000)
        except Exception:
            self.provider.typing(chat, False)
            raise

    def finish(self, key, generation, chat, source_id, token, epoch, text, checkpoint_revision,
               checkpoint, verify):
        if not isinstance(text,str) or not text.startswith('🤖') or not text[1:].strip():
            raise ValueError('Expected AI-identified final response')
        action = invocation_action_key(self.ref,generation,chat,source_id)
        fingerprint = sha256(text.encode()).hexdigest()
        # Revalidate the route and executor before reserving the final dispatch.
        verified = verify()
        if not verified['verified']:
            raise ValueError('Unverified invocation')
        self.library.call('automation_lease', dict(key=key,operation='renew',executor_token=token,epoch=epoch))
        with closing(self.library.accounts.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT state,ack,quote,final_hash,receipt FROM invocation_delivery '
                             'WHERE action=? AND automation=? AND epoch=?',(action,key,epoch)).fetchone()
            if not row or row[0] not in ('preparing','confirmed') or row[3] not in (None,fingerprint):
                raise ValueError('Invocation unavailable or requires reconciliation')
            state, ack, quote, _, receipt = row
            if state == 'preparing':
                db.execute("UPDATE invocation_delivery SET state='finishing',final_hash=? WHERE action=?",
                           (fingerprint,action))
        try:
            if state == 'preparing':
                receipt = (self.provider.edit(chat,ack,text) if ack else
                           self.provider.send(chat,text,source_id if verified['later_message'] else quote))
                with closing(self.library.accounts.connect()) as db, db:
                    db.execute("UPDATE invocation_delivery SET state='confirmed',receipt=? WHERE action=?", (receipt,action))
            saved = self.library.finish_invocation_action(key,self.ref,generation,chat,source_id,token,epoch,
                                                         {'receipt':receipt},checkpoint_revision,checkpoint)
            return dict(receipt=receipt,**saved)
        finally:
            self.provider.typing(chat, False)
