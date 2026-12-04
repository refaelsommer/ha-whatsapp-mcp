"""Private durable invocation deferral. No Slack, registration or permissions API.

Signals contain chat identity only, never message text. Same-chat signals coalesce
until claim; signals arriving during delivery remain pending after that snapshot.
"""
from dataclasses import dataclass
import fcntl
import hashlib
import json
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
                # Additive audit-table migration after account validation. Never
                # clears existing pending, claimed or unknown work.
                self.db.execute('CREATE TABLE IF NOT EXISTS reviews (batch TEXT PRIMARY KEY, outcome TEXT NOT NULL, evidence TEXT NOT NULL, snapshot TEXT NOT NULL)')
                self.db.execute('CREATE TABLE IF NOT EXISTS recovery_requests (id TEXT PRIMARY KEY, batch TEXT NOT NULL, packet TEXT NOT NULL)')
                self.db.execute('CREATE INDEX IF NOT EXISTS recovery_requests_batch ON recovery_requests(batch,id)')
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

    def _recovery_packet(self,packet):
        required={'account','work_id','batch_id','outcome','maintenance_snapshot','queue_snapshot','evidence'}
        if (type(packet) is not dict or set(packet) not in (required,required|{'source'})
                or packet['account']!=self.account or packet['outcome'] not in ('delivered','not_sent')
                or ('source' in packet and packet['source']!='terminal_receipt')):
            raise InvocationQueueError('Invalid invocation recovery request')
        _id(packet['batch_id'])
        for key in ('work_id','maintenance_snapshot','queue_snapshot','evidence'):
            if type(packet[key]) is not str or re.fullmatch(r'[a-f0-9]{64}',packet[key]) is None:
                raise InvocationQueueError('Invalid invocation recovery request')
        raw=json.dumps(packet,sort_keys=True,separators=(',',':'))
        return hashlib.sha256(raw.encode()).hexdigest(),raw

    def remember_recovery_request(self,packet):
        """Persist exact review inputs before either outcome journal changes.

        Multiple immutable proposals may exist after a stale observation. A
        stored proposal is not an applied review, outcome proof or permission.
        """
        request,raw=self._recovery_packet(packet)
        with self.lock,self.db:
            previous=self.db.execute('SELECT batch,packet FROM recovery_requests WHERE id=?',(request,)).fetchone()
            if previous is not None:
                if previous['packet']!=raw or previous['batch']!=packet['batch_id']:
                    raise InvocationQueueError('Recovery request integrity mismatch')
                return request
            if self.db.execute('SELECT count(*) FROM recovery_requests').fetchone()[0]>=self.batch_capacity:
                raise InvocationQueueError('Recovery request capacity requires review')
            self.db.execute('INSERT INTO recovery_requests VALUES (?,?,?)',(request,packet['batch_id'],raw))
        return request

    def recovery_request(self,request):
        """Load an exact retained proposal, never invent inputs for old reviews."""
        if type(request) is not str or re.fullmatch(r'[a-f0-9]{64}',request) is None:
            raise InvocationQueueError('Invalid invocation recovery request')
        with self.lock:
            row=self.db.execute('SELECT batch,packet FROM recovery_requests WHERE id=?',(request,)).fetchone()
            if row is None:raise InvocationQueueError('Invocation recovery request unavailable')
            try:
                if type(row['packet']) is not str or len(row['packet'])>2048:raise ValueError()
                packet=json.loads(row['packet']);actual,raw=self._recovery_packet(packet)
                if actual!=request or raw!=row['packet'] or packet['batch_id']!=row['batch']:raise ValueError()
            except (ValueError,TypeError,KeyError,RecursionError):
                raise InvocationQueueError('Invocation recovery request integrity mismatch') from None
            return packet

    def saved_recovery_requests(self,batch,*,limit=20,after=None):
        """Find proposals saved before an interrupted outcome commit; no replay."""
        _id(batch)
        if type(limit) is not int or not 1<=limit<=100:
            raise InvocationQueueError('Invalid recovery request page limit')
        if after is not None and (type(after) is not str or re.fullmatch(r'[a-f0-9]{64}',after) is None):
            raise InvocationQueueError('Invalid recovery request cursor')
        with self.lock:
            rows=self.db.execute('SELECT id FROM recovery_requests WHERE batch=? AND id>? ORDER BY id LIMIT ?',
                (batch,after or '',limit+1)).fetchall()
            items=[]
            for row in rows[:limit]:
                packet=self.recovery_request(row['id'])
                items.append(dict(request_id=row['id'],outcome=packet['outcome'],queue_snapshot=packet['queue_snapshot']))
            return dict(items=items,next_cursor=rows[limit-1]['id'] if len(rows)>limit else None)

    def recovery_observation(self,batch):
        """Bounded operator observation; absence alone never proves no dispatch."""
        _id(batch)
        with self.lock:
            row=self.db.execute('SELECT state FROM batches WHERE id=?',(batch,)).fetchone()
            if row is None:
                return dict(account=self.account,batch=batch,state='not_found',review_mode=None)
            review=self.db.execute('SELECT outcome,evidence,snapshot FROM reviews WHERE batch=?',(batch,)).fetchone()
            if review is not None:
                if (review['outcome'] not in ('delivered','not_sent')
                        or row['state'] not in (review['outcome'],'reviewed_'+review['outcome'])
                        or any(type(review[key]) is not str or re.fullmatch(r'[a-f0-9]{64}',review[key]) is None
                               for key in ('evidence','snapshot'))):
                    raise InvocationQueueError('Invalid recorded invocation review')
                request=None
                if self.db.execute('SELECT 1 FROM recovery_requests WHERE id=?',(review['evidence'],)).fetchone():
                    self.recovery_request(review['evidence']);request=review['evidence']
                return dict(account=self.account,batch=batch,state='review_recorded',review_mode='retry_original',
                    outcome=review['outcome'],evidence=review['evidence'],snapshot=review['snapshot'],request_id=request)
            if row['state']=='unknown':return dict(self.review_snapshot(batch),review_mode='unknown')
            if row['state'] in ('delivered','not_sent'):
                return dict(self.terminal_snapshot(batch),review_mode='recorded')
            if row['state']=='claimed':
                return dict(account=self.account,batch=batch,state='claimed',review_mode=None)
            raise InvocationQueueError('Invalid invocation recovery state')

    def _unknown_snapshot(self,batch):
        row=self.db.execute('SELECT state FROM batches WHERE id=?',(batch,)).fetchone()
        if row is None or row['state']!='unknown':raise InvocationQueueError('Unknown invocation batch required')
        rows=self.db.execute('SELECT i.chat,i.generation AS claimed,c.generation AS current,c.batch,c.state FROM items i LEFT JOIN chats c ON c.chat=i.chat WHERE i.batch=? ORDER BY i.chat',(batch,)).fetchall()
        if not 1<=len(rows)<=200:raise InvocationQueueError('Invocation review binding changed')
        for row in rows:
            if (row['batch']!=batch or row['state']!='unknown' or type(row['claimed']) is not int
                    or type(row['current']) is not int or not 1<=row['claimed']<=row['current']<=2**63-1):
                raise InvocationQueueError('Invocation review binding changed')
        private=dict(account=self.account,batch=batch,items=[dict(row) for row in rows])
        digest=hashlib.sha256(json.dumps(private,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        return rows,digest

    def review_snapshot(self,batch):
        """Internal read-only review metadata; no chat identifiers or contents."""
        _id(batch)
        with self.lock:
            rows,digest=self._unknown_snapshot(batch)
            return dict(account=self.account,batch=batch,state='unknown',chats=len(rows),
                chats_with_new_arrivals=sum(row['current']>row['claimed'] for row in rows),snapshot=digest)

    def terminal_snapshot(self,batch):
        """Retained delivery/no-dispatch receipt, independent of later batches.

        This is local acknowledgement evidence, not proof that Dot ran. No chat
        identifiers are returned, and current pending/claimed work is untouched.
        """
        _id(batch)
        with self.lock:
            row=self.db.execute('SELECT state FROM batches WHERE id=?',(batch,)).fetchone()
            if row is None or row['state'] not in ('delivered','not_sent'):
                raise InvocationQueueError('Terminal invocation receipt required')
            items=self.db.execute('SELECT chat,generation FROM items WHERE batch=? ORDER BY chat',(batch,)).fetchall()
            if not 1<=len(items)<=200:raise InvocationQueueError('Invalid terminal invocation receipt')
            for item in items:
                if (type(item['chat']) is not str or len(item['chat'])>249
                        or re.fullmatch(r'[0-9]+(?:-[0-9]+)?@(s\.whatsapp\.net|g\.us)',item['chat']) is None
                        or type(item['generation']) is not int or not 1<=item['generation']<=2**63-1):
                    raise InvocationQueueError('Invalid terminal invocation receipt')
            value=dict(account=self.account,batch=batch,state=row['state'],items=[dict(item) for item in items])
            digest=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            return dict(account=self.account,batch=batch,state=row['state'],chats=len(items),snapshot=digest)

    def record_terminal_review(self,batch,outcome,*,evidence_digest,expected_snapshot):
        """Audit a terminal receipt without changing any delivery/queue state."""
        _id(batch)
        if (outcome not in ('delivered','not_sent') or any(type(value) is not str
                or re.fullmatch(r'[a-f0-9]{64}',value) is None for value in (evidence_digest,expected_snapshot))):
            raise InvocationQueueError('Explicit invocation review evidence required')
        with self.lock,self.db:
            receipt=self.terminal_snapshot(batch)
            if receipt['state']!=outcome or receipt['snapshot']!=expected_snapshot:
                raise InvocationQueueError('Terminal invocation review binding changed')
            previous=self.db.execute('SELECT outcome,evidence,snapshot FROM reviews WHERE batch=?',(batch,)).fetchone()
            if previous is not None:
                if tuple(previous)!=(outcome,evidence_digest,expected_snapshot):
                    raise InvocationQueueError('Invocation review conflicts with recorded outcome')
                return
            self.db.execute('INSERT INTO reviews VALUES (?,?,?,?)',(batch,outcome,evidence_digest,expected_snapshot))

    def resolve_unknown(self,batch,outcome,*,evidence_digest,expected_snapshot):
        """Trusted operator review only; hashes record review, not proof of Slack.

        No public tool/automatic caller is provided. Never replays a batch here.
        """
        _id(batch)
        if (outcome not in ('delivered','not_sent') or any(type(value) is not str
                or re.fullmatch(r'[a-f0-9]{64}',value) is None for value in (evidence_digest,expected_snapshot))):
            raise InvocationQueueError('Explicit invocation review evidence required')
        with self.lock,self.db:
            previous=self.db.execute('SELECT outcome,evidence,snapshot FROM reviews WHERE batch=?',(batch,)).fetchone()
            if previous is not None:
                if tuple(previous)!=(outcome,evidence_digest,expected_snapshot):
                    raise InvocationQueueError('Invocation review conflicts with recorded outcome')
                return
            rows,digest=self._unknown_snapshot(batch)
            if digest!=expected_snapshot:raise InvocationQueueError('Invocation review snapshot changed')
            for row in rows:
                state='pending' if outcome=='not_sent' or row['current']>row['claimed'] else 'delivered'
                self.db.execute('UPDATE chats SET state=? WHERE chat=?',(state,row['chat']))
            self.db.execute('INSERT INTO reviews VALUES (?,?,?,?)',(batch,outcome,evidence_digest,expected_snapshot))
            self.db.execute('UPDATE batches SET state=? WHERE id=?',('reviewed_'+outcome,batch))

    def unknown_batches(self,*,limit=20,after=None):
        """Bounded private operator inventory; exposes no JIDs, text or tokens."""
        if type(limit) is not int or not 1<=limit<=100:raise InvocationQueueError('Invalid review page limit')
        if after is not None:_id(after)
        with self.lock:
            rows=self.db.execute("SELECT id FROM batches WHERE state='unknown' AND id>? ORDER BY id LIMIT ?",(after or '',limit+1)).fetchall()
            page=rows[:limit]
            return dict(batches=[self.review_snapshot(row['id']) for row in page],
                next_cursor=page[-1]['id'] if len(rows)>limit else None)
