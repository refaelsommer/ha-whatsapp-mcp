import sys
from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'whatsapp_mcp'))
from accounts import Accounts
from dot_tokens import DotTokens

class Tokens(unittest.TestCase):
    def test_rotation_and_restart(self):
        with TemporaryDirectory() as tmp:
            accounts=Accounts(Path(tmp))
            store=DotTokens(accounts)
            a=store.create('First')
            b=store.create('Second')
            store=DotTokens(accounts)
            with closing(accounts.connect()) as db:
                key=db.execute("SELECT id FROM dot_tokens WHERE label='First'").fetchone()[0]
                self.assertNotIn(a,str(db.execute('SELECT * FROM dot_tokens').fetchall()))
            store.revoke(key)
            self.assertFalse(store.accepts(('Bearer '+a).encode()))
            self.assertTrue(store.accepts(('Bearer '+b).encode()))
            panel=store.panel('example')
            self.assertNotIn(b,panel)
            self.assertIn('•••• '+b[-4:],panel)

if __name__=='__main__':
    unittest.main()
