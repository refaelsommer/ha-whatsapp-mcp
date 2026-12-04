import os
from pathlib import Path
import selectors
import socket
import subprocess
import sys
import threading
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from setup_daemon import READY, read_page, run
from setup_ingress import MAX_PAGE_BYTES


class SetupDaemonTests(unittest.TestCase):
    def command(self,port=0):
        return [sys.executable,str(Path(__file__).parents[1]/'candidates/setup_daemon.py'),
                '--host','127.0.0.1','--port',str(port)]

    def test_real_child_ready_then_signal_exit(self):
        process=subprocess.Popen(self.command(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'PYTHONUNBUFFERED':'1'})
        try:
            process.stdin.write(b'<!doctype html><p>Person A / Person B</p>');process.stdin.close()
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout,selectors.EVENT_READ)
                self.assertTrue(selector.select(5))
                self.assertEqual(process.stdout.readline(),(READY+'\n').encode())
            self.assertIsNone(process.poll());process.terminate()
            self.assertEqual(process.wait(timeout=5),0)
            self.assertEqual(process.stderr.read(),b'')
        finally:
            if process.poll() is None:process.kill();process.wait()
            for stream in (process.stdin,process.stdout,process.stderr):stream.close()

    def test_invalid_input_is_generic_and_never_ready(self):
        for page in (b'',b'\xffPRIVATE',b'x'*(MAX_PAGE_BYTES+1)):
            result=subprocess.run(self.command(),input=page,capture_output=True,timeout=7)
            self.assertEqual(result.returncode,1)
            self.assertEqual(result.stdout,b'')
            self.assertEqual(result.stderr,b'Setup presentation unavailable.\n')

    def test_occupied_port_has_no_false_readiness(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen()
            result=subprocess.run(self.command(listener.getsockname()[1]),input=b'<p>review</p>',capture_output=True,timeout=7)
            self.assertEqual(result.returncode,1);self.assertEqual(result.stdout,b'')
            self.assertNotIn(b'Traceback',result.stderr)

    def test_missing_input_eof_has_bounded_wait(self):
        reader,writer=os.pipe()
        try:
            with os.fdopen(reader,'rb',buffering=0) as stream:
                with self.assertRaises(ValueError):read_page(stream,timeout=.05)
        finally:os.close(writer)

    def test_callback_failure_closes_bound_server(self):
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        def fail():raise RuntimeError('fixture')
        with self.assertRaises(RuntimeError):run(b'<p>review</p>',threading.Event(),fail,host='127.0.0.1',port=port)
        with socket.socket() as probe:probe.bind(('127.0.0.1',port))
