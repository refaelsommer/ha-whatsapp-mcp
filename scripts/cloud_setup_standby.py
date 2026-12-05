"""Offline provisioning of the three explicitly reviewed maintenance endpoints."""
import copy
import json
from pathlib import Path

from cloud_account_observation import ROLES
from cloud_maintenance_provision import _sync
from cloud_observation_service import _private_directory
from cloud_operator_callback_config import _config, initialize_operator_callback, load_operator_callbacks
from cloud_operator_parent_config import _parent, initialize_operator_parent, load_operator_parents

FIELDS={'host','port','certificate','private_key','callback_token','parent_control_token',
        'observation_token','parent_url','parent_ca'}


def review_setup_standby(accounts,profiles):
    """Validate explicit inputs offline; matching TLS keys checked on private write."""
    value=copy.deepcopy(accounts)
    if type(value) is not dict or set(value)!=set(ROLES) or type(profiles) is not dict or set(profiles)!=set(ROLES):raise ValueError()
    tokens=[];addresses=set();urls=set()
    for role,item in value.items():
        if type(item) is not dict or set(item)!=FIELDS:raise ValueError()
        for field in ('certificate','private_key','parent_ca'):
            if type(item[field]) is not str or not 0<len(item[field])<=16384:raise ValueError()
            item[field]=item[field].encode('ascii')
        config={k:item[k] for k in ('host','port','callback_token','parent_control_token','observation_token')}
        _config(json.dumps(dict(config,version=1,account=role)).encode(),role)
        _parent(json.dumps(dict(version=1,account=role,url=item['parent_url'],profile_digest=profiles[role])).encode(),item['parent_ca'],role)
        tokens.extend(config[k] for k in ('callback_token','parent_control_token','observation_token'))
        addresses.add((item['host'],item['port']));urls.add(item['parent_url'])
    if len(set(tokens))!=9 or len(addresses)!=3 or len(urls)!=3:raise ValueError()
    return value


def provision_setup_standby(directory,accounts,profiles):
    """Exclusive retained-state writes; never identity-read, bind or request standby."""
    try:
        value=review_setup_standby(accounts,profiles)
        root=Path(directory)
        if not root.is_absolute():raise ValueError()
        parent=_private_directory(root.parent)
        root.mkdir(mode=0o700);_sync(root.parent);identity=_private_directory(root)
        for role,item in value.items():
            initialize_operator_callback(root,role,**{k:item[k] for k in FIELDS-{'parent_url','parent_ca'}})
            initialize_operator_parent(root,role,url=item['parent_url'],profile_digest=profiles[role],ca_pem=item['parent_ca'])
        callbacks=load_operator_callbacks(root);load_operator_parents(root,callbacks)
        if _private_directory(root.parent)!=parent or _private_directory(root)!=identity:raise ValueError()
    except Exception:
        raise ValueError('Standby setup unavailable; retained private state requires review') from None
