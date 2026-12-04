import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_controller import AdmittedMediaGrant
from media_ledger import MediaLedger, TransferError
from media_payload import PayloadPool, PayloadError
from media_provider import LocalWhatsAppProvider


class ExtendedProviderTests(unittest.TestCase):
    def test_provider_deadline_is_not_renewed_per_chunk(self):
        for account in ('person-a', 'person-b'):
            now = [1000]
            data = b'x' * (2 * PayloadPool.MAX_CHUNK)
            grant = AdmittedMediaGrant(account, 'fixture', '31600000001@s.whatsapp.net',
                'fixture.bin', 'application/octet-stream', '', len(data),
                hashlib.sha256(data).hexdigest(), 1000, 87400)
            with patch.object(LocalWhatsAppProvider, '_validate_socket'):
                provider = LocalWhatsAppProvider('/unused-fixture.sock', clock=lambda: now[0])
            connection = Mock()
            provider._connection = Mock(return_value=connection)
            def slow_send(chunk):
                now[0] += 3601
            connection.send.side_effect = slow_send
            def read(offset, limit):
                chunk = data[offset:offset+limit]
                return dict(data=chunk, next_offset=offset+len(chunk),
                            sha256=hashlib.sha256(chunk).hexdigest(), eof=offset+len(chunk)==len(data))
            with self.assertRaises(TransferError): provider.send(grant, read)
            self.assertEqual(connection.send.call_count, 1)
            connection.close.assert_called_once()
            self.assertEqual(connection.sock.settimeout.call_args.args, (3600,))

    def test_default_internal_apis_keep_one_hour_bounds(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = MediaLedger(Path(root) / 'ledger', clock=lambda: 1000)
            pool = PayloadPool(root, 100, reserve=0, clock=lambda: 1000)
            try:
                with self.assertRaises(TransferError):
                    ledger.begin('person-a', 'key', 'a'*64, 7, 'b'*64, 4601)
                with self.assertRaises(PayloadError):
                    pool.begin('person-a', 'job', 7, 'b'*64, 3601)
            finally:
                pool.close()
                ledger.close()
