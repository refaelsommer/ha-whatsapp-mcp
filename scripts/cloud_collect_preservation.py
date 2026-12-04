"""Operator-only preservation collection; private bounded JSON on stdin.

Requires already-authorized Supervisor I/O and explicit access to all data roots.
No environment discovery, app changes, key initialization, grants or MCP exposure.
A successful collection is not permission to deploy or proof of completeness.
"""
import json
import os
from pathlib import Path
import stat
import sys

from cloud_artifact_check import COMPONENTS,unique_pairs
from cloud_preservation_collection import collect_configuration_digests
from cloud_preservation_key import load_key
from cloud_protected_files import fingerprint_files
from cloud_protected_inventory import source_inventory
from supervisor_preservation import SupervisorSnapshotProvider
from supervisor_transport import SupervisorInventoryTransport


def collect(request,bindings,roots,features,key,*,traversable_directories=False):
    selected={};inventories={}
    def protected(role,slug):
        path,owner,identity=selected[role]
        def unchanged():
            info=path.lstat()
            if path!=path.resolve(strict=True) or (info.st_dev,info.st_ino)!=identity:
                raise ValueError('Bound data root changed')
        unchanged()
        result=fingerprint_files(path,role,inventories[role],key,root_owner=owner,
                                 traversable_directories=traversable_directories)
        unchanged()
        return result
    provider=SupervisorSnapshotProvider(request,bindings,protected)
    if (type(roots) is not dict or set(roots)!=set(COMPONENTS)
            or type(features) is not dict or set(features)!=set(COMPONENTS)
            or type(traversable_directories) is not bool):raise ValueError('Invalid preservation roots')
    identities=set()
    for role in COMPONENTS:
        item=roots[role]
        if (type(item) is not dict or set(item)!={'path','owner'} or type(item['path']) is not str
                or not 0<len(item['path'])<=4096 or type(item['owner']) is not int or item['owner']<0):raise ValueError('Invalid preservation root')
        path=Path(item['path'])
        if not path.is_absolute() or path!=path.resolve(strict=True):raise ValueError('Canonical data root required')
        info=path.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid!=item['owner']
                or stat.S_IMODE(info.st_mode)&(0o022 if traversable_directories else 0o077)):raise ValueError('Private data root unavailable')
        identity=(info.st_dev,info.st_ino)
        if identity in identities:raise ValueError('Data roots must be separate')
        identities.add(identity)
        if any(path.is_relative_to(other) or other.is_relative_to(path) for other,_,_ in selected.values()):
            raise ValueError('Data roots must not overlap')
        selected[role]=(path,item['owner'],identity)
        inventories[role]=source_inventory(role,features[role])
    return collect_configuration_digests(provider,bindings,key)


def main():
    try:
        raw=sys.stdin.buffer.read(16385)
        if not 0<len(raw)<=16384:raise ValueError()
        value=json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs,
            parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
        if type(value) is not dict or set(value)!={'supervisor_token','bindings','roots','features','key_directory','traversable_directories'}:raise ValueError()
        if type(value['key_directory']) is not str:raise ValueError()
        key_directory=Path(value['key_directory'])
        if not key_directory.is_absolute() or key_directory!=key_directory.resolve(strict=True):raise ValueError()
        transport=SupervisorInventoryTransport(value['supervisor_token'],[value['bindings'][r]['slug'] for r in COMPONENTS])
        key=load_key(key_directory)  # Existing private key only; never generate/recover.
        report=collect(transport,value['bindings'],value['roots'],value['features'],key,
                       traversable_directories=value['traversable_directories'])
        print(json.dumps(report,sort_keys=True));return 0
    except Exception:
        print('{"error":"Preservation collection unavailable; review authorized roots and profile","execution_authorized":false}')
        return 2


if __name__=='__main__':raise SystemExit(main())
