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
from cloud_observation_clients import open_preservation_collector
from cloud_operator_health_config import _clients as parse_health_bindings
from cloud_rollout_review import collect_rollout_review
from supervisor_transport import SupervisorInventoryTransport


def main():
    try:
        raw=sys.stdin.buffer.read(32769)
        if not 0<len(raw)<=32768:raise ValueError()
        config=json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        common={'supervisor_token','bindings','docker','platform','expected_bundles','target_bundle'}
        local=common|{'roots','features','key_directory','traversable_directories'}
        remote=common|{'observation_clients'}
        if type(config) is not dict or set(config) not in (local,local|{'account_health'},remote,remote|{'account_health'}):raise ValueError()
        remote_config=config.get('observation_clients')
        if 'observation_clients' in config and (type(remote_config) is not dict
                or set(remote_config)!={'directory','expected_profiles'}):raise ValueError()
        probes=None
        if 'account_health' in config:
            health=config['account_health']
            if type(health) is not dict or set(health)!={'person-a','person-b'}:raise ValueError()
            if any(type(v) is not dict or set(v)!={'url','token','ca_pem'} for v in health.values()):raise ValueError()
            if health['person-a']['token']==health['person-b']['token']:raise ValueError()
            _,clients=parse_health_bindings(json.dumps(dict(version=1,accounts=health)).encode())
            probes={role:client.connection_status for role,client in clients.items()}
        docker=config['docker']
        if type(docker) is not dict or set(docker)!={'socket_path','owner_uid','api_version','timeout','bindings'}:raise ValueError()
        if remote_config is None:
            if type(config['key_directory']) is not str:raise ValueError()
            directory=Path(config['key_directory'])
            if not directory.is_absolute() or directory!=directory.resolve(strict=True):raise ValueError()
            key=load_key(directory)
        elif type(remote_config['directory']) is not str:
            raise ValueError()
        request=SupervisorInventoryTransport(config['supervisor_token'],[config['bindings'][r]['slug'] for r in COMPONENTS])
        inspection=DockerInspectionTransport(docker['socket_path'],{role:{key:docker['bindings'][role][key]
            for key in ('container_id','image_id')} for role in COMPONENTS},
            owner_uid=docker['owner_uid'],api_version=docker['api_version'],timeout=docker['timeout'])
        if remote_config is not None:
            preservation=open_preservation_collector(remote_config['directory'],request,config['bindings'],remote_config['expected_profiles'])
        else:
            def preservation():
                return collect_preservation(request,config['bindings'],config['roots'],config['features'],key,
                    traversable_directories=config['traversable_directories'])
        report=collect_rollout_review(request,inspection,config['bindings'],docker['bindings'],
            platform=config['platform'],expected_bundles=config['expected_bundles'],
            target_bundle=config['target_bundle'],preservation=preservation,account_health=probes)
        print(json.dumps(report,sort_keys=True))
        return 0 if report['rollout']['result']=='plan_prepared' else 2
    except Exception:
        print('{"error":"Installation review unavailable; verify authorized bindings and state","execution_authorized":false}')
        return 2


if __name__=='__main__':raise SystemExit(main())
