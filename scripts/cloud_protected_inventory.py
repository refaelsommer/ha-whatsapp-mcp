"""Reviewed source-layout inventory; not automatic deployed-profile discovery.

Caller must bind the exact candidate artifact, account and effective feature
profile. Existing optional files are always fingerprinted, even when disabled.
Mutable databases/queues/payloads need separate recovery and quiescence evidence.
"""
import hashlib
import json
import re

FEATURES=('generated_token','tls','cloud','download','media','archive','managed','publisher')


def source_inventory(account,features):
    if account not in ('person-a','person-b','gateway') or type(features) is not dict:
        raise ValueError('Invalid protected inventory profile')
    result={}
    def add(alias,path,owner,required,public=False):
        result[alias]=dict(path=path,owner=owner,optional=not required,public=public)
    add('effective_options','options.json',0,True)
    # cloud-observation/startup.json is software/profile binding metadata, not
    # preserved configuration: its artifact changes across reviewed upgrades.
    # Startup validates it privately; the operator separately verifies image
    # provenance and the expected profile. Never use this file as attestation.
    # Optional while disabled; explicit observation startup requires every file.
    # Existing material is covered even when the runtime listener is not active.
    for alias,name in (('observation_config','service.json'),('observation_certificate','tls-cert.pem'),
                       ('observation_tls_key','tls-key.pem'),('observation_preservation_key','preservation.key')):
        add(alias,'cloud-observation/'+name,0,False)
    for alias,name in (('recovery_config','service.json'),('recovery_certificate','tls-cert.pem'),
                       ('recovery_tls_key','tls-key.pem'),('recovery_activation','activation.json')):
        add(alias,'cloud-recovery/'+name,0,False)
    add('observation_status','cloud-maintenance/observation/credentials.json',65532,False)
    for alias,name in (('standby_config','service.json'),('standby_certificate','tls-cert.pem'),
                       ('standby_tls_key','tls-key.pem'),('standby_callback','callback.json'),
                       ('standby_callback_ca','callback-ca.pem')):
        add(alias,'cloud-standby/'+name,0,False)

    if account=='gateway':
        add('maintenance_manifest','cloud-maintenance/complete.json',65532,False)
        if features:raise ValueError('Gateway profile has no account feature switches')
        return result
    if set(features)!=set(FEATURES) or any(type(v) is not bool for v in features.values()):
        raise ValueError('Explicit account feature profile required')
    if ((features['download'] or features['media']) and not features['cloud']) or (features['archive'] and not features['media']):
        raise ValueError('Inconsistent account feature profile')
    # Optional while disabled, but existing private health material must survive
    # upgrades and participate in drift detection. Runtime loader requires all
    # three files when explicitly enabled; these are owned by the account UID.
    for alias,name in (('backend_health_config','health.json'),
                       ('backend_health_certificate','tls-cert.pem'),('backend_health_key','tls-key.pem')):
        add(alias,'cloud-operator-health/'+name,65532,False)
    add('legacy_token','mcp-token',0,features['generated_token'])
    add('tls_certificate','tls-cert.pem',0,features['tls'],True)
    add('tls_key','tls-key.pem',0,features['tls'])
    add('tls_host','tls-host',0,features['tls'],True)
    add('legacy_aliases','slack-watch-chats.json',65532,False)
    add('managed_aliases','store/invocation-registry/slack-watch-chats.json',65532,features['managed'])
    add('registry_migration','store/invocation-registry/migration.json',65532,features['managed'])
    add('cloud_token','cloud/token',65532,features['cloud'])
    add('cloud_policy','cloud/policy.json',65532,features['cloud'])
    add('download_config','cloud-download/download.json',65532,features['download'])
    add('media_config','cloud-media/media.json',65532,features['media'])
    add('archive_config','cloud-media/archive.json',65532,features['archive'])
    add('maintenance_manifest','cloud-maintenance/complete.json',65532,features['managed'])
    for component,enabled in (('legacy',True),('http',True),('cloud',features['cloud']),
                              ('media',features['media']),('publisher',features['publisher'])):
        add('maintenance_'+component,'cloud-maintenance/'+component+'/participants.json',65532,features['managed'] and enabled)
    return result


def observation_profile(account,features,artifact_digest,*,root_owner,traversable_directories):
    """Derive public expected bindings without files, credentials or network.

    Use reviewed artifact/layout inputs, never trust a live response to choose
    its own expected software identity. Inventory equality excludes software.
    """
    if (type(artifact_digest) is not str or re.fullmatch(r'[a-f0-9]{64}',artifact_digest) is None
            or type(root_owner) is not int or root_owner<0 or type(traversable_directories) is not bool):
        raise ValueError('Invalid observation profile binding')
    inventory=source_inventory(account,features)
    profile=dict(version=1,account=account,artifact_digest=artifact_digest,inventory=inventory,
                 traversable_directories=traversable_directories,root_owner=root_owner)
    layout={k:v for k,v in profile.items() if k!='artifact_digest'}
    encode=lambda value:json.dumps(value,sort_keys=True,separators=(',',':')).encode()
    return dict(inventory=inventory,
        profile_digest=hashlib.sha256(b'ha-whatsapp-mcp/account-profile/v1\0'+encode(profile)).hexdigest(),
        inventory_digest=hashlib.sha256(b'ha-whatsapp-mcp/account-inventory/v1\0'+encode(layout)).hexdigest())
