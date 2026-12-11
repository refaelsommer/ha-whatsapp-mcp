import hashlib
import json
import os
from contextlib import closing
from pathlib import Path
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from cloud_maintenance_provision import initialize,open_controller
from invocation_registry import migrate_registry,load_registry
from invocation_queue import InvocationQueue
from invocation_daemon import READY,read_configuration
from cloud_maintenance_gate import MaintenanceError


class InvocationDaemonTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='ipd-',dir='/tmp');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()

    def fixture(self,account,opened=False):
        root=self.root/account;root.mkdir(mode=0o700)
        roles={'publisher':['invocation']}
        state=root/'state';initialize(state,account,roles)
        controller=open_controller(state,account,roles)
        def close():
            if not controller.close(0):
                for listener in controller._sockets:listener.close()
                controller.gate.close()
        self.addCleanup(close)
        if opened:controller.gate.release_after_review('initial_setup','a'*64)
        legacy=root/'legacy.json';legacy.write_bytes(b'{}');legacy.chmod(0o600)
        migrate_registry(legacy,root/'registry',account,hashlib.sha256(b'{}').hexdigest(),os.getuid(),os.getgid())
        event=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);event.bind(str(root/'events.sock'))
        (root/'events.sock').chmod(0o600);self.addCleanup(event.close)
        config={'webhook':'https://hooks.slack.com/services/T/B/fixture','bot_token':'','channel':'',
            'watch_chat':'','watch_map':'','account_label':account.replace('-','_').upper()}
        return root,state,event,config,controller

    def launch(self,root,state,event,config,account,raw=None,fail=False):
        record=root/'signals.jsonl'
        # Every child uses a fake sink. No test can contact Slack.
        script="""import json,sys
from pathlib import Path
import slack_signal
record=Path(sys.argv[1]);fail=sys.argv[2]=='fail'
def fake(url,text,*args):
    with record.open('a') as f:f.write(json.dumps(text)+'\\n')
    if fail and text.startswith('DOT-WA-INVOKE '):raise OSError('synthetic acknowledgement loss')
slack_signal.post_signal=fake
sys.argv=[sys.argv[0]]+sys.argv[3:]
from invocation_daemon import main
raise SystemExit(main())
"""
        source='whatsapp_mcp_refael' if account=='person-a' else 'whatsapp_mcp_ortal'
        process=subprocess.Popen([sys.executable,'-c',script,str(record),'fail' if fail else 'ok',
            '--account',account,'--directory',str(state),'--registry-directory',str(root/'registry'),
            '--event-fd',str(event.fileno()),'--event-path',str(root/'events.sock')],
            env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'PYTHONPATH':os.pathsep.join(str(ROOT/p) for p in ('scripts','candidates',source))},
            pass_fds=(event.fileno(),),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        def close():
            if process.poll() is None:process.kill()
            process.communicate(timeout=5)
        self.addCleanup(close)
        process.stdin.write(raw if raw is not None else json.dumps(config).encode());process.stdin.close();process.stdin=None
        return process,record

    def ready(self,process):
        self.assertTrue(select.select([process.stdout],[],[],5)[0])
        self.assertEqual(process.stdout.readline().decode().strip(),READY)

    def send(self,root):
        with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sender:
            sender.sendto(b'INVOKE:1@s.whatsapp.net',str(root/'events.sock'))

    def wait_signal(self,record):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            if record.exists():
                lines=[json.loads(line) for line in record.read_text().splitlines()]
                if any(line.startswith('DOT-WA-INVOKE ') for line in lines):return lines
            time.sleep(.02)
        self.fail('Synthetic invocation signal missing')

    def finish(self,process):
        process.send_signal(signal.SIGTERM);out,err=process.communicate(timeout=5)
        self.assertEqual(process.returncode,0);self.assertEqual(out,b'')
        return err

    def test_both_accounts_dispatch_and_preserve_alias_without_live_network(self):
        for account in ('person-a','person-b'):
            root,state,event,config,controller=self.fixture(account,opened=True)
            process,record=self.launch(root,state,event,config,account);self.ready(process);self.send(root)
            signals=self.wait_signal(record);self.finish(process)
            registry=json.loads(load_registry(root/'registry',account).read_text())
            alias=next(iter(registry))
            self.assertEqual(registry[alias],'1@s.whatsapp.net')
            self.assertIn('DOT-WA-INVOKE '+config['account_label']+' '+alias,signals)
            self.assertFalse(any('s.whatsapp.net' in value for value in signals))
            queue=InvocationQueue(state/'invocations',account)
            self.assertEqual(queue.counts(),{'delivered':1});queue.close()
            self.assertEqual(controller.status()['active'],0)

    def test_held_gate_defers_signal_without_registering_or_publishing(self):
        root,state,event,config,controller=self.fixture('person-a')
        process,record=self.launch(root,state,event,config,'person-a');self.ready(process);self.send(root)
        # Wait for observed durable receipt rather than assuming datagram delivery.
        import sqlite3
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            with closing(sqlite3.connect(state/'invocations'/'invocations.sqlite3')) as db, db:
                count=db.execute('SELECT count(*) FROM chats').fetchone()[0]
            if count:break
            time.sleep(.02)
        self.assertEqual(count,1);self.finish(process)
        self.assertFalse(record.exists())
        self.assertEqual(json.loads(load_registry(root/'registry','person-a').read_text()),{})
        queue=InvocationQueue(state/'invocations','person-a');self.assertEqual(queue.counts(),{'pending':1});queue.close()

    def test_uncertain_publication_is_persisted_for_review(self):
        root,state,event,config,controller=self.fixture('person-a',opened=True)
        process,record=self.launch(root,state,event,config,'person-a',fail=True);self.ready(process);self.send(root)
        self.wait_signal(record);self.finish(process)
        queue=InvocationQueue(state/'invocations','person-a');self.assertEqual(queue.counts(),{'unknown':1});queue.close()
        self.assertEqual(controller.status()['unknown'],1)

    def test_invalid_private_input_never_announces_ready_or_emits_secrets(self):
        root,state,event,config,controller=self.fixture('person-a')
        for raw in (b'{"secret":"SENSITIVE_FIXTURE","secret":"duplicate"}',b'x'*65537):
            process,record=self.launch(root,state,event,config,'person-a',raw=raw)
            out,err=process.communicate(timeout=5)
            self.assertEqual(process.returncode,1);self.assertNotIn(READY.encode(),out)
            self.assertNotIn(b'SENSITIVE_FIXTURE',out+err);self.assertFalse(record.exists())

    def test_wrong_account_cannot_open_registry_or_publish(self):
        root,state,event,config,controller=self.fixture('person-a',opened=True)
        process,record=self.launch(root,state,event,config,'person-b')
        out,err=process.communicate(timeout=5)
        self.assertEqual(process.returncode,1);self.assertNotIn(READY.encode(),out)
        self.assertFalse(record.exists());self.assertEqual(controller.status()['completed'],0)

    def test_nonprivate_socket_fails_before_publication(self):
        root,state,event,config,controller=self.fixture('person-a')
        (root/'events.sock').chmod(0o666)
        process,record=self.launch(root,state,event,config,'person-a');out,err=process.communicate(timeout=5)
        self.assertEqual(process.returncode,1);self.assertNotIn(READY.encode(),out);self.assertFalse(record.exists())

    def test_private_pipe_read_is_bounded_without_eof(self):
        reader,writer=os.pipe()
        try:
            os.write(writer,b'{')
            with self.assertRaises(MaintenanceError):read_configuration(reader,timeout=.02)
        finally:os.close(reader);os.close(writer)


if __name__=='__main__':unittest.main()
