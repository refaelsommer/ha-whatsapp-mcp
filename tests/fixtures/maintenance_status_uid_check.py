"""Linux root reader / UID 65532 owner fixture. Temporary synthetic files only."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import threading

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'))
sys.path.insert(0,str(ROOT/'candidates'))
from cloud_account_state_reader import AccountStateReader
from cloud_account_observation import AccountObservationClient,AccountObservationRPC,AccountObservationError
from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
from cloud_maintenance_status import MaintenanceStatusRPC,MaintenanceStatusSocket,MaintenanceStatusClient
from cloud_protected_inventory import FEATURES
from cloud_maintenance_status_config import initialize_status,load_status
from cloud_maintenance_provision import initialize
from maintenance_daemon import run,component_roles


def child():
    assert os.geteuid()==65532
    value=json.loads(sys.stdin.readline())
    private=Path(value['private'])
    try:private.read_bytes()
    except PermissionError:pass
    else:raise AssertionError('Non-root owner could read root private data')
    root=Path(value['root'])
    roles=component_roles(gateway=value['account']=='gateway')
    initialize(root/'managed',value['account'],roles)
    if value['account']=='gateway':
        assert roles=={} and not list((root/'managed').rglob('participants.json'))
    initialize_status(root/'observation',value['account'],client_uid=0)
    stop=threading.Event()
    def wait_stop():
        assert sys.stdin.readline()=='stop\n'
        stop.set()
    waiter=threading.Thread(target=wait_stop,daemon=True);waiter.start()
    code=run(root/'managed',value['account'],roles,stop,
        lambda:print('ready-private-status',flush=True),status_directory=root/'observation')
    assert code==0
    waiter.join(2)


def main():
    assert sys.platform=='linux' and os.geteuid()==0
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);root.chmod(0o755)
        for role in ('person-a','person-b','gateway'):
            work=root/(role+'-owner');work.mkdir(mode=0o700);os.chown(work,65532,65532)
            data=root/(role+'-data');data.mkdir(mode=0o700)
            options=data/'options.json';options.write_text('{"fixture_secret":"root-only"}');options.chmod(0o600)
            token_file=data/'mcp-token';token_file.write_text('ROOT_PRIVATE_FIXTURE');token_file.chmod(0o600)
            process=subprocess.Popen([sys.executable,__file__,'--child'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,text=True,user=65532,group=65532,extra_groups=[],
                env={'PYTHONDONTWRITEBYTECODE':'1','PATH':'/usr/local/bin:/usr/bin:/bin'})
            try:
                process.stdin.write(json.dumps(dict(root=str(work),private=str(token_file),account=role))+'\n');process.stdin.flush()
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout,selectors.EVENT_READ)
                    assert selector.select(5),'Private status owner startup timeout'
                    assert process.stdout.readline()=='ready-private-status\n','Private status owner failed'
                binding=load_status(work/'observation',role,owner_uid=65532)
                status=MaintenanceStatusClient(work/'observation/status.sock',role,binding['token'],owner_uid=65532)
                state=status.status()
                cycle=state.pop('cycle_fingerprint')
                assert len(cycle)==64 and all(c in '0123456789abcdef' for c in cycle)
                assert state==dict(phase='held',active=0,supervision_active=0,unknown=0,completed=0)
                assert status.status()['cycle_fingerprint']==cycle
                try:MaintenanceGate(work/'managed/gate',role)
                except MaintenanceError:pass
                else:raise AssertionError('Root reader opened another SQLite owner')
                features={} if role=='gateway' else dict.fromkeys(FEATURES,False)
                if role!='gateway':features['generated_token']=True
                reader=AccountStateReader(role,data,features,'a'*64,b'k'*32,status,root_owner=0)
                rpc=AccountObservationRPC(role,reader.profile_digest,'t'*32,reader)
                result=AccountObservationClient(role,reader.profile_digest,'t'*32,rpc.call).observe()
                assert result['protocol']==5
                assert len(result['maintenance_cycle_digest'])==64
                assert result['maintenance_cycle_digest']==reader()['maintenance_cycle_digest']
                assert result['account']==role and result['maintenance']['phase']=='held'
                assert result['execution_authorized'] is False and result['snapshot_complete'] is False
                assert 'root-only' not in json.dumps(result) and 'ROOT_PRIVATE_FIXTURE' not in json.dumps(result)
                assert token_file.stat().st_uid==0 and token_file.stat().st_mode&0o777==0o600
                wrong=MaintenanceStatusClient(work/'observation/status.sock',role,binding['token'],owner_uid=0)
                try:wrong.status()
                except AccountObservationError:pass
                else:raise AssertionError('Wrong owner UID accepted')
                process.stdin.write('stop\n');process.stdin.flush();process.wait(timeout=5)
                assert process.returncode==0 and not (work/'observation/status.sock').exists()
                try:reader()
                except AccountObservationError:pass
                else:raise AssertionError('Stopped owner converted into empty status')
            finally:
                if process.poll() is None:process.kill();process.wait(timeout=5)
                process.stdin.close();process.stdout.close()
    print('Provisioned daemon / root reader / UID 65532 maintenance owner: all roles, file-mode preservation, peer binding and stopped-owner denial PASS')


if __name__=='__main__':
    if sys.argv[1:]==['--child']:child()
    else:main()
