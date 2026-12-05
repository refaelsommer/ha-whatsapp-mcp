from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from transfer_notice import TransferNotices, EditWindowClosed


class NoticesTest(unittest.TestCase):
    def test_thresholds_and_final_replacement(self):
        with TemporaryDirectory() as folder:
            provider=Mock()
            provider.send.side_effect=['progress1','progress2']
            tracker=TransferNotices(Path(folder)/'jobs.sqlite',provider)
            def update(**args):
                tracker.update('job',dict(job='job',**args))
            update(upload_percent=10)
            provider.send.assert_not_called()
            tracker.enable('job','he')
            update(upload_percent=6)
            provider.send.assert_called_once_with('job','🤖 מעלה ל-Drive… 5%')
            update(upload_percent=9)
            provider.edit.assert_not_called()
            update(upload_percent=24)
            provider.edit.assert_called_once_with('job','progress1','🤖 מעלה ל-Drive… 20%')
            provider.edit.side_effect=EditWindowClosed()
            update(ha_fetch_percent=5)
            update(ha_fetch_percent=100)
            self.assertEqual(provider.send.call_count,1)
            update(media_state='succeeded',receipt='mediaReceipt')
            update(media_state='succeeded',receipt='mediaReceipt')
            self.assertEqual(provider.send.call_count,2)
            provider.send.assert_called_with('job','🤖 ✅ נמסר ל-WhatsApp')

    def test_restart_after_uncertain_send(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'jobs.sqlite'
            provider=Mock()
            provider.send.side_effect=TimeoutError()
            tracker=TransferNotices(path,provider)
            tracker.enable('job','en')
            with self.assertRaises(TimeoutError):
                tracker.update('job',dict(job='job',upload_percent=30))
            TransferNotices(path,provider).update('job',dict(job='job',upload_percent=35))
            self.assertEqual(provider.send.call_count,1)


if __name__=='__main__':
    unittest.main()
