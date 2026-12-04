from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).parents[1] / 'candidates'))
from media_dispatch_identity import planned_message_id
from media_ledger import TransferError
from media_provider import AdmissionWhatsAppProvider, LocalWhatsAppProvider


class DispatchProviderTests(unittest.TestCase):
    def test_preflight_rejects_old_or_mismatched_provider_before_dispatch(self):
        provider = object.__new__(AdmissionWhatsAppProvider)
        grant = SimpleNamespace(fingerprint=lambda: 'a'*64)
        connection = Mock()
        provider._connection = Mock(return_value=connection)
        provider._headers = Mock(return_value={})
        expected = planned_message_id(grant.fingerprint())
        for response in ({'allowed': True}, {'allowed': True, 'dispatch_id': 'wrong'},
                         {'allowed': True, 'dispatch_id': expected, 'extra': True},
                         {'allowed': True, 'dispatch_id': expected}):
            provider._result = Mock(return_value=response)
            self.assertEqual(provider.preflight(grant), response == {'allowed': True, 'dispatch_id': expected})
        self.assertEqual(connection.close.call_count, 4)

    def test_client_also_rejects_a_wrong_send_receipt(self):
        provider = object.__new__(AdmissionWhatsAppProvider)
        grant = SimpleNamespace(fingerprint=lambda: 'a'*64)
        with patch.object(LocalWhatsAppProvider, 'send', return_value='wrong_receipt'):
            with self.assertRaises(TransferError): provider.send(grant, Mock())


if __name__ == '__main__':
    unittest.main()
