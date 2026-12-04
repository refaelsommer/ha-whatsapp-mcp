"""Collect redacted three-component image/exit facts, never authorize rollout.

The injected transport and expected bindings need independent provenance. Two
passes detect observed changes; they do not exclude a restart after collection.
Normal HA stops may remove containers, so this is a retained-container diagnostic,
not a required post-stop HA lifecycle gate. Missing inspections remain failures.
"""
import re
import time

from cloud_artifact_check import COMPONENTS
from cloud_container_exit import observe_container_exit, _timestamp
from cloud_image_observation import observe_image


class ContainerCollectionError(ValueError):
    pass


def collect_stopped_bundle(transport, bindings, *, platform, expected_bundle,
                           wall_clock=time.time_ns, monotonic_clock=time.monotonic_ns):
    """Read all images/exits, then re-read every exit before publishing any facts.

    Returns no raw Docker data, names, environment, mounts or health logs. It does
    not authenticate supplied bindings or turn inspection into a maintenance lock.
    """
    try:
        if (platform not in ('arm64', 'amd64') or type(expected_bundle) is not str
                or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', expected_bundle)
                or type(bindings) is not dict or set(bindings) != set(COMPONENTS)):
            raise ValueError()
        expected = {}
        for role, binding in bindings.items():
            if (type(binding) is not dict or set(binding) != {
                    'container_id', 'container_name', 'image_id', 'expected_started_at'}
                    or any(type(value) is not str for value in binding.values())
                    or not re.fullmatch(r'[a-f0-9]{64}', binding['container_id'])
                    or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', binding['container_name'])
                    or not re.fullmatch(r'sha256:[a-f0-9]{64}', binding['image_id'])):
                raise ValueError()
            _timestamp(binding['expected_started_at'])
            expected[role] = dict(binding)
        if (len({b['container_id'] for b in expected.values()}) != len(COMPONENTS)
                or len({b['container_name'] for b in expected.values()}) != len(COMPONENTS)):
            raise ValueError()
        start = monotonic_clock()
        if type(start) is not int or start < 0: raise ValueError()
        last_tick, last_wall = start, 0
        def stamp():
            nonlocal last_tick, last_wall
            tick, wall = monotonic_clock(), wall_clock()
            if (type(tick) is not int or not last_tick <= tick <= start+30_000_000_000
                    or type(wall) is not int or not 0 < wall <= 253402300799999999999
                    or wall < last_wall): raise ValueError()
            last_tick, last_wall = tick, wall
            return wall
        facts = {}
        for role in COMPONENTS:
            stamp()
            raw = transport.inspect_container(role)
            observed = stamp()
            image_raw = transport.inspect_image(role)
            now = stamp()
            binding = expected[role]
            image = observe_image(raw, image_raw, component=role, platform=platform,
                                  container_id=binding['container_id'], container_name=binding['container_name'])
            if image['bundle'] != expected_bundle: raise ValueError()
            exit_fact = observe_container_exit(raw, component=role, **binding,
                                              observed_at_ns=observed, now_ns=now)
            facts[role] = dict(image=image, exit=exit_fact)
        # Revisit early components after the complete first pass. Compare exact
        # run/finish/image identity; later observation timestamps may differ.
        for role in COMPONENTS:
            stamp()
            raw = transport.inspect_container(role)
            now = stamp()
            final = observe_container_exit(raw, component=role, **expected[role],
                                           observed_at_ns=now, now_ns=now)
            first = facts[role]['exit']
            if any(first[key] != final[key] for key in (
                    'container_id', 'image_id', 'started_at', 'finished_at')): raise ValueError()
            facts[role]['exit'] = final
        finished = stamp()
        return dict(result='matches_reviewed_stopped_bundle', bundle=expected_bundle,
                    platform=platform, observed_at_ns=finished, components=facts,
                    source_authenticated=False, live_barrier_verified=False,
                    execution_authorized=False, configuration_preservation_verified=False)
    except Exception:
        raise ContainerCollectionError('Bound container collection unavailable or inconsistent') from None
