"""Reconstruct inspection providers from trusted installer configuration.

No discovery, live requests, file writes, approval reconstruction or auto-setup.
Config-entry/browser arguments must never supply this private configuration.
"""
import copy
import json
from pathlib import Path

from cloud_artifact_check import CATALOG, COMPONENTS, unique_pairs
from cloud_account_observation import _hex
from cloud_installation_inspection import RemoteInstallationInspection
from cloud_rollout_journal import identifier, rollout_spec

FIELDS = {'observation_directory','supervisor_directory','docker_directory',
          'docker_reviewed','health_directory','health_urls','expected_profiles',
          'expected_bundles','repositories'}


def open_operator_inspection(configuration, *, snapshot, bindings, platform):
    """Explicit executor-only reconstruction, bound to the same validated plan."""
    try:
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
        if (type(docker) is not dict or docker.get('mode')!='name'
                or type(docker.get('bindings')) is not dict
                or set(docker['bindings'])!=set(COMPONENTS)):raise ValueError()
        names={}
        for role in COMPONENTS:
            bundle=config['expected_bundles'][role]
            if type(bundle) is not str or bundle not in bundles:raise ValueError()
            image=docker['bindings'][role]
            if (type(image) is not dict or set(image)!={'container_name','image_id'}
                    or image['image_id']!=bundles[bundle]['components'][role]['config_digests'][platform]):raise ValueError()
            names[role]=image['container_name']
        hosts={role:dict(slug=bound[role]['slug'],repository=config['repositories'][role]) for role in COMPONENTS}
        return RemoteInstallationInspection(config['observation_directory'],None,None,hosts,None,
            platform=platform,expected_profiles=config['expected_profiles'],
            expected_bundles=config['expected_bundles'],target_bundle=saved['target_bundle'],
            container_names=names,supervisor_directory=config['supervisor_directory'],
            docker_directory=config['docker_directory'],docker_reviewed=docker,
            health_directory=config['health_directory'],health_urls=config['health_urls'])
    except Exception:
        raise ValueError('Private operator inspection reconstruction unavailable') from None
