"""Operator-only bound container inspection; reads a reviewed JSON binding on stdin.

No app discovery, stopping, grants, restart exclusion, approval or rollout. Run
only inside an independently approved local Docker inspection boundary. Output
is observation-only; successful reads do not authenticate supplied HA bindings.
"""
import argparse
import json
import sys

from cloud_artifact_check import COMPONENTS, unique_pairs
from cloud_container_collection import collect_stopped_bundle
from cloud_running_collection import collect_running_images
from cloud_docker_inspection import DockerInspectionTransport


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError()


def main(argv=None):
    try:
        parser = _Parser(description=__doc__)
        parser.add_argument('--mode', choices=('stopped', 'running'), default='stopped')
        parser.add_argument('--socket-path', required=True)
        parser.add_argument('--socket-owner-uid', required=True, type=int)
        parser.add_argument('--api-version', required=True)
        parser.add_argument('--request-timeout', type=float, default=10)
        args = parser.parse_args(argv)
        raw = sys.stdin.buffer.read(16385)
        if not 0 < len(raw) <= 16384: raise ValueError()
        request = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        expectation = 'expected_bundle' if args.mode == 'stopped' else 'expected_bundles'
        if (type(request) is not dict or set(request) != {'platform',expectation,'bindings'}
                or type(request['bindings']) is not dict
                or set(request['bindings']) != set(COMPONENTS)): raise ValueError()
        transport_bindings = {role: {key: request['bindings'][role][key]
                                     for key in ('container_id','image_id')} for role in COMPONENTS}
        transport = DockerInspectionTransport(args.socket_path, transport_bindings,
            owner_uid=args.socket_owner_uid, api_version=args.api_version, timeout=args.request_timeout)
        collect = collect_stopped_bundle if args.mode == 'stopped' else collect_running_images
        result = collect(transport, **request)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:
        print('{"error":"Container collection unavailable; review local bindings and state",'
              '"source_authenticated":false,"live_barrier_verified":false,"execution_authorized":false}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
