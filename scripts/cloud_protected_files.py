"""Fingerprint an explicit private configuration-file inventory, read-only.

No discovery, defaults, mutation or claim the caller's inventory is complete.
Trusted canonical parent paths and a maintenance barrier remain caller duties.
Never include mutable archives, queues, ledgers or media payloads here.
"""
import hashlib
import hmac
import os
import re
import stat
import time


class ProtectedFilesError(ValueError):
    pass


def fingerprint_files(root,account,inventory,key,*,root_owner,traversable_directories=False,monotonic=time.monotonic):
    root_fd=None
    try:
        if (account not in ('person-a','person-b','gateway') or type(inventory) is not dict
                or not 0<len(inventory)<=64 or type(key) is not bytes or not 32<=len(key)<=64
                or type(root_owner) is not int or root_owner<0 or type(traversable_directories) is not bool):raise ValueError()
        entries={};paths=set()
        for name,item in inventory.items():
            if (type(name) is not str or re.fullmatch(r'[a-z][a-z0-9_]{0,63}',name) is None
                    or type(item) is not dict or set(item) not in ({'path','owner','optional'},{'path','owner','optional','public'})
                    or type(item.get('public',False)) is not bool
                    or type(item['owner']) is not int or item['owner']<0 or type(item['optional']) is not bool
                    or type(item['path']) is not str):raise ValueError()
            parts=item['path'].split('/')
            if not 1<=len(parts)<=8 or any(re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}',p) is None for p in parts):raise ValueError()
            if item['path'] in paths:raise ValueError()
            paths.add(item['path']);entries[name]=(parts,item['owner'],item['optional'],item.get('public',False))
        def private_dir(fd,owners):
            info=os.fstat(fd)
            if not stat.S_ISDIR(info.st_mode) or info.st_uid not in owners or stat.S_IMODE(info.st_mode)&(0o022 if traversable_directories else 0o077):raise ValueError()
            return info
        def stamp(info):return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns,info.st_ctime_ns,info.st_mode,info.st_uid,info.st_gid,info.st_nlink)
        start=monotonic()
        def deadline():
            elapsed=monotonic()-start
            if not 0<=elapsed<=30:raise ValueError()
        root_fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        initial=private_dir(root_fd,{root_owner})
        result={};total=0
        for name,(parts,owner,optional,public) in entries.items():
            deadline();parent=os.dup(root_fd);fd=None
            try:
                try:
                    for part in parts[:-1]:
                        next_fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
                        os.close(parent);parent=next_fd
                        private_dir(parent,{root_owner,owner})
                    fd=os.open(parts[-1],os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=parent)
                except FileNotFoundError:
                    if not optional:raise
                    result[name]={'state':'absent'}
                    continue
                before=os.fstat(fd)
                if (not stat.S_ISREG(before.st_mode) or before.st_uid!=owner or before.st_nlink!=1
                        or stat.S_IMODE(before.st_mode)&(0o133 if public else 0o177) or not 0<=before.st_size<=1024*1024):raise ValueError()
                digest=hmac.new(key,b'ha-whatsapp-mcp/protected-file/v1\0'+account.encode()+b'\0'+name.encode()+b'\0'+'/'.join(parts).encode()+b'\0',hashlib.sha256)
                size=0
                while True:
                    deadline();chunk=os.read(fd,65536)
                    if not chunk:break
                    size+=len(chunk);total+=len(chunk)
                    if size>1024*1024 or total>4*1024*1024:raise ValueError()
                    digest.update(chunk)
                after=os.fstat(fd)
                # Re-resolve from the held root: the original parent descriptor
                # alone could still refer to a directory renamed during reading.
                verify=os.dup(root_fd)
                try:
                    for part in parts[:-1]:
                        next_fd=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=verify)
                        os.close(verify);verify=next_fd
                        private_dir(verify,{root_owner,owner})
                    current=os.stat(parts[-1],dir_fd=verify,follow_symlinks=False)
                finally:os.close(verify)
                if size!=before.st_size or stamp(before)!=stamp(after) or stamp(after)!=stamp(current):raise ValueError()
                result[name]={'state':'present','size':size,'mode':stat.S_IMODE(after.st_mode),
                    'uid':after.st_uid,'gid':after.st_gid,'hmac_sha256':digest.hexdigest()}
            finally:
                if fd is not None:os.close(fd)
                os.close(parent)
        deadline()
        current=os.stat(root,follow_symlinks=False)
        if (current.st_dev,current.st_ino)!=(initial.st_dev,initial.st_ino):raise ValueError()
        private_dir(root_fd,{root_owner})
        return {'files':result}
    except Exception:
        raise ProtectedFilesError('Declared protected configuration unavailable or changed') from None
    finally:
        if root_fd is not None:os.close(root_fd)
