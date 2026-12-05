"""Bound running-image observations for staged rollout; no runtime-health claim.

Exact container identities come from a trusted operator binding, not discovery.
Mixed reviewed versions are explicit per role during sequential upgrades. Two
reads detect observed restarts but cannot guarantee continued process identity.
"""
import hashlib
import json
import re
import time

from cloud_artifact_check import CATALOG, COMPONENTS, unique_pairs
from cloud_container_exit import _timestamp
from cloud_image_observation import observe_image, _document


class RunningCollectionError(ValueError):
    pass


def collect_running_images(transport, bindings, *, platform, expected_bundles,
                           wall_clock=time.time_ns, monotonic_clock=time.monotonic_ns):
    try:
        if (platform not in ('arm64', 'amd64') or type(bindings) is not dict
                or set(bindings) != set(COMPONENTS) or type(expected_bundles) is not dict
                or set(expected_bundles) != set(COMPONENTS)):
            raise ValueError()
        catalog = json.loads(CATALOG.read_text(), object_pairs_hook=unique_pairs)
        bundles = {item['id']: item for item in catalog['bundles']}
        expected, bound = {}, {}
        for role in COMPONENTS:
            bundle_id = expected_bundles[role]
            item = bindings[role]
            if (type(bundle_id) is not str or bundle_id not in bundles
                    or type(item) is not dict or set(item) != {
                        'container_id', 'container_name', 'image_id', 'expected_started_at'}
                    or any(type(v) is not str for v in item.values())
                    or not re.fullmatch(r'[a-f0-9]{64}', item['container_id'])
                    or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', item['container_name'])
                    or item['image_id'] != bundles[bundle_id]['components'][role]['config_digests'][platform]):
                raise ValueError()
            _timestamp(item['expected_started_at'])
            expected[role], bound[role] = bundle_id, dict(item)
        if any(len({item[key] for item in bound.values()}) != 3 for key in ('container_id', 'container_name')):
            raise ValueError()
        start = monotonic_clock()
        if type(start) is not int or start < 0: raise ValueError()
        last_tick, last_wall = start, 0

        def stamp():
            nonlocal last_tick, last_wall
            tick, wall = monotonic_clock(), wall_clock()
            if (type(tick) is not int or not last_tick <= tick <= start + 30_000_000_000
                    or type(wall) is not int or not 0 < wall <= 253402300799999999999
                    or wall < last_wall): raise ValueError()
            last_tick, last_wall = tick, wall
            return wall

        def running(raw, role, observed):
            data = _document(raw)
            item = bound[role]
            if (data.get('Id') != item['container_id'] or data.get('Name') != item['container_name']
                    or data.get('Image') != item['image_id']): raise ValueError()
            state = data['State']
            if (state.get('Status') != 'running' or state.get('Running') is not True
                    or any(state.get(key) is not False for key in ('Paused', 'Dead', 'Restarting', 'OOMKilled'))
                    or type(state.get('Pid')) is not int or state['Pid'] <= 0
                    or state.get('Error') != '' or state.get('StartedAt') != item['expected_started_at']
                    or _timestamp(state['StartedAt']) > observed): raise ValueError()
            return state['Pid']

        facts, pids = {}, {}
        for role in COMPONENTS:
            stamp()
            raw = transport.inspect_container(role)
            observed = stamp()
            pids[role] = running(raw, role, observed)
            image_raw = transport.inspect_image(role)
            stamp()
            item = bound[role]
            image = observe_image(raw, image_raw, component=role, platform=platform,
                container_id=item['container_id'], container_name=item['container_name'])
            if image['bundle'] != expected[role] or not image['container_running']: raise ValueError()
            # Retain a comparison token for callers composing multiple collections.
            # Raw PID/container identity stays out of the public report.
            identity = [item['container_id'], item['image_id'], item['expected_started_at'], pids[role]]
            image['run_fingerprint'] = hashlib.sha256(b'wa-running-observation-v1\0' +
                json.dumps(identity, separators=(',', ':')).encode()).hexdigest()
            facts[role] = image
        for role in COMPONENTS:
            stamp()
            raw = transport.inspect_container(role)
            if running(raw, role, stamp()) != pids[role]: raise ValueError()
        return dict(result='matches_reviewed_running_images', platform=platform,
            observed_at_ns=stamp(), components=facts, stable_across_reads=True,
            source_authenticated=False, runtime_health_verified=False,
            configuration_preservation_verified=False, live_barrier_verified=False,
            execution_authorized=False)
    except Exception:
        raise RunningCollectionError('Bound running image collection unavailable or inconsistent') from None


def bind_running_images(transport, container_names, *, platform, expected_bundles,
                        wall_clock=time.time_ns, monotonic_clock=time.monotonic_ns):
    """Acquire private run bindings for exact, independently reviewed app names.

    Useful after a container replacement: no listing, fallback to another image,
    or mutation of an existing binding. The caller must authenticate the transport
    and bind each name to its HA app. The returned bindings are private installer
    state, not a public report or authority to advance a rollout.
    """
    try:
        if (platform not in ('arm64', 'amd64') or type(container_names) is not dict
                or set(container_names) != set(COMPONENTS)
                or type(expected_bundles) is not dict or set(expected_bundles) != set(COMPONENTS)):
            raise ValueError()
        names, expected = dict(container_names), dict(expected_bundles)
        catalog = json.loads(CATALOG.read_text(), object_pairs_hook=unique_pairs)
        bundles = {item['id']: item for item in catalog['bundles']}
        for role in COMPONENTS:
            if (type(names[role]) is not str
                    or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', names[role])
                    or type(expected[role]) is not str or expected[role] not in bundles):
                raise ValueError()
        if len(set(names.values())) != len(COMPONENTS): raise ValueError()
        start = monotonic_clock()
        if type(start) is not int or start < 0: raise ValueError()
        last = start
        def tick():
            nonlocal last
            value = monotonic_clock()
            if type(value) is not int or not last <= value <= start + 30_000_000_000:
                raise ValueError()
            last = value
            return value
        bindings, pids = {}, {}
        for role in COMPONENTS:
            tick()
            data = _document(transport.inspect_container(role))
            tick()
            image = bundles[expected[role]]['components'][role]['config_digests'][platform]
            if (data.get('Name') != names[role] or data.get('Image') != image
                    or type(data.get('Id')) is not str
                    or not re.fullmatch(r'[a-f0-9]{64}', data['Id'])): raise ValueError()
            state = data['State']
            _timestamp(state['StartedAt'])
            if type(state['Pid']) is not int or state['Pid'] <= 0: raise ValueError()
            pids[role] = state['Pid']
            bindings[role] = dict(container_id=data['Id'], container_name=names[role],
                image_id=image, expected_started_at=state['StartedAt'])
        class BoundTransport:
            def inspect_container(self, role):
                raw = transport.inspect_container(role)
                if _document(raw)['State']['Pid'] != pids[role]: raise ValueError()
                return raw
            def inspect_image(self, role):
                return transport.inspect_image(role)
        report = collect_running_images(BoundTransport(), bindings, platform=platform,
            expected_bundles=expected, wall_clock=wall_clock, monotonic_clock=tick)
        tick()
        return dict(bindings=bindings, report=report)
    except Exception:
        raise RunningCollectionError('Private running image binding unavailable or inconsistent') from None
