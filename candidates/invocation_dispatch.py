"""Optional durable invocation dispatcher; injected registry, publisher and IPC.

No live networking, credential lookup, permissions or runtime activation here.
"""
import re
import secrets
import threading


class InvocationDispatchError(ValueError): pass


class InvocationDispatcher:
    def __init__(self,queue,account,account_label,register,publish,maintenance):
        if (getattr(queue,'account',None)!=account
                or type(account_label) is not str or re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}',account_label) is None
                or not callable(register) or not callable(publish)
                or any(not callable(getattr(maintenance,name,None)) for name in ('admit','finish'))):
            raise InvocationDispatchError('Invalid invocation dispatcher configuration')
        self.queue,self.label,self.register,self.publish,self.maintenance=queue,account_label,register,publish,maintenance
        self.lock=threading.Lock()

    def accept(self,data):
        if type(data) is not bytes or len(data)>256:return False
        try:value=data.decode('ascii')
        except UnicodeError:return False
        if re.fullmatch(r'INVOKE:[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)',value) is None:return False
        self.queue.accept(value[7:])
        return True

    def dispatch_once(self):
        with self.lock:
            if not self.queue.counts().get('pending'):return None
            ticket='invoke_'+secrets.token_hex(16)
            # Admission before claim avoids consuming retained queue receipts on
            # ordinary maintenance closure. A lost admission leaves pending data
            # untouched and any controller ticket unresolved, never dispatched.
            try:self.maintenance.admit(ticket,'invocation')
            except Exception:
                raise InvocationDispatchError('Invocation admission unavailable; pending retained') from None
            batch=None;dispatch_started=False;queue_finished=False;finish_attempted=False
            try:
                batch=self.queue.claim(batch_id=ticket)
                if batch is None:
                    finish_attempted=True;self.maintenance.finish(ticket,unknown=False)
                    return None
                labels=set()
                for chat in batch.chats:
                    alias=self.register(chat)
                    if type(alias) is not str or re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}',alias) is None:
                        raise ValueError()
                    labels.add(alias)
                text='DOT-WA-INVOKE '+self.label+' '+','.join(sorted(labels))
                dispatch_started=True
                acknowledgement=self.publish(text)
                if acknowledgement is not None and acknowledgement is not True:raise ValueError()
                self.queue.finish(ticket,'delivered');queue_finished=True
                finish_attempted=True;self.maintenance.finish(ticket,unknown=False)
                return {'state':'delivered','chats':len(batch.chats)}
            except Exception:
                if batch is not None and not queue_finished:
                    try:self.queue.finish(ticket,'unknown' if dispatch_started else 'not_sent')
                    except Exception:pass  # Claimed state cannot automatically replay.
                if not finish_attempted:
                    try:self.maintenance.finish(ticket,unknown=True)
                    except Exception:pass
                raise InvocationDispatchError('Invocation dispatch requires status review') from None

    def publish_signal(self,text):
        """Guard existing best-effort startup/activity probes; not durable invokes."""
        if (type(text) is not str or (text not in ('DOT-HA-TEST','DOT-WA-ACTIVITY')
                and re.fullmatch(r'DOT-WA-ACTIVITY [A-Z][A-Z0-9_-]{0,31}(?:,[A-Z][A-Z0-9_-]{0,31}){0,199}',text) is None)):
            raise InvocationDispatchError('Invalid non-invocation signal')
        ticket='signal_'+secrets.token_hex(16)
        try:self.maintenance.admit(ticket,'invocation')
        except Exception:
            raise InvocationDispatchError('Signal admission unavailable') from None
        unknown=True
        try:
            acknowledgement=self.publish(text)
            if acknowledgement is not None and acknowledgement is not True:raise ValueError()
            unknown=False
        except Exception:
            raise InvocationDispatchError('Signal delivery uncertain') from None
        finally:
            try:self.maintenance.finish(ticket,unknown=unknown)
            except Exception:pass  # Never turn a confirmed probe into a retry.
