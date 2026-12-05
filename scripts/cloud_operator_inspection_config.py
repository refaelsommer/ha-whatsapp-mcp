"""Reconstruct inspection providers from trusted installer configuration.

Explicit private provisioning only; no discovery, live requests, approval
reconstruction or auto-setup.
Config-entry/browser arguments must never supply this private configuration.
"""
import copy
import hashlib
import json
import re
from pathlib import Path

from cloud_artifact_check import CATALOG, COMPONENTS, unique_pairs
from cloud_account_observation import _hex, _decode
from cloud_installation_inspection import RemoteInstallationInspection
from cloud_rollout_journal import identifier, rollout_spec, canonical
from cloud_maintenance_provision import _write, _sync
from cloud_observation_service import _private_directory, _private_file

FIELDS = {'observation_directory','supervisor_directory','docker_directory',
          'docker_reviewed','health_directory','health_urls','expected_profiles',
          'expected_bundles','repositories'}


def _review(configuration, snapshot, bindings, platform):
    config,saved,bound=copy.deepcopy((configuration,snapshot,bindings))
    rollout_spec(saved,bound,platform)
    if type(config) is not dict or set(config)!=FIELDS:raise ValueError()
    for key in ('observation_directory','supervisor_directory','docker_directory','health_directory'):
        if type(config[key]) is not str or not Path(config[key]).is_absolute():raise ValueError()
    for key in ('expected_profiles','expected_bundles','repositories'):
        if type(config[key]) is not dict or set(config[key])!=set(COMPONENTS):raise ValueError()
    if any(not _hex(v,64) for v in config['expected_profiles'].values()):raise ValueError()
    if any(not identifier(v) for v in config['repositories'].values()):raise ValueError()
    catalog=json.loads(CATALOG.read_text(),object_pairs_hook=unique_pairs)
    bundles={b['id']:b for b in catalog['bundles']}
    docker=config['docker_reviewed']
    if (type(docker) is not dict
            or set(docker)!={'version','mode','socket_path','owner_uid','api_version','bindings'}
            or type(docker['version']) is not int or docker['version']!=1
            or type(docker['socket_path']) is not str or not Path(docker['socket_path']).is_absolute()
            or type(docker['owner_uid']) is not int or docker['owner_uid']<0
            or type(docker['api_version']) is not str or not re.fullmatch(r'v1\.[0-9]{2,3}',docker['api_version'])
            or docker.get('mode')!='name'
            or type(docker.get('bindings')) is not dict
            or set(docker['bindings'])!=set(COMPONENTS)):raise ValueError()
    names={}
    for role in COMPONENTS:
        bundle=config['expected_bundles'][role]
        if type(bundle) is not str or bundle not in bundles:raise ValueError()
        image=docker['bindings'][role]
        if (type(image) is not dict or set(image)!={'container_name','image_id'}
                or image['image_id']!=bundles[bundle]['components'][role]['config_digests'][platform]):raise ValueError()
        name=image['container_name']
        if type(name) is not str or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',name):raise ValueError()
        names[role]=name
    if len(set(names.values()))!=len(COMPONENTS):raise ValueError()
    urls=config['health_urls']
    if (type(urls) is not dict or set(urls)!=set(COMPONENTS[:2])
            or any(type(v) is not str or not v for v in urls.values())):raise ValueError()
    hosts={role:dict(slug=bound[role]['slug'],repository=config['repositories'][role]) for role in COMPONENTS}
    return config,saved,hosts,names


def open_operator_inspection(configuration, *, snapshot, bindings, platform):
    """Explicit executor-only reconstruction, bound to the same validated plan."""
    try:
        config,saved,hosts,names=_review(configuration,snapshot,bindings,platform)
        return RemoteInstallationInspection(config['observation_directory'],None,None,hosts,None,
            platform=platform,expected_profiles=config['expected_profiles'],
            expected_bundles=config['expected_bundles'],target_bundle=saved['target_bundle'],
            container_names=names,supervisor_directory=config['supervisor_directory'],
            docker_directory=config['docker_directory'],docker_reviewed=config['docker_reviewed'],
            health_directory=config['health_directory'],health_urls=config['health_urls'])
    except Exception:
        raise ValueError('Private operator inspection reconstruction unavailable') from None


def review_inspection_pair(configuration,target_configuration,*,snapshot,bindings,platform):
    """Validate against the local artifact catalog; no private-provider access."""
    before,_,hosts,names=_review(configuration,snapshot,bindings,platform)
    after,_,target_hosts,target_names=_review(target_configuration,snapshot,bindings,platform)
    changing={'expected_profiles','expected_bundles','docker_reviewed'}
    if (any(before[k]!=after[k] for k in FIELDS-changing)
            or hosts!=target_hosts or names!=target_names
            or any(before['docker_reviewed'][k]!=after['docker_reviewed'][k]
                   for k in before['docker_reviewed'] if k!='bindings')):raise ValueError()
    bundles={b['id']:b for b in json.loads(CATALOG.read_text(),object_pairs_hook=unique_pairs)['bundles']}
    expected=rollout_spec(snapshot,bindings,platform)['expected']
    for role in COMPONENTS:
        if after['expected_bundles'][role]!=snapshot['target_bundle']:raise ValueError()
        for phase,descriptor in (('before',before),('after',after)):
            artifact=bundles[descriptor['expected_bundles'][role]]['components'][role]
            if expected[role][phase]!=dict(version=artifact['version'],revision=artifact['revision'],
                                          manifest_digest=artifact['platforms'][platform]):raise ValueError()
    return before,after,hosts,names


def open_rollout_phase_inspection(configuration, target_configuration, journal, *, reconcile_role=None,
                                  maintenance_cycles=None,supervised_roles=(),maintenance_only=False):
    """Reconstruct exact mixed-version read bindings from a live local journal.

    Trusted startup supplies both reviewed descriptors. No browser phase/image
    selector, fallback, provider write, network request or execution grant.
    Reconstruct for every phase; never reuse an old provider after an update.
    An explicit reconciliation probe may select the reviewed target only for
    the current unknown operation, without altering its outcome or resending it.
    """
    from cloud_rollout_journal import RolloutJournal
    from cloud_operator_docker_config import load_operator_docker, _transport
    try:
        if type(journal) is not RolloutJournal:raise ValueError()
        with journal.lock:
            snapshot=journal.spec['snapshot'];bindings=journal.spec['bindings'];platform=journal.spec['platform']
            before,after,hosts,names=review_inspection_pair(configuration,target_configuration,
                snapshot=snapshot,bindings=bindings,platform=platform)
            catalog=json.loads(CATALOG.read_text(),object_pairs_hook=unique_pairs)
            bundles={value['id']:value for value in catalog['bundles']}
            selected=copy.deepcopy(before)
            rows=journal.status()['components']
            if reconcile_role is not None:
                current=next((row for row in rows if row['state']!='verified'),None)
                if (type(reconcile_role) is not str or reconcile_role not in COMPONENTS
                        or current is None or current['role']!=reconcile_role
                        or current['state']!='unknown' or current['job'] is not None):raise ValueError()
            for row in rows:
                role=row['role'];state=row['state']
                if state not in ('pending','verify','verified') and not (role==reconcile_role and state=='unknown'):raise ValueError()
                original=bundles[before['expected_bundles'][role]]['components'][role]
                if (original['version']!=snapshot['components'][role]['installed_version']
                        or after['expected_bundles'][role]!=snapshot['target_bundle']):raise ValueError()
                descriptor=before if state=='pending' else after
                artifact=bundles[descriptor['expected_bundles'][role]]['components'][role]
                expected=journal.expected[role]['before' if state=='pending' else 'after']
                if expected!=dict(version=artifact['version'],revision=artifact['revision'],
                                  manifest_digest=artifact['platforms'][platform]):raise ValueError()
                for key in ('expected_profiles','expected_bundles'):
                    selected[key][role]=descriptor[key][role]
                selected['docker_reviewed']['bindings'][role]=copy.deepcopy(descriptor['docker_reviewed']['bindings'][role])
            # Verify the original private socket/name/image descriptor still
            # matches disk before deriving read access to reviewed target images.
            # The new transport retains exactly those names and socket metadata.
            load_operator_docker(before['docker_directory'],before['docker_reviewed'])
            docker=_transport(selected['docker_reviewed'])
            return RemoteInstallationInspection(selected['observation_directory'],None,docker,hosts,None,
                platform=platform,expected_profiles=selected['expected_profiles'],
                expected_bundles=selected['expected_bundles'],target_bundle=snapshot['target_bundle'],
                container_names=names,supervisor_directory=selected['supervisor_directory'],
                health_directory=selected['health_directory'],health_urls=selected['health_urls'],
                maintenance_cycles=maintenance_cycles,supervised_roles=supervised_roles,maintenance_only=maintenance_only)
    except Exception:
        raise ValueError('Rollout phase inspection unavailable; review the saved operation') from None


class RolloutPhaseInspection:
    """Read-only provider that reconstructs exact expectations on every call."""
    def __init__(self, configuration, target_configuration, journal):
        from cloud_rollout_journal import RolloutJournal
        if type(journal) is not RolloutJournal:raise ValueError('Bound rollout journal required')
        self._before,self._after=copy.deepcopy((configuration,target_configuration))
        review_inspection_pair(self._before,self._after,snapshot=journal.spec['snapshot'],
            bindings=journal.spec['bindings'],platform=journal.spec['platform'])
        self._journal=journal

    def __call__(self):
        with self._journal.lock:
            return open_rollout_phase_inspection(self._before,self._after,self._journal)()

    def inspect_unknown_target(self, role):
        """Trusted reconciliation read only; never mark success or retry update."""
        with self._journal.lock:
            return open_rollout_phase_inspection(self._before,self._after,self._journal,reconcile_role=role)()

    def inspect_held(self, cycles, *, supervised_roles=(), reconcile_role=None):
        """Explicit held-cycle read; does not claim live WhatsApp health."""
        with self._journal.lock:
            return open_rollout_phase_inspection(self._before,self._after,self._journal,
                maintenance_cycles=cycles,supervised_roles=supervised_roles,
                maintenance_only=True,reconcile_role=reconcile_role)()

    def inspect_backup_held(self, backup, *, supervised_roles=(), reconcile_role=None):
        """Compare fresh held observations with this journal's private backup.

        This is continuity evidence only. Backup metadata, replacement custody
        and source authenticity still require final preflight checks.
        """
        from cloud_backup_operation import ApprovedBackupOperation
        try:
            if type(backup) is not ApprovedBackupOperation or backup.consent.journal is not self._journal:raise ValueError()
            with self._journal.lock:
                baseline=backup.private_record()['approved_maintenance_components']
                if type(baseline) is not dict or set(baseline)!=set(COMPONENTS):raise ValueError()
                stable=('maintenance_cycle_digest','protected_state_digest','inventory_digest')
                for role,row in baseline.items():
                    if (type(row) is not dict or any(not _hex(row.get(key),64) for key in stable)
                            or row.get('profile_digest')!=self._before['expected_profiles'][role]):raise ValueError()
                    state=row['maintenance']
                    if (type(state) is not dict or state.get('phase')!='held'
                            or any(type(state.get(key)) is not int or state[key]!=0
                                   for key in ('active','supervision_active','unknown'))):raise ValueError()
                cycles={role:row['maintenance_cycle_digest'] for role,row in baseline.items()}
                result=self.inspect_held(cycles,supervised_roles=supervised_roles,reconcile_role=reconcile_role)
                observed=result['held_account_observations']['components']
                if (result.get('inspection_mode')!='maintenance_held'
                        or result.get('account_connection_health_observed') is not False
                        or result.get('execution_authorized') is not False
                        or type(observed) is not dict or set(observed)!=set(COMPONENTS)):raise ValueError()
                for role in COMPONENTS:
                    if any(observed[role].get(key)!=baseline[role][key] for key in stable):raise ValueError()
                # Re-read through the operation's consent gate after network I/O.
                if backup.private_record()['approved_maintenance_components']!=baseline:raise ValueError()
                return dict(result,backup_maintenance_baseline_matched=True)
        except Exception:
            raise ValueError('Backup-bound held inspection unavailable or changed') from None

    def inspect_replacement_parent(self, backup, client, *, reconcile_role=None):
        """Read a target parent only for the approved journal replacement phase.

        Uses the original backup source's exact client binding and the reviewed
        target profile. Does not dispatch standby or certify custody.
        """
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_standby_transport import StandbyClient
        try:
            if (type(backup) is not ApprovedBackupOperation or backup.consent.journal is not self._journal
                    or type(client) is not StandbyClient):raise ValueError()
            with self._journal.lock:
                role=client.account
                record=backup.private_record()
                sender=backup.source._dispatches[role]
                if (sender.journal is not self._journal or sender.consent is not backup.consent
                        or sender.approval!=backup.approval or sender._request!=client.request
                        or sender.runtime!=client._runtime
                        or client.profile!=self._before['expected_profiles'][role]):raise ValueError()
                rows=self._journal.status()['components']
                current=next((row for row in rows if row['state']!='verified'),None)
                row=next(row for row in rows if row['role']==role)
                if reconcile_role is not None:
                    if (reconcile_role!=role or current is None or current['role']!=role
                            or row['state']!='unknown' or row['job'] is not None):raise ValueError()
                elif row['state'] not in ('verify','verified'):raise ValueError()
                replacement=client.inspect_replacement(previous_runtime=sender.runtime,
                    target_profile=self._after['expected_profiles'][role])
                if backup.private_record()!=record:raise ValueError()
                return replacement
        except Exception:
            raise ValueError('Approved replacement parent inspection unavailable or changed') from None

    def inspect_backup_continuity(self, backup, token, *, supervised_roles=(), reconcile_role=None):
        """Bracket held inspection with fresh metadata; no execution authority.

        All observations share one 30-second budget. Replacement-parent custody
        remains a separate required precondition for execution.
        """
        import math
        import time
        from cloud_backup_operation import ApprovedBackupOperation
        try:
            if type(backup) is not ApprovedBackupOperation or backup.consent.journal is not self._journal:raise ValueError()
            with self._journal.lock:
                wall=backup.consent.clock
                def valid(v):return type(v) in (int,float) and math.isfinite(v) and v>=0
                start,tick=wall(),time.monotonic()
                if not valid(start) or not valid(tick):raise ValueError()
                last_wall,last_tick=start,tick
                def check(report=None):
                    nonlocal last_wall,last_tick
                    now,elapsed=wall(),time.monotonic()
                    if (not valid(now) or not valid(elapsed) or not last_wall<=now<=start+30
                            or not last_tick<=elapsed<=tick+30):raise ValueError()
                    last_wall,last_tick=now,elapsed
                    if report is not None and (type(report.get('observed_at')) is not int
                            or not int(start)<=report['observed_at']<=now):raise ValueError()
                    return int(now)
                record=backup.private_record()
                before=backup.recheck_metadata(token);check(before)
                report=self.inspect_backup_held(backup,supervised_roles=supervised_roles,reconcile_role=reconcile_role)
                check(report)
                after=backup.recheck_metadata(token);check(after)
                components=report['components']
                if type(components) is not dict or set(components)!=set(COMPONENTS):raise ValueError()
                for role in COMPONENTS:
                    if components[role]['configuration_digest']!=self._journal.spec['bindings'][role]['configuration_digest']:
                        raise ValueError()
                for metadata in (before,after):
                    if (metadata.get('result')!='backup_metadata_match'
                            or any(metadata.get(k) is not False for k in ('held_source_continuity_verified',
                                'archive_content_reverified','source_authenticated','recovery_verified','execution_authorized'))
                            or metadata.get('metadata_digest')!=record['metadata_digest']
                            or metadata.get('historical_archive_sha256')!=record['archive_sha256']
                            or metadata.get('approved_source_binding_digest')!=record['approved_source_binding_digest']):raise ValueError()
                if ({k:v for k,v in before.items() if k!='observed_at'}!=
                        {k:v for k,v in after.items() if k!='observed_at'}
                        or report.get('backup_maintenance_baseline_matched') is not True
                        or report.get('execution_authorized') is not False
                        or backup.private_record()!=record):raise ValueError()
                return dict(report,observed_at=check(),backup_metadata_continuity_verified=True,
                    reviewed_configuration_preserved=True)
        except Exception:
            raise ValueError('Backup and held-state continuity unavailable or changed') from None

    def prepare_replacement_standby(self, backup, client, callbacks, token):
        """Bind the verified replacement to the existing durable dispatch path.

        Does not send standby. Retain the returned dispatcher and use its normal
        dispatch/reconcile lifecycle; never reconstruct it to retry a write.
        """
        from cloud_standby_callbacks import StandbyCallbacks
        from cloud_standby_dispatch import StandbyDispatch
        import time
        try:
            with self._journal.lock:
                if type(callbacks) is not StandbyCallbacks or callbacks._approval!=backup.approval:raise ValueError()
                from cloud_account_observation import _time
                started=_time(backup.consent.clock)
                tick=time.monotonic()
                database=next(row[2] for row in self._journal.db.execute('PRAGMA database_list') if row[1]=='main')
                if (Path(callbacks._directory)/'rollout.sqlite3').resolve(strict=True)!=Path(database).resolve(strict=True):raise ValueError()
                # The replacement owns one supervision ticket until its workers
                # stop. Other components must already be held with no work.
                evidence=self.inspect_backup_continuity(backup,token,supervised_roles=(client.account,))
                replacement=self.inspect_replacement_parent(backup,client)
                if (evidence.get('backup_metadata_continuity_verified') is not True
                        or evidence.get('backup_maintenance_baseline_matched') is not True
                        or evidence.get('reviewed_configuration_preserved') is not True
                        or evidence.get('execution_authorized') is not False):raise ValueError()
                backup.private_record()  # Consent gate before callback mutation.
                if (not 0<=_time(backup.consent.clock)-started<=30
                        or not 0<=time.monotonic()-tick<=30):raise ValueError()
                callbacks.replace_parent(replacement,previous_runtime=client._runtime)
                return StandbyDispatch(self._journal,backup.approval,backup.consent,
                    replacement.account,replacement.profile,replacement._runtime,replacement.request)
        except Exception:
            raise ValueError('Replacement standby preparation unavailable; inspect existing state') from None

    def inspect_approved_maintenance(self, backup, token, dispatches):
        """Fresh all-role custody bracketing; not live WhatsApp health."""
        import time
        from cloud_account_observation import _time
        from cloud_backup_operation import ApprovedBackupOperation
        from cloud_standby_dispatch import StandbyDispatch
        try:
            if (type(backup) is not ApprovedBackupOperation or backup.consent.journal is not self._journal
                    or type(dispatches) is not dict or set(dispatches)!=set(COMPONENTS)):raise ValueError()
            with self._journal.lock:
                bound=dict(dispatches);started=_time(backup.consent.clock);tick=time.monotonic()
                rows={row['role']:row for row in self._journal.status()['components']}
                for role,sender in bound.items():
                    state=rows[role]['state']
                    if state not in ('pending','verify','verified'):raise ValueError()
                    expected=self._before if state=='pending' else self._after
                    original=backup.source._dispatches[role]
                    action=next(step['proposed_action'] for step in self._journal.spec['steps'] if step['component']==role)
                    if (type(sender) is not StandbyDispatch or sender.account!=role
                            or sender.journal is not self._journal or sender.consent is not backup.consent
                            or sender.approval!=backup.approval
                            or sender.profile!=expected['expected_profiles'][role]
                            or state=='pending' and sender is not original
                            or state!='pending' and action=='update' and sender.runtime==original.runtime):raise ValueError()
                last_wall,last_tick=started,tick
                def check():
                    nonlocal last_wall,last_tick
                    now=_time(backup.consent.clock);elapsed=time.monotonic()
                    if not last_wall<=now<=started+30 or not last_tick<=elapsed<=tick+30:raise ValueError()
                    last_wall,last_tick=now,elapsed
                    backup.private_record()
                    return int(now)
                def holds():
                    values={}
                    for role,sender in bound.items():
                        check();values[role]=sender.observe_approved_hold();check()
                    return values
                before=holds()
                report=self.inspect_backup_continuity(backup,token)
                check()
                if before!=holds():raise ValueError()
                observed=report['held_account_observations']['components']
                for role in COMPONENTS:
                    if observed[role]['profile_digest']!=bound[role].profile:raise ValueError()
                if (report.get('reviewed_configuration_preserved') is not True
                        or report.get('backup_metadata_continuity_verified') is not True
                        or report.get('backup_maintenance_baseline_matched') is not True
                        or report.get('execution_authorized') is not False):raise ValueError()
                return dict(report,observed_at=check(),approved_maintenance_custody_verified=True)
        except Exception:
            raise ValueError('Approved maintenance evidence unavailable or changed') from None


class ApprovedMaintenanceExecutorEvidence:
    """Executor interfaces backed by fresh approved maintenance observations.

    No cached success, live-health assertion, resume or Supervisor mutation.
    The dispatcher mapping is operator-owned and follows approved replacements.
    """
    def __init__(self, inspection, backup, token, dispatches):
        from cloud_backup_operation import ApprovedBackupOperation
        if (type(inspection) is not RolloutPhaseInspection or type(backup) is not ApprovedBackupOperation
                or backup.consent.journal is not inspection._journal
                or type(dispatches) is not dict or set(dispatches)!=set(COMPONENTS)):
            raise ValueError('Approved executor evidence bindings unavailable')
        self._inspection,self._backup,self._token,self._dispatches=inspection,backup,token,dispatches
        self._journal=inspection._journal

    def _role(self, slug):
        if type(slug) is not str:raise ValueError()
        return next(role for role,binding in self._journal.spec['bindings'].items() if binding['slug']==slug)

    def _collect(self):
        import time
        from cloud_account_observation import _time
        with self._journal.lock:
            started=_time(self._backup.consent.clock);tick=time.monotonic()
            report=self._inspection.inspect_approved_maintenance(self._backup,self._token,dict(self._dispatches))
            now=_time(self._backup.consent.clock)
            if (not 0<=now-started<=30 or not 0<=time.monotonic()-tick<=30
                    or type(report.get('observed_at')) is not int or not int(started)<=report['observed_at']<=now
                    or report.get('inspection_mode')!='maintenance_held'
                    or report.get('account_connection_health_observed') is not False
                    or report.get('execution_authorized') is not False
                    or any(report.get(key) is not True for key in ('approved_maintenance_custody_verified',
                        'reviewed_configuration_preserved','backup_metadata_continuity_verified',
                        'backup_maintenance_baseline_matched'))):raise ValueError()
            rows={row['role']:row for row in self._journal.status()['components']}
            if type(report.get('components')) is not dict or set(report['components'])!=set(COMPONENTS):raise ValueError()
            observations={}
            for role,row in rows.items():
                if row['state'] not in ('pending','verify','verified'):raise ValueError()
                expected=self._journal.expected[role]['before' if row['state']=='pending' else 'after']
                item=report['components'][role];inventory=item['inventory'];binding=self._journal.spec['bindings'][role]
                if (item['artifact']!=expected or item['configuration_digest']!=binding['configuration_digest']
                        or inventory.get('installed') is not True or inventory.get('state')!='started'
                        or inventory.get('installed_version')!=expected['version']
                        or inventory.get('auto_update') is not False
                        or type(inventory.get('available')) is not bool
                        or type(inventory.get('store_version')) is not str):raise ValueError()
                observations[role]=dict(binding,artifact=copy.deepcopy(expected),
                    store_version=inventory['store_version'],available=inventory['available'],
                    readiness_mode='maintenance_held',maintenance_ready=True)
            self._backup.private_record()  # Final consent/ownership check.
            if not 0<=_time(self._backup.consent.clock)-started<=30 or not 0<=time.monotonic()-tick<=30:raise ValueError()
            return report['observed_at'],observations

    def preflight(self, slug, recovery_reference):
        try:
            self._role(slug)
            if recovery_reference!=self._backup.approval.recovery_reference:raise ValueError()
            observed,_=self._collect()
            return dict(observed_at=observed,recovery_reference=recovery_reference,
                recovery_verified=True,jobs_quiescent=True)
        except Exception:
            raise ValueError('Approved maintenance preflight unavailable') from None

    def observe(self, slug):
        try:
            role=self._role(slug);observed,observations=self._collect()
            return dict(observed_at=observed,observation=observations[role])
        except Exception:
            raise ValueError('Approved maintenance observation unavailable') from None


def initialize_inspection_configuration(directory, configuration, *, snapshot, bindings, platform):
    """Exclusively persist the reviewed descriptor; return its non-secret SHA-256.

    Keep the returned pin in trusted installer state, separate from this file.
    No private provider material is read and no connections are made here.
    """
    try:
        config,_,_,_=_review(configuration,snapshot,bindings,platform)
        fingerprint=hashlib.sha256(canonical(rollout_spec(snapshot,bindings,platform)).encode()).hexdigest()
        raw=canonical(dict(version=1,plan_fingerprint=fingerprint,configuration=config)).encode()
        _decode(raw)  # Same size/UTF-8/unique-key constraints as restart loading.
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent=_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent)
        identity=_private_directory(root)
        if _private_directory(root.parent)!=parent or _private_directory(root)!=identity:raise ValueError()
        _write(root/'inspection.json',raw)
        return hashlib.sha256(raw).hexdigest()
    except Exception:
        raise ValueError('Inspection provisioning failed; existing state requires review') from None


def load_inspection_configuration(directory, expected_digest, *, snapshot, bindings, platform):
    """Restore a pinned private descriptor, never consent or operation outcomes."""
    try:
        if not _hex(expected_digest,64):raise ValueError()
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        identity=_private_directory(root);loaded=_private_file(root/'inspection.json')
        if hashlib.sha256(loaded[0]).hexdigest()!=expected_digest:raise ValueError()
        value=_decode(loaded[0])
        fingerprint=hashlib.sha256(canonical(rollout_spec(snapshot,bindings,platform)).encode()).hexdigest()
        if (type(value) is not dict or set(value)!={'version','plan_fingerprint','configuration'}
                or type(value['version']) is not int or value['version']!=1
                or value['plan_fingerprint']!=fingerprint):raise ValueError()
        config,_,_,_=_review(value['configuration'],snapshot,bindings,platform)
        if _private_directory(root)!=identity or _private_file(root/'inspection.json')!=loaded:raise ValueError()
        return config
    except Exception:
        raise ValueError('Saved inspection configuration unavailable; review private provisioning') from None
