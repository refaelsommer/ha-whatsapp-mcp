"""Reviewed recovery source paths for the current A/B/gateway source layout.

No filesystem discovery or provenance claim. Caller binds the exact deployed
artifact/features and verifies complete runtime state before using this catalog.
"""
import hashlib
import json
from cloud_protected_inventory import observation_profile


def recovery_inventory(account,features,artifact_digest,*,root_owner=0):
    profile=observation_profile(account,features,artifact_digest,root_owner=root_owner,
                                traversable_directories=True)
    result={item['path']:dict(owner=item['owner'],optional=item['optional'],public=item.get('public',False))
            for item in profile['inventory'].values()}
    # A restore must retain its reviewed software binding too, even though that
    # binding deliberately does not participate in configuration drift hashes.
    result['cloud-observation/startup.json']=dict(owner=0,optional=True,public=False)
    # Revision 2 accounts for persistent regular lock files. They are hashed,
    # never ignored as empty or used to infer a live process after restore.
    result['cloud-maintenance/gate/owner.lock']=dict(owner=65532,optional=True,public=False)
    if account!='gateway':
        for path in ('cloud-maintenance/invocations/owner.lock','cloud-media/ledger/owner.lock'):
            result[path]=dict(owner=65532,optional=True,public=False)
        # configure_media runs in the root supervisor before service children.
        # Its containing directory is deliberately chowned to the service UID.
        result['cloud-media/supervisor.lock']=dict(owner=0,parent_owner=65532,optional=True,public=False)
    databases=[]
    def database(path,required):
        databases.append(path)
        result[path]=dict(owner=65532,optional=not required,public=False)
        for suffix in ('-wal','-shm','-journal'):
            result[path+suffix]=dict(owner=65532,optional=True,public=False)
    database('cloud-maintenance/gate/maintenance.sqlite3',False if account=='gateway' else features['managed'])
    if account!='gateway':
        database('store/whatsapp.db',True)
        database('cloud-maintenance/invocations/invocations.sqlite3',features['publisher'])
        database('cloud-media/ledger/media.sqlite3',features['media'])
    # Candidate runtime uses root:root or the dedicated 65532:65532 service.
    # Existing files with a different group require review, never repair here.
    for item in result.values():item['group']=item['owner']
    sockets={'cloud-maintenance/observation/status.sock':dict(owner=65532,group=65532)}
    if account!='gateway':
        for component in ('legacy','http','cloud','media','publisher'):
            sockets['cloud-maintenance/'+component+'/controller.sock']=dict(owner=65532,group=65532)
        for name in ('provider.sock','rpc.sock','archive.sock'):
            sockets['cloud-media/'+name]=dict(owner=65532,group=65532)
        sockets['store/dot-events.sock']=dict(owner=65532,group=65532)
    layout=dict(revision=5,account=account,profile_digest=profile['profile_digest'],
                inventory=result,sqlite_paths=databases,sockets=sockets)
    digest=hashlib.sha256(b'ha-whatsapp-mcp/recovery-inventory/v1\0'+
        json.dumps(layout,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return dict(account=account,profile_digest=profile['profile_digest'],inventory_revision=5,inventory_digest=digest,inventory=result,socket_inventory=sockets,
                sqlite_paths=databases,inventory_complete=False,execution_authorized=False)


def bind_sqlite_checks(manifest,reviewed_paths):
    """Opt in only present, sidecar-free reviewed databases; never drop WAL.

    An absent optional database stays absent. A present sidecar requires another
    verified recovery strategy; no automatic checkpoint or hash-only fallback.
    """
    import copy
    from cloud_account_observation import ROLES
    from cloud_backup_archive import _required_files
    value=_required_files(manifest)
    if value is None or type(reviewed_paths) is not dict or set(reviewed_paths)!=set(ROLES):raise ValueError()
    value=copy.deepcopy(value)
    for role,paths in reviewed_paths.items():
        if type(paths) is not list or any(type(p) is not str for p in paths) or len(set(paths))!=len(paths):raise ValueError()
        for path in paths:
            key='data/'+path
            if key not in value[role]:raise ValueError()
            if any(value[role].get(key+suffix)!={'absent':True} for suffix in ('-wal','-shm','-journal')):raise ValueError()
            if value[role][key]!={'absent':True}:value[role][key]['sqlite']=True
    return _required_files(value)


def bind_owner_checks(manifest,inventories):
    """Bind present archive members to the same reviewed source owner UIDs."""
    from cloud_account_observation import ROLES
    from cloud_backup_archive import _required_files
    value=_required_files(manifest)
    if value is None or type(inventories) is not dict or set(inventories)!=set(ROLES):raise ValueError()
    for role,inventory in inventories.items():
        if type(inventory) is not dict or set(value[role])!={'data/'+p for p in inventory}:raise ValueError()
        for path,source in inventory.items():
            uid=source['owner']
            if type(uid) is not int or not 0<=uid<=2147483647:raise ValueError()
            if value[role]['data/'+path].get('absent') is not True:
                value[role]['data/'+path]['uid']=uid
                if 'group' in source:
                    gid=source['group']
                    if type(gid) is not int or not 0<=gid<=2147483647:raise ValueError()
                    value[role]['data/'+path]['gid']=gid
    return _required_files(value)


def reviewed_device_bindings(value):
    """Freeze exact independently reviewed device IDs; never infer or discover."""
    from cloud_artifact_check import COMPONENTS
    if (type(value) is not dict or set(value)!=set(COMPONENTS[:2])
            or any(type(v) is not str or not 1<=len(v)<=255
                   or any(ord(c)<33 or ord(c)==127 for c in v) for v in value.values())
            or len(set(value.values()))!=2):raise ValueError('Invalid private device bindings')
    return dict(value)


def bind_device_checks(manifest,device_jids):
    """Attach reviewed IDs only to already selected sidecar-free account DBs."""
    from cloud_backup_archive import _required_files
    expected=reviewed_device_bindings(device_jids);value=_required_files(manifest)
    if value is None:raise ValueError('Missing recovery manifest')
    for role,device in expected.items():
        facts=value[role].get('data/store/whatsapp.db')
        if (type(facts) is not dict or facts.get('sqlite') is not True
                or ('device_jid' in facts and facts['device_jid']!=device)):
            raise ValueError('Device binding cannot be attached to recovery manifest')
        facts['device_jid']=device
    return _required_files(value)
