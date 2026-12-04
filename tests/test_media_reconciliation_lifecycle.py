from dataclasses import asdict
from http.client import BadStatusLine
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
sys.path.insert(0, str(Path(__file__).parents[1]/'candidates'))
from media_controller import MediaGrant
from media_ledger import TransferError
from media_provision import MediaOwner
from media_reconciliation_config import load_archive_config
from media_reconciliation_provision import configure_archive
from media_reconciliation_worker import ArchiveReconciliationAttempts


class ArchiveLifecycleTests(unittest.TestCase):
    def value(self):
        grant=MediaGrant('person-a','original','31600000001@s.whatsapp.net','fixture.txt','text/plain','',7,'a'*64,100,400)
        return dict(version=1,job='media_'+'a'*32,approval='fresh_read',grant=asdict(grant),read_starts=1000,read_expires=1300)

    def test_provision_is_opt_in_account_bound_and_retains_owner(self):
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root)/'cloud-media';directory.mkdir(mode=0o700)
            owner=MediaOwner(directory)
            try:
                options=dict(cloud_archive_enabled=True,cloud_archive_config=json.dumps(self.value()),allowed_recipients=['unchanged'])
                original=dict(options)
                env={'HA_DOT_MEDIA_ENABLED':'true','HA_DOT_ARCHIVE_ENABLED':'true'}
                self.assertTrue(configure_archive(options,root,'person-a',owner,os.getuid(),os.getgid(),env,clock=lambda:1100))
                self.assertEqual(options,original)
                self.assertEqual(env['HA_DOT_ARCHIVE_ENABLED'],'true')
                self.assertEqual(load_archive_config(directory,'person-a').approval,'fresh_read')
                with self.assertRaises(TransferError):MediaOwner(directory)
                for account,active,now,enabled in [('person-b',owner,1100,True),('person-a',None,1100,True),
                                                   ('person-a',owner,1300,True),('person-a',owner,1100,False)]:
                    self.assertFalse(configure_archive(dict(options,cloud_archive_enabled=enabled),root,account,active,
                                                       os.getuid(),os.getgid(),env,clock=lambda:now))
                    self.assertEqual(env['HA_DOT_ARCHIVE_ENABLED'],'false')
                self.assertEqual(list(directory.glob('.archive-config-*')),[])
            finally:owner.close()

    def test_archive_retries_are_bounded_and_do_not_read_inflight_jobs(self):
        config=SimpleNamespace(job='media_'+'a'*32,approval='fresh',grant=SimpleNamespace(account='person-a',fingerprint=lambda:'a'*64),read_starts=1000,read_expires=1300)
        ledger=Mock();ledger.bound_status.return_value={'state':'dispatching'}
        now=[1100]
        with patch('media_reconciliation_worker.load_archive_config',return_value=config),patch('media_reconciliation_worker.ArchiveSendVerifier') as provider:
            provider.return_value.reconcile.side_effect=BadStatusLine('synthetic broken response')
            worker=ArchiveReconciliationAttempts('/fixture','person-a',ledger,clock=lambda:now[0])
            worker.tick();provider.assert_not_called()
            ledger.bound_status.return_value={'state':'unknown_outcome'}
            for moment,expected in [(1105,1),(1106,1),(1110,2),(1115,3),(1120,3)]:
                now[0]=moment;worker.tick()
                self.assertEqual(provider.return_value.reconcile.call_count,expected)
            self.assertTrue(worker.done)
            self.assertEqual(worker.attempts,3)
            ledger.record_archive_send.assert_not_called()

    def test_success_and_expiry_stop_further_reads(self):
        config=SimpleNamespace(job='media_'+'a'*32,approval='fresh',grant=SimpleNamespace(account='person-a',fingerprint=lambda:'a'*64),read_starts=1000,read_expires=1300)
        for now,expected in [(1100,1),(1300,0)]:
            with patch('media_reconciliation_worker.load_archive_config',return_value=config),patch('media_reconciliation_worker.ArchiveSendVerifier') as provider:
                ledger=Mock();ledger.bound_status.return_value={'state':'unknown_outcome'}
                worker=ArchiveReconciliationAttempts('/fixture','person-a',ledger,clock=lambda:now)
                worker.tick();worker.tick()
                self.assertEqual(provider.return_value.reconcile.call_count,expected)
                self.assertTrue(worker.done)

if __name__=='__main__':unittest.main()
