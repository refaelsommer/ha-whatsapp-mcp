import sys
import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Event, Thread
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from cloud_catalog import AccountEndpoint
from upload_progress import UploadProgress, NAME
import drive_admin


class ProgressTest(unittest.TestCase):
    def test_admin_listener_continues_after_invalid_worker_responses(self):
        job = 'media_' + '1' * 32
        command = json.dumps(dict(operation='drive_cancel', account='person-a', job=job))
        receipt = dict(job=job, drive_state='cancelled_deleted', media_state='cancelled', receipt=None)
        result = json.dumps(dict(result=receipt)).encode()
        bodies = [b'null', b'{"result":[]}', result.ljust(drive_admin.MAX_RESPONSE_BYTES + 1), result, result]
        replies = []
        for body, declared in zip(bodies, [None, None, None, len(result) + 1, len(result)]):
            response = MagicMock(status=200, length=declared)
            response.__enter__.return_value = response
            response.read.return_value = body
            replies.append(response)
        output = io.StringIO()
        with patch('drive_admin.socket.socket'), patch('drive_admin.http.client.HTTPConnection') as connection, \
                TemporaryFile() as commands, redirect_stdout(output):
            # EOF terminates the final command even without a trailing newline.
            malformed = '[' * (sys.getrecursionlimit() + 1)
            commands.write('\n'.join([malformed, *([command] * len(bodies))]).encode())
            commands.seek(0)
            connection.return_value.getresponse.side_effect = replies
            drive_admin.listen(Event(), commands)
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[:-1], ['Drive cancellation unconfirmed; inspect job status.'] * 5)
        self.assertEqual(json.loads(lines[-1]), dict(operation='drive_cancel', account='person-a', **receipt))
        self.assertEqual(connection.return_value.request.call_count, len(bodies))

    def test_partial_command_stops_while_supervisor_keeps_stdin_open(self):
        read_fd, write_fd = os.pipe()
        stop, consumed = Event(), Event()
        read = os.read
        def observed_read(fd, count):
            chunk = read(fd, count)
            consumed.set()
            return chunk
        with os.fdopen(read_fd, 'rb') as source, os.fdopen(write_fd, 'wb', buffering=0) as sender, \
                patch('drive_admin.os.read', side_effect=observed_read), patch('drive_admin.cancel') as cancel:
            listener = Thread(target=drive_admin.listen, args=(stop, source), daemon=True)
            listener.start()
            try:
                sender.write(b'{"operation":"drive_cancel"')
                self.assertTrue(consumed.wait(2))
                stop.set()
                listener.join(2)
                self.assertFalse(listener.is_alive())
                cancel.assert_not_called()
            finally:
                stop.set()
                sender.close()
                listener.join(2)

    def test_shutdown_skips_other_commands_in_same_read(self):
        stop = Event()
        job = 'media_' + '2' * 32
        command = json.dumps(dict(operation='drive_cancel', account='person-a', job=job)).encode()
        def complete(ref, job):
            stop.set()
            return dict(job=job, drive_state='cancelled_deleted')
        with TemporaryFile() as commands, patch('drive_admin.cancel', side_effect=complete) as cancel, \
                redirect_stdout(io.StringIO()):
            commands.write((command + b'\n') * 2)
            commands.seek(0)
            drive_admin.listen(stop, commands)
            cancel.assert_called_once_with('person-a', job)

    def test_monotonic_offsets_survive_restart_and_require_job_ownership(self):
        with TemporaryDirectory() as tmp:
            accounts = Accounts(Path(tmp))
            account = accounts.add('Example','generation')
            job = 'media_'+'0'*32
            media_state = 'receiving'
            def status(tool,args):
                self.assertEqual(tool,'drive_status')
                if args['job'] != job:
                    return {'isError':True}
                return {'structuredContent':{'job':job,'declared_bytes':200,'media_state':media_state,'drive_state':'awaiting_upload'}}
            endpoint = AccountEndpoint(account,{NAME,'drive_status'},lambda:[{'name':'drive_status'}],status)
            def report(key,n):
                tool = UploadProgress(accounts).bind(endpoint)
                return tool.call_tool(NAME,{'job':key,'acknowledged_bytes':n})['structuredContent']
            def read_status(key):
                return UploadProgress(accounts).bind(endpoint).call_tool('drive_status',{'job':key})
            self.assertNotIn('upload_percent',read_status(job)['structuredContent'])
            for value in (20,20,10):
                self.assertEqual(report(job,value)['upload_percent'],10)
            media_state = 'interrupted'
            final = report(job,200)
            self.assertEqual(final['upload_percent'],100)
            self.assertEqual(final['media_state'],'interrupted')
            self.assertEqual(final['drive_state'],'awaiting_upload')
            self.assertEqual(read_status(job)['structuredContent']['acknowledged_bytes'],200)
            self.assertTrue(read_status('media_'+'1'*32)['isError'])
            for key,n in [(job,201),(job,False),('media_'+'1'*32,20)]:
                with self.assertRaises(ValueError):
                    report(key,n)


if __name__=='__main__':
    unittest.main()
