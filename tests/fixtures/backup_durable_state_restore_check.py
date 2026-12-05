"""Encrypted synthetic restore preserves uncertain writes; no network or live data."""
import hashlib
import io
import os
from pathlib import Path
import stat
import sys
import tarfile
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'candidates')]
from cloud_maintenance_gate import MaintenanceGate, MaintenanceError
from invocation_queue import InvocationQueue
from media_ledger import MediaLedger, TransferError
from securetar import SecureTarArchive, SecureTarFile

ROLES=('person-a','person-b','gateway')
PASSWORD='synthetic-durable-restore-only'


def main():
    with tempfile.TemporaryDirectory(prefix='durable-restore-') as temporary:
        root=Path(temporary).resolve();original=root/'original';original.mkdir(mode=0o700)
        expected={};jobs={}
        for role in ROLES:
            data=original/role;data.mkdir(mode=0o700)
            gate=MaintenanceGate(data/'gate',role,initialize=True)
            try:
                if role!='gateway':
                    gate.release_after_review('initial_setup','a'*64)
                    gate.admit('fixture_write','provider')
                    gate.finish('fixture_write',unknown=True)
                    gate.drain('fixture_recovery')
                    queue=InvocationQueue(data/'invocations',role,initialize=True)
                    try:
                        queue.accept('1@s.whatsapp.net');queue.claim(batch_id='fixture_batch')
                        # Persist claimed work; reopen must quarantine, never replay.
                    finally:queue.close()
                    ledger=MediaLedger(data/'ledger',clock=lambda:1000)
                    try:
                        jobs[role]={}
                        for key in ('uncertain','delivered'):
                            job=ledger.begin(role,key,'a'*64,4,'b'*64,1100)['job']
                            ledger.verified(role,job,4,'b'*64)
                            assert ledger.claim(role,job,'a'*64)
                            if key=='delivered':ledger.finish(role,job,'fixture_receipt')
                            jobs[role][key]=job
                    finally:ledger.close()
            finally:gate.close()
            facts={}
            for path in [data,*sorted(data.rglob('*'))]:
                info=path.lstat();assert stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)
                name='data'+('/'+path.relative_to(data).as_posix() if path!=data else '')
                content=path.read_bytes() if path.is_file() else None
                facts[name]=dict(uid=info.st_uid,gid=info.st_gid,mode=stat.S_IMODE(info.st_mode),content=content)
            expected[role]=facts
        archive=root/'fixture.tar'
        with SecureTarArchive(archive,'w',password=PASSWORD,create_version=3) as outer:
            for role,facts in expected.items():
                with outer.create_tar(role+'.tar.gz',gzip=True) as inner:
                    for name,item in facts.items():
                        member=tarfile.TarInfo(name);member.uid=item['uid'];member.gid=item['gid'];member.mode=item['mode']
                        if item['content'] is None:member.type=tarfile.DIRTYPE;inner.addfile(member)
                        else:member.size=len(item['content']);inner.addfile(member,io.BytesIO(item['content']))
        restored=root/'restored';restored.mkdir(mode=0o700)
        with tarfile.open(archive,'r:') as outer:
            members=outer.getmembers();assert {m.name for m in members}=={r+'.tar.gz' for r in ROLES} and len(members)==3
            for role,facts in expected.items():
                component=restored/role;component.mkdir(mode=0o700);seen=set()
                with SecureTarFile(fileobj=outer.extractfile(role+'.tar.gz'),gzip=True,password=PASSWORD) as inner:
                    for member in inner:
                        name=member.name.removeprefix('./');assert name in facts and name not in seen
                        seen.add(name);item=facts[name];target=component/name
                        assert (member.uid,member.gid,member.mode)==(item['uid'],item['gid'],item['mode'])
                        if item['content'] is None:
                            assert member.isdir();target.mkdir(mode=item['mode'])
                        else:
                            assert member.isfile() and member.size==len(item['content'])
                            with inner.extractfile(member) as stream:content=stream.read(member.size+1)
                            assert hashlib.sha256(content).digest()==hashlib.sha256(item['content']).digest()
                            with target.open('xb') as output:output.write(content)
                            target.chmod(item['mode'])
                        os.chown(target,item['uid'],item['gid'])
                assert seen==set(facts)
        for role in ROLES:
            data=restored/role/'data';gate=MaintenanceGate(data/'gate',role)
            try:
                assert gate.status()['phase']!='open'
                try:gate.admit('new_write','provider')
                except MaintenanceError:pass
                else:raise AssertionError('Restored maintenance admitted a write')
                if role=='gateway':continue
                assert gate.status()['unknown']==1
                queue=InvocationQueue(data/'invocations',role)
                try:
                    assert queue.counts()=={'unknown':1}
                    assert queue.claim() is None
                finally:queue.close()
                ledger=MediaLedger(data/'ledger',clock=lambda:1000)
                try:
                    for key,job in jobs[role].items():
                        record=ledger.status(role,job)
                        assert record['state']==('unknown_outcome' if key=='uncertain' else 'succeeded')
                        assert record['receipt']==(None if key=='uncertain' else 'fixture_receipt')
                        assert ledger.begin(role,key,'a'*64,4,'b'*64,1100)['job']==job
                        assert ledger.claim(role,job,'a'*64) is False
                        try:ledger.status('person-b' if role=='person-a' else 'person-a',job)
                        except TransferError:pass
                        else:raise AssertionError('Restored ledger exposed another account')
                finally:ledger.close()
            finally:gate.close()
        print('Encrypted durable-state restore: closed maintenance, quarantined invocation/media, preserved receipts/retries and account isolation PASS')


if __name__=='__main__':main()
