"""Private-file backup verification; never extract, restore or authorize rollout.

Requires pinned SecureTar in the operator environment. Limits are checked before
and after reads; a hosting worker must separately enforce hard CPU/memory/wall
limits, because a cooperative deadline cannot interrupt blocked filesystem I/O.
"""
from contextlib import ExitStack
import gzip
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tarfile
import time

from cloud_artifact_check import COMPONENTS
from cloud_rollout_journal import identifier
from supervisor_job_protocol import _unique
from cloud_sqlite_integrity import verify_sqlite_image,MAX_SQLITE_BYTES


class BackupArchiveError(ValueError):
    pass


class _CheckedReader:
    def __init__(self,source,check,consume=None):
        self.source,self.check,self.consume=source,check,consume
    def read(self,size):
        self.check()
        # Refuse giant PAX/header allocations and unbounded library reads.
        if type(size) is not int or not 0<=size<=2*1024*1024: raise ValueError()
        data=self.source.read(size)
        self.check()
        if self.consume is not None:self.consume(len(data))
        return data
    def seek(self,*args):
        self.check();result=self.source.seek(*args);self.check();return result
    def tell(self):return self.source.tell()
    def seekable(self):
        self.check()
        return getattr(self.source,'seekable',lambda:False)()


def _required_files(value):
    """Copy a bounded caller-reviewed content manifest; never discover paths."""
    if value is None:return None
    if type(value) is not dict or set(value)!=set(COMPONENTS):raise ValueError()
    result={};count=0
    for role,items in value.items():
        if type(items) is not dict or not items:raise ValueError()
        result[role]={}
        for name,item in items.items():
            count+=1
            if (count>256 or type(name) is not str or not 0<len(name)<=512
                    or '\\' in name or '\0' in name or name.startswith('/')
                    or any(part in ('','.','..') for part in name.split('/'))
                    or type(item) is not dict):raise ValueError()
            absent=set(item)=={'absent'} and item['absent'] is True
            if not absent and (not {'size','sha256'} <= set(item) or not set(item) <= {'size','sha256','sqlite','uid','gid','device_jid'}
                    or ('sqlite' in item and item['sqlite'] is not True)
                    or ('device_jid' in item and (role=='gateway' or name!='data/store/whatsapp.db'
                        or item.get('sqlite') is not True or type(item['device_jid']) is not str
                        or not 1<=len(item['device_jid'])<=255
                        or any(ord(c)<33 or ord(c)==127 for c in item['device_jid'])))
                    or any(key in item and (type(item[key]) is not int or not 0<=item[key]<=2147483647) for key in ('uid','gid'))
                    or type(item['size']) is not int or not 0<=item['size']<=2**40
                    or type(item['sha256']) is not str
                    or re.fullmatch('[a-f0-9]{64}',item['sha256']) is None):raise ValueError()
            result[role][name]=dict(item)
    devices=[item['device_jid'] for items in result.values() for item in items.values() if 'device_jid' in item]
    if len(set(devices))!=len(devices):raise ValueError()
    for items in result.values():
        for name,item in items.items():
            if item.get('sqlite') is True:
                if not 100<=item['size']<=MAX_SQLITE_BYTES:raise ValueError()
                if any(items.get(name+suffix)!={'absent':True} for suffix in ('-wal','-shm','-journal')):raise ValueError()
    return result



def _required_permissions(key, mode):
    # These are the only public file paths in the reviewed source inventory.
    # Credentials, databases and other selected content remain owner-only.
    public = key in ('data/tls-cert.pem','data/tls-host')
    forbidden = 0o7133 if public else 0o7177
    if type(mode) is not int or mode < 0 or mode > 0o7777 or not mode & 0o400 or mode & forbidden:
        raise ValueError()


def _required_directory_permissions(mode):
    # This is a safe-mode floor only, not exact source directory attestation.
    if (type(mode) is not int or not 0<=mode<=0o7777 or mode&0o7022
            or mode&0o500!=0o500):raise ValueError()


def _required_directories(value):
    """Exact private data-directory requirements, including the data root."""
    if value is None:return None
    if type(value) is not dict or set(value)!=set(COMPONENTS):raise ValueError()
    result={};count=0
    for role,items in value.items():
        if type(items) is not dict or 'data' not in items:raise ValueError()
        result[role]={}
        for path,fact in items.items():
            count+=1
            if (count>512 or type(path) is not str or len(path)>512
                    or (path!='data' and not path.startswith('data/')) or '\\' in path or '\0' in path
                    or any(p in ('','.','..') for p in path.split('/'))
                    or type(fact) is not dict or set(fact)!={'uid','gid','mode'}
                    or any(type(fact[k]) is not int or not 0<=fact[k]<=2147483647 for k in ('uid','gid'))):raise ValueError()
            _required_directory_permissions(fact['mode'])
            result[role][path]=dict(fact)
        for path in items:
            if path!='data' and path.rsplit('/',1)[0] not in items:raise ValueError()
    return result


def verify_backup_archive(path,backup_slug,bindings,expected_sha256,*,password=None,
                          max_archive_bytes=2_000_000_000,max_plaintext_bytes=4_000_000_000,
                          max_members=100000,timeout=120,monotonic=time.monotonic,required_files=None,require_data_coverage=False,required_directories=None):
    """Verify a caller-bound private copy without opening any other source.

    Expected hash and role identities must come from trusted acquisition/state;
    this function cannot authenticate their origin. Input is retained unchanged.
    No plaintext paths, names, passwords or raw metadata leave the function.
    """
    try:
        required=_required_files(required_files)
        directories=_required_directories(required_directories)
        if directories is not None and require_data_coverage is not True:raise ValueError()
        if type(require_data_coverage) is not bool or (require_data_coverage and required is None):raise ValueError()
        from securetar import SecureTarDecryptStream, SecureTarHeader, SecureTarRootKeyContext
        if version('securetar')!='2026.10.0':raise ValueError()
        if (not identifier(backup_slug) or type(bindings) is not dict or set(bindings)!=set(COMPONENTS)
                or type(expected_sha256) is not str or re.fullmatch('[a-f0-9]{64}',expected_sha256) is None
                or (password is not None and (type(password) is not str or not 0<len(password)<=4096))):raise ValueError()
        for value,upper in ((max_archive_bytes,2**40),(max_plaintext_bytes,2**40),(max_members,1000000)):
            if type(value) is not int or not 0<value<=upper:raise ValueError()
        if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0<timeout<=300:raise ValueError()
        bound={}
        for role,item in bindings.items():
            if (type(item) is not dict or set(item)!={'slug','version'} or not identifier(item['slug'])
                    or type(item['version']) is not str or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}',item['version']) is None):raise ValueError()
            bound[role]=dict(item)
        if len({v['slug'] for v in bound.values()})!=3:raise ValueError()
        started=last=monotonic()
        def check():
            nonlocal last
            now=monotonic()
            if (type(now) not in (int,float) or not math.isfinite(now)
                    or not 0<=started<=last<=now<=started+timeout):raise ValueError()
            last=now
        check()
        path=Path(path)
        if not path.is_absolute() or path!=path.resolve(strict=True):raise ValueError()
        def identity(info):
            return (info.st_dev,info.st_ino,info.st_size,info.st_mode,info.st_uid,info.st_nlink,info.st_mtime_ns,info.st_ctime_ns)
        initial=path.lstat()
        if (not stat.S_ISREG(initial.st_mode) or initial.st_uid!=os.geteuid()
                or stat.S_IMODE(initial.st_mode)!=0o600 or initial.st_nlink!=1
                or not 0<initial.st_size<=max_archive_bytes):raise ValueError()
        plain_bytes=members=0
        def consume(count):
            nonlocal plain_bytes
            plain_bytes+=count
            if plain_bytes>max_plaintext_bytes:raise ValueError()
        def name(member):
            nonlocal members
            members+=1
            if members>max_members or '\\' in member.name or '\0' in member.name:raise ValueError()
            value=PurePosixPath(member.name)
            if (value.is_absolute() or '..' in value.parts or member.sparse is not None
                    or not (member.isfile() or member.isdir())):raise ValueError()
            return str(value)
        with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as source:
            if identity(os.fstat(source.fileno()))!=identity(initial):raise ValueError()
            def hash_file():
                source.seek(0);digest=hashlib.sha256();total=0
                while True:
                    check();chunk=source.read(65536);check()
                    if not chunk:break
                    total+=len(chunk)
                    if total>initial.st_size:raise ValueError()
                    digest.update(chunk)
                if total!=initial.st_size or digest.hexdigest()!=expected_sha256:raise ValueError()
                source.seek(0)
            hash_file()
            with tarfile.open(fileobj=_CheckedReader(source,check),mode='r:') as outer:
                entries={}
                for member in outer:
                    key=name(member)
                    if key in entries:raise ValueError()
                    entries[key]=member
                meta=entries.get('backup.json')
                if meta is None or not meta.isfile() or not 0<meta.size<=1024*1024:raise ValueError()
                with outer.extractfile(meta) as stream:
                    data=json.loads(stream.read(meta.size).decode('utf-8'),object_pairs_hook=_unique,
                        parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
                if (type(data) is not dict or data.get('slug')!=backup_slug
                        or type(data.get('protected')) is not bool or type(data.get('compressed')) is not bool
                        or data.get('version') not in (1,2) or type(data.get('version')) is not int
                        or (password is not None)!=data['protected'] or type(data.get('addons')) is not list):raise ValueError()
                apps={}
                for app in data['addons']:
                    if type(app) is not dict or not identifier(app.get('slug')) or app['slug'] in apps:raise ValueError()
                    apps[app['slug']]=app.get('version')
                if any(apps.get(item['slug'])!=item['version'] for item in bound.values()):raise ValueError()
                root_key=SecureTarRootKeyContext(password) if password is not None else None
                results={}
                for role,item in bound.items():
                    check()
                    key=item['slug']+'.tar'+('.gz' if data['compressed'] else '')
                    member=entries.get(key)
                    if member is None or not member.isfile() or member.size<=0:raise ValueError()
                    with ExitStack() as stack:
                        raw=stack.enter_context(outer.extractfile(member))
                        checked=_CheckedReader(raw,check)
                        cipher=None
                        if root_key is not None:
                            cipher=SecureTarHeader.from_bytes(checked).version
                            checked.seek(0)
                            decoded=stack.enter_context(SecureTarDecryptStream(checked,ciphertext_size=member.size,root_key_context=root_key))
                        else:decoded=checked
                        plain=stack.enter_context(gzip.GzipFile(fileobj=decoded,mode='rb')) if data['compressed'] else decoded
                        bounded=_CheckedReader(plain,check,consume)
                        seen=set();verified_directories=set();files=0;file_bytes=0;verified=set();sqlite_verified=0;devices_verified=0
                        absent=set() if required is None else {p for p,v in required[role].items() if v.get('absent') is True}
                        present=set() if required is None else set(required[role])-absent
                        with tarfile.open(fileobj=bounded,mode='r|') as inner:
                            for part in inner:
                                key=name(part)
                                if any(key==p or key.startswith(p+'/') for p in absent):raise ValueError()
                                if key in seen:raise ValueError()
                                seen.add(key)
                                if require_data_coverage and part.isdir() and (key=='data' or key.startswith('data/')):
                                    if part.size!=0:raise ValueError()
                                    _required_directory_permissions(part.mode)
                                if directories is not None and (key=='data' or key.startswith('data/')):
                                    expected_directory=directories[role].get(key)
                                    if part.isdir():
                                        if expected_directory is None or any(getattr(part,k)!=v for k,v in expected_directory.items()):raise ValueError()
                                        verified_directories.add(key)
                                    elif expected_directory is not None or key.rsplit('/',1)[0] not in directories[role]:raise ValueError()
                                if part.isfile():
                                    if not 0<=part.size<=max_plaintext_bytes:raise ValueError()
                                    files+=1;size=0
                                    expected=None if required is None else required[role].get(key)
                                    if require_data_coverage and (key=='data' or (key.startswith('data/') and expected is None)):
                                        raise ValueError()
                                    if expected is not None:
                                        if part.size!=expected['size']:raise ValueError()
                                        _required_permissions(key,part.mode)
                                        if 'uid' in expected and (type(part.uid) is not int or part.uid!=expected['uid']):raise ValueError()
                                        if 'gid' in expected and (type(part.gid) is not int or part.gid!=expected['gid']):raise ValueError()
                                    digest=hashlib.sha256() if expected is not None else None
                                    sqlite_data=bytearray() if expected is not None and expected.get('sqlite') is True else None
                                    with inner.extractfile(part) as content:
                                        while chunk:=content.read(65536):
                                            check();size+=len(chunk)
                                            if digest is not None:digest.update(chunk)
                                            if sqlite_data is not None:
                                                if len(sqlite_data)+len(chunk)>MAX_SQLITE_BYTES:raise ValueError()
                                                sqlite_data.extend(chunk)
                                    if size!=part.size:raise ValueError()
                                    if expected is not None:
                                        if digest.hexdigest()!=expected['sha256']:raise ValueError()
                                        verified.add(key)
                                    if sqlite_data is not None:
                                        kind={'data/store/whatsapp.db':'whatsapp',
                                              'data/cloud-maintenance/gate/maintenance.sqlite3':'maintenance',
                                              'data/cloud-maintenance/invocations/invocations.sqlite3':'invocation',
                                              'data/cloud-media/ledger/media.sqlite3':'media'}.get(key)
                                        verify_sqlite_image(sqlite_data,check,kind=kind,account=role if kind else None,
                                            device_jid=expected.get('device_jid'))
                                        sqlite_verified+=1
                                        devices_verified+=int('device_jid' in expected)
                                        del sqlite_data
                                    file_bytes+=size
                        # Consume trailers/final ciphertext frames even after tar EOF.
                        while bounded.read(65536):pass
                        if files==0 or (required is not None and verified!=present):raise ValueError()
                        if directories is not None and verified_directories!=set(directories[role]):raise ValueError()
                        results[role]=dict(version=item['version'],files=files,file_bytes=file_bytes,
                            required_directories_verified=len(verified_directories),cipher_version=cipher,required_files_verified=len(verified),required_absences_verified=len(absent),sqlite_files_verified=sqlite_verified,device_identities_verified=devices_verified)
            hash_file()
            if identity(os.fstat(source.fileno()))!=identity(initial) or identity(path.lstat())!=identity(initial):raise ValueError()
        check()
        return dict(result='bound_archive_read_verified',archive_sha256=expected_sha256,
            archive_bytes=initial.st_size,plaintext_bytes=plain_bytes,components=results,
            authenticated_encryption_verified=all(v['cipher_version']==3 for v in results.values()),
            source_authenticated=False,recovery_verified=False,execution_authorized=False,
            plaintext_written=False,required_content_verified=required is not None,
            data_file_coverage_verified=require_data_coverage,directory_metadata_verified=directories is not None)
    except Exception:
        raise BackupArchiveError('Bound backup archive unavailable or inconsistent') from None
