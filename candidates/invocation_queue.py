"""Private durable invocation deferral. No Slack, registration or permissions API.

Signals contain chat identity only, never message text. Same-chat signals coalesce
until claim; signals arriving during delivery remain pending after that snapshot.
"""
from dataclasses import dataclass
import fcntl
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import threading


class InvocationQueueError(ValueError): pass


@dataclass(frozen=True, repr=False)
class InvocationBatch:
    id: str
    chats: tuple


def _id(value):
    if type(value) is not str or re.fullmatch(r'[A-Za-z0-9_-]{1,128}',value) is None:
        raise InvocationQueueError('Invalid invocation identifier')
    return value


class InvocationQueue:
    def __init__(self,directory,account,*,initialize=False,capacity=10000,batch_capacity=100000):
        _id(account)
        if (type(initialize) is not bool or type(capacity) is not int or not 1<=capacity<=10000
                or type(batch_capacity) is not int or not 1<=batch_capacity<=100000):
            raise InvocationQueueError('Invalid invocation queue configuration')
        self.lock,self.db,self.owner=threading.RLock(),None,None
        self.capacity,self.batch_capacity=capacity,batch_capacity
        self.account=account
        try:
            path=Path(directory)
            if not path.is_absolute() or '..' in path.parts:raise ValueError()
            if initialize:path.mkdir(mode=0o700,parents=True,exist_ok=True)
            info=path.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o700:raise ValueError()
            def private(fd):
                info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_nlink!=1 or stat.S_IMODE(info.st_mode)!=0o600:raise ValueError()
            self.owner=os.open(path/'owner.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
            private(self.owner);fcntl.flock(self.owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
            database=path/'invocations.sqlite3'
            flags=os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK
            if initialize:flags|=os.O_CREAT|os.O_EXCL
            fd=os.open(database,flags,0o600)
            try:private(fd)
            finally:os.close(fd)
            self.db=sqlite3.connect(database,check_same_thread=False)
            self.db.row_factory=sqlite3.Row
            self.db.execute('PRAGMA journal_mode=DELETE');self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                if initialize:
                    self.db.execute('CREATE TABLE binding (account TEXT NOT NULL)')
                    self.db.execute('INSERT INTO binding VALUES (?)',(account,))
                    self.db.execute('CREATE TABLE chats (chat TEXT PRIMARY KEY, generation INTEGER NOT NULL, state TEXT NOT NULL, batch TEXT)')
                    self.db.execute('CREATE TABLE batches (id TEXT PRIMARY KEY, state TEXT NOT NULL)')
                    self.db.execute('CREATE TABLE items (batch TEXT NOT NULL, chat TEXT NOT NULL, generation INTEGER NOT NULL, PRIMARY KEY(batch,chat))')
                rows=self.db.execute('SELECT account FROM binding').fetchall()
                if len(rows)!=1 or rows[0]['account']!=account:raise ValueError()
                self.db.execute("UPDATE chats SET state='unknown' WHERE state='claimed'")
                self.db.execute("UPDATE batches SET state='unknown' WHERE state='claimed'")
        except Exception:
            self.close()
            raise InvocationQueueError('Invocation queue unavailable; do not dispatch') from None

    def close(self):
        with self.lock:
            if self.db is not None:self.db.close();self.db=None
            if self.owner is not None:os.close(self.owner);self.owner=None

    def accept(self,chat):
        if type(chat) is not str or len(chat)>249 or re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)',chat) is None:
            raise InvocationQueueError('Invalid invocation chat')
        with self.lock,self.db:
            row=self.db.execute('SELECT generation,state FROM chats WHERE chat=?',(chat,)).fetchone()
            if row is None:
                if self.db.execute('SELECT COUNT(*) FROM chats').fetchone()[0]>=self.capacity:
                    raise InvocationQueueError('Invocation queue capacity requires review')
                self.db.execute("INSERT INTO chats VALUES (?,1,'pending',NULL)",(chat,))
            else:
                if row['generation']>=2**63-1:raise InvocationQueueError('Invocation generation exhausted')
                state='pending' if row['state']=='delivered' else row['state']
                self.db.execute('UPDATE chats SET generation=generation+1,state=? WHERE chat=?',(state,chat))

    def claim(self,limit=200,*,batch_id=None):
        if type(limit) is not int or not 1<=limit<=200:raise InvocationQueueError('Invalid invocation batch limit')
        if batch_id is not None:_id(batch_id)
        with self.lock,self.db:
            if batch_id is not None and self.db.execute('SELECT 1 FROM batches WHERE id=?',(batch_id,)).fetchone():
                raise InvocationQueueError('Invocation batch identifier already used')
            rows=self.db.execute("SELECT chat,generation FROM chats WHERE state='pending' ORDER BY chat LIMIT ?",(limit,)).fetchall()
            if not rows:return None
            for row in rows:
                if (type(row['chat']) is not str or len(row['chat'])>249 or re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)',row['chat']) is None
                        or type(row['generation']) is not int or not 1<=row['generation']<=2**63-1):
                    raise InvocationQueueError('Invocation state requires review')
            if self.db.execute('SELECT COUNT(*) FROM batches').fetchone()[0]>=self.batch_capacity:
                raise InvocationQueueError('Invocation receipt capacity requires review')
            batch=batch_id if batch_id is not None else 'invoke_'+secrets.token_hex(16)
            self.db.execute("INSERT INTO batches VALUES (?,'claimed')",(batch,))
            for row in rows:
                self.db.execute('INSERT INTO items VALUES (?,?,?)',(batch,row['chat'],row['generation']))
                self.db.execute("UPDATE chats SET state='claimed',batch=? WHERE chat=?",(batch,row['chat']))
            return InvocationBatch(batch,tuple(row['chat'] for row in rows))

    def finish(self,batch,outcome):
        """delivered requires acknowledgement; not_sent requires no dispatch.

        Unknown is retained without an automatic replay/reconciliation operation.
        """
        _id(batch)
        if outcome not in ('delivered','not_sent','unknown'):raise InvocationQueueError('Invalid invocation outcome')
        with self.lock,self.db:
            row=self.db.execute('SELECT state FROM batches WHERE id=?',(batch,)).fetchone()
            if row is None:raise InvocationQueueError('Invocation batch unavailable')
            if row['state']==outcome:return
            if row['state']!='claimed':raise InvocationQueueError('Invocation outcome requires review')
            items=self.db.execute('SELECT * FROM items WHERE batch=?',(batch,)).fetchall()
            for item in items:
                current=self.db.execute('SELECT generation,batch FROM chats WHERE chat=?',(item['chat'],)).fetchone()
                if current is None or current['batch']!=batch:raise InvocationQueueError('Invocation binding changed')
                state=('unknown' if outcome=='unknown' else 'pending' if outcome=='not_sent' or current['generation']>item['generation'] else 'delivered')
                self.db.execute('UPDATE chats SET state=? WHERE chat=?',(state,item['chat']))
            self.db.execute('UPDATE batches SET state=? WHERE id=?',(outcome,batch))

    def counts(self):
        with self.lock:
            return dict(self.db.execute('SELECT state,COUNT(*) FROM chats GROUP BY state').fetchall())
