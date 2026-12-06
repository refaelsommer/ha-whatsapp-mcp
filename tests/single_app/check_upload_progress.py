import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from cloud_catalog import AccountEndpoint
from upload_progress import UploadProgress, NAME


class ProgressTest(unittest.TestCase):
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
