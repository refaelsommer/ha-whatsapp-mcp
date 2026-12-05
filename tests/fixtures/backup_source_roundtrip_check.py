"""Synthetic source -> encrypted archive -> acquisition worker conformance.

Only Supervisor metadata/download I/O is replaced. No live HA or WhatsApp access.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import tarfile
import tempfile
from unittest.mock import patch

from securetar import SecureTarArchive, SecureTarFile
from cloud_backup_acquisition import acquire_backup_review, BackupAcquisitionError
from cloud_maintenance_gate import MaintenanceGate
from cloud_recovery_manifest import collect_recovery_files
from cloud_recovery_inventory import bind_owner_checks


ROLES=('person-a','person-b','gateway')
PASSWORD='synthetic-source-roundtrip-only'



def restore_fixture(archive, destination):
    """Restore only this generated fixture, never an arbitrary or live backup.

    Exact member names/types are required; no extractall or production restore
    API is used. The caller owns the isolated temporary destination.
    """
    destination.mkdir(mode=0o700)
    with tarfile.open(archive, 'r:') as outer:
        members={}
        for member in outer:
            name=member.name.removeprefix('./')
            assert name not in members and member.isfile()
            members[name]=member
        assert set(members)=={'backup.json',*(f'{r}.tar.gz' for r in ROLES)}, set(members)
        for role in ROLES:
            component=destination/role;component.mkdir(mode=0o700)
            seen=set();directories=[]
            with SecureTarFile(fileobj=outer.extractfile(members[f'{role}.tar.gz']),
                               gzip=True,password=PASSWORD) as inner:
                for member in inner:
                    assert member.name in ('./data','./data/empty','./data/fixture.bin')
                    assert member.name not in seen
                    seen.add(member.name)
                    path=component/member.name.removeprefix('./')
                    if member.name=='./data/fixture.bin':
                        assert member.isfile() and member.size<1024
                        with inner.extractfile(member) as source, path.open('xb') as target:
                            content=source.read(1024)
                            assert len(content)==member.size
                            target.write(content)
                        os.chown(path,member.uid,member.gid);path.chmod(member.mode)
                    else:
                        assert member.isdir() and member.size==0
                        path.mkdir(mode=0o700)
                        directories.append((path,member))
                assert seen=={'./data','./data/empty','./data/fixture.bin'}
            for path,member in reversed(directories):
                os.chown(path,member.uid,member.gid);path.chmod(member.mode)
    return {role:destination/role/'data' for role in ROLES}


def verify_restored_fixture(archive, root, roots, gates, inventories):
    restored=restore_fixture(archive,root/'restored')
    def snapshot(data,role):
        gate=gates[role]
        value=collect_recovery_files(data,role,inventories[role],gate,
            gate.status()['maintenance_id'],root_owner=0,socket_inventory={})
        assert value['regular_file_coverage_verified'] is True
        assert value['recovery_verified'] is False
        return value['required_files'],value['required_directories']
    for role in ROLES:
        expected=snapshot(roots[role],role)
        assert snapshot(restored[role],role)==expected
        original=(roots[role]/'fixture.bin').stat()
        copied=(restored[role]/'fixture.bin').stat()
        assert (copied.st_uid,copied.st_gid,stat.S_IMODE(copied.st_mode))==(
            original.st_uid,original.st_gid,stat.S_IMODE(original.st_mode))
        # A readable but altered payload or directory must not count as recovery.
        file=restored[role]/'fixture.bin';payload=file.read_bytes()
        file.write_bytes(b'changed fixture\n')
        assert snapshot(restored[role],role)!=expected
        file.write_bytes(payload)
        empty=restored[role]/'empty';empty.chmod(0o750)
        assert snapshot(restored[role],role)!=expected
        empty.chmod(0o700)
        assert snapshot(restored[role],role)==expected
    print('Isolated encrypted fixture restore: all roles, bytes, ownership, modes, empty directories and drift detection PASS')


def main():
    assert os.geteuid()==0, 'Fixture requires root/service ownership separation'
    with tempfile.TemporaryDirectory(prefix='source-backup-roundtrip-') as temporary:
        root=Path(temporary).resolve();root.chmod(0o700)
        roots={};gates={};inventories={};payloads={}
        try:
            for role in ROLES:
                data=root/role;data.mkdir(mode=0o700);roots[role]=data
                empty=data/'empty';empty.mkdir(mode=0o700);os.chown(empty,65532,65532)
                payloads[role]=('synthetic '+role+'\n').encode()
                file=data/'fixture.bin';file.write_bytes(payloads[role]);file.chmod(0o600);os.chown(file,65532,65532)
                gates[role]=MaintenanceGate(root/(role+'-gate'),role,initialize=True)
                inventories[role]={'fixture.bin':dict(owner=65532,group=65532,optional=False)}
            archive=root/'fixture.tar'
            with SecureTarArchive(archive,'w',password=PASSWORD,create_version=3) as outer:
                for role,data in roots.items():
                    with outer.create_tar('./'+role+'.tar.gz',gzip=True) as inner:
                        for relative in ('','empty','fixture.bin'):
                            path=data/relative;info=path.stat()
                            member=tarfile.TarInfo('./data'+('/'+relative if relative else ''))
                            member.uid=info.st_uid;member.gid=info.st_gid;member.mode=stat.S_IMODE(info.st_mode)
                            if path.is_dir():member.type=tarfile.DIRTYPE;inner.addfile(member)
                            else:
                                member.size=info.st_size;inner.addfile(member,io.BytesIO(path.read_bytes()))
                metadata=json.dumps(dict(version=2,slug='fixture',type='partial',name='Synthetic only',
                    date='2026-12-05T00:00:00Z',protected=True,compressed=True,
                    addons=[dict(slug=r,version='fixture') for r in ROLES])).encode()
                member=tarfile.TarInfo('./backup.json');member.size=len(metadata)
                outer.tar.addfile(member,io.BytesIO(metadata))
            verify_restored_fixture(archive,root,roots,gates,inventories)
            encrypted=archive.read_bytes();digest=hashlib.sha256(encrypted).hexdigest()
            stage=root/'stage';stage.mkdir(mode=0o700)
            bindings={r:dict(slug=r,version='fixture') for r in ROLES}
            metadata=dict(protected=True,size_bytes=len(encrypted),metadata_digest='a'*64,observed_at=1)
            class Download:
                def __init__(self,*args,**kwargs):pass
                def download_to(self,sink,**kwargs):
                    sink.write(encrypted)
                    return dict(archive_sha256=digest,archive_bytes=len(encrypted))
            for mutation in (None,'mode','extra_file'):
                calls=[]
                def source():
                    if calls:
                        if mutation=='mode':(roots['person-b']/'empty').chmod(0o750)
                        elif mutation=='extra_file':(roots['person-b']/'unexpected').write_bytes(b'review required')
                    calls.append(True);files={};directories={}
                    for role in ROLES:
                        gate=gates[role]
                        value=collect_recovery_files(roots[role],role,inventories[role],gate,
                            gate.status()['maintenance_id'],root_owner=0,socket_inventory={})
                        assert value['regular_file_coverage_verified'] is True
                        assert value['required_directories']['data/empty']['uid']==65532
                        files[role]=value['required_files'];directories[role]=value['required_directories']
                    return dict(required_files=bind_owner_checks(files,inventories),required_directories=directories)
                with patch('cloud_backup_acquisition.SupervisorBackupReviewTransport'), \
                     patch('cloud_backup_acquisition.collect_backup_review',return_value=metadata), \
                     patch('cloud_backup_acquisition.SupervisorBackupDownloadTransport',Download):
                    try:
                        result=acquire_backup_review('synthetic-token','fixture',bindings,directory=stage,
                            location='local',created_after=1,created_before=2,password=PASSWORD,
                            source_snapshot=source,require_data_coverage=True)
                    except BackupAcquisitionError:
                        if mutation is None:raise
                    else:
                        assert mutation is None
                        assert all(result[k] is True for k in ('temporary_copy_removed','source_content_stable',
                            'required_content_verified','data_file_coverage_verified','directory_metadata_verified'))
                        assert all(result[k] is False for k in ('recovery_verified','execution_authorized','source_authenticated','plaintext_written'))
                        assert all(result['components'][r]['required_directories_verified']==2 for r in ROLES)
                assert calls==[True,True]
                assert [p.name for p in stage.iterdir()]==['.backup-review.lock']
                (roots['person-b']/'empty').chmod(0o700)
                assert all((roots[r]/'fixture.bin').read_bytes()==payloads[r] for r in ROLES)
            print('Composed real source/directory -> encrypted archive -> bounded acquisition: success, directory drift and extra-file rejection with cleanup PASS')
        finally:
            for gate in gates.values():gate.close()


if __name__=='__main__':main()
