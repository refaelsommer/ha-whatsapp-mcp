import hashlib
import io
import json
import re
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts'))
from build_cloud_admin_panel import build, ROLES


class AdminPanelBundleTests(unittest.TestCase):
    def setUp(self):
        self.bindings = {role: {'slug': 'fixture_' + role, 'repository': 'fixture_repo'} for role in ROLES}

    def test_bundle_links_all_modules_and_limits_registration(self):
        raw = json.dumps(self.bindings).encode()
        result = build(raw)
        self.assertEqual(result, build(raw))
        with zipfile.ZipFile(io.BytesIO(result)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            config = json.loads(archive.read('configuration-snippet.yaml'))['panel_custom'][0]
            self.assertTrue(config['require_admin'])
            self.assertNotIn('coordinator_enabled',config['config'])
            self.assertFalse(manifest['execution_authorized'])
            self.assertFalse(manifest['installed'])
            self.assertEqual(config['config']['bindings'], self.bindings)
            module = 'www/' + config['module_url'].removeprefix('/local/')
            self.assertIn(module, archive.namelist())
            self.assertIn(str(Path(module).parent / 'supervisor-read.mjs'), archive.namelist())
            self.assertEqual(set(archive.namelist()), set(manifest['sha256']) | {'manifest.json'})
            for name, digest in manifest['sha256'].items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
                self.assertFalse(name.startswith('/') or '..' in Path(name).parts)
            for name in archive.namelist():
                if name.endswith('.mjs'):
                    self.assertNotIn(b'fixture_repo', archive.read(name))
                    for imported in re.findall(rb"['\"](\./[^'\"]+\.mjs)['\"]", archive.read(name)):
                        self.assertIn(str(Path(name).parent / imported.decode()),archive.namelist())

    def test_rejects_ambiguous_or_extra_configuration(self):
        bad = [b'{}', b'x' * 4097, b'{"person-a":{},"person-a":{}}']
        for key, value in [('token', 'PRIVATE'), ('slug', '../escape')]:
            bindings = json.loads(json.dumps(self.bindings))
            bindings['person-a'][key] = value
            bad.append(json.dumps(bindings).encode())
        bindings = json.loads(json.dumps(self.bindings))
        bindings['person-b']['slug'] = bindings['person-a']['slug']
        bad.append(json.dumps(bindings).encode())
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                build(raw)

    def test_cli_does_not_overwrite_existing_file_or_follow_symlink(self):
        script = Path(__file__).parents[1] / 'scripts/build_cloud_admin_panel.py'
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'review.zip'
            command = [sys.executable, str(script), '--output', str(target)]
            raw = json.dumps(self.bindings).encode()
            first = subprocess.run(command, input=raw, capture_output=True)
            self.assertEqual(first.returncode, 0)
            saved = target.read_bytes()
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            second = subprocess.run(command, input=raw, capture_output=True)
            self.assertEqual(second.returncode, 2)
            self.assertEqual(target.read_bytes(), saved)
            link = Path(directory) / 'linked.zip'
            link.symlink_to(target)
            rejected = subprocess.run(command[:-1] + [str(link)], input=raw, capture_output=True)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(target.read_bytes(), saved)
            self.assertNotIn(b'fixture_repo', first.stdout + second.stderr + rejected.stderr)
