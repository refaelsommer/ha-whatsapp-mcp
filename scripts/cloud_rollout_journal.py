"""Durable three-app coordination core, without an HA adapter or live execution.

The trusted future executor must check owner approval and fresh observations
before claiming an operation. A claim commits BEFORE calling Supervisor. Lost
responses never make an operation eligible for a second submission.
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

from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_plan import plan


class RolloutError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) is not None


def rollout_spec(snapshot, bindings, platform):
    """Pure reviewed plan binding; no storage, approval or live observation."""
    proposal = plan(snapshot)
    if proposal['result'] != 'plan_prepared' or platform not in ('arm64', 'amd64'):
        raise RolloutError('Rollout plan unavailable')
    if type(bindings) is not dict or set(bindings) != set(COMPONENTS):
        raise RolloutError('Invalid rollout bindings')
    for binding in bindings.values():
        if (type(binding) is not dict or set(binding) != {'slug', 'configuration_digest'}
                or not identifier(binding['slug']) or type(binding['configuration_digest']) is not str
                or re.fullmatch(r'[a-f0-9]{64}', binding['configuration_digest']) is None):
            raise RolloutError('Invalid rollout bindings')
    if len({v['slug'] for v in bindings.values()}) != len(COMPONENTS):
        raise RolloutError('Duplicate rollout binding')
    catalog = json.loads(CATALOG.read_text())
    spec = json.loads(canonical(dict(snapshot=snapshot, bindings=bindings, platform=platform, steps=proposal['steps'])))
    expected = {}
    for step in spec['steps']:
        role = step['component']
        old = spec['snapshot']['components'][role]['installed_version']
        prior = next((b['components'][role] for b in catalog['bundles'] if b['components'][role]['version'] == old), None)
        expected[role] = dict(
            before=None if prior is None else dict(version=old, revision=prior['revision'], manifest_digest=prior['platforms'][platform]),
            after=dict(version=step['target_version'], revision=step['target_revision'], manifest_digest=step['target_platforms'][platform]))
    spec['expected'] = expected
    return spec


def validate_saved_steps(rows):
    """Reject lost/ambiguous durable operations before reopening or inspection."""
    if len(rows)!=len(COMPONENTS) or {r[0] for r in rows}!=set(COMPONENTS):raise RolloutError('Incomplete saved rollout')
    for role,state,job in rows:
        if state not in ('pending','claimed','unknown','waiting','verify','verified','failed'):raise RolloutError('Invalid saved rollout state')
        if job is not None and not identifier(job):raise RolloutError('Invalid saved operation')
        if state in ('waiting','failed') and job is None:raise RolloutError('Missing saved operation')
        if state in ('pending','claimed','unknown') and job is not None:raise RolloutError('Conflicting saved operation')


class RolloutJournal:
    def __init__(self, directory, snapshot, bindings, platform):
        self.lock, self.owner, self.db = threading.RLock(), None, None
        self.spec = rollout_spec(snapshot, bindings, platform)
        self.expected = self.spec['expected']
        encoded = canonical(self.spec)
        self.fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
        path = Path(directory)
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            root = path.lstat()
            if (not stat.S_ISDIR(root.st_mode) or root.st_uid != os.geteuid()
                    or stat.S_IMODE(root.st_mode) != 0o700): raise ValueError()
            def private(info):
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                        or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1): raise ValueError()
            # Validate recovery sidecars before SQLite can follow or mutate them.
            # Never repair permissions on storage that may belong to another use.
            for name in ('owner.lock','rollout.sqlite3','rollout.sqlite3-journal',
                         'rollout.sqlite3-wal','rollout.sqlite3-shm'):
                try: info = (path/name).lstat()
                except FileNotFoundError: continue
                private(info)
            flags=os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK
            try:
                self.owner=os.open(path/'owner.lock',flags|os.O_CREAT|os.O_EXCL,0o600);new_owner=True
            except FileExistsError:
                self.owner=os.open(path/'owner.lock',flags);new_owner=False
            private(os.fstat(self.owner))
            fcntl.flock(self.owner, fcntl.LOCK_EX|fcntl.LOCK_NB)
            database = path/'rollout.sqlite3'
            if not new_owner:
                # A retained ownership record with a missing database is lost
                # history, not a request to create a new rollout.
                fd=os.open(database,flags);existing_data=True
            else:
                try:
                    fd=os.open(database,flags|os.O_CREAT|os.O_EXCL,0o600);existing_data=False
                except FileExistsError:
                    fd=os.open(database,flags);existing_data=True
            try:
                info=os.fstat(fd);private(info)
                if existing_data and info.st_size<100:raise ValueError()
            finally: os.close(fd)
            self.db = sqlite3.connect(database, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.execute('PRAGMA journal_mode=DELETE')
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                if existing_data:
                    tables=self.db.execute("SELECT name,type FROM sqlite_schema WHERE name IN ('binding','steps') ORDER BY name").fetchall()
                    if [tuple(r) for r in tables]!=[('binding','table'),('steps','table')]:raise ValueError()
                self.db.execute('CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY CHECK(id=1), spec TEXT NOT NULL)')
                saved=self.db.execute('SELECT id,spec FROM binding').fetchmany(2)
                if existing_data and (len(saved)!=1 or saved[0]['id']!=1):raise ValueError()
                old=saved[0] if saved else None
                if old is not None:
                    if old['spec'] != encoded:raise ValueError()
                    # A saved binding must retain every component's durable
                    # operation state. Do not recreate a lost steps table and
                    # or silently reset lost operations to a fresh sequence.
                    validate_saved_steps(self.db.execute('SELECT role,state,job FROM steps').fetchmany(len(COMPONENTS)+1))
                self.db.execute('CREATE TABLE IF NOT EXISTS steps (role TEXT PRIMARY KEY, state TEXT NOT NULL, job TEXT UNIQUE)')
                self.db.execute('CREATE TABLE IF NOT EXISTS reconciliations (role TEXT PRIMARY KEY, observed_at INTEGER NOT NULL, approval_id TEXT NOT NULL, recovery_reference TEXT NOT NULL, evidence_digest TEXT NOT NULL)')
                if old is None:
                    self.db.execute('INSERT INTO binding VALUES (1,?)', (encoded,))
                    self.db.executemany('INSERT INTO steps VALUES (?, ?, NULL)', [(role, 'pending') for role in COMPONENTS])
                self.db.execute("UPDATE steps SET state='unknown' WHERE state='claimed'")
        except Exception:
            self.close()
            raise RolloutError('Rollout journal unavailable or bound to another plan') from None

    def close(self):
        with self.lock:
            if self.db is not None: self.db.close(); self.db = None
            if self.owner is not None: os.close(self.owner); self.owner = None

    def _row(self, role):
        if role not in COMPONENTS: raise RolloutError('Invalid component')
        return self.db.execute('SELECT * FROM steps WHERE role=?', (role,)).fetchone()

    def _current(self, role):
        row = self._row(role)
        for previous in COMPONENTS[:COMPONENTS.index(role)]:
            if self._row(previous)['state'] != 'verified':
                raise RolloutError('Earlier component not verified')
        return row

    def _observation(self, role, observation, *, after):
        base = {'slug', 'configuration_digest', 'artifact', 'store_version', 'available'}
        if type(observation) is not dict:
            raise RolloutError('Invalid rollout observation')
        held=set(observation)==base|{'readiness_mode','maintenance_ready'}
        if held:
            if observation['readiness_mode']!='maintenance_held' or observation['maintenance_ready'] is not True:
                raise RolloutError('Maintenance readiness unverified')
        elif set(observation)!=base|{'healthy'} or type(observation['healthy']) is not bool:
            raise RolloutError('Invalid rollout observation')
        binding = self.spec['bindings'][role]
        if (any(observation[k] != binding[k] for k in binding)
                or type(observation['available']) is not bool
                or observation['artifact'] != self.expected[role]['after' if after else 'before']):
            raise RolloutError('Rollout observation mismatch')
        if after:
            if not held and not observation['healthy']: raise RolloutError('Component health unverified')
        elif observation['store_version'] != self.expected[role]['after']['version'] or not observation['available']:
            raise RolloutError('Store offer changed or unavailable')

    def claim(self, role, observation):
        """Journal intent only. Caller must separately authorize actual execution."""
        with self.lock, self.db:
            row = self._current(role)
            step = self.spec['steps'][COMPONENTS.index(role)]
            if row['state'] != 'pending' or step['proposed_action'] == 'verify_existing':
                raise RolloutError('Operation cannot be submitted')
            self._observation(role, observation, after=False)
            self.db.execute("UPDATE steps SET state='claimed' WHERE role=?", (role,))
        return dict(component=role, action=step['proposed_action'], execution_authorized=False)

    def record_job(self, role, job):
        if not identifier(job): raise RolloutError('Invalid operation identifier')
        with self.lock, self.db:
            row = self._current(role)
            if row['job'] == job and row['state'] in ('waiting', 'verify', 'verified', 'failed'): return
            if row['state'] != 'claimed' or self.db.execute('SELECT 1 FROM steps WHERE job=?', (job,)).fetchone():
                raise RolloutError('Operation receipt conflict')
            self.db.execute("UPDATE steps SET state='waiting', job=? WHERE role=?", (job, role))

    def record_unknown(self, role):
        with self.lock, self.db:
            row = self._current(role)
            if row['state'] == 'unknown': return
            if row['state'] != 'claimed': raise RolloutError('Operation is not awaiting receipt')
            self.db.execute("UPDATE steps SET state='unknown' WHERE role=?", (role,))

    def record_result(self, role, job, outcome):
        if outcome not in ('running', 'succeeded', 'failed'): raise RolloutError('Invalid operation result')
        with self.lock, self.db:
            row = self._current(role)
            if row['job'] is None or row['job'] != job: raise RolloutError('Operation receipt mismatch')
            target = {'running':'waiting', 'succeeded':'verify', 'failed':'failed'}[outcome]
            if row['state'] == target or (row['state'] == 'verified' and outcome == 'succeeded'): return
            if row['state'] != 'waiting': raise RolloutError('Operation result conflict')
            self.db.execute('UPDATE steps SET state=? WHERE role=?', (target, role))

    def verify(self, role, observation):
        with self.lock, self.db:
            row = self._current(role)
            action = self.spec['steps'][COMPONENTS.index(role)]['proposed_action']
            if row['state'] not in ('verify', 'verified') and not (row['state'] == 'pending' and action == 'verify_existing'):
                raise RolloutError('Operation completion unverified')
            self._observation(role, observation, after=True)
            self.db.execute("UPDATE steps SET state='verified' WHERE role=?", (role,))

    def reconcile_observed_target(self, role, observation, *, observed_at, approval_id, recovery_reference):
        """Record verified target state after a lost receipt, never enable resend.

        Trusted coordinator must enforce active consent and recovery/quiescence.
        This is observation evidence, not a recovered Supervisor job receipt.
        """
        if (type(observed_at) is not int or not 0 <= observed_at <= 253402300799
                or not identifier(approval_id) or not identifier(recovery_reference)):
            raise RolloutError('Invalid reconciliation evidence')
        with self.lock, self.db:
            row = self._current(role)
            if row['state'] != 'unknown' or row['job'] is not None:
                raise RolloutError('Operation is not awaiting reconciliation')
            self._observation(role, observation, after=True)
            digest = hashlib.sha256(canonical(observation).encode()).hexdigest()
            self.db.execute('INSERT INTO reconciliations VALUES (?,?,?,?,?)',
                            (role, observed_at, approval_id, recovery_reference, digest))
            self.db.execute("UPDATE steps SET state='verify' WHERE role=?", (role,))

    def status(self):
        with self.lock:
            rows = [dict(self._row(role)) for role in COMPONENTS]
            evidence = [dict(row) for row in self.db.execute('SELECT * FROM reconciliations ORDER BY role')]
            return dict(plan_fingerprint=self.fingerprint, components=rows, reconciliations=evidence,
                        installation_observations_complete=all(row['state']=='verified' for row in rows),
                        execution_authorized=False, cloud_acceptance_verified=False)
