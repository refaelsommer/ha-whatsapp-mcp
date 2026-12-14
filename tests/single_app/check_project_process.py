"""Real process, synthetic project program. No Codex account, network or WhatsApp."""
import os
from pathlib import Path
import pwd
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'clients'))
import project_relay

PROGRAM = r"""#!/usr/bin/python3
import json, os, re, sys, time
from pathlib import Path
assert os.geteuid() == Path.cwd().stat().st_uid != 0
assert 'PROJECT_RELAY_CONFIG' not in os.environ
assert sys.argv[1:7] == ['exec','--sandbox','read-only','--ignore-user-config','resume','--json']
assert len(sys.argv)==9 and sys.argv[-1]=='-'
text=sys.stdin.read()
q=json.loads(text.splitlines()[-1])['question']
if q=='sleep':
    time.sleep(10)
if q=='big':
    sys.stdout.write('x'*300000)
    sys.stdout.flush()
    time.sleep(10)
tag=re.search(r'PROJECT-[0-9a-f]{32}',text)[0]
print(json.dumps(dict(type='thread.started', thread_id=sys.argv[-2])))
print(json.dumps(dict(type='turn.started')))
print(json.dumps(dict(type='item.completed', item=dict(type='agent_message',text=tag+'\nVerified'))))
print(json.dumps(dict(type='turn.completed')))
"""


class Process(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        base.chmod(0o755)
        executable = base/'fixture'
        executable.write_text(PROGRAM)
        executable.chmod(0o755)
        workspace = base/'shared'
        workspace.mkdir()
        if os.geteuid() == 0:
            user = pwd.getpwnam('nobody')
            os.chown(workspace, user.pw_uid, user.pw_gid)
        else:
            # Exercise the exact local stream handling as current uid.
            # The Linux CI job runs as root with a real uid transition.
            self.enterContext(patch.object(project_relay.os,'geteuid',return_value=0))
            popen = project_relay.subprocess.Popen
            def local(*a,**kw):
                for key in ('user','group','extra_groups'):
                    kw.pop(key)
                return popen(*a,**kw)
            self.enterContext(patch.object(project_relay.subprocess,'Popen',local))
            executable.write_text(PROGRAM.replace('/usr/bin/python3',sys.executable))
        self.app = project_relay.Relay(project='demo',thread=str(uuid4()),workspace=workspace,
            executable=executable,secret='x'*40,journal=base/'journal.sqlite')
        self.enterContext(patch.dict(os.environ,PROJECT_RELAY_CONFIG='not-inherited'))

    def request(self,q):
        return self.app.dispatch(dict(project='demo', correlation=uuid4().hex, nonce=uuid4().hex,
                                      question=q, language='he'))

    def test_real_pipes(self):
        self.assertEqual(self.request('שלום?\n'+'א'*8100),'Verified')

    def test_deadline_and_cap(self):
        with patch.object(project_relay,'CLI_TIMEOUT',0.5):
            with self.assertRaises(ValueError):
                self.request('sleep')
        with self.assertRaises(ValueError):
            self.request('big')
        self.assertEqual(self.request('next job'),'Verified')


if __name__=='__main__':
    unittest.main()
