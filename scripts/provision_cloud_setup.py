"""Trusted local stdin-only provider and disabled-review provisioning.

Consumes explicitly supplied existing credentials; no discovery, network calls,
service activation, HA restart, installation, consent or WhatsApp access.
"""
import copy
import json
from pathlib import Path
import sys

from cloud_artifact_check import CATALOG, COMPONENTS, unique_pairs
from cloud_account_observation import _decode
from cloud_maintenance_provision import _sync
from cloud_observation_service import _private_directory
from cloud_observation_clients import _bindings, initialize_client_bindings
from cloud_operator_supervisor_config import _config, initialize_operator_supervisor
from cloud_operator_docker_config import _transport, initialize_operator_docker
from cloud_operator_health_config import _clients, initialize_operator_health
from cloud_operator_inspection_config import _review, review_inspection_pair
from cloud_operator_bootstrap import _parent, DIRECTORY
from cloud_setup_recovery import reviewed_setup_recovery, provision_setup_recovery
from provision_cloud_review import provision_review, STATE_DIRECTORY

PROVIDERS_DIRECTORY='whatsapp_cloud_setup_providers'
FIELDS={'version','ha_config_directory','entry_unique_id','snapshot','bindings','platform','providers'}
PROVIDER_FIELDS={'supervisor_token','observation_accounts','health_accounts','docker_reviewed',
                 'repositories','expected_profiles','expected_bundles'}


def provision_setup(document):
    try:
        value=copy.deepcopy(document)
        if (type(value) is not dict or set(value)!=FIELDS or type(value['version']) is not int
                or value['version'] not in (1,2) or type(value['ha_config_directory']) is not str
                or type(value['providers']) is not dict
                or set(value['providers']) not in (
                    [PROVIDER_FIELDS] if value['version']==1 else
                    [PROVIDER_FIELDS|{'recovery'},PROVIDER_FIELDS|{'recovery','target_profiles'}])):raise ValueError()
        root=Path(value['ha_config_directory']);parent_identity=_parent(root)
        providers=root/PROVIDERS_DIRECTORY;config=value['providers']
        for directory in (providers,root/STATE_DIRECTORY,root/DIRECTORY):
            try:directory.lstat()
            except FileNotFoundError:continue
            raise ValueError()
        descriptor={key:copy.deepcopy(config[key]) for key in
                    ('docker_reviewed','repositories','expected_profiles','expected_bundles')}
        descriptor.update({kind+'_directory':str(providers/kind) for kind in
                           ('observation','supervisor','docker','health')})
        descriptor['health_urls']={role:item['url'] for role,item in config['health_accounts'].items()}
        _review(descriptor,value['snapshot'],value['bindings'],value['platform'])
        target_descriptor=None
        if 'target_profiles' in config:
            target_descriptor=copy.deepcopy(descriptor)
            target=next(b for b in json.loads(CATALOG.read_text(),object_pairs_hook=unique_pairs)['bundles']
                        if b['id']==value['snapshot']['target_bundle'])
            target_descriptor['expected_profiles']=copy.deepcopy(config['target_profiles'])
            target_descriptor['expected_bundles']=dict.fromkeys(COMPONENTS,target['id'])
            for role in COMPONENTS:
                target_descriptor['docker_reviewed']['bindings'][role]['image_id']=target['components'][role]['config_digests'][value['platform']]
            review_inspection_pair(descriptor,target_descriptor,snapshot=value['snapshot'],bindings=value['bindings'],platform=value['platform'])
        from cloud_rollout_journal import identifier
        if not identifier(value['entry_unique_id']):raise ValueError()
        slugs={role:value['bindings'][role]['slug'] for role in COMPONENTS}
        # Constructors inspect only local material, including socket metadata.
        _config(json.dumps(dict(version=1,slugs=slugs,token=config['supervisor_token'])).encode())
        observations=_bindings(config['observation_accounts'])
        _decode(json.dumps(dict(version=1,accounts=observations)).encode())
        _clients(json.dumps(dict(version=1,accounts=config['health_accounts'])).encode())
        _transport(config['docker_reviewed'])
        tokens=[config['supervisor_token']]+[item['token'] for item in observations.values()]+[
            item['token'] for item in config['health_accounts'].values()]
        if len(set(tokens))!=len(tokens):raise ValueError()
        recovery=None if value['version']==1 else reviewed_setup_recovery(
            config['recovery'],config['expected_profiles'],tokens)
        if _parent(root)!=parent_identity:raise ValueError()
        providers.mkdir(mode=0o700);_sync(root);identity=_private_directory(providers)
        initialize_operator_supervisor(providers/'supervisor',token=config['supervisor_token'],slugs=slugs)
        initialize_operator_docker(providers/'docker',config['docker_reviewed'])
        initialize_operator_health(providers/'health',config['health_accounts'])
        initialize_client_bindings(providers/'observation',observations)
        if recovery is not None:
            provision_setup_recovery(providers,recovery,config['expected_profiles'],tokens)
        if _parent(root)!=parent_identity or _private_directory(providers)!=identity:raise ValueError()
        review={key:value[key] for key in FIELDS-{'providers'}}
        review['version']=1  # Paired inspection below opts into review version 2.
        review['inspection_configuration']=descriptor
        if target_descriptor is not None:
            review.update(version=2,inspection_target_configuration=target_descriptor)
        provision_review(review)
        return dict(result='setup_review_provisioned',integration_installed=False,entry_registered=False,
                    execution_authorized=False,live_scope_authorized=False)
    except Exception:
        raise ValueError('Setup provisioning unavailable; inspect retained private state before retrying') from None


def main():
    try:
        raw=sys.stdin.buffer.read(65537)
        if not 0<len(raw)<=65536:raise ValueError()
        result=provision_setup(json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs))
        print(json.dumps(result,sort_keys=True));return 0
    except Exception:
        print(json.dumps(dict(result='setup_provisioning_unavailable',execution_authorized=False,
                              live_scope_authorized=False)))
        return 2


if __name__=='__main__':raise SystemExit(main())
