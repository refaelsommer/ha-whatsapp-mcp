"""Independent read-only check of committed standby intent and maintenance consent.

Runs in the trusted operator environment, not in a WhatsApp container with a
shared journal mount. No grants, writes, table creation, lock acquisition on the
RolloutJournal object, network endpoint or credential loading. A future bounded
authenticated callback must bind this reader to the correct parent identity.
"""
from dataclasses import asdict
import fcntl
import hashlib
import math
import os
from pathlib import Path
import sqlite3
import stat
import time

from cloud_account_observation import ROLES, _hex
from cloud_rollout_executor import MaintenanceApproval
from cloud_rollout_journal import canonical, identifier


class StandbyConsentError(ValueError):
    pass


def _clock(clock):
    value=clock()
    if type(value) not in (int,float) or not math.isfinite(value) or not 0 <= value <= 253402300799:
        raise ValueError()
    return value


class StandbyConsentReader:
    MAX_DATABASE = 16*1024*1024
    MAX_SECONDS = .5

    def __init__(self, directory, approval, account, profile_digest, runtime_id,
                 *, clock=time.time, monotonic=time.monotonic):
        try:
            if (type(approval) is not MaintenanceApproval or account not in ROLES
                    or not _hex(profile_digest,64) or not _hex(runtime_id,64)
                    or not callable(clock) or not callable(monotonic)):
                raise ValueError()
            self._directory=Path(directory)
            self._approval=approval
            self._account,self._profile,self._runtime=account,profile_digest,runtime_id
            self._clock,self._monotonic=clock,monotonic
            self._owner=os.geteuid()
            self._identity=self._files()
            self._approval_document=canonical(asdict(approval))
        except Exception:
            raise StandbyConsentError('Invalid private standby consent binding') from None

    def _files(self):
        root=self._directory;info=root.lstat()
        if (not root.is_absolute() or root!=root.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
                or info.st_uid!=self._owner or stat.S_IMODE(info.st_mode)!=0o700):raise ValueError()
        identities=[(info.st_dev,info.st_ino)]
        for name in ('rollout.sqlite3','owner.lock','rollout.sqlite3-journal','rollout.sqlite3-wal','rollout.sqlite3-shm'):
            try:item=(root/name).lstat()
            except FileNotFoundError:
                if name in ('rollout.sqlite3','owner.lock'):raise
                continue
            if (not stat.S_ISREG(item.st_mode) or item.st_uid!=self._owner
                    or stat.S_IMODE(item.st_mode)!=0o600 or item.st_nlink!=1
                    or not 0 <= item.st_size <= self.MAX_DATABASE):raise ValueError()
            if name in ('rollout.sqlite3','owner.lock'):identities.append((item.st_dev,item.st_ino))
        return tuple(identities)

    def _owner_active(self):
        # A nonblocking kernel-lock probe avoids the Python dispatch lock and
        # denies an orphaned claim after its operator has closed. The future
        # RPC lifecycle must still bind this reader to the intended operator.
        fd=os.open(self._directory/'owner.lock',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        try:
            info=os.fstat(fd)
            if (info.st_dev,info.st_ino)!=self._identity[2]:return False
            try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return True
            fcntl.flock(fd,fcntl.LOCK_UN)
            return False
        finally:os.close(fd)

    def __call__(self, request):
        """Return literal False on any missing, late, changed or uncertain state.

        Only an already committed `claimed` intent can authorize initial parent
        acceptance. Accepted parent retries/status never call this authorizer.
        The result describes a checked transaction, not a reusable permission.
        """
        db=None
        try:
            approval=self._approval
            expected={'account','profile_digest','runtime_id','request_id','approval_id','plan_fingerprint'}
            if (type(request) is not dict or set(request)!=expected
                    or request['account']!=self._account or request['profile_digest']!=self._profile
                    or request['runtime_id']!=self._runtime or not identifier(request['request_id'])
                    or request['approval_id']!=approval.approval_id
                    or request['plan_fingerprint']!=approval.plan_fingerprint or not approval.enabled):
                return False
            request_id=request['request_id']
            request=canonical(request)
            started=_clock(self._monotonic);now=_clock(self._clock)
            if not approval.starts <= now < approval.expires or self._files()!=self._identity or not self._owner_active():return False
            db=sqlite3.connect((self._directory/'rollout.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=.05)
            db.row_factory=sqlite3.Row
            db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
            db.set_progress_handler(lambda: int(not 0 <= _clock(self._monotonic)-started <= self.MAX_SECONDS),100)
            db.execute('BEGIN')
            # No application lock is touched; the dispatching thread can retain
            # its lock while this connection observes the committed claim.
            row=db.execute('''SELECT b.spec,c.approval,c.actor_id,c.recorded_at,c.revoked_at,c.revoked_by,
                i.document,i.phase FROM binding b,maintenance_consents c,standby_intents i
                WHERE b.id=1 AND c.approval_id=? AND i.account=? AND i.runtime_id=? AND i.request_id=?''',
                (approval.approval_id,self._account,self._runtime,request_id)).fetchone()
            steps=db.execute('SELECT role,state FROM steps').fetchall()
            if (row is None or type(row['spec']) is not str or len(row['spec'])>65536
                    or hashlib.sha256(row['spec'].encode()).hexdigest()!=approval.plan_fingerprint
                    or row['approval']!=self._approval_document or not identifier(row['actor_id'])
                    or type(row['recorded_at']) is not int or not approval.starts <= row['recorded_at'] <= now
                    or row['revoked_at'] is not None or row['revoked_by'] is not None
                    or row['document']!=request or row['phase']!='claimed'
                    or len(steps)!=len(ROLES) or {s['role'] for s in steps}!=set(ROLES)
                    or any(s['state'] not in ('pending','verify','verified') for s in steps)):
                return False
            end=_clock(self._clock)
            return bool(now <= end < approval.expires
                and 0 <= _clock(self._monotonic)-started <= self.MAX_SECONDS
                and self._files()==self._identity and self._owner_active())
        except Exception:
            return False
        finally:
            if db is not None:db.close()
