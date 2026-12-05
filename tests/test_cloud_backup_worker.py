"""Actual child-process IPC failures; no HA or private archive access."""
import os
import json
from pathlib import Path
import sys
import time
import threading
import subprocess
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from cloud_backup_worker import _exchange, verify_backup_in_worker, BackupWorkerError, ERROR, MAX_WIRE, BACKUP_MAX_WIRE


class WorkerTests(unittest.TestCase):
    def run_child(self, code, data=b'fixture', timeout=2):
        return _exchange([sys.executable, '-E', '-s', '-B', '-c', code], data, timeout)

    def test_bounded_roundtrip(self):
        data = b'x' * MAX_WIRE
        self.assertEqual(self.run_child('import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())', data), data)

    def test_backup_private_pipe_bound_keeps_default_recovery_limit(self):
        code='import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())'
        command=[sys.executable,'-E','-s','-B','-c',code]
        data=b'x'*BACKUP_MAX_WIRE
        self.assertEqual(_exchange(command,data,2,max_wire=BACKUP_MAX_WIRE),data)
        for limit,payload in ((MAX_WIRE,data),(BACKUP_MAX_WIRE,data+b'x'),(BACKUP_MAX_WIRE+1,b'x')):
            with self.assertRaises(BackupWorkerError):_exchange(command,payload,2,max_wire=limit)

    def test_full_catalog_and_maximum_unicode_password_fit_private_backup_pipe(self):
        from cloud_protected_inventory import FEATURES
        from cloud_recovery_inventory import recovery_inventory
        roles=('person-a','person-b','gateway');required={}
        for role in roles:
            features={} if role=='gateway' else dict.fromkeys(FEATURES,True)
            catalog=recovery_inventory(role,features,'a'*64)
            required[role]={'data/'+path:dict(size=1,sha256='b'*64,uid=item['owner']) for path,item in catalog['inventory'].items()}
        report=dict(result='bound_archive_read_verified',source_authenticated=False,recovery_verified=False,
                    execution_authorized=False,plaintext_written=False,required_content_verified=True,data_file_coverage_verified=False,
                    components={role:dict(required_files_verified=len(required[role]),required_absences_verified=0,
                                          sqlite_files_verified=0,device_identities_verified=0) for role in roles})
        with patch('cloud_backup_worker.sys.platform','linux'),patch('cloud_backup_worker._exchange',return_value=json.dumps(report).encode()) as exchange:
            verify_backup_in_worker('/fixture','fixture',{r:dict(slug=r,version='fixture') for r in roles},
                                    'a'*64,required_files=required,password='🔑'*4096)
        self.assertEqual(json.loads(exchange.call_args.args[1])['request']['password'],'🔑'*4096)
        size=len(exchange.call_args.args[1])
        self.assertGreater(size,MAX_WIRE);self.assertLessEqual(size,BACKUP_MAX_WIRE)
        self.assertEqual(exchange.call_args.kwargs['max_wire'],BACKUP_MAX_WIRE)

    def test_limits_and_failures_are_redacted(self):
        cases = [
            ('import time;time.sleep(30)', b'password-never-log', .1),
            ('import sys;sys.stdout.write("x"*20000)', b'fixture', 2),
            ('import sys;sys.stderr.write("private-error");sys.exit(2)', b'fixture', 2),
            ('pass', b'x'*(MAX_WIRE+1), 2),
            ('import sys,time;sys.stdin.buffer.read();sys.stdout.close();time.sleep(30)', b'x', .1),
        ]
        for code, data, timeout in cases:
            with self.subTest(code=code):
                started = time.monotonic()
                with self.assertRaises(BackupWorkerError) as error:
                    self.run_child(code, data, timeout)
                self.assertEqual(str(error.exception), ERROR)
                self.assertLess(time.monotonic()-started, 4)

    def test_cancellation_before_spawn_and_during_pipe_or_exit_wait(self):
        stop=threading.Event();stop.set()
        with patch('cloud_backup_worker.subprocess.Popen') as spawn:
            with self.assertRaises(BackupWorkerError):_exchange(['unused'],b'fixture',30,stop=stop)
            spawn.assert_not_called()
        original=subprocess.Popen
        for code in ('import time;time.sleep(30)',
                     'import sys,os,time;sys.stdin.buffer.read();os.close(1);time.sleep(30)'):
            stop=threading.Event();processes=[]
            def spawn(*args,**kwargs):
                process=original(*args,**kwargs);processes.append(process);return process
            timer=threading.Timer(.15,stop.set);timer.start();started=time.monotonic()
            try:
                with patch('cloud_backup_worker.subprocess.Popen',side_effect=spawn):
                    with self.assertRaises(BackupWorkerError):
                        _exchange([sys.executable,'-E','-s','-B','-c',code],b'fixture',30,stop=stop)
                self.assertLess(time.monotonic()-started,3)
                self.assertTrue(processes);self.assertIsNotNone(processes[0].poll())
            finally:timer.cancel();timer.join()

    def test_kills_child_holding_pipe(self):
        code = 'import os,time;pid=os.fork();time.sleep(30) if pid==0 else None'
        with self.assertRaises(BackupWorkerError):
            self.run_child(code, timeout=.2)

    @unittest.skipUnless(sys.platform == 'linux', 'Linux resource limits')
    def test_actual_worker_resource_limits(self):
        scripts = str(Path(__file__).resolve().parents[1] / 'scripts')
        prefix = ('import sys,types,resource;sys.path.insert(0,' + repr(scripts) + ');'
                  'from cloud_backup_worker import _worker;'
                  'module=types.ModuleType("cloud_backup_archive");')
        payload = json.dumps(dict(request={}, cpu_seconds=1, memory_bytes=128*1024*1024)).encode()
        def execute(body, timeout=5):
            code = prefix + 'exec(' + repr(body) + ');module.verify_backup_archive=verify;sys.modules["cloud_backup_archive"]=module;sys.exit(_worker())'
            return self.run_child(code, payload, timeout)
        result = json.loads(execute('def verify(**kwargs):\n return {name:resource.getrlimit(getattr(resource,name)) for name in ("RLIMIT_AS","RLIMIT_CPU","RLIMIT_CORE","RLIMIT_FSIZE")}'))
        self.assertEqual(result, dict(RLIMIT_AS=[128*1024*1024]*2, RLIMIT_CPU=[1,1], RLIMIT_CORE=[0,0], RLIMIT_FSIZE=[0,0]))
        with self.assertRaises(BackupWorkerError):
            execute('def verify(**kwargs):\n data=bytearray(256*1024*1024)\n return {}')
        started = time.monotonic()
        with self.assertRaises(BackupWorkerError):
            execute('def verify(**kwargs):\n while True: pass', timeout=8)
        self.assertLess(time.monotonic()-started, 5)

    def test_requested_content_evidence_cannot_be_omitted_by_worker(self):
        roles=('person-a','person-b','gateway')
        required={r:{'data/state':dict(size=1,sha256='a'*64)} for r in roles}
        report=dict(result='bound_archive_read_verified',source_authenticated=False,
            recovery_verified=False,execution_authorized=False,plaintext_written=False,
            required_content_verified=True,data_file_coverage_verified=False,components={r:dict(required_files_verified=1,required_absences_verified=0,sqlite_files_verified=0,device_identities_verified=0) for r in roles})
        with patch('cloud_backup_worker.sys.platform','linux'),patch('cloud_backup_worker._exchange') as exchange:
            exchange.return_value=json.dumps(report).encode()
            self.assertEqual(verify_backup_in_worker('/fixture','fixture',{},'a'*64,required_files=required),report)
            payload=json.loads(exchange.call_args.args[1])
            self.assertEqual(payload['request']['required_files'],required)
            for change in ('flag','count','absence','missing'):
                value=json.loads(json.dumps(report))
                if change=='flag':value['required_content_verified']=False
                elif change=='count':value['components']['person-b']['required_files_verified']=0
                elif change=='absence':value['components']['person-b']['required_absences_verified']=1
                else:del value['components']['person-b']
                exchange.return_value=json.dumps(value).encode()
                with self.subTest(change=change),self.assertRaises(BackupWorkerError):
                    verify_backup_in_worker('/fixture','fixture',{},'a'*64,required_files=required)

    def test_exact_directory_evidence_is_bound_to_private_request(self):
        roles=('person-a','person-b','gateway')
        required={r:{'data/state':dict(size=1,sha256='a'*64)} for r in roles}
        directories={r:{'data':dict(uid=0,gid=0,mode=0o700)} for r in roles}
        report=dict(result='bound_archive_read_verified',source_authenticated=False,
            recovery_verified=False,execution_authorized=False,plaintext_written=False,
            required_content_verified=True,data_file_coverage_verified=True,directory_metadata_verified=True,
            components={r:dict(required_files_verified=1,required_absences_verified=0,
                sqlite_files_verified=0,device_identities_verified=0,required_directories_verified=1) for r in roles})
        with patch('cloud_backup_worker.sys.platform','linux'),patch('cloud_backup_worker._exchange') as exchange:
            exchange.return_value=json.dumps(report).encode()
            kwargs=dict(required_files=required,required_directories=directories,require_data_coverage=True)
            self.assertEqual(verify_backup_in_worker('/fixture','fixture',{},'a'*64,**kwargs),report)
            self.assertEqual(json.loads(exchange.call_args.args[1])['request']['required_directories'],directories)
            for mode in ('flag','missing','number','count'):
                value=json.loads(json.dumps(report))
                if mode=='flag':value['directory_metadata_verified']=False
                elif mode=='missing':value.pop('directory_metadata_verified')
                elif mode=='number':value['directory_metadata_verified']=1
                else:value['components']['person-a']['required_directories_verified']=True
                exchange.return_value=json.dumps(value).encode()
                with self.assertRaises(BackupWorkerError):verify_backup_in_worker('/fixture','fixture',{},'a'*64,**kwargs)
            exchange.reset_mock()
            with self.assertRaises(BackupWorkerError):
                verify_backup_in_worker('/fixture','fixture',{},'a'*64,required_files=required,required_directories=directories)
            exchange.assert_not_called()

    def test_requested_device_identity_count_is_explicit_and_not_optional(self):
        roles=('person-a','person-b','gateway');device='31600000001:7@s.whatsapp.net'
        required={r:{'data/state':dict(size=1,sha256='a'*64)} for r in roles}
        path='data/store/whatsapp.db'
        required['person-a']={path:dict(size=1024,sha256='b'*64,sqlite=True,device_jid=device)}
        for suffix in ('-wal','-shm','-journal'):required['person-a'][path+suffix]={'absent':True}
        report=dict(result='bound_archive_read_verified',source_authenticated=False,recovery_verified=False,
            execution_authorized=False,plaintext_written=False,required_content_verified=True,data_file_coverage_verified=False,
            components={r:dict(required_files_verified=1,required_absences_verified=3 if r=='person-a' else 0,
                sqlite_files_verified=1 if r=='person-a' else 0,
                device_identities_verified=1 if r=='person-a' else 0) for r in roles})
        with patch('cloud_backup_worker.sys.platform','linux'),patch('cloud_backup_worker._exchange') as exchange:
            exchange.return_value=json.dumps(report).encode()
            result=verify_backup_in_worker('/fixture','fixture',{},'a'*64,required_files=required)
            self.assertEqual(result,report);self.assertNotIn(device,json.dumps(result))
            for count in (None,0,True,2):
                changed=json.loads(json.dumps(report))
                if count is None:del changed['components']['person-a']['device_identities_verified']
                else:changed['components']['person-a']['device_identities_verified']=count
                exchange.return_value=json.dumps(changed).encode()
                with self.subTest(count=count),self.assertRaises(BackupWorkerError):
                    verify_backup_in_worker('/fixture','fixture',{},'a'*64,required_files=required)

    def test_complete_data_coverage_request_must_have_manifest_and_matching_result(self):
        required={r:{'data/state':dict(size=1,sha256='a'*64)} for r in ('person-a','person-b','gateway')}
        report=dict(result='bound_archive_read_verified',source_authenticated=False,recovery_verified=False,
            execution_authorized=False,plaintext_written=False,required_content_verified=True,
            data_file_coverage_verified=True,components={r:dict(required_files_verified=1,
                required_absences_verified=0,sqlite_files_verified=0,device_identities_verified=0) for r in required})
        with patch('cloud_backup_worker.sys.platform','linux'),patch('cloud_backup_worker._exchange') as exchange:
            for options in ({'require_data_coverage':True},{'require_data_coverage':1,'required_files':required}):
                with self.assertRaises(BackupWorkerError):verify_backup_in_worker('/fixture','fixture',{},'a'*64,**options)
            exchange.assert_not_called()
            exchange.return_value=json.dumps(report).encode()
            self.assertEqual(verify_backup_in_worker('/fixture','fixture',{},'a'*64,
                required_files=required,require_data_coverage=True),report)
            self.assertIs(json.loads(exchange.call_args.args[1])['request']['require_data_coverage'],True)
            for flag in (None,False,1):
                changed=dict(report)
                if flag is None:del changed['data_file_coverage_verified']
                else:changed['data_file_coverage_verified']=flag
                exchange.return_value=json.dumps(changed).encode()
                with self.assertRaises(BackupWorkerError):verify_backup_in_worker('/fixture','fixture',{},'a'*64,
                    required_files=required,require_data_coverage=True)

    def test_rejects_invalid_options(self):
        for options in ({'wall_seconds':float('nan')}, {'cpu_seconds':True}, {'memory_bytes':1}):
            with self.assertRaises(BackupWorkerError):
                verify_backup_in_worker('/missing', 'fixture', {}, '0'*64, **options)


if __name__ == '__main__':
    unittest.main()
