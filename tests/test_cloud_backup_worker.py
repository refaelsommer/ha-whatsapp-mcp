"""Actual child-process IPC failures; no HA or private archive access."""
import os
import json
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from cloud_backup_worker import _exchange, verify_backup_in_worker, BackupWorkerError, ERROR, MAX_WIRE


class WorkerTests(unittest.TestCase):
    def run_child(self, code, data=b'fixture', timeout=2):
        return _exchange([sys.executable, '-E', '-s', '-B', '-c', code], data, timeout)

    def test_bounded_roundtrip(self):
        data = b'x' * MAX_WIRE
        self.assertEqual(self.run_child('import sys;sys.stdout.buffer.write(sys.stdin.buffer.read())', data), data)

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

    def test_rejects_invalid_options(self):
        for options in ({'wall_seconds':float('nan')}, {'cpu_seconds':True}, {'memory_bytes':1}):
            with self.assertRaises(BackupWorkerError):
                verify_backup_in_worker('/missing', 'fixture', {}, '0'*64, **options)


if __name__ == '__main__':
    unittest.main()
