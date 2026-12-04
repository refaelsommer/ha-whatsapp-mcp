"""Prepare all three HA components through exact read-only Supervisor routes.

Run only in an authorized HA administration environment on its internal network.
Read credential/bindings/target from private stdin; never argv or environment.
No install/update, discovery, grant, backup or execution approval is performed.
"""
import json
import sys

from cloud_artifact_check import COMPONENTS, unique_pairs
from supervisor_inventory import collect_rollout_plan
from supervisor_transport import SupervisorInventoryTransport


def main():
    try:
        raw = sys.stdin.buffer.read(16385)
        if not 0 < len(raw) <= 16384: raise ValueError()
        request = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if (type(request) is not dict or set(request) != {'supervisor_token','bindings','target_bundle'}
                or type(request['bindings']) is not dict
                or set(request['bindings']) != set(COMPONENTS)): raise ValueError()
        slugs = [request['bindings'][role]['slug'] for role in COMPONENTS]
        transport = SupervisorInventoryTransport(request['supervisor_token'], slugs)
        report = collect_rollout_plan(transport,request['bindings'],request['target_bundle'])
        print(json.dumps(report,sort_keys=True))
        return 0 if report['rollout']['result'] == 'plan_prepared' else 2
    except Exception:
        print('{"error":"Setup preparation unavailable; review authorized connection and bindings",'
              '"execution_authorized":false}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
