"""Collect one read-only installation review in an approved operator environment.

Private JSON stdin supplies existing credentials, exact roots and image bindings.
No discovery, key creation, permission changes, service operations or approval.
"""
import json
from pathlib import Path
import sys

from cloud_artifact_check import COMPONENTS, unique_pairs
from cloud_collect_preservation import collect as collect_preservation
from cloud_docker_inspection import DockerInspectionTransport
from cloud_preservation_key import load_key
from cloud_rollout_review import collect_rollout_review
from supervisor_transport import SupervisorInventoryTransport


def main():
    try:
        raw=sys.stdin.buffer.read(32769)
        if not 0<len(raw)<=32768:raise ValueError()
        config=json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        fields={'supervisor_token','bindings','roots','features','key_directory',
            'traversable_directories','docker','platform','expected_bundles','target_bundle'}
        if type(config) is not dict or set(config)!=fields:raise ValueError()
        docker=config['docker']
        if type(docker) is not dict or set(docker)!={'socket_path','owner_uid','api_version','timeout','bindings'}:raise ValueError()
        if type(config['key_directory']) is not str:raise ValueError()
        directory=Path(config['key_directory'])
        if not directory.is_absolute() or directory!=directory.resolve(strict=True):raise ValueError()
        key=load_key(directory)
        request=SupervisorInventoryTransport(config['supervisor_token'],[config['bindings'][r]['slug'] for r in COMPONENTS])
        inspection=DockerInspectionTransport(docker['socket_path'],{role:{key:docker['bindings'][role][key]
            for key in ('container_id','image_id')} for role in COMPONENTS},
            owner_uid=docker['owner_uid'],api_version=docker['api_version'],timeout=docker['timeout'])
        def preservation():
            return collect_preservation(request,config['bindings'],config['roots'],config['features'],key,
                traversable_directories=config['traversable_directories'])
        report=collect_rollout_review(request,inspection,config['bindings'],docker['bindings'],
            platform=config['platform'],expected_bundles=config['expected_bundles'],
            target_bundle=config['target_bundle'],preservation=preservation)
        print(json.dumps(report,sort_keys=True))
        return 0 if report['rollout']['result']=='plan_prepared' else 2
    except Exception:
        print('{"error":"Installation review unavailable; verify authorized bindings and state","execution_authorized":false}')
        return 2


if __name__=='__main__':raise SystemExit(main())
