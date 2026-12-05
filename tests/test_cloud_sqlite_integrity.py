import sqlite3
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_sqlite_integrity import verify_sqlite_image


class SQLiteImageTests(unittest.TestCase):
    def test_invalid_input_rejected(self):
        for data in (b'',b'not a database'*100,object()):
            with self.assertRaises(ValueError):verify_sqlite_image(data,lambda:None)

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_integrity_corruption_and_deadline_without_files(self):
        db=sqlite3.connect(':memory:')
        try:
            db.execute('CREATE TABLE fixture(value TEXT)')
            db.execute("INSERT INTO fixture VALUES ('private synthetic')")
            data=db.serialize()
        finally:db.close()
        verify_sqlite_image(data,lambda:None)
        wal=bytearray(data);wal[18]=wal[19]=2
        verify_sqlite_image(wal,lambda:None)
        self.assertEqual(wal[18:20],b'\x02\x02')
        broken=bytearray(data);broken[100]=0
        with self.assertRaises(ValueError):verify_sqlite_image(broken,lambda:None)
        def expired():raise TimeoutError()
        with self.assertRaises(ValueError):verify_sqlite_image(data,expired)

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_real_managed_journals_schema_and_account_without_mutation(self):
        import tempfile
        sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
        from cloud_maintenance_gate import MaintenanceGate
        from invocation_queue import InvocationQueue
        for kind,owner_type,name in (('maintenance',MaintenanceGate,'maintenance.sqlite3'),
                                     ('invocation',InvocationQueue,'invocations.sqlite3')):
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory)/'journal'
                owner=owner_type(root,'person-a',initialize=True);owner.close()
                data=(root/name).read_bytes()
                verify_sqlite_image(data,lambda:None,kind=kind,account='person-a')
                self.assertEqual((root/name).read_bytes(),data)
                with self.assertRaises(ValueError):verify_sqlite_image(data,lambda:None,kind=kind,account='person-b')
                db=sqlite3.connect(':memory:')
                try:
                    db.deserialize(data)
                    table='cycles' if kind=='maintenance' else 'items'
                    db.execute('DROP TABLE '+table)
                    broken=db.serialize()
                finally:db.close()
                verify_sqlite_image(broken,lambda:None)  # structurally valid is insufficient
                with self.assertRaises(ValueError):verify_sqlite_image(broken,lambda:None,kind=kind,account='person-a')

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_media_account_checks_preserve_unknown_outcome(self):
        import tempfile
        sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
        from media_ledger import MediaLedger
        with tempfile.TemporaryDirectory() as directory:
            owner=MediaLedger(directory,clock=lambda:1000)
            try:
                job=owner.begin('person-a','fixture','a'*64,31,'b'*64,1100)['job']
                owner.verified('person-a',job,31,'b'*64)
                owner.claim('person-a',job,'a'*64)
                owner.finish('person-a',job)
            finally:owner.close()
            path=Path(directory)/'media.sqlite3';data=path.read_bytes()
            verify_sqlite_image(data,lambda:None,kind='media',account='person-a')
            for account in ('person-b','gateway'):
                with self.assertRaises(ValueError):verify_sqlite_image(data,lambda:None,kind='media',account=account)
            self.assertEqual(path.read_bytes(),data)
            db=sqlite3.connect(':memory:')
            try:
                db.deserialize(data)
                self.assertEqual(db.execute('SELECT state FROM transfers').fetchall(),[('unknown_outcome',)])
                db.execute('DROP TABLE dispatch_identities');broken=db.serialize()
            finally:db.close()
            verify_sqlite_image(broken,lambda:None)
            with self.assertRaises(ValueError):verify_sqlite_image(broken,lambda:None,kind='media',account='person-a')

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_foreign_key_violation_rejected_without_repair(self):
        db=sqlite3.connect(':memory:')
        try:
            db.execute('CREATE TABLE parent(id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE child(parent_id INTEGER REFERENCES parent(id))')
            db.execute('INSERT INTO child VALUES (7)')
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(),[('ok',)])
            invalid=db.serialize()
            with self.assertRaises(ValueError):verify_sqlite_image(invalid,lambda:None)
            self.assertEqual(db.execute('SELECT parent_id FROM child').fetchall(),[(7,)])
            db.execute('INSERT INTO parent VALUES (7)')
            valid=db.serialize()
        finally:db.close()
        verify_sqlite_image(valid,lambda:None)

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_exact_reviewed_device_binding_rejects_empty_foreign_and_multiple_devices(self):
        from cloud_whatsapp_schema import TABLE_COLUMNS
        db=sqlite3.connect(':memory:')
        try:
            for table,columns in TABLE_COLUMNS.items():
                db.execute('CREATE TABLE '+table+' ('+','.join('"'+column+'"' for column in sorted(columns))+')')
            expected='31600000001:7@s.whatsapp.net'
            for rows,valid in (([],False),([expected],True),(['31600000002:7@s.whatsapp.net'],False),
                               ([expected,'31600000002:7@s.whatsapp.net'],False)):
                db.execute('DELETE FROM whatsmeow_device')
                db.executemany('INSERT INTO whatsmeow_device (jid) VALUES (?)',[(row,) for row in rows])
                image=db.serialize()
                if valid:
                    verify_sqlite_image(image,lambda:None,kind='whatsapp',account='person-a',device_jid=expected)
                else:
                    with self.assertRaisesRegex(ValueError,'^SQLite image integrity unavailable$'):
                        verify_sqlite_image(image,lambda:None,kind='whatsapp',account='person-a',device_jid=expected)
                self.assertEqual(db.execute('SELECT jid FROM whatsmeow_device').fetchall(),[(row,) for row in rows])
            for invalid in ('',True,'x'*256,'contains space','line\nbreak'):
                with self.assertRaises(ValueError):
                    verify_sqlite_image(image,lambda:None,kind='whatsapp',account='person-a',device_jid=invalid)
            with self.assertRaises(ValueError):verify_sqlite_image(image,lambda:None,device_jid=expected)
        finally:db.close()

    def test_whatsapp_schema_matches_recorded_native_evidence(self):
        import json
        from cloud_whatsapp_schema import TABLE_COLUMNS, UPSTREAM_REVISION
        evidence=json.loads((Path(__file__).parents[1]/'docs/recovery-whatsapp-schema.json').read_text())
        self.assertEqual(UPSTREAM_REVISION,evidence['upstream_revision'])
        self.assertEqual(TABLE_COLUMNS,{name:set(columns) for name,columns in evidence['tables'].items()})

    @unittest.skipUnless(hasattr(sqlite3.Connection,'serialize'),'SQLite serialization support')
    def test_structurally_valid_unrelated_database_cannot_be_whatsapp_backup(self):
        db=sqlite3.connect(':memory:')
        try:
            db.execute('CREATE TABLE fixture(id INTEGER PRIMARY KEY)');data=db.serialize()
        finally:db.close()
        verify_sqlite_image(data,lambda:None)
        with self.assertRaises(ValueError):verify_sqlite_image(data,lambda:None,kind='whatsapp',account='person-a')


@unittest.skipUnless(hasattr(sqlite3.Connection,'deserialize'),'SQLite deserialization support')
class SyntheticJournalRestoreTests(unittest.TestCase):
    """Restore generated bytes only; not a production restore implementation."""

    def test_structural_integrity_does_not_certify_media_relationships(self):
        import tempfile
        sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
        from media_ledger import MediaLedger
        from media_admission import MediaAdmissionPolicy
        with tempfile.TemporaryDirectory() as directory:
            owner=MediaLedger(directory,clock=lambda:1000)
            try:
                policy=MediaAdmissionPolicy('person-a','fixture',('31600000001@s.whatsapp.net',),1000,1500,10000,2,300)
                status,grant=owner.begin_admitted(policy,dict(request_key='fixture',recipient=policy.recipients[0],
                    filename='fixture.txt',mime_type='text/plain',caption='',size=31,sha256='a'*64))
                owner.verified('person-a',status['job'],31,'a'*64)
                owner.claim('person-a',status['job'],grant.fingerprint(),bind_dispatch_identity=True)
            finally:owner.close()
            data=(Path(directory)/'media.sqlite3').read_bytes()
            verify_sqlite_image(data,lambda:None,kind='media',account='person-a')
            mutations=["UPDATE transfers SET job='different'", "UPDATE dispatch_identities SET fingerprint='different'",
                       'DELETE FROM admissions','DELETE FROM media_intents',
                       "INSERT INTO archive_reconciliations VALUES ('missing','unknown_outcome','{}',1000)",
                       "INSERT INTO retired_transfers VALUES ('missing',1000)"]
            for mutation in mutations:
                with self.subTest(mutation=mutation):
                    db=sqlite3.connect(':memory:')
                    try:
                        db.deserialize(data);db.execute(mutation);db.commit();broken=db.serialize()
                    finally:db.close()
                    verify_sqlite_image(broken,lambda:None)
                    with self.assertRaises(ValueError):
                        verify_sqlite_image(broken,lambda:None,kind='media',account='person-a')

    def test_restored_admitted_send_retains_identity_and_rejects_replacement_after_expiry(self):
        import tempfile
        from dataclasses import replace
        sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
        from media_ledger import MediaLedger,TransferError
        from media_admission import MediaAdmissionPolicy
        for account in ('person-a','person-b'):
            with self.subTest(account=account),tempfile.TemporaryDirectory() as directory:
                policy=MediaAdmissionPolicy(account,'synthetic',('31600000001@s.whatsapp.net',),
                                            1000,1500,10000,2,300,'fixture')
                declaration=dict(request_key='original',recipient=policy.recipients[0],
                    filename='fixture.txt',mime_type='text/plain',caption='fixture',size=31,sha256='a'*64)
                owner=MediaLedger(Path(directory)/'source',clock=lambda:1000)
                try:
                    status,grant=owner.begin_admitted(policy,declaration);job=status['job']
                    fingerprint=grant.fingerprint()
                    owner.verified(account,job,31,'a'*64)
                    self.assertTrue(owner.claim(account,job,fingerprint,bind_dispatch_identity=True))
                    message_id=owner.dispatch_identity(account,job,fingerprint)
                    self.assertIsNotNone(message_id)
                finally:owner.close()
                payload=(Path(directory)/'source/media.sqlite3').read_bytes()
                verify_sqlite_image(payload,lambda:None,kind='media',account=account)
                restored=Path(directory)/'restored';restored.mkdir(mode=0o700)
                target=restored/'media.sqlite3';target.write_bytes(payload);target.chmod(0o600)
                for now in (1100,1600):
                    reopened=MediaLedger(restored,clock=lambda:now)
                    try:
                        self.assertEqual(reopened.status(account,job)['state'],'unknown_outcome')
                        self.assertEqual(reopened.dispatch_identity(account,job,fingerprint),message_id)
                        self.assertFalse(reopened.claim(account,job,fingerprint,bind_dispatch_identity=True))
                        if now==1100:
                            retry,retry_grant=reopened.begin_admitted(policy,declaration)
                            self.assertEqual(retry['job'],job);self.assertEqual(retry_grant,grant)
                        else:
                            with self.assertRaises(TransferError):reopened.begin_admitted(policy,declaration)
                        # Neither a new request key nor a renewed policy/caption
                        # makes an uncertain recipient+file intent safe to send.
                        renewed=replace(policy,starts=now,expires=now+500,approval='renewed')
                        with self.assertRaisesRegex(TransferError,'uncertain send'):
                            reopened.begin_admitted(renewed,dict(declaration,request_key='replacement',
                                filename='renamed.txt',caption='fixture changed'))
                        self.assertEqual(reopened.db.execute('SELECT count(*) FROM transfers').fetchone()[0],1)
                    finally:reopened.close()

    def test_restored_media_retains_receipts_and_does_not_redispatch(self):
        import tempfile
        sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
        from media_ledger import MediaLedger,TransferError
        for account in ('person-a','person-b'):
            with self.subTest(account=account),tempfile.TemporaryDirectory() as directory:
                source=Path(directory)/'source';owner=MediaLedger(source,clock=lambda:1000)
                jobs={}
                try:
                    for key in ('receiving','verified','dispatching','succeeded'):
                        job=owner.begin(account,key,'a'*64,31,'b'*64,1100)['job'];jobs[key]=job
                        if key!='receiving':owner.verified(account,job,31,'b'*64)
                        if key in ('dispatching','succeeded'):self.assertTrue(owner.claim(account,job,'a'*64))
                        if key=='succeeded':owner.finish(account,job,'synthetic_receipt')
                finally:owner.close()
                payload=(source/'media.sqlite3').read_bytes()
                verify_sqlite_image(payload,lambda:None,kind='media',account=account)
                restored=Path(directory)/'restored';restored.mkdir(mode=0o700)
                target=restored/'media.sqlite3';target.write_bytes(payload);target.chmod(0o600)
                for _ in range(2):
                    reopened=MediaLedger(restored,clock=lambda:1000)
                    try:
                        expected={'receiving':'interrupted','verified':'interrupted',
                                  'dispatching':'unknown_outcome','succeeded':'succeeded'}
                        for key,job in jobs.items():
                            value=reopened.begin(account,key,'a'*64,31,'b'*64,1100)
                            self.assertEqual(value['job'],job)
                            self.assertEqual(value['state'],expected[key])
                            self.assertFalse(reopened.claim(account,job,'a'*64))
                            with self.assertRaises(TransferError):
                                reopened.status('person-b' if account=='person-a' else 'person-a',job)
                        self.assertEqual(reopened.status(account,jobs['succeeded'])['receipt'],'synthetic_receipt')
                    finally:reopened.close()

    def test_restored_journals_preserve_holds_and_quarantine_uncertain_work(self):
        import tempfile
        sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
        from cloud_maintenance_gate import MaintenanceGate,MaintenanceError
        from invocation_queue import InvocationQueue,InvocationQueueError
        for account in ('person-a','person-b'):
            for kind,owner_type,error,name in (
                ('maintenance',MaintenanceGate,MaintenanceError,'maintenance.sqlite3'),
                ('invocation',InvocationQueue,InvocationQueueError,'invocations.sqlite3')):
                with self.subTest(account=account,kind=kind),tempfile.TemporaryDirectory() as directory:
                    source=Path(directory)/'source'
                    owner=owner_type(source,account,initialize=True)
                    try:
                        if kind=='maintenance':
                            owner.begin_supervision('synthetic_runtime')
                        else:
                            owner.accept('31600000001@s.whatsapp.net')
                            claimed=owner.claim()
                    finally:owner.close()
                    payload=(source/name).read_bytes()
                    verify_sqlite_image(payload,lambda:None,kind=kind,account=account)
                    restored=Path(directory)/'restored';restored.mkdir(mode=0o700)
                    target=restored/name
                    target.write_bytes(payload);target.chmod(0o600)
                    other='person-b' if account=='person-a' else 'person-a'
                    with self.assertRaises(error):owner_type(restored,other)
                    self.assertEqual(target.read_bytes(),payload)
                    # Reopen twice: quarantine must survive subsequent restarts.
                    for _ in range(2):
                        reopened=owner_type(restored,account)
                        try:
                            if kind=='maintenance':
                                state=reopened.status()
                                self.assertEqual(state['phase'],'held')
                                self.assertEqual(state['unknown'],1)
                                self.assertFalse(state['execution_authorized'])
                                with self.assertRaises(MaintenanceError):reopened.admit('new','upload')
                                with self.assertRaises(MaintenanceError):reopened.begin_supervision('next_runtime')
                                with self.assertRaises(MaintenanceError):reopened.release_after_review('initial_setup','a'*64)
                            else:
                                reopened.accept('31600000001@s.whatsapp.net')
                                self.assertIsNone(reopened.claim())
                                self.assertEqual(reopened.counts(),{'unknown':1})
                                with self.assertRaises(InvocationQueueError):reopened.finish(claimed.id,'delivered')
                        finally:reopened.close()


if __name__=='__main__':unittest.main()
