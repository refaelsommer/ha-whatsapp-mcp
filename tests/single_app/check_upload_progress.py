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
            def status(tool,args):
                self.assertEqual(tool,'drive_status')
                if args['job'] != job:
                    return {'isError':True}
                return {'structuredContent':{'job':job,'declared_bytes':200}}
            endpoint = AccountEndpoint(account,{NAME,'drive_status'},lambda:[{'name':'drive_status'}],status)
            def report(key,n):
                tool = UploadProgress(accounts).bind(endpoint)
                return tool.call_tool(NAME,{'job':key,'acknowledged_bytes':n})['structuredContent']
            for value in (20,20,10):
                self.assertEqual(report(job,value)['upload_percent'],10)
            self.assertEqual(report(job,200)['upload_percent'],100)
            for key,n in [(job,201),(job,False),('media_'+'1'*32,20)]:
                with self.assertRaises(ValueError):
                    report(key,n)


if __name__=='__main__':
    unittest.main()
