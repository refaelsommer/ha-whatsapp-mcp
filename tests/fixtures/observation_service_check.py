"""Provisioned root HTTPS service plus actual non-root status daemon; synthetic."""
import json
import os
from pathlib import Path
import selectors
import socket
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from cloud_account_observation import AccountObservationClient,AccountObservationError
from cloud_observation_transport import ObservationTransport
from cloud_observation_service import open_observation
from cloud_protected_inventory import FEATURES,observation_profile
from maintenance_status_uid_check import child
from cryptography.hazmat.primitives import serialization


def write(path,data):
    path.write_bytes(data);path.chmod(0o600)


def main():
    assert sys.platform=='linux' and os.geteuid()==0
    tls=Path(os.environ['WA_TEST_TLS_DIRECTORY'])
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);root.chmod(0o755)
        for role in ('person-a','person-b','gateway'):
            data=root/role;data.mkdir(mode=0o755)
            write(data/'options.json',b'{"synthetic_secret":"root-only"}')
            write(data/'mcp-token',b'ROOT_PRIVATE_FIXTURE')
            work=data/'cloud-maintenance';work.mkdir(mode=0o700);os.chown(work,65532,65532)
            configdir=data/'cloud-observation';configdir.mkdir(mode=0o700)
            write(configdir/'tls-cert.pem',(tls/'cert.pem').read_bytes())
            write(configdir/'tls-key.pem',(tls/'key.pem').read_bytes())
            write(configdir/'preservation.key',b'k'*32)
            with socket.socket() as reserve:
                reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
            config=dict(version=1,account=role,bind_host='127.0.0.1',bind_port=port,token='t'*32)
            original=json.dumps(config).encode();write(configdir/'service.json',original)
            features={} if role=='gateway' else dict.fromkeys(FEATURES,False)
            if role!='gateway':features['generated_token']=True
            process=subprocess.Popen([sys.executable,__file__,'--child'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,text=True,user=65532,group=65532,extra_groups=[],
                env={'PYTHONDONTWRITEBYTECODE':'1','PATH':'/usr/local/bin:/usr/bin:/bin'})
            service=None
            try:
                process.stdin.write(json.dumps(dict(root=str(work),private=str(data/'mcp-token'),account=role))+'\n');process.stdin.flush()
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout,selectors.EVENT_READ)
                    assert selector.select(5) and process.stdout.readline()=='ready-private-status\n'
                service=open_observation(data,role,'a'*64,features)
                expected=observation_profile(role,features,'a'*64,root_owner=0,traversable_directories=True)['profile_digest']
                service.check()
                assert service.profile_digest==expected
                client=AccountObservationClient(role,expected,'t'*32,
                    ObservationTransport('https://127.0.0.1:'+str(port)+ObservationTransport.PATH,(tls/'cert.pem').read_text()))
                result=client.observe()
                assert result['account']==role and result['maintenance']['phase']=='held'
                assert result['execution_authorized'] is False and result['snapshot_complete'] is False
                assert 'root-only' not in json.dumps(result) and 'ROOT_PRIVATE_FIXTURE' not in json.dumps(result)
                assert len(result['protected_state_digest'])==64
                assert sorted(p.name for p in configdir.iterdir())==['preservation.key','service.json','tls-cert.pem','tls-key.pem']
                profile=service.profile_digest
                service.close();service.close();service=None
                service=open_observation(data,role,'a'*64,features)
                assert service.profile_digest==profile and client.observe()['account']==role
                service.close();service=None
                # Malformed or changed material is rejected without re-provisioning.
                for field,value in (('account','foreign'),('bind_host','0.0.0.0'),('bind_port',0),('version',True)):
                    bad=dict(config);bad[field]=value;write(configdir/'service.json',json.dumps(bad).encode())
                    try:open_observation(data,role,'a'*64,features)
                    except AccountObservationError:pass
                    else:raise AssertionError('Invalid root binding accepted')
                write(configdir/'service.json',original)
                key=configdir/'preservation.key';key.unlink()
                try:open_observation(data,role,'a'*64,features)
                except AccountObservationError:pass
                else:raise AssertionError('Missing key accepted')
                assert not key.exists();write(key,b'k'*32)
                key.chmod(0o644)
                try:open_observation(data,role,'a'*64,features)
                except AccountObservationError:pass
                else:raise AssertionError('Public key material accepted')
                assert key.stat().st_mode&0o777==0o644;key.chmod(0o600)
                private_key=serialization.load_pem_private_key((tls/'key.pem').read_bytes(),password=None)
                encrypted=private_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                    serialization.BestAvailableEncryption(b'synthetic-password'))
                write(configdir/'tls-key.pem',encrypted)
                try:open_observation(data,role,'a'*64,features)
                except AccountObservationError:pass
                else:raise AssertionError('Password-protected key silently accepted')
                assert (configdir/'tls-key.pem').read_bytes()==encrypted
                write(configdir/'tls-key.pem',(tls/'key.pem').read_bytes())
                process.stdin.write('stop\n');process.stdin.flush();process.wait(timeout=5)
                assert process.returncode==0
                try:open_observation(data,role,'a'*64,features)
                except AccountObservationError:pass
                else:raise AssertionError('Unavailable owner accepted at startup')
            finally:
                if service:service.close()
                if process.poll() is None:process.kill();process.wait(timeout=5)
                process.stdin.close();process.stdout.close()
    print('Provisioned root HTTPS observation service: all roles, real UID 65532 daemon, TLS roundtrip, no material creation/repair PASS')


if __name__=='__main__':
    if sys.argv[1:]==['--child']:child()
    else:main()
