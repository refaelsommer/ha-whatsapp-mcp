import sys
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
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
        bodies = [b'null', b'{"result":[]}', result.ljust(drive_admin.MAX_RESPONSE_BYTES + 1), result]
        response = MagicMock(status=200)
        response.read.side_effect = bodies
        output = io.StringIO()
        with patch('drive_admin.socket.socket'), patch('drive_admin.http.client.HTTPConnection') as connection, \
                patch('drive_admin.sys.stdin', io.StringIO((command + '\n') * len(bodies))), redirect_stdout(output):
            connection.return_value.getresponse.return_value.__enter__.return_value = response
            drive_admin.listen()
        lines = output.getvalue().splitlines()
        self.assertEqual(lines[:-1], ['Drive cancellation unconfirmed; inspect job status.'] * 3)
        self.assertEqual(json.loads(lines[-1]), dict(operation='drive_cancel', account='person-a', **receipt))
        self.assertEqual(connection.return_value.request.call_count, len(bodies))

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
