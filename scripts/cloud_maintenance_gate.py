"""Durable admission/drain core for a future trusted maintenance controller.

Used by optional candidate process integration, never as execution approval.
One owner process serves participants; a file lock excludes competing owners. Evidence digests record
trusted caller review, not proof that an external action or approval occurred.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import threading


class MaintenanceError(ValueError):
    pass


def _id(value):
    if type(value) is not str or re.fullmatch(r'[A-Za-z0-9_-]{1,128}',value) is None:
        raise MaintenanceError('Invalid maintenance identifier')
    return value


def _evidence(value):
    if type(value) is not str or re.fullmatch(r'[a-f0-9]{64}',value) is None:
        raise MaintenanceError('Maintenance review evidence required')
    return value


def _origin(work_id,participant,local_id):
    if participant is None and local_id is None:return
    _id(participant);_id(local_id)
    if hashlib.sha256((participant+'\0'+local_id).encode()).hexdigest()!=work_id:
        raise MaintenanceError('Maintenance ticket origin does not match')


class MaintenanceGate:
    KINDS=frozenset(('original_call','upload','download','provider','reconciliation','invocation','supervisor'))

    def __init__(self,directory,account,*,initialize=False,capacity=100000):
        _id(account)
        if type(initialize) is not bool or type(capacity) is not int or not 1<=capacity<=1000000:
            raise MaintenanceError('Invalid maintenance configuration')
        self.lock,self.db,self.owner=threading.RLock(),None,None
        self.capacity=capacity
        try:
            path=Path(directory)
            if initialize:path.mkdir(mode=0o700,parents=True,exist_ok=True)
            if path.is_symlink() or not path.is_dir() or path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077:
                raise ValueError()
            self.owner=os.open(path/'owner.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
            info=os.fstat(self.owner)
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:raise ValueError()
            fcntl.flock(self.owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
            database=path/'maintenance.sqlite3'
            flags=os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK
            if initialize:flags|=os.O_CREAT|os.O_EXCL
            fd=os.open(database,flags,0o600)
            try:
                info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_nlink!=1 or info.st_mode&0o077:raise ValueError()
            finally:os.close(fd)
            self.db=sqlite3.connect(database,check_same_thread=False)
            self.db.row_factory=sqlite3.Row
            self.db.execute('PRAGMA journal_mode=DELETE')
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                if initialize:
                    self.db.execute('CREATE TABLE gate (id INTEGER PRIMARY KEY CHECK(id=1), account TEXT NOT NULL, phase TEXT NOT NULL, owner TEXT, release_evidence TEXT)')
                    self.db.execute('CREATE TABLE work (id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL, evidence TEXT, participant TEXT, local_id TEXT)')
                    self.db.execute('CREATE TABLE cycles (id TEXT PRIMARY KEY, released INTEGER NOT NULL, evidence TEXT)')
                    self.db.execute("INSERT INTO cycles VALUES ('initial_setup',0,NULL)")
                    self.db.execute("INSERT INTO gate VALUES (1,?,'held','initial_setup',NULL)",(account,))
                gate=self.db.execute('SELECT * FROM gate WHERE id=1').fetchone()
                if gate is None or gate['account']!=account or gate['phase'] not in ('open','draining','held'):raise ValueError()
                self.account=account
                # Only new managed reservations receive a creation sequence.
                # Do not invent ordering for historical or externally admitted rows.
                self.db.execute('CREATE TABLE IF NOT EXISTS supervision_runs (sequence INTEGER PRIMARY KEY AUTOINCREMENT, work_id TEXT NOT NULL UNIQUE)')
                # Add only nullable origin metadata after verifying account
                # ownership. Historical opaque tickets must never be guessed.
                columns={row['name'] for row in self.db.execute('PRAGMA table_info(work)')}
                for name in ('participant','local_id'):
                    if name not in columns:self.db.execute('ALTER TABLE work ADD COLUMN '+name+' TEXT')
                # A lost controller cannot know whether admitted work completed.
                self.db.execute("UPDATE work SET state='unknown' WHERE state='active'")
                if self.db.execute("SELECT 1 FROM work WHERE state='unknown' LIMIT 1").fetchone() and gate['phase']=='open':
                    # Use a fresh durable cycle so stale release calls cannot match.
                    import secrets
                    recovery='restart_'+secrets.token_hex(16)
                    self.db.execute('INSERT INTO cycles VALUES (?,0,NULL)',(recovery,))
                    self.db.execute("UPDATE gate SET phase='draining',owner=? WHERE id=1",(recovery,))
        except Exception:
            self.close()
            raise MaintenanceError('Maintenance gate unavailable; admission remains closed') from None

    def close(self):
        with self.lock:
            if self.db is not None:self.db.close();self.db=None
            if self.owner is not None:os.close(self.owner);self.owner=None

    def status(self):
        with self.lock:
            gate=self.db.execute('SELECT phase,owner FROM gate WHERE id=1').fetchone()
            counts={r['state']:r['n'] for r in self.db.execute('SELECT state,count(*) AS n FROM work GROUP BY state')}
            # A kind label alone does not establish a tracked parent runtime.
            supervision=self.db.execute(
                "SELECT count(*) FROM work JOIN supervision_runs ON supervision_runs.work_id=work.id "
                "WHERE work.kind='supervisor' AND work.state='active' "
                "AND work.participant IS NULL AND work.local_id IS NULL").fetchone()[0]
            return dict(phase=gate['phase'],maintenance_id=gate['owner'],active=counts.get('active',0),supervision_active=supervision,
                unknown=counts.get('unknown',0),completed=counts.get('done',0),
                live_barrier_verified=False,execution_authorized=False)

    def admit(self,work_id,kind,*,participant=None,local_id=None):
        _id(work_id)
        _origin(work_id,participant,local_id)
        if type(kind) is not str or kind not in self.KINDS:raise MaintenanceError('Invalid maintenance work kind')
        with self.lock,self.db:
            if self.status()['phase']!='open':raise MaintenanceError('Maintenance admission closed')
            if self.db.execute('SELECT 1 FROM work WHERE id=?',(work_id,)).fetchone():raise MaintenanceError('Work identity already recorded; do not redispatch')
            if self.db.execute('SELECT count(*) FROM work').fetchone()[0]>=self.capacity:raise MaintenanceError('Maintenance record capacity reached')
            self.db.execute("INSERT INTO work (id,kind,state,evidence,participant,local_id) VALUES (?,?,'active',NULL,?,?)",
                (work_id,kind,participant,local_id))
        # Commit precedes permission for the participant to start real work.
        return work_id

    def begin_supervision(self,work_id):
        """Trusted controller reservation before launching managed dependents.

        Unlike participant admission, this is permitted while held: it records
        process responsibility, never permission to perform account operations.
        No participant IPC exposes this operation. A lost owner becomes unknown
        on reopen and must be reviewed before starting another supervision run.
        """
        _id(work_id)
        with self.lock,self.db:
            if self.db.execute("SELECT 1 FROM work WHERE kind='supervisor' AND state IN ('active','unknown') LIMIT 1").fetchone():
                raise MaintenanceError('Previous supervised runtime requires review')
            if self.db.execute('SELECT 1 FROM work WHERE id=?',(work_id,)).fetchone():
                raise MaintenanceError('Supervision identity already recorded')
            if self.db.execute('SELECT count(*) FROM work').fetchone()[0]>=self.capacity:
                raise MaintenanceError('Maintenance record capacity reached')
            self.db.execute("INSERT INTO work (id,kind,state,evidence,participant,local_id) VALUES (?,'supervisor','active',NULL,NULL,NULL)",(work_id,))
            self.db.execute('INSERT INTO supervision_runs (work_id) VALUES (?)',(work_id,))
        return work_id

    def unknown_work(self,*,limit=20,after=None):
        """Bounded trusted-local inventory, not evidence or authority to clear it.

        Cursor order is stable by retained work ID. Concurrent new unknown work
        can sort before a cursor; refresh from the start before final review.
        Origin is present only when recorded at admission; historical tickets
        remain unattributed. A local ID is not proof of a remote write outcome.
        """
        if type(limit) is not int or not 1<=limit<=100:
            raise MaintenanceError('Invalid maintenance inventory limit')
        if after is not None:_id(after)
        with self.lock:
            rows=self.db.execute("SELECT id,kind,participant,local_id FROM work WHERE state='unknown' AND id>? ORDER BY id LIMIT ?",
                (after or '',limit+1)).fetchall()
            items=[]
            for row in rows[:limit]:
                _id(row['id'])
                _origin(row['id'],row['participant'],row['local_id'])
                if row['kind'] not in self.KINDS:raise MaintenanceError('Invalid maintenance inventory state')
                value={'account':self.account,'work_id':row['id'],'kind':row['kind'],'state':'unknown'}
                if row['participant'] is not None:
                    value.update(participant=row['participant'],local_work_id=row['local_id'])
                snapshot=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
                items.append({'work_id':row['id'],'kind':row['kind'],'snapshot':snapshot,
                    'participant':row['participant'],'local_work_id':row['local_id']})
            state=self.status()
            return {'account':self.account,'phase':state['phase'],'maintenance_id':state['maintenance_id'],
                'unknown':state['unknown'],'items':items,
                'next_after':rows[limit-1]['id'] if len(rows)>limit else None,
                'execution_authorized':False}

    def supervision_work(self,*,limit=20,after=None):
        """Bounded retained runtime history, never a latest-run or exit claim.

        Done with review evidence differs from ordinary recorded completion.
        Opening the gate classifies previously active work as unknown first.
        Lexical cursors enumerate IDs, not chronological container starts.
        """
        if type(limit) is not int or not 1<=limit<=100:
            raise MaintenanceError('Invalid supervision inventory limit')
        if after is not None:_id(after)
        with self.lock:
            rows=self.db.execute("SELECT work.*, supervision_runs.sequence AS run_sequence FROM work LEFT JOIN supervision_runs ON supervision_runs.work_id=work.id WHERE kind='supervisor' AND id>? ORDER BY id LIMIT ?",
                (after or '',limit+1)).fetchall()
            items=[]
            for row in rows[:limit]:
                _id(row['id'])
                if (row['state'] not in ('active','unknown','done') or row['participant'] is not None
                        or row['local_id'] is not None):
                    raise MaintenanceError('Invalid supervision inventory state')
                if row['evidence'] is not None:
                    _evidence(row['evidence'])
                    if row['state']!='done':raise MaintenanceError('Invalid supervision review state')
                outcome=('recorded_completion' if row['evidence'] is None else 'reviewed_completion') if row['state']=='done' else row['state']
                if row['run_sequence'] is not None and (type(row['run_sequence']) is not int or row['run_sequence']<1):
                    raise MaintenanceError('Invalid supervision sequence')
                items.append(dict(work_id=row['id'],state=row['state'],outcome=outcome,
                    run_sequence=row['run_sequence'],
                    managed_identity=bool(re.fullmatch(r'runtime_[a-f0-9]{32}',row['id'])),
                    review_evidence=row['evidence']))
            state=self.status()
            return dict(account=self.account,phase=state['phase'],maintenance_id=state['maintenance_id'],
                active=state['active'],unknown=state['unknown'],items=items,
                next_after=rows[limit-1]['id'] if len(rows)>limit else None,
                chronological_order=False,container_binding_verified=False,
                live_barrier_verified=False,execution_authorized=False)

    def review_work(self,work_id):
        """Trusted-local recovery view; a completed review retains its binding.

        The snapshot describes the original unknown ticket, even after review,
        so interrupted cross-journal reconciliation can retry without guessing.
        """
        _id(work_id)
        with self.lock:
            row=self.db.execute('SELECT * FROM work WHERE id=?',(work_id,)).fetchone()
            if row is None or row['state'] not in ('unknown','done'):
                raise MaintenanceError('Maintenance review unavailable')
            _origin(work_id,row['participant'],row['local_id'])
            if row['kind'] not in self.KINDS:raise MaintenanceError('Invalid maintenance inventory state')
            value=dict(account=self.account,work_id=work_id,kind=row['kind'],state='unknown')
            if row['participant'] is not None:
                value.update(participant=row['participant'],local_work_id=row['local_id'])
            digest=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            return dict(value,state=row['state'],snapshot=digest,evidence=row['evidence'])

    def finish(self,work_id,*,unknown=False):
        _id(work_id)
        if type(unknown) is not bool:raise MaintenanceError('Invalid work outcome')
        with self.lock,self.db:
            row=self.db.execute('SELECT state FROM work WHERE id=?',(work_id,)).fetchone()
            target='unknown' if unknown else 'done'
            if row is None or row['state'] not in ('active',target):raise MaintenanceError('Work outcome requires review')
            self.db.execute('UPDATE work SET state=? WHERE id=?',(target,work_id))

    def reconcile(self,work_id,evidence_digest):
        _id(work_id);_evidence(evidence_digest)
        with self.lock,self.db:
            row=self.db.execute('SELECT state,evidence FROM work WHERE id=?',(work_id,)).fetchone()
            if row is None or not (row['state']=='unknown' or (row['state']=='done' and row['evidence']==evidence_digest)):
                raise MaintenanceError('Unresolved work review unavailable')
            self.db.execute("UPDATE work SET state='done',evidence=? WHERE id=?",(evidence_digest,work_id))

    def reconcile_supervision(self,work_id,*,expected_snapshot,evidence_digest):
        """Offline trusted review of stopped workers, never account outcomes.

        Caller must verify actual dependent/container exit and retain evidence.
        Digests bind the review; they do not establish that exit or permission.
        """
        _evidence(expected_snapshot);_evidence(evidence_digest)
        if type(work_id) is not str or re.fullmatch(r'runtime_[a-f0-9]{32}',work_id) is None:
            raise MaintenanceError('Invalid supervised runtime identity')
        with self.lock:
            state=self.status()
            if state['phase'] not in ('held','draining') or state['active']:
                raise MaintenanceError('Supervision review requires closed inactive ownership')
            ticket=self.review_work(work_id)
            if (ticket['kind']!='supervisor' or ticket.get('participant') is not None
                    or ticket.get('local_work_id') is not None or ticket['snapshot']!=expected_snapshot):
                raise MaintenanceError('Supervision review binding changed')
            record=dict(account=self.account,work_id=work_id,snapshot=expected_snapshot,
                evidence=evidence_digest,outcome='workers_stopped')
            binding=hashlib.sha256(json.dumps(record,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            self.reconcile(work_id,binding)
            return dict(account=self.account,work_id=work_id,state='reviewed_workers_stopped',
                execution_authorized=False)

    def drain(self,maintenance_id):
        _id(maintenance_id)
        with self.lock,self.db:
            state=self.status()
            if state['phase']!='open' and state['maintenance_id']!=maintenance_id:raise MaintenanceError('Maintenance already owned')
            if state['phase']=='open':
                if self.db.execute('SELECT 1 FROM cycles WHERE id=?',(maintenance_id,)).fetchone():raise MaintenanceError('Maintenance identity already used')
                if self.db.execute('SELECT count(*) FROM cycles').fetchone()[0]>=100000:raise MaintenanceError('Maintenance cycle capacity reached')
                self.db.execute('INSERT INTO cycles VALUES (?,0,NULL)',(maintenance_id,))
                self.db.execute("UPDATE gate SET phase='draining',owner=? WHERE id=1",(maintenance_id,))
        return self.status()

    def hold(self,maintenance_id):
        _id(maintenance_id)
        with self.lock,self.db:
            state=self.status()
            if state['maintenance_id']!=maintenance_id or state['phase'] not in ('draining','held') or state['active'] or state['unknown']:
                raise MaintenanceError('Maintenance work has not drained')
            self.db.execute("UPDATE gate SET phase='held' WHERE id=1")
        return self.status()

    def release_after_review(self,maintenance_id,evidence_digest):
        _id(maintenance_id);_evidence(evidence_digest)
        with self.lock,self.db:
            state=self.status()
            if state['phase']!='held' or state['maintenance_id']!=maintenance_id or state['active'] or state['unknown']:
                raise MaintenanceError('Maintenance release requires held reviewed state')
            self.db.execute("UPDATE gate SET phase='open',owner=NULL,release_evidence=? WHERE id=1",(evidence_digest,))
            self.db.execute("UPDATE cycles SET released=1,evidence=? WHERE id=?",(evidence_digest,maintenance_id))

    def release_for_supervised_restart(self,maintenance_id,evidence_digest,work_id):
        """Trusted reviewed release plus next runtime reservation in one commit.

        Records supplied review, not proof of approval. No participant RPC exposes
        this transition. A lost owner leaves the new reservation unknown on reopen.
        """
        _id(maintenance_id);_evidence(evidence_digest);_id(work_id)
        with self.lock,self.db:
            state=self.status()
            if state['phase']!='held' or state['maintenance_id']!=maintenance_id or state['active'] or state['unknown']:
                raise MaintenanceError('Supervised release requires held reviewed state')
            if self.db.execute('SELECT 1 FROM work WHERE id=?',(work_id,)).fetchone():
                raise MaintenanceError('Supervision identity already recorded')
            if self.db.execute('SELECT count(*) FROM work').fetchone()[0]>=self.capacity:
                raise MaintenanceError('Maintenance record capacity reached')
            self.db.execute("INSERT INTO work (id,kind,state,evidence,participant,local_id) VALUES (?,'supervisor','active',NULL,NULL,NULL)",(work_id,))
            self.db.execute('INSERT INTO supervision_runs (work_id) VALUES (?)',(work_id,))
            self.db.execute("UPDATE gate SET phase='open',owner=NULL,release_evidence=? WHERE id=1",(evidence_digest,))
            self.db.execute("UPDATE cycles SET released=1,evidence=? WHERE id=?",(evidence_digest,maintenance_id))
        return work_id
