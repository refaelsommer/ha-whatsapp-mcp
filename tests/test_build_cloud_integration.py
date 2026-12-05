import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from build_cloud_integration import build, PREFIX


class IntegrationBundleTests(unittest.TestCase):
    def test_closed_reproducible_uninstalled_package(self):
        data=build();self.assertEqual(data,build())
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            report=json.loads(archive.read('integration-candidate.json'))
            self.assertFalse(report['installed']);self.assertFalse(report['execution_authorized'])
            self.assertTrue(report['provisioning_required']);self.assertTrue(report['config_flow_available'])
            self.assertEqual(set(archive.namelist()),set(report['sha256'])|{'integration-candidate.json'})
            for name,digest in report['sha256'].items():
                self.assertTrue(name.startswith(PREFIX));self.assertNotIn('..',name)
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(),digest)
            from build_cloud_admin_panel import frontend_modules
            revision,modules=frontend_modules()
            frontend=json.loads(archive.read(PREFIX+'frontend-manifest.json'))
            self.assertEqual(report['frontend_revision'],revision)
            self.assertFalse(report['panel_registered'])
            self.assertEqual(frontend['revision'],revision)
            self.assertEqual(frontend['entrypoint'],'panel.mjs')
            self.assertEqual(set(frontend['sha256']),set(modules))
            for name,source in modules.items():
                self.assertEqual(archive.read(PREFIX+'frontend/'+revision+'/'+name),source)
                self.assertEqual(frontend['sha256'][name],hashlib.sha256(source).hexdigest())
            manifest=json.loads(archive.read(PREFIX+'manifest.json'))
            self.assertEqual(manifest['domain'],'whatsapp_cloud_setup')
            self.assertTrue(manifest['single_config_entry'])
            self.assertEqual(manifest['dependencies'],['frontend'])
            self.assertTrue(report['panel_registration_available'])
            self.assertIn(PREFIX+'whatsapp_cloud_operator/ha_panel.py',archive.namelist())
            self.assertTrue(manifest['config_flow']);self.assertEqual(manifest['requirements'],[])
            self.assertIn(PREFIX+'whatsapp_cloud_operator/ha_config_entry.py',archive.namelist())
            flow=archive.read(PREFIX+'config_flow.py').decode()
            self.assertIn('async_abort',flow);self.assertIn("async_create_entry(title='WhatsApp Cloud Setup',data={})",flow)
            self.assertIn('review_bootstrap_identity',flow)
            self.assertEqual(archive.read(PREFIX+'strings.json'),archive.read(PREFIX+'translations/en.json'))
            self.assertIn(PREFIX+'whatsapp_cloud_operator/data/reviewed-artifact-bundles.json',archive.namelist())
            self.assertNotIn('register_entry_bindings',archive.read(PREFIX+'__init__.py').decode())
