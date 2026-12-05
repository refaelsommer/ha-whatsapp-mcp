"""Private account-local recovery content collection; no archive or restore action.

Explicit reviewed files only. Caller must establish source provenance, complete
inventory and approved maintenance. Output contains sensitive path/content hashes;
keep it private and pass it to backup verification, never public logs or MCP tools.
"""
import hashlib
import math
import os
from pathlib import Path
import stat
import time
from cloud_account_observation import ROLES
from cloud_directory_metadata import directory_facts, verify_file_parents
from cloud_maintenance_gate import MaintenanceGate
from cloud_maintenance_status import MaintenanceStatusClient


class RecoveryManifestError(ValueError):
    pass


def _source_roster(root_fd, entries, sockets, check, root_owner):
    """Metadata-only closed-tree check; never read or follow unknown objects."""
    if type(sockets) is not dict or len(sockets)>32:raise ValueError()
    for path,item in sockets.items():
        if (type(path) is not str or not 0<len(path)<=507 or '\\' in path or '\0' in path
                or any(p in ('','.','..') for p in path.split('/')) or path in entries
                or type(item) is not dict or set(item)!={'owner','group'}
                or any(type(v) is not int or not 0<=v<=2147483647 for v in item.values())):raise ValueError()
    allowed_owners={root_owner}|{v['owner'] for v in entries.values()}|{v['owner'] for v in sockets.values()}
    result={};device=os.fstat(root_fd).st_dev
    def stamp(info):
        return (info.st_dev,info.st_ino,info.st_mode,info.st_uid,info.st_gid,
                info.st_size,info.st_mtime_ns,info.st_ctime_ns,info.st_nlink)
    def visit(fd,prefix,depth):
        check()
        if depth>16:raise ValueError()
        initial=os.fstat(fd)
        if (initial.st_dev!=device or not stat.S_ISDIR(initial.st_mode)
                or initial.st_uid not in allowed_owners or stat.S_IMODE(initial.st_mode)&0o7022
                or stat.S_IMODE(initial.st_mode)&0o500!=0o500):raise ValueError()
        result[prefix]=stamp(initial)
        with os.scandir(fd) as children:
            for child in children:
                check()
                if len(result)>=512:raise ValueError()
                name=prefix+'/'+child.name if prefix else child.name
                info=os.stat(child.name,dir_fd=fd,follow_symlinks=False)
                if info.st_dev!=device:raise ValueError()
                if stat.S_ISDIR(info.st_mode):
                    nested=os.open(child.name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                    try:
                        if stamp(os.fstat(nested))!=stamp(info):raise ValueError()
                        visit(nested,name,depth+1)
                    finally:os.close(nested)
                elif stat.S_ISREG(info.st_mode):
                    if name not in entries or info.st_nlink!=1:raise ValueError()
                    result[name]=stamp(info)
                elif stat.S_ISSOCK(info.st_mode):
                    binding=sockets.get(name)
                    if (binding is None or info.st_uid!=binding['owner'] or info.st_gid!=binding['group']
                            or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1):raise ValueError()
                    result[name]=stamp(info)
                else:raise ValueError()
                if stamp(os.stat(child.name,dir_fd=fd,follow_symlinks=False))!=stamp(info):raise ValueError()
        if stamp(os.fstat(fd))!=stamp(initial):raise ValueError()
        check()
    visit(root_fd,'',0)
    return result


def collect_recovery_files(root,account,inventory,status,expected_cycle,*,root_owner,
                           max_bytes=4_000_000_000,timeout=120,monotonic=time.monotonic,socket_inventory=None):
    """Two stable reads of declared files under the same stopped held cycle.

    Inventory keys are relative to the account data root; values have exact owner
    and optional fields. Missing optional paths produce explicit absence entries.
    Bounds are cooperative; production callers need an owned bounded worker.
    Never opens another process's SQLite database or creates a snapshot/sidecar.
    """
    root_fd=None
    try:
        if (account not in ROLES or type(status) not in (MaintenanceGate,MaintenanceStatusClient)
                or status.account!=account or type(inventory) is not dict or not 0<len(inventory)<=256
                or type(root_owner) is not int or root_owner<0
                or type(max_bytes) is not int or not 0<max_bytes<=2**40
                or type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<timeout<=300):raise ValueError()
        entries={}
        for name,item in inventory.items():
            if (type(name) is not str or not 0<len(name)<=507 or '\\' in name or '\0' in name
                    or any(p in ('','.','..') for p in name.split('/'))
                    or type(item) is not dict or not {'owner','optional'}<=set(item)<= {'owner','optional','public','parent_owner','group'}
                    or type(item.get('public',False)) is not bool
                    or type(item['owner']) is not int or item['owner']<0
                    or ('group' in item and (type(item['group']) is not int or not 0<=item['group']<=2147483647))
                    or type(item.get('parent_owner',item['owner'])) is not int
                    or item.get('parent_owner',item['owner'])<0 or type(item['optional']) is not bool):raise ValueError()
            entries[name]=dict(item)
        path=Path(root)
        if not path.is_absolute() or path!=path.resolve(strict=True):raise ValueError()
        start=last=monotonic()
        def check():
            nonlocal last
            now=monotonic()
            if (type(now) not in (int,float) or not math.isfinite(now)
                    or not 0<=start<=last<=now<=start+timeout):raise ValueError()
            last=now
        def stamp(info):
            return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,
                    info.st_mode,info.st_uid,info.st_gid,info.st_nlink)
        def directory(fd,owners):
            info=os.fstat(fd)
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid not in owners
                    or stat.S_IMODE(info.st_mode)&0o7022 or stat.S_IMODE(info.st_mode)&0o500!=0o500):raise ValueError()
            return info
        root_fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        root_identity=stamp(directory(root_fd,{root_owner}))
        def held():
            check();value=status.status();check()
            cycle_field='maintenance_id' if type(status) is MaintenanceGate else 'cycle_fingerprint'
            if (value[cycle_field]!=expected_cycle or value['phase']!='held'
                    or any(value[k]!=0 for k in ('active','supervision_active','unknown'))):raise ValueError()
            return value
        before=held();passes=[]
        for _ in range(2):
            roster=None if socket_inventory is None else _source_roster(root_fd,entries,socket_inventory,check,root_owner)
            result={};identities={};total=0
            for name,item in entries.items():
                check();parent=os.dup(root_fd);fd=None
                try:
                    try:
                        parts=name.split('/')
                        for part in parts[:-1]:
                            next_fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
                            os.close(parent);parent=next_fd;directory(parent,{root_owner,item.get('parent_owner',item['owner'])})
                        fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
                    except FileNotFoundError:
                        if not item['optional']:raise
                        result['data/'+name]={'absent':True};identities[name]=None
                        continue
                    initial=os.fstat(fd)
                    if (not stat.S_ISREG(initial.st_mode) or initial.st_uid!=item['owner'] or initial.st_nlink!=1
                            or ('group' in item and initial.st_gid!=item['group'])
                            or not stat.S_IMODE(initial.st_mode)&0o400
                            or stat.S_IMODE(initial.st_mode)&(0o7133 if item.get('public',False) else 0o7177) or not 0<=initial.st_size<=max_bytes):raise ValueError()
                    digest=hashlib.sha256();size=0
                    while True:
                        check();chunk=os.read(fd,65536);check()
                        if not chunk:break
                        size+=len(chunk);total+=len(chunk)
                        if total>max_bytes or size>initial.st_size:raise ValueError()
                        digest.update(chunk)
                    verify=os.dup(root_fd)
                    try:
                        for part in parts[:-1]:
                            next_fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=verify)
                            os.close(verify);verify=next_fd;directory(verify,{root_owner,item.get('parent_owner',item['owner'])})
                        current=os.stat(parts[-1],dir_fd=verify,follow_symlinks=False)
                    finally:os.close(verify)
                    if (size!=initial.st_size or stamp(initial)!=stamp(os.fstat(fd))
                            or stamp(initial)!=stamp(current)):raise ValueError()
                    result['data/'+name]=dict(size=size,sha256=digest.hexdigest());identities[name]=stamp(initial)
                finally:
                    if fd is not None:os.close(fd)
                    os.close(parent)
            if stamp(os.stat(path,follow_symlinks=False))!=root_identity or path!=path.resolve(strict=True):raise ValueError()
            if held()!=before:raise ValueError()
            if roster is not None and _source_roster(root_fd,entries,socket_inventory,check,root_owner)!=roster:raise ValueError()
            passes.append((result,identities,roster))
        if passes[0]!=passes[1]:raise ValueError()
        check()
        directories=None
        if socket_inventory is not None:
            directories=directory_facts({'data'+('/'+path if path else ''):
                dict(uid=facts[3],gid=facts[4],mode=stat.S_IMODE(facts[2]))
                for path,facts in passes[1][2].items() if stat.S_ISDIR(facts[2])})
            verify_file_parents(passes[1][0],directories)
        return dict(account=account,required_files=passes[1][0],required_directories=directories,stable_across_reads=True,
                    regular_file_coverage_verified=socket_inventory is not None,
                    inventory_complete=False,recovery_verified=False,execution_authorized=False)
    except Exception:
        raise RecoveryManifestError('Private recovery source unavailable or changed') from None
    finally:
        if root_fd is not None:os.close(root_fd)
