"""Join bound inventory, running images and preservation into one read-only review.

No approval, health inference or mutation. Trusted callers supply authenticated
transports, verified HA/container bindings and the existing preservation collector.
The result is review evidence, deliberately not an executor observation.
"""
import math
import re
import time

from cloud_artifact_check import COMPONENTS, review as review_artifacts
from cloud_running_collection import collect_running_images
from supervisor_inventory import collect_inventory
from cloud_rollout_plan import plan


class RolloutReviewError(ValueError):
    pass


def collect_rollout_review(request, docker, bindings, image_bindings, *, platform,
                           expected_bundles, target_bundle, preservation,
                           clock=time.time, monotonic=time.monotonic, account_health=None):
    """Bracket image/preservation collection with inventory and digest rechecks.

    `preservation()` must invoke the bound private collector, not load a previous
    JSON report. Its source/profile/root binding remains the caller's duty.
    Callback I/O must have its own deadline; no worker threads or retries occur.
    """
    try:
        probes = None
        if account_health is not None:
            if type(account_health) is not dict or set(account_health) != {'person-a','person-b'}:
                raise ValueError()
            probes = dict(account_health)
            if any(not callable(probe) for probe in probes.values()): raise ValueError()
        start = monotonic()
        wall_start = clock()
        def valid(value):
            return type(value) in (int, float) and math.isfinite(value) and value >= 0
        if not valid(start) or not valid(wall_start): raise ValueError()
        last_tick, last_wall = start, wall_start
        def check():
            nonlocal last_tick, last_wall
            tick, wall = monotonic(), clock()
            if (not valid(tick) or not valid(wall) or not last_tick <= tick <= start + 30
                    or not last_wall <= wall <= wall_start + 30): raise ValueError()
            last_tick, last_wall = tick, wall
            return wall
        # The inventory collector copies exact role/slug/repository bindings.
        # Copy caller-owned structures before any callback can alter them.
        import copy
        bound, images, expected = copy.deepcopy((bindings, image_bindings, expected_bundles))
        first = collect_inventory(request, bound, clock=check)
        snapshot = dict(target_bundle=target_bundle, components={role:{key:row[key]
            for key in ('installed_version','store_version','available')}
            for role,row in first['components'].items()})
        proposal = plan(snapshot)
        check()
        # Installation from absent components uses a different evidence path.
        if any(not row['installed'] or row['state'] != 'started' for row in first['components'].values()):
            raise ValueError()
        image_report = collect_running_images(docker, images, platform=platform,
            expected_bundles=expected, wall_clock=lambda:int(check()*1_000_000_000))
        check()
        def digests():
            requested_at = check()
            report = preservation()
            now = check()
            if (type(report) is not dict or report.get('stable_across_reads') is not True
                    or type(report.get('observed_at')) is not int
                    or not math.floor(requested_at) <= report['observed_at'] <= now
                    or type(report.get('components')) is not dict
                    or set(report['components']) != set(COMPONENTS)):
                raise ValueError()
            result = {}
            for role in COMPONENTS:
                digest = report['components'][role]['configuration_digest']
                if type(digest) is not str or not re.fullmatch('[a-f0-9]{64}',digest): raise ValueError()
                result[role] = digest
            return result
        before = digests()
        health = {}
        if probes is not None:
            for role in ('person-a','person-b'):
                requested_at = check()
                status = probes[role]()
                observed_at = check()
                if (type(status) is not dict or set(status) != {'connected','logged_in','pairing'}
                        or any(type(value) is not bool for value in status.values())): raise ValueError()
                health[role] = dict(status=dict(status), requested_at=requested_at,
                    observed_at=observed_at,
                    connected_ready=status['connected'] and status['logged_in'] and not status['pairing'])
        final = collect_inventory(request, bound, clock=check)
        after = digests()
        final_images = collect_running_images(docker, images, platform=platform,
            expected_bundles=expected, wall_clock=lambda:int(check()*1_000_000_000))
        if (first['components'] != final['components'] or before != after
                or image_report['components'] != final_images['components']): raise ValueError()
        components = {}
        for role in COMPONENTS:
            inventory = final['components'][role]
            artifact = image_report['components'][role]['artifact']
            if inventory['installed_version'] != artifact['version']: raise ValueError()
            components[role] = dict(inventory=inventory, artifact=artifact,
                configuration_digest=after[role])
        artifact_review = review_artifacts(dict(platform=platform,
            components={role:row['artifact'] for role,row in components.items()}))
        report = dict(result='rollout_review_collected',observed_at=int(check()),
            components=components,artifact_review=artifact_review,rollout=proposal,
            source_authenticated=False,configuration_completeness_verified=False,
            runtime_health_verified=False,recovery_verified=False,
            maintenance_verified=False,execution_authorized=False)
        if probes is not None:
            report['account_connection_health'] = health
        return report
    except Exception:
        raise RolloutReviewError('Combined rollout review unavailable or inconsistent') from None
