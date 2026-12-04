from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'candidates'))
from media_controller import MediaGrant
from media_dispatch_identity import planned_message_id
from media_ledger import TransferError


class DispatchIdentityTests(unittest.TestCase):
    def test_same_binding_is_stable_and_changed_scope_separates_identity(self):
        grant=MediaGrant('person-a','intent','31600000001@s.whatsapp.net','fixture.txt','text/plain','',35,'a'*64,1000,1300)
        first=planned_message_id(grant.fingerprint())
        self.assertRegex(first,r'^3EB0[A-F0-9]{18}$')
        self.assertEqual(planned_message_id(grant.fingerprint()),first)
        for changed in (replace(grant,account='person-b'),replace(grant,approval='other'),
                        replace(grant,recipient='31600000002@s.whatsapp.net'),replace(grant,sha256='b'*64),
                        replace(grant,starts=1001,expires=1301)):
            self.assertNotEqual(planned_message_id(changed.fingerprint()),first)

    def test_invalid_fingerprints_are_not_normalized(self):
        for value in (None,True,'','a'*63,'A'*64,'a'*64+'\n'):
            with self.assertRaises(TransferError):planned_message_id(value)


if __name__ == '__main__':unittest.main()
