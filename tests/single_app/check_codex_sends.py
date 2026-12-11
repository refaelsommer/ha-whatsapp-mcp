import sys
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'whatsapp_mcp'))
from codex_sends import CodexSends

class CodexSendTests(unittest.TestCase):
    def test_exact_account_recipient_and_operation(self):
        group = '123@g.us'
        accounts = Mock()
        accounts.generation.return_value = 'generation'
        accounts.deleting.return_value = []
        worker = Mock()
        worker.process.poll.return_value = None
        workers = SimpleNamespace(accounts=accounts, profiles={'person-a':{'send_recipients':[group]}},
                                  account_locks={'person-a':RLock()},running={'person-a':worker})
        catalog = CodexSends(workers, {'person-a':{'generation':'generation','recipients':[group]}})
        name = catalog.list_tools()[0]['name']
        with patch('codex_sends.WorkerTextClient') as transport:
            for bad_name, args in [('person_b__send_message',dict(recipient=group,text='a')),
                    (name,dict(recipient='other',text='a')), (name,dict(recipient=group,text='a',account='person-b'))]:
                with self.assertRaises(ValueError):
                    catalog.call_tool(bad_name,args)
            transport.assert_not_called()
            args = dict(recipient=group,text='example')
            catalog.call_tool(name,args)
            transport.return_value.request.assert_called_once_with('tools/call',dict(name='send_message',arguments=args))
            accounts.generation.return_value = 'replacement'
            self.assertEqual(catalog.list_tools(),[])
            with self.assertRaises(ValueError):
                catalog.call_tool(name,args)

if __name__ == '__main__':
    unittest.main()
