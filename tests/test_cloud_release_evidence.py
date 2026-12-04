"""Exercise the publication workflow's actual jq evidence gate with fixtures."""
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import unittest

REPO = Path(__file__).parents[1]


@unittest.skipUnless(shutil.which('jq'), 'workflow gate requires jq')
class ReleaseEvidenceTests(unittest.TestCase):
    def accepts(self, record, reactions='true'):
        source = (REPO/'.github/workflows/build-cloud-candidates.yml').read_text()
        line = next(line.strip() for line in source.splitlines() if line.strip().startswith('jq -e '))
        args = [part.replace('$SOURCE_REVISION', 'a'*40).replace('$REACTIONS', reactions)
                for part in shlex.split(line)]
        result = subprocess.run(args, input=json.dumps({'workflow_runs': [record]}),
                                text=True, capture_output=True)
        return result.returncode == 0

    def test_exact_revision_success_and_profile_are_all_required(self):
        valid = dict(head_sha='a'*40, conclusion='success', status='completed',
                     display_title='Cloud validation (reactions=true, large_payload=false)')
        self.assertTrue(self.accepts(valid))
        for changed in ({'head_sha': 'b'*40}, {'conclusion': 'failure'},
                        {'status': 'in_progress'},
                        {'display_title': 'Cloud validation (reactions=false, large_payload=true)'},
                        {'display_title': 'Test cloud connectivity pilot'}):
            self.assertFalse(self.accepts(dict(valid, **changed)))
        self.assertFalse(self.accepts(valid, 'false'))
        self.assertTrue(self.accepts(dict(valid, display_title='Cloud validation (reactions=false, large_payload=false)'), 'false'))
