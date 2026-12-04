from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'candidates'))
from cloud_maintenance_gate import MaintenanceGate
from invocation_queue import InvocationQueue


class RecoveryCommandTests(unittest.TestCase):
    def fixture(self,account='person-a',active=False):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        gate=MaintenanceGate(root/'gate',account,initialize=True)
        queue=InvocationQueue(root/'queue',account,initialize=True)
        self.addCleanup(gate.close);self.addCleanup(queue.close)
        batch='invoke_fixture';actor='publisher_invocation'
        ticket=hashlib.sha256((actor+'\0'+batch).encode()).hexdigest()
        gate.release_after_review('initial_setup','a'*64)
        gate.admit(ticket,'invocation',participant=actor,local_id=batch)
        queue.accept('1@s.whatsapp.net');queue.claim(batch_id=batch)
        if not active:
            gate.finish(ticket,unknown=True);queue.finish(batch,'unknown');gate.drain('review')
        gate.close();queue.close()
        return root

    def run_command(self,root,action,*,account='person-a',raw=None,offline=True):
        command=[sys.executable,str(ROOT/'scripts/cloud_invocation_recovery_cli.py'),
            '--account',account,'--gate-directory',str(root/'gate'),'--queue-directory',str(root/'queue')]
        if offline:command.append('--offline-reviewed')
        result=subprocess.run(command+action,input=raw,text=True,capture_output=True,cwd=root,timeout=10)
        self.assertNotIn('@',result.stdout);self.assertNotIn('Traceback',result.stderr)
        return result

    def test_both_accounts_inspect_review_saved_resume_without_release(self):
        for account in ('person-a','person-b'):
            root=self.fixture(account)
            report=self.run_command(root,['inspect'],account=account)
            self.assertEqual(report.returncode,0,report.stderr)
            item=json.loads(report.stdout)['items'][0]
            request=dict(work_id=item['work_id'],batch_id=item['local_work_id'],outcome='delivered',
                maintenance_snapshot=item['snapshot'],queue_snapshot=item['queue']['snapshot'],
                evidence_digest='b'*64,recorded=False)
            result=self.run_command(root,['review'],account=account,raw=json.dumps(request))
            self.assertEqual(result.returncode,0,result.stdout)
            receipt=json.loads(result.stdout)
            resumed=self.run_command(root,['resume',receipt['request_id']],account=account)
            self.assertEqual(json.loads(resumed.stdout),receipt)
            saved=self.run_command(root,['saved',item['local_work_id']],account=account)
            self.assertEqual(json.loads(saved.stdout)['items'][0]['request_id'],receipt['request_id'])
            gate=MaintenanceGate(root/'gate',account);self.addCleanup(gate.close)
            queue=InvocationQueue(root/'queue',account);self.addCleanup(queue.close)
            self.assertEqual(gate.status()['phase'],'draining');self.assertEqual(gate.status()['unknown'],0)
            self.assertIsNone(queue.claim())

    def test_explicit_offline_flag_and_existing_owner_are_required(self):
        root=self.fixture()
        self.assertEqual(self.run_command(root,['inspect'],offline=False).returncode,2)
        gate=MaintenanceGate(root/'gate','person-a');self.addCleanup(gate.close)
        result=self.run_command(root,['inspect'])
        self.assertEqual(result.returncode,2);self.assertNotIn(str(root),result.stdout)

    def test_missing_wrong_account_and_malformed_input_never_initialize(self):
        root=self.fixture()
        for raw in ('{}','{"recorded":true,"recorded":false}','x'*2049):
            self.assertEqual(self.run_command(root,['review'],raw=raw).returncode,2)
        self.assertEqual(self.run_command(root,['inspect'],account='person-b').returncode,2)
        missing=root/'missing';missing.mkdir()
        self.assertEqual(self.run_command(missing,['inspect']).returncode,2)
        self.assertEqual(list(missing.iterdir()),[])

    def test_inspect_explicitly_performs_restart_classification(self):
        root=self.fixture(active=True)
        result=self.run_command(root,['inspect']);self.assertEqual(result.returncode,0)
        report=json.loads(result.stdout)
        self.assertEqual(report['phase'],'draining');self.assertEqual(report['active'],0)
        self.assertEqual(report['unknown'],1);self.assertEqual(report['items'][0]['queue']['state'],'unknown')
        self.assertFalse(report['execution_authorized'])


if __name__=='__main__':unittest.main()
