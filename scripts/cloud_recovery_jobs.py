"""Memory-only private recovery jobs; no listener, credential handling or grant.

One collector runs per owner. Result expiry is autonomous; shutdown owns worker
and timer threads through completion. These read-only jobs are not durable sends.
"""
from cloud_directory_metadata import directory_facts, verify_file_parents

import copy
import json
import math
import secrets
import threading
import time
from cloud_account_observation import _decode,_hex
from cloud_account_recovery import AccountRecoverySource


class RecoveryJobsError(ValueError):
    pass


class RecoveryJobs:
    def __init__(self,source,*,ttl=300,capacity=16):
        if (type(source) is not AccountRecoverySource or type(ttl) not in (int,float)
                or not math.isfinite(ttl) or not .01<=ttl<=300
                or type(capacity) is not int or not 1<=capacity<=16):
            raise RecoveryJobsError('Invalid recovery job owner')
        self._source,self._ttl,self._capacity=source,ttl,capacity
        self._lock=threading.RLock();self._jobs={};self._keys={}
        self._threads=[];self._timers=[];self._active=None;self._closed=False

    def _expire(self,job_id):
        with self._lock:
            record=self._jobs.pop(job_id,None)
            if record is None:return
            self._keys.pop(record['request_key'],None)
            record['stop'].set();record['result']=None;record['state']='expired'
            record['timer'].cancel()

    def _prune(self):
        for job_id,record in list(self._jobs.items()):
            if time.monotonic()>=record['expires']:self._expire(job_id)
        self._threads=[t for t in self._threads if t.is_alive()]
        self._timers=[t for t in self._timers if t.is_alive()]

    def _record(self,job_id):
        if self._closed or not _hex(job_id,32):raise ValueError()
        self._prune()
        record=self._jobs.get(job_id)
        if record is None:raise ValueError()
        return record

    def begin(self,request_key,maintenance_cycle_digest):
        try:
            with self._lock:
                if self._closed or not _hex(request_key,32) or not _hex(maintenance_cycle_digest,64):raise ValueError()
                self._prune()
                if request_key in self._keys:
                    job_id=self._keys[request_key];record=self._jobs[job_id]
                    if record['cycle']!=maintenance_cycle_digest:raise ValueError()
                    return dict(job_id=job_id,state=record['state'])
                if len(self._jobs)>=self._capacity or (self._active is not None and self._active.is_alive()):raise ValueError()
                job_id=secrets.token_hex(16)
                if job_id in self._jobs:raise ValueError()
                stop=threading.Event()
                record=dict(request_key=request_key,cycle=maintenance_cycle_digest,state='running',result=None,
                            stop=stop,expires=time.monotonic()+self._ttl)
                timer=threading.Timer(self._ttl,self._expire,args=(job_id,));timer.daemon=True
                record['timer']=timer;self._jobs[job_id]=record;self._keys[request_key]=job_id
                def run():
                    value=None
                    try:
                        started=time.time()
                        value=_decode(json.dumps(self._source(stop=stop),allow_nan=False).encode())
                        fields={'account','profile_digest','maintenance_cycle_digest','observed_at','required_files','required_directories',
                                'regular_file_coverage_verified','inventory_digest','stable_across_reads','inventory_complete','recovery_verified','execution_authorized'}
                        if (type(value) is not dict or set(value)!=fields
                                or type(value['observed_at']) is not int or not int(started)<=value['observed_at']<=time.time()
                                or value.get('account')!=self._source._account
                                or value.get('profile_digest')!=self._source._catalog['profile_digest']
                                or value.get('regular_file_coverage_verified') is not True
                                or value.get('inventory_digest')!=self._source._catalog['inventory_digest']
                                or value.get('maintenance_cycle_digest')!=record['cycle']
                                or value.get('stable_across_reads') is not True
                                or any(value.get(k) is not False for k in ('inventory_complete','recovery_verified','execution_authorized'))):raise ValueError()
                        inventory=self._source._catalog['inventory'];facts=value['required_files']
                        directories=directory_facts(value['required_directories'])
                        verify_file_parents(facts,directories)
                        if type(facts) is not dict or set(facts)!={'data/'+p for p in inventory}:raise ValueError()
                        total=0
                        for path,fact in facts.items():
                            if type(fact) is not dict:raise ValueError()
                            if set(fact)=={'absent'}:
                                if fact['absent'] is not True or inventory[path[5:]]['optional'] is not True:raise ValueError()
                            else:
                                if (set(fact)!={'size','sha256'} or type(fact['size']) is not int
                                        or not 0<=fact['size']<=4_000_000_000 or not _hex(fact['sha256'],64)):raise ValueError()
                                total+=fact['size']
                        if total>4_000_000_000:raise ValueError()
                        with self._lock:
                            if (not self._closed and not stop.is_set() and self._jobs.get(job_id) is record
                                    and time.monotonic()<record['expires']):
                                record['result']=value;record['state']='ready'
                    except BaseException:
                        with self._lock:
                            if self._jobs.get(job_id) is record and not stop.is_set():record['state']='failed'
                    finally:value=None
                thread=threading.Thread(target=run,daemon=True);self._active=thread
                try:
                    timer.start();self._timers.append(timer)
                    thread.start();self._threads.append(thread)
                except Exception:
                    stop.set();timer.cancel();record['state']='failed'
                    raise
                return dict(job_id=job_id,state='running')
        except Exception:
            raise RecoveryJobsError('Recovery collection unavailable; inspect the existing job') from None

    def status(self,job_id):
        try:
            with self._lock:return dict(job_id=job_id,state=self._record(job_id)['state'])
        except Exception:raise RecoveryJobsError('Recovery job unavailable') from None

    def result(self,job_id):
        try:
            with self._lock:
                record=self._record(job_id)
                if record['state']!='ready' or record['result'] is None:raise ValueError()
                return copy.deepcopy(record['result'])
        except Exception:raise RecoveryJobsError('Recovery result unavailable') from None

    def release(self,job_id):
        try:
            with self._lock:
                record=self._record(job_id);record['stop'].set();record['result']=None;record['state']='released'
                return dict(job_id=job_id,state='released')
        except Exception:raise RecoveryJobsError('Recovery job unavailable') from None

    def close(self,timeout=4):
        if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<timeout<=5:
            raise RecoveryJobsError('Invalid recovery shutdown bound')
        with self._lock:
            self._closed=True
            for record in self._jobs.values():record['stop'].set();record['result']=None
            timers=list(self._timers);threads=list(self._threads)
            for timer in timers:timer.cancel()
        deadline=time.monotonic()+timeout
        for thread in timers+threads:thread.join(max(0,deadline-time.monotonic()))
        if any(thread.is_alive() for thread in timers+threads):
            raise RecoveryJobsError('Recovery collection still running; ownership retained')
        with self._lock:
            self._jobs.clear();self._keys.clear();self._threads.clear();self._timers.clear();self._active=None
