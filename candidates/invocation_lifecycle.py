"""Optional owner for a configured durable publisher; no automatic startup.

Caller supplies this object as invocation_factory and its stop event to the
publisher loop. Stop/join the loop before process unload; close guards storage
against late callbacks even while a socket receive is unwinding.
"""
import math
import re
import threading
import time

from cloud_maintenance_config import load_participants
from invocation_dispatch import InvocationDispatcher, InvocationDispatchError
from invocation_queue import InvocationQueue


class InvocationPublisherOwner:
    def __init__(self,queue_directory,maintenance_directory,account,account_label):
        if type(account_label) is not str or re.fullmatch(r'[A-Z][A-Z0-9_-]{0,31}',account_label) is None:
            raise InvocationDispatchError('Invalid publisher account label')
        self.condition=threading.Condition(threading.RLock())
        self.stop=threading.Event()
        self.active=0;self.closing=False;self.closed=False;self.bound=False
        self.queue=None;self.dispatcher=None
        self.account,self.label=account,account_label
        # Requested missing/invalid config never falls back or initializes state.
        clients=load_participants(maintenance_directory,account,('invocation',))
        self.participant=clients['invocation']
        self.queue=InvocationQueue(queue_directory,account)

    def __call__(self,registry,account_label,publish):
        with self.condition:
            if self.closing or self.bound or account_label!=self.label:
                raise InvocationDispatchError('Publisher binding unavailable')
            self.bound=True
            self.dispatcher=InvocationDispatcher(self.queue,self.account,self.label,
                registry.register,publish,self.participant)
            return self

    def _call(self,name,*args):
        with self.condition:
            if self.closing or self.dispatcher is None:
                raise InvocationDispatchError('Publisher is stopping or unbound')
            self.active+=1
        try:return getattr(self.dispatcher,name)(*args)
        finally:
            with self.condition:
                self.active-=1
                self.condition.notify_all()

    def accept(self,data):return self._call('accept',data)
    def dispatch_once(self):return self._call('dispatch_once')
    def publish_signal(self,text):return self._call('publish_signal',text)

    def close(self,timeout=30):
        if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<=timeout<=60:
            raise InvocationDispatchError('Invalid publisher drain timeout')
        deadline=time.monotonic()+timeout
        with self.condition:
            self.closing=True;self.stop.set()
            while self.active:
                remaining=deadline-time.monotonic()
                if remaining<=0:return False
                self.condition.wait(remaining)
            if not self.closed:
                if self.queue is not None:self.queue.close()
                self.closed=True
            return True
