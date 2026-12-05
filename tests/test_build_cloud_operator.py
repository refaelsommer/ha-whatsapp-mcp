import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from build_cloud_operator import build, PACKAGE


class OperatorBundleTests(unittest.TestCase):
    def test_packaged_maintenance_command_runs_without_checkout_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            with zipfile.ZipFile(io.BytesIO(build())) as archive:archive.extractall(directory)
            result=subprocess.run([sys.executable,'-B','-m','whatsapp_cloud_operator.provision_cloud_maintenance'],
                cwd=directory,input=b'{"private":"never-echo-fixture"}',capture_output=True)
            self.assertEqual(result.returncode,2)
            self.assertEqual(result.stderr,b'')
            self.assertEqual(json.loads(result.stdout),dict(result='maintenance_preparation_unavailable',
                execution_authorized=False,live_scope_authorized=False))
            self.assertNotIn(b'never-echo-fixture',result.stdout)

    def test_deterministic_closed_bundle_and_hashes(self):
        data=build();self.assertEqual(data,build())
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            manifest=json.loads(archive.read('operator-bundle.json'))
            self.assertFalse(manifest['installed']);self.assertFalse(manifest['execution_authorized'])
            self.assertEqual(set(archive.namelist()),set(manifest['sha256'])|{'operator-bundle.json'})
            for name,digest in manifest['sha256'].items():self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(),digest)
            self.assertIn(PACKAGE+'/cloud_backup_archive.py',archive.namelist())
            self.assertIn(PACKAGE+'/ha_integration.py',archive.namelist())
            self.assertIn(PACKAGE+'/ha_config_entry.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_operator_saved_plan.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_operator_docker_config.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_operator_inspection_config.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_operator_bootstrap.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_frontend_assets.py',archive.namelist())
            self.assertIn(PACKAGE+'/provision_cloud_review.py',archive.namelist())
            self.assertIn(PACKAGE+'/provision_cloud_setup.py',archive.namelist())
            self.assertIn(PACKAGE+'/provision_cloud_maintenance.py',archive.namelist())
            self.assertIn(PACKAGE+'/install_cloud_integration.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_operator_health.py',archive.namelist())
            self.assertIn(PACKAGE+'/cloud_backend_health_provision.py',archive.namelist())
            self.assertNotIn('initialize_operator(',archive.read(PACKAGE+'/__init__.py').decode())
    def test_relative_import_identity_and_catalog_without_bare_module_pollution(self):
        with tempfile.TemporaryDirectory() as directory:
            with zipfile.ZipFile(io.BytesIO(build())) as archive:archive.extractall(directory)
            script='''import sys,types
sys.path.insert(0,sys.argv[1])
sentinel=types.ModuleType('cloud_rollout_journal');sys.modules['cloud_rollout_journal']=sentinel
from whatsapp_cloud_operator import cloud_rollout_journal as journal, cloud_rollout_executor as executor, cloud_artifact_check as artifacts
assert journal is not sentinel and executor.identifier is journal.identifier
assert artifacts.CATALOG.is_file()
assert sys.modules['cloud_rollout_journal'] is sentinel
assert 'cloud_artifact_check' not in sys.modules
'''
            result=subprocess.run([sys.executable,'-B','-c',script,directory],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)


if __name__=='__main__':unittest.main()
