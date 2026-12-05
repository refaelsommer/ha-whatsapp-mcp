"""Install a hash-approved integration archive locally; never restart HA.

Trusted operator command, not an MCP tool. Existing installations are refused.
The expected archive hash must be reviewed independently, not read from the ZIP.
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import zipfile

from cloud_artifact_check import unique_pairs
from cloud_operator_bootstrap import _parent
from cloud_maintenance_provision import _sync

DOMAIN='whatsapp_cloud_setup'
PREFIX='custom_components/'+DOMAIN+'/'
MAX_ARCHIVE=16*1024*1024
MAX_EXPANDED=32*1024*1024


def verified_files(data, expected_sha256):
    """Return only bounded, exactly manifested package files; no extraction."""
    if (type(data) is not bytes or not 0<len(data)<=MAX_ARCHIVE
            or type(expected_sha256) is not str or re.fullmatch('[a-f0-9]{64}',expected_sha256) is None
            or hashlib.sha256(data).hexdigest()!=expected_sha256):raise ValueError()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries=archive.infolist();names=[entry.filename for entry in entries]
        if not 0<len(entries)<=512 or len(set(names))!=len(names):raise ValueError()
        if sum(entry.file_size for entry in entries)>MAX_EXPANDED:raise ValueError()
        for entry in entries:
            name=entry.filename
            if (entry.flag_bits&1 or entry.is_dir() or entry.file_size>MAX_ARCHIVE
                    or (entry.external_attr>>16)!=0o100644
                    or '\\' in name or '\0' in name
                    or any(p in ('','.','..') for p in name.split('/'))
                    or (name!='integration-candidate.json' and not name.startswith(PREFIX))):raise ValueError()
        report=json.loads(archive.read('integration-candidate.json'),object_pairs_hook=unique_pairs)
        if (type(report) is not dict or report.get('domain')!=DOMAIN
                or type(report.get('schema_version')) is not int or report['schema_version']!=1 or report.get('installed') is not False
                or report.get('execution_authorized') is not False
                or type(report.get('sha256')) is not dict
                or set(report['sha256'])!=set(names)-{'integration-candidate.json'}):raise ValueError()
        files={}
        for name,digest in report['sha256'].items():
            content=archive.read(name)
            if type(digest) is not str or hashlib.sha256(content).hexdigest()!=digest:raise ValueError()
            files[name[len(PREFIX):]]=content
        if not {'__init__.py','config_flow.py','manifest.json','frontend-manifest.json'}<=set(files):raise ValueError()
        return files


def install(archive_path, expected_sha256, config_directory):
    """Stage under an exclusive operator lock, then activate the code directory.

    Private staging is retained after failure for deliberate recovery. There is no
    overwrite, upgrade, credential provisioning, HA entry creation or live grant.
    """
    lock=None
    try:
        path=Path(archive_path)
        with path.open('rb') as source:data=source.read(MAX_ARCHIVE+1)
        files=verified_files(data,expected_sha256)
        root=Path(config_directory);identity=_parent(root)
        custom=root/'custom_components'
        try:custom.mkdir(mode=0o755);_sync(root)
        except FileExistsError:pass
        custom_identity=_parent(custom)
        lock=os.open(custom/'.whatsapp-cloud-install.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
        info=os.fstat(lock)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid()
                or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1):raise ValueError()
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        target=custom/DOMAIN;stage=custom/'.whatsapp-cloud-install-staging'
        for item in (target,stage):
            try:item.lstat()
            except FileNotFoundError:continue
            raise ValueError()
        stage.mkdir(mode=0o700);_sync(custom)
        for relative,content in sorted(files.items()):
            output=stage/relative;parent=stage
            for part in Path(relative).parts[:-1]:
                parent=parent/part
                try:parent.mkdir(mode=0o755)
                except FileExistsError:pass
                _parent(parent)
            fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o644)
            with os.fdopen(fd,'wb') as stream:
                stream.write(content);stream.flush();os.fsync(stream.fileno())
        # Root-owned, non-writable ancestors plus the persistent lock prevent
        # ordinary writers or another installer from replacing the destination.
        if _parent(root)!=identity or _parent(custom)!=custom_identity:raise ValueError()
        for directory in sorted((p for p in stage.rglob('*') if p.is_dir()),key=lambda p:len(p.parts),reverse=True):_sync(directory)
        _sync(stage)
        try:target.lstat()
        except FileNotFoundError:pass
        else:raise ValueError()
        os.rename(stage,target);_sync(custom)
        return dict(result='integration_installed',restart_performed=False,entry_registered=False,
                    execution_authorized=False,live_scope_authorized=False)
    except Exception:
        raise ValueError('Integration installation unavailable; inspect retained staging before retrying') from None
    finally:
        if lock is not None:os.close(lock)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',required=True)
    parser.add_argument('--sha256',required=True)
    parser.add_argument('--config-directory',required=True)
    args=parser.parse_args()
    try:result=install(args.archive,args.sha256,args.config_directory)
    except Exception:
        print('Integration installation unavailable; inspect retained staging before retrying.')
        return 2
    print(json.dumps(result,sort_keys=True));return 0


if __name__=='__main__':raise SystemExit(main())
