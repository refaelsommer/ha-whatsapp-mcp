"""Validate supplied Docker inspection bytes against reviewed image identities.

No Docker access, CLI, token loading or runtime authorization. The future trusted
collector must authenticate both observations and bind the container to its HA
app. Matching supplied bytes does not establish their provenance or freshness.
"""
import json
import re

from cloud_artifact_check import CATALOG, COMPONENTS, unique_pairs


class ImageObservationError(ValueError):
    pass


def _document(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 1024*1024: raise ValueError()
    value=json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs,
                     parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    if type(value) is not dict: raise ValueError()
    return value


def observe_image(container_raw, image_raw, *, component, container_id, container_name, platform):
    """Bind exact container ID/name -> image ID -> reviewed config -> manifest.

    Returns no environment, mounts, paths, credentials or private source fields.
    Docker running/health status remains separate from actual MCP/account health.
    """
    try:
        if (component not in COMPONENTS or platform not in ('arm64','amd64')
                or type(container_id) is not str or not re.fullmatch(r'[a-f0-9]{64}',container_id)
                or type(container_name) is not str
                or not re.fullmatch(r'/[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',container_name)):
            raise ValueError()
        container, image = _document(container_raw), _document(image_raw)
        if container.get('Id')!=container_id or container.get('Name')!=container_name: raise ValueError()
        image_id=image.get('Id')
        if (type(image_id) is not str or not re.fullmatch(r'sha256:[a-f0-9]{64}',image_id)
                or container.get('Image')!=image_id or image.get('Architecture')!=platform
                or image.get('Os')!='linux'):
            raise ValueError()
        catalog=json.loads(CATALOG.read_text(),object_pairs_hook=unique_pairs)
        if catalog['version']!=1: raise ValueError()
        matches=[]
        for bundle in catalog['bundles']:
            artifact=bundle['components'][component]
            if artifact.get('config_digests',{}).get(platform)==image_id:
                matches.append((bundle['id'],artifact))
        if len(matches)!=1: raise ValueError()
        bundle,artifact=matches[0]
        labels=image['Config']['Labels']
        if (type(labels) is not dict
                or labels.get('org.opencontainers.image.version')!=artifact['version']
                or labels.get('org.opencontainers.image.revision')!=artifact['revision']):
            raise ValueError()
        state=container['State']
        if type(state) is not dict or any(type(state.get(k)) is not bool for k in ('Running','Paused','Dead','Restarting')):
            raise ValueError()
        if state.get('Status') not in ('created','running','paused','restarting','removing','exited','dead'):
            raise ValueError()
        health='not_reported'
        if 'Health' in state:
            health=state['Health']['Status']
            if health not in ('starting','healthy','unhealthy'): raise ValueError()
        return dict(result='matches_reviewed_image',component=component,bundle=bundle,
            artifact=dict(version=artifact['version'],revision=artifact['revision'],manifest_digest=artifact['platforms'][platform]),
            container_running=state['Running'] and not any(state[k] for k in ('Paused','Dead','Restarting')) and state['Status']=='running',
            docker_health=health,source_authenticated=False,runtime_health_verified=False,
            configuration_preservation_verified=False)
    except (ValueError,TypeError,KeyError,UnicodeError,RecursionError,OSError):
        raise ImageObservationError('Installed image observation unavailable or mismatched') from None
