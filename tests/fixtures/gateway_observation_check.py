"""Actual assembled gateway modules, root TLS owner and UID 65532 lifecycle child."""
import json
import os
from pathlib import Path
import selectors
import shutil
import socket
import subprocess
import sys
import tempfile
from unittest.mock import patch

REPO=Path(__file__).parents[2]
sys.path.insert(0,str(REPO/'scripts'))
from prepare_cloud_gateway_candidate import prepare_gateway


def write(path,data):
    path.write_bytes(data);path.chmod(0o600)


def main():
    assert sys.platform=='linux' and os.geteuid()==0
    with tempfile.TemporaryDirectory() as directory:
        root=Path(directory);root.chmod(0o755)
        context=root/'context';prepare_gateway(REPO,context)
        sys.path.insert(0,str(context))
        from gateway_observation import GatewayObservation
        from cloud_account_observation import AccountObservationClient
        from cloud_observation_transport import ObservationTransport
        from cloud_protected_inventory import observation_profile
        data=root/'data';data.mkdir(mode=0o755)
        staging=root/'staging';staging.mkdir(mode=0o700);os.chown(staging,65532,65532)
        initializer="""import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from cloud_maintenance_provision import initialize
from cloud_maintenance_status_config import initialize_status
root=Path(sys.argv[2])/'cloud-maintenance'
initialize(root,'gateway',{})
initialize_status(root/'observation','gateway',client_uid=0)
"""
        subprocess.run([sys.executable,'-c',initializer,str(context),str(staging)],check=True,
            user=65532,group=65532,extra_groups=(),env={'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1'})
        (staging/'cloud-maintenance').rename(data/'cloud-maintenance')
        write(data/'options.json',b'{"private_fixture":"not returned"}')
        private=data/'cloud-observation'
        tls=Path(os.environ['WA_TEST_TLS_DIRECTORY'])
        with socket.socket() as reserve:reserve.bind(('127.0.0.1',0));port=reserve.getsockname()[1]
        from cloud_observation_provision import initialize_observation
        initialize_observation(data,'gateway',bind_host='127.0.0.1',bind_port=port,
            certificate=(tls/'cert.pem').read_bytes(),private_key=(tls/'key.pem').read_bytes())
        binding=json.loads((private/'service.json').read_text())
        # Synthetic-fixture diagnostics only; production children suppress stderr.
        processes=[];real_spawn=subprocess.Popen
        def capture(*args,**kwargs):
            kwargs['stderr']=subprocess.PIPE
            process=real_spawn(*args,**kwargs);processes.append(process);return process
        import gateway_observation as implementation
        real_open=implementation.open_observation
        def observed_open(*args,**kwargs):
            print('Gateway fixture: lifecycle child ready',flush=True)
            return real_open(*args,**kwargs)
        try:
            with patch('maintenance_supervisor.subprocess.Popen',side_effect=capture),patch.object(implementation,'open_observation',side_effect=observed_open):
                owner=GatewayObservation(data,'a'*64)
        except Exception:
            for process in processes:
                if process.poll() is not None:print('Synthetic child diagnostic:',process.stderr.read(4096).decode(errors='replace'),flush=True)
            raise
        finally:
            for process in processes:
                if process.stderr is not None:process.stderr.close()
        worker=None
        class Certificates:
            cleaned=False
            def cleanup(self):self.cleaned=True
        certificates=Certificates()
        try:
            expected=observation_profile('gateway',{},'a'*64,root_owner=0,traversable_directories=True)['profile_digest']
            client=AccountObservationClient('gateway',expected,binding['token'],
                ObservationTransport('https://127.0.0.1:'+str(port)+ObservationTransport.PATH,(tls/'cert.pem').read_text()))
            report=client.observe()
            assert report['maintenance']['active']==1 and report['execution_authorized'] is False
            assert report['maintenance']['supervision_active']==1 and report['protocol']==4
            assert not list((data/'cloud-maintenance').rglob('participants.json'))
            status_socket=data/'cloud-maintenance/observation/status.sock'
            assert status_socket.stat().st_uid==65532
            worker=subprocess.Popen([sys.executable,'-c',
                "import signal,time;signal.signal(signal.SIGTERM,lambda *_:exit(0));print('ready',flush=True);time.sleep(60)"],stdout=subprocess.PIPE)
            with selectors.DefaultSelector() as selector:
                selector.register(worker.stdout,selectors.EVENT_READ)
                assert selector.select(5) and worker.stdout.readline()==b'ready\n'
            owner.standby([worker],None)
            assert worker.returncode==0 and not certificates.cleaned and status_socket.exists()
            held=client.observe()
            assert held['maintenance']['phase']=='held'
            assert all(held['maintenance'][k]==0 for k in ('active','supervision_active','unknown'))
            assert held['execution_authorized'] is False and held['live_barrier_verified'] is False
            owner.check()
            owner.standby([worker],None)
            owner.close([worker],None,certificates)
            assert worker.returncode==0 and certificates.cleaned and not status_socket.exists()
            inspector="""import json,sys
sys.path.insert(0,sys.argv[1])
from cloud_maintenance_gate import MaintenanceGate
gate=MaintenanceGate(sys.argv[2],'gateway')
s=gate.status();assert s['active']==0 and s['unknown']==0 and s['phase']=='held'
gate.close()
"""
            subprocess.run([sys.executable,'-c',inspector,str(context),str(data/'cloud-maintenance/gate')],check=True,
                user=65532,group=65532,extra_groups=(),env={'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1'})
        finally:
            if worker is not None and worker.poll() is None:worker.kill();worker.wait(5)
            if worker is not None:worker.stdout.close()
            if not owner._closed:
                try:owner.close([],None,certificates,failure_pending=True)
                except Exception:pass
        print('Assembled gateway root observer / actual UID 65532 lifecycle child / TLS / clean child exit PASS')
        print('Gateway standby: stopped worker, retained TLS observation/status, held zero counters, repeat and final cleanup PASS')


if __name__=='__main__':main()
