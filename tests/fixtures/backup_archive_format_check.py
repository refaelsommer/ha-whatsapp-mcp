"""Pinned SecureTar conformance only; synthetic data, no HA/WhatsApp access.

No production archive validator or restore authority. Check all components: a
first-member/password check is not whole-backup integrity evidence.
"""
import copy
import hashlib
from importlib.metadata import version
import io
import json
import os
from pathlib import Path
import random
import sqlite3
import tarfile
import tempfile
import sys
sys.path.insert(0,'/verification/scripts')
from cloud_backup_archive import verify_backup_archive, BackupArchiveError
from cloud_backup_worker import verify_backup_in_worker

from securetar import SecureTarArchive, SecureTarFile

ROLES=('person-a','person-b','gateway')
PASSWORD='synthetic-fixture-password-only'


def create(path,payload,*,protected,compressed,cipher=3,file_mode=0o600,member_path='data/fixture.bin',extra_data_role=None,directory_mode=None,extra_directory=None):
    with SecureTarArchive(path,'w',password=PASSWORD if protected else None,create_version=cipher) as outer:
        for role in ROLES:
            name=role+'.tar'+('.gz' if compressed else '')
            with outer.create_tar('./'+name,gzip=compressed) as inner:
                if directory_mode is not None:
                    parent=tarfile.TarInfo('./data');parent.type=tarfile.DIRTYPE;parent.mode=directory_mode
                    inner.addfile(parent)
                if extra_directory is not None:
                    extra=tarfile.TarInfo('./data/'+extra_directory);extra.type=tarfile.DIRTYPE;extra.mode=0o700
                    inner.addfile(extra)
                data=payload[role] if type(payload) is dict else payload
                member=tarfile.TarInfo('./'+(member_path[role] if type(member_path) is dict else member_path));member.size=len(data);member.mode=file_mode
                inner.addfile(member,io.BytesIO(data))
                if role==extra_data_role:
                    extra=tarfile.TarInfo('./data/unreviewed.bin');extra.size=1;extra.mode=0o600
                    inner.addfile(extra,io.BytesIO(b'x'))
        metadata=json.dumps(dict(version=2,slug='fixture',type='partial',name='Synthetic only',
            date='2026-12-05T00:00:00Z',protected=protected,compressed=compressed,
            addons=[dict(slug=role,version='fixture') for role in ROLES])).encode()
        member=tarfile.TarInfo('./backup.json');member.size=len(metadata)
        outer.tar.addfile(member,io.BytesIO(metadata))


def read_payloads(path,payload,*,protected,compressed):
    expected=hashlib.sha256(payload).hexdigest()
    with tarfile.open(path,'r:') as outer:
        members={member.name.removeprefix('./'):member for member in outer}
        for role in ROLES:
            name=role+'.tar'+('.gz' if compressed else '')
            with SecureTarFile(fileobj=outer.extractfile(members[name]),gzip=compressed,
                               password=PASSWORD if protected else None) as inner:
                count=0
                for member in inner:
                    assert member.isfile() and member.name=='./data/fixture.bin'
                    digest=hashlib.sha256();size=0
                    with inner.extractfile(member) as source:
                        while chunk:=source.read(64*1024):digest.update(chunk);size+=len(chunk)
                    assert size==len(payload) and digest.hexdigest()==expected
                    count+=1
                assert count==1


def validates(path,*,password=PASSWORD,basic=False):
    with SecureTarArchive(path,'r',password=password) as archive:
        members={member.name.removeprefix('./'):member for member in archive.tar}
        check=archive.validate_password if basic else archive.validate
        return [check(members[role+'.tar.gz']) for role in ROLES]


def damage(source,target,*,truncate=False):
    with tarfile.open(source,'r:') as original,tarfile.open(target,'w',format=tarfile.PAX_FORMAT) as output:
        for member in original:
            data=original.extractfile(member).read()
            if member.name.removeprefix('./')=='person-b.tar.gz':
                if truncate:data=data[:-17]
                else:data=data[:-1]+bytes([data[-1]^1])
            member=copy.copy(member);member.size=len(data)
            member.pax_headers={k:v for k,v in member.pax_headers.items() if k!='size'}
            output.addfile(member,io.BytesIO(data))


def main():
    assert version('securetar')=='2026.10.0'
    from backup_source_roundtrip_check import main as source_roundtrip
    source_roundtrip()
    payload=random.Random(1248).randbytes(1024*1024)
    bindings={role:dict(slug=role,version='fixture') for role in ROLES}
    def verify(path,**kwargs):
        path.chmod(0o600)
        return verify_backup_archive(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),**kwargs)
    def denied(path,**kwargs):
        try:verify(path,**kwargs)
        except BackupArchiveError as error:
            assert str(error)=='Bound backup archive unavailable or inconsistent'
        else:raise AssertionError('Invalid archive accepted')
    with tempfile.TemporaryDirectory(prefix='backup-format-') as directory:
        root=Path(directory)
        for mode,protected,cipher in (('plain',False,3),('v2',True,2),('v3',True,3)):
            for compressed in (False,True):
                path=root/(mode+('-gz' if compressed else '')+'.tar')
                create(path,payload,protected=protected,compressed=compressed,cipher=cipher)
                read_payloads(path,payload,protected=protected,compressed=compressed)
                try:report=verify(path,password=PASSWORD if protected else None)
                except BackupArchiveError as error:
                    # Synthetic-only diagnostics: exception type/line numbers,
                    # never passwords, archive content or exception messages.
                    cause=error.__context__;lines=[]
                    trace=cause.__traceback__ if cause else None
                    while trace is not None:
                        lines.append((Path(trace.tb_frame.f_code.co_filename).name,trace.tb_lineno))
                        trace=trace.tb_next
                    print('Synthetic verifier failure',mode,compressed,type(cause).__name__,lines,flush=True)
                    raise
                worker_report=verify_backup_in_worker(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),password=PASSWORD if protected else None)
                assert worker_report==report
                required={role:{'data/fixture.bin':dict(size=len(payload),sha256=hashlib.sha256(payload).hexdigest())}
                    for role in ROLES}
                for role in ROLES:required[role]['data/fixture.bin-wal']={'absent':True}
                bound_report=verify(path,password=PASSWORD if protected else None,required_files=required)
                bound_worker=verify_backup_in_worker(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),
                    password=PASSWORD if protected else None,required_files=required)
                assert bound_report==bound_worker and bound_report['required_content_verified']
                assert not bound_report['recovery_verified'] and not bound_report['plaintext_written']
                assert all(row['required_files_verified']==1 and row['required_absences_verified']==1 for row in bound_report['components'].values())
                invalid_absence=copy.deepcopy(required)
                invalid_absence['person-a']['data/fixture.bin']={'absent':True}
                denied(path,password=PASSWORD if protected else None,required_files=invalid_absence)
                invalid_absence['person-a']['data']={'absent':True}
                del invalid_absence['person-a']['data/fixture.bin']
                denied(path,password=PASSWORD if protected else None,required_files=invalid_absence)
                assert 'fixture.bin' not in json.dumps(bound_report)
                for mismatch in ('hash','size','missing'):
                    invalid=copy.deepcopy(required)
                    if mismatch=='hash':invalid['person-b']['data/fixture.bin']['sha256']='0'*64
                    elif mismatch=='size':invalid['person-b']['data/fixture.bin']['size']+=1
                    else:invalid['person-b']['data/missing.bin']=invalid['person-b'].pop('data/fixture.bin')
                    denied(path,password=PASSWORD if protected else None,required_files=invalid)

                assert report['authenticated_encryption_verified']==(protected and cipher==3)
                assert not report['recovery_verified'] and not report['execution_authorized']
                assert not report['plaintext_written']
                assert all(row['file_bytes']==len(payload) for row in report['components'].values())
                assert PASSWORD not in json.dumps(report)
                denied(path,password=PASSWORD if protected else None,max_plaintext_bytes=1024)
                denied(path,password=PASSWORD if protected else None,max_members=1)
                if protected:denied(path,password='wrong-synthetic-password')
                if protected and compressed:
                    assert validates(path)==[True]*3
                    assert validates(path,password='wrong-synthetic-password')==[False]*3
        # Real SQLite bytes, including closed WAL-mode headers, stay in memory
        # during archive validation; no database image is extracted by verifier.
        db_path=root/'synthetic-source.sqlite'
        database=sqlite3.connect(db_path)
        database.execute('PRAGMA journal_mode=WAL')
        database.execute('CREATE TABLE fixture(value TEXT)')
        database.execute("INSERT INTO fixture VALUES ('synthetic only')")
        database.commit();database.close()
        sqlite_payload=db_path.read_bytes()
        assert not any(Path(str(db_path)+suffix).exists() for suffix in ('-wal','-shm','-journal'))
        db_path.unlink()
        for mode,protected,cipher in (('plain',False,3),('v2',True,2),('v3',True,3)):
            for compressed in (False,True):
                path=root/('sqlite-'+mode+str(compressed)+'.tar')
                create(path,sqlite_payload,protected=protected,compressed=compressed,cipher=cipher)
                required={role:{'data/fixture.bin':dict(size=len(sqlite_payload),
                    sha256=hashlib.sha256(sqlite_payload).hexdigest(),sqlite=True),
                    **{'data/fixture.bin'+suffix:{'absent':True} for suffix in ('-wal','-shm','-journal')}} for role in ROLES}
                report=verify(path,password=PASSWORD if protected else None,required_files=required)
                worker=verify_backup_in_worker(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),
                    password=PASSWORD if protected else None,required_files=required)
                assert report==worker and all(v['sqlite_files_verified']==1 for v in report['components'].values())
                assert not report['recovery_verified'] and not report['plaintext_written']
        damaged_sqlite=bytearray(sqlite_payload);damaged_sqlite[100]=0
        path=root/'sqlite-corrupt.tar';create(path,damaged_sqlite,protected=True,compressed=True)
        for role in ROLES:required[role]['data/fixture.bin']['sha256']=hashlib.sha256(damaged_sqlite).hexdigest()
        denied(path,password=PASSWORD,required_files=required)
        print('In-memory SQLite integrity: closed WAL headers, required sidecar absences, corrupt page denial and bounded worker equality PASS')
        # Canonical journal paths select schema/account verification inside the
        # archive parser, including the hard-limited child, not only unit helpers.
        from cloud_maintenance_gate import MaintenanceGate
        from cloud_backup_worker import BackupWorkerError
        managed_payloads={}
        with tempfile.TemporaryDirectory(prefix='synthetic-journal-sources-') as source_directory:
            for role in ROLES:
                source=Path(source_directory)/role
                owner=MaintenanceGate(source,role,initialize=True)
                try:
                    with owner.db:
                        owner.db.execute("INSERT INTO work VALUES ('fixture','fixture','unknown',NULL,NULL,NULL)")
                finally:owner.close()
                managed_payloads[role]=(source/'maintenance.sqlite3').read_bytes()
        journal_path='data/cloud-maintenance/gate/maintenance.sqlite3'
        def journal_required(payloads):
            return {role:{journal_path:dict(size=len(data),sha256=hashlib.sha256(data).hexdigest(),sqlite=True),
                          **{journal_path+suffix:{'absent':True} for suffix in ('-wal','-shm','-journal')}}
                    for role,data in payloads.items()}
        for mode,protected,cipher in (('plain',False,3),('v2',True,2),('v3',True,3)):
            for compressed in (False,True):
                path=root/('managed-'+mode+str(compressed)+'.tar')
                create(path,managed_payloads,protected=protected,compressed=compressed,cipher=cipher,member_path=journal_path)
                required=journal_required(managed_payloads)
                report=verify(path,password=PASSWORD if protected else None,required_files=required)
                worker=verify_backup_in_worker(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),
                    password=PASSWORD if protected else None,required_files=required)
                assert report==worker and all(v['sqlite_files_verified']==1 for v in report['components'].values())
                assert not report['recovery_verified'] and not report['plaintext_written']
        swapped=dict(managed_payloads);swapped['person-b']=managed_payloads['person-a']
        path=root/'managed-swapped.tar';create(path,swapped,protected=True,compressed=True,member_path=journal_path)
        required=journal_required(swapped)  # hashes match; rejection must be account/schema validation
        denied(path,password=PASSWORD,required_files=required)
        try:verify_backup_in_worker(path,'fixture',bindings,hashlib.sha256(path.read_bytes()).hexdigest(),password=PASSWORD,required_files=required)
        except BackupWorkerError:pass
        else:raise AssertionError('Foreign-account managed journal accepted by worker')
        print('Canonical managed archive schemas: six formats, owned worker, unknown-state retention and matching-hash foreign-account denial PASS')
        good=root/'v3-gz.tar'
        from backup_acquisition_check import check_acquisition
        check_acquisition(good,PASSWORD,bindings,source_payload=payload)
        for truncated in (False,True):
            target=root/('truncated.tar' if truncated else 'corrupted.tar')
            damage(good,target,truncate=truncated)
            assert validates(target)==[True,False,True]
            # All initial frames remain intact: a password-only check passes.
            assert validates(target,basic=True)==[True]*3
            denied(target,password=PASSWORD)
        denied(good,password=PASSWORD,max_archive_bytes=1)
        denied(good,password=PASSWORD,monotonic=iter((0,0,301)).__next__)
        try:verify_backup_archive(good,'fixture',bindings,'0'*64,password=PASSWORD)
        except BackupArchiveError:pass
        else:raise AssertionError('Wrong archive hash accepted')
        good.chmod(0o644)
        try:verify_backup_archive(good,'fixture',bindings,hashlib.sha256(good.read_bytes()).hexdigest(),password=PASSWORD)
        except BackupArchiveError:pass
        else:raise AssertionError('Non-private archive accepted')
        good.chmod(0o600)
        malformed=root/'malformed.tar'
        for mode in ('missing','duplicate','traversal','link','metadata','wrong_version','sparse'):
            with tarfile.open(good,'r:') as original,tarfile.open(malformed,'w',format=tarfile.PAX_FORMAT) as output:
                for member in original:
                    key=member.name.removeprefix('./')
                    if mode=='missing' and key=='person-b.tar.gz':continue
                    raw=original.extractfile(member).read()
                    if mode=='metadata' and key=='backup.json':
                        raw=raw.replace(b'"slug": "fixture"',b'"slug": "fixture", "slug": "fixture"')
                    if mode=='wrong_version' and key=='backup.json':raw=raw.replace(b'"version": "fixture"',b'"version": "other"',1)
                    item=copy.copy(member);item.size=len(raw)
                    output.addfile(item,io.BytesIO(raw))
                    if mode=='duplicate' and key=='backup.json':output.addfile(item,io.BytesIO(raw))
                if mode=='sparse':
                    item=tarfile.TarInfo('sparse');item.type=tarfile.GNUTYPE_SPARSE
                    output.addfile(item)
                if mode in ('traversal','link'):
                    item=tarfile.TarInfo('../outside' if mode=='traversal' else 'link')
                    if mode=='link':item.type=tarfile.SYMTYPE;item.linkname='backup.json'
                    output.addfile(item)
            denied(malformed,password=PASSWORD)
        alias=root/'alias.tar'
        alias.symlink_to(good)
        denied(alias,password=PASSWORD)
        alias.unlink()
        os.link(good,alias)
        denied(good,password=PASSWORD)
        alias.unlink()
        permission_path=root/'bad-permissions.tar'
        permission_required={role:{'data/fixture.bin':dict(size=len(payload),sha256=hashlib.sha256(payload).hexdigest())} for role in ROLES}
        create(permission_path,payload,protected=True,compressed=True)
        owned=copy.deepcopy(permission_required)
        for role in ROLES:owned[role]['data/fixture.bin']['uid']=0
        verify(permission_path,password=PASSWORD,required_files=owned)
        owned['person-b']['data/fixture.bin']['uid']=65532
        denied(permission_path,password=PASSWORD,required_files=owned)
        print('Required archive owner UID: matching bytes with wrong numeric owner denied PASS')
        grouped=copy.deepcopy(permission_required)
        for role in ROLES:grouped[role]['data/fixture.bin']['gid']=0
        verify(permission_path,password=PASSWORD,required_files=grouped)
        verify_backup_in_worker(permission_path,'fixture',bindings,
            hashlib.sha256(permission_path.read_bytes()).hexdigest(),password=PASSWORD,required_files=grouped)
        grouped['person-b']['data/fixture.bin']['gid']=65532
        denied(permission_path,password=PASSWORD,required_files=grouped)
        from cloud_backup_worker import BackupWorkerError
        try:
            verify_backup_in_worker(permission_path,'fixture',bindings,
                hashlib.sha256(permission_path.read_bytes()).hexdigest(),password=PASSWORD,required_files=grouped)
        except BackupWorkerError:pass
        else:raise AssertionError('Worker accepted wrong group')
        print('Required archive group GID: matching bytes with wrong numeric group denied PASS')
        for bad_mode in (0o644,0o660,0o700,0o4600,0o000):
            create(permission_path,payload,protected=True,compressed=True,file_mode=bad_mode)
            denied(permission_path,password=PASSWORD,required_files=permission_required)
        print('Required private archive permissions: disclosure/write/execute/setid/unreadable entries denied PASS')
        coverage_archive=root/'data-coverage.tar'
        create(coverage_archive,payload,protected=True,compressed=True)
        coverage=verify(coverage_archive,password=PASSWORD,required_files=permission_required,require_data_coverage=True)
        assert coverage['data_file_coverage_verified'] is True and not coverage['recovery_verified']
        checked=verify_backup_in_worker(coverage_archive,'fixture',bindings,
            hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),password=PASSWORD,
            required_files=permission_required,require_data_coverage=True)
        assert checked==coverage
        for role in ROLES:
            create(coverage_archive,payload,protected=True,compressed=True,extra_data_role=role)
            partial=verify(coverage_archive,password=PASSWORD,required_files=permission_required)
            assert partial['data_file_coverage_verified'] is False
            denied(coverage_archive,password=PASSWORD,required_files=permission_required,require_data_coverage=True)
            try:verify_backup_in_worker(coverage_archive,'fixture',bindings,
                hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),password=PASSWORD,
                required_files=permission_required,require_data_coverage=True)
            except ValueError:pass
            else:raise AssertionError('Worker accepted unreviewed data file')
        print('Explicit data-file coverage: exact manifest accepted, extra account/gateway files rejected in archive and worker PASS')
        for mode in (0o700,0o755,0o777,0o1700,0o2700,0o4700,0o600):
            create(coverage_archive,payload,protected=True,compressed=True,directory_mode=mode)
            if mode in (0o700,0o755):
                verify(coverage_archive,password=PASSWORD,required_files=permission_required,require_data_coverage=True)
                verify_backup_in_worker(coverage_archive,'fixture',bindings,
                    hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),password=PASSWORD,
                    required_files=permission_required,require_data_coverage=True)
            else:
                denied(coverage_archive,password=PASSWORD,required_files=permission_required,require_data_coverage=True)
                try:
                    verify_backup_in_worker(coverage_archive,'fixture',bindings,
                        hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),password=PASSWORD,
                        required_files=permission_required,require_data_coverage=True)
                except BackupWorkerError:pass
                else:raise AssertionError('Worker accepted unsafe data directory')
        print('Strict archive data-directory modes: safe accepted, writable/special/unsearchable rejected in reader and worker PASS')
        directories={r:{'data':dict(uid=0,gid=0,mode=0o700),'data/empty':dict(uid=0,gid=0,mode=0o700)} for r in ROLES}
        create(coverage_archive,payload,protected=True,compressed=True,directory_mode=0o700,extra_directory='empty')
        opts=dict(password=PASSWORD,required_files=permission_required,require_data_coverage=True,required_directories=directories)
        exact=verify(coverage_archive,**opts)
        assert exact['directory_metadata_verified'] is True
        assert all(v['required_directories_verified']==2 for v in exact['components'].values())
        assert verify_backup_in_worker(coverage_archive,'fixture',bindings,
            hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),**opts)==exact
        for role in ROLES:
            for field,wrong in (('uid',65532),('gid',65532),('mode',0o755)):
                changed=copy.deepcopy(directories);changed[role]['data/empty'][field]=wrong
                bad=dict(opts,required_directories=changed);denied(coverage_archive,**bad)
                try:verify_backup_in_worker(coverage_archive,'fixture',bindings,hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),**bad)
                except BackupWorkerError:pass
                else:raise AssertionError('Worker accepted different directory metadata')
        for extra in (None,'foreign'):
            create(coverage_archive,payload,protected=True,compressed=True,directory_mode=0o700,extra_directory=extra)
            denied(coverage_archive,**opts)
            try:verify_backup_in_worker(coverage_archive,'fixture',bindings,hashlib.sha256(coverage_archive.read_bytes()).hexdigest(),**opts)
            except BackupWorkerError:pass
            else:raise AssertionError('Worker accepted missing or extra directory')
        print('Exact directory metadata: all account UID/GID/mode mismatches and missing/extra empty directories rejected PASS')
        from cloud_whatsapp_schema import TABLE_COLUMNS
        device_ids={'person-a':'31600000001:7@s.whatsapp.net','person-b':'31600000002:9@s.whatsapp.net'}
        device_payload={'gateway':b'synthetic gateway'}
        device_paths={role:'data/store/whatsapp.db' if role!='gateway' else 'data/fixture.bin' for role in ROLES}
        for role,device in device_ids.items():
            database=sqlite3.connect(':memory:')
            try:
                for table,columns in TABLE_COLUMNS.items():
                    database.execute('CREATE TABLE '+table+' ('+','.join('"'+column+'"' for column in sorted(columns))+')')
                database.execute('INSERT INTO whatsmeow_device (jid) VALUES (?)',(device,))
                device_payload[role]=database.serialize()
            finally:database.close()
        identity_archive=root/'device-identity.tar'
        create(identity_archive,device_payload,protected=True,compressed=True,member_path=device_paths)
        device_required={role:{device_paths[role]:dict(size=len(data),sha256=hashlib.sha256(data).hexdigest())}
                         for role,data in device_payload.items()}
        for role,device in device_ids.items():
            name=device_paths[role];device_required[role][name].update(sqlite=True,device_jid=device)
            for suffix in ('-wal','-shm','-journal'):device_required[role][name+suffix]={'absent':True}
        report=verify(identity_archive,password=PASSWORD,required_files=device_required)
        worker=verify_backup_in_worker(identity_archive,'fixture',bindings,
            hashlib.sha256(identity_archive.read_bytes()).hexdigest(),password=PASSWORD,required_files=device_required)
        assert report==worker and not report['recovery_verified'] and not report['plaintext_written']
        assert {r:v['device_identities_verified'] for r,v in report['components'].items()}=={'person-a':1,'person-b':1,'gateway':0}
        swapped=copy.deepcopy(device_required)
        swapped['person-a'][device_paths['person-a']]['device_jid']=device_ids['person-b']
        denied(identity_archive,password=PASSWORD,required_files=swapped)
        try:verify_backup_in_worker(identity_archive,'fixture',bindings,
            hashlib.sha256(identity_archive.read_bytes()).hexdigest(),password=PASSWORD,required_files=swapped)
        except ValueError:pass
        else:raise AssertionError('Worker accepted foreign device binding')
        print('Exact private device binding: matching synthetic accounts accepted, foreign binding denied in archive and worker PASS')
        # Only explicitly created archive fixtures remain. The SQLite source
        # fixture is already removed; the verifier must never extract a database.
        expected={mode+('-gz' if compressed else '')+'.tar'
            for mode in ('plain','v2','v3') for compressed in (False,True)}
        expected|={'sqlite-'+mode+str(compressed)+'.tar'
            for mode in ('plain','v2','v3') for compressed in (False,True)}
        expected|={'managed-'+mode+str(compressed)+'.tar' for mode in ('plain','v2','v3') for compressed in (False,True)}
        expected|={'managed-swapped.tar','device-identity.tar','data-coverage.tar'}
        expected|={'sqlite-corrupt.tar','truncated.tar','corrupted.tar','malformed.tar','bad-permissions.tar'}
        assert {p.name for p in root.iterdir()}==expected
        assert all(p.is_file() and p.suffix=='.tar' for p in root.iterdir())
    assert not root.exists()
    print('Bound backup process: plain/v2/v3 profiles match in hard-limited worker PASS')
    print('Bound backup verifier: all required payloads, private input/hash, expansion/member/deadline limits and generic failures PASS')
    print('Pinned SecureTar: plain/v2/v3 compressed/uncompressed three-app reads, wrong password, second-member corruption/truncation and fixture cleanup PASS')


if __name__=='__main__':main()
