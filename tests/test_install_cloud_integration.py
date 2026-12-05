import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import sys

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import install_cloud_integration as installer
from build_cloud_integration import build


class IntegrationInstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive=build();cls.digest=hashlib.sha256(cls.archive).hexdigest()

    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config=self.root/'config';self.config.mkdir()
        self.source=self.root/'integration.zip';self.source.write_bytes(self.archive)
        parent=installer._parent
        self.enterContext(patch.object(installer,'_parent',side_effect=lambda p:parent(p,owner=os.geteuid())))

    def install(self):return installer.install(self.source,self.digest,self.config)

    def test_actual_bundle_installs_exact_files_without_activation(self):
        result=self.install()
        self.assertEqual(result,dict(result='integration_installed',restart_performed=False,entry_registered=False,
                                    execution_authorized=False,live_scope_authorized=False))
        expected=installer.verified_files(self.archive,self.digest)
        directory=self.config/'custom_components'/installer.DOMAIN
        actual={str(p.relative_to(directory)):p.read_bytes() for p in directory.rglob('*') if p.is_file()}
        self.assertEqual(actual,expected)
        self.assertFalse((self.config/'whatsapp_cloud_setup_private').exists())
        for p in directory.rglob('*'):self.assertEqual(p.stat().st_mode&0o022,0)
        with self.assertRaises(ValueError):self.install()
        self.assertEqual(actual,{str(p.relative_to(directory)):p.read_bytes() for p in directory.rglob('*') if p.is_file()})

    def test_hash_failure_does_not_create_output(self):
        with self.assertRaises(ValueError):installer.install(self.source,'0'*64,self.config)
        self.assertEqual(list(self.config.iterdir()),[])

    def test_existing_foreign_installation_or_stage_preserved(self):
        custom=self.config/'custom_components';custom.mkdir()
        for name in (installer.DOMAIN,'.whatsapp-cloud-install-staging'):
            with self.subTest(name=name):
                target=custom/name;target.mkdir();sentinel=target/'owner.txt';sentinel.write_text('preserve')
                with self.assertRaises(ValueError):self.install()
                self.assertEqual(sentinel.read_text(),'preserve')
                sentinel.unlink();target.rmdir()

    def test_failed_commit_retains_staging_without_registered_code(self):
        with patch.object(installer.os,'rename',side_effect=OSError('fixture')):
            with self.assertRaises(ValueError):self.install()
        custom=self.config/'custom_components'
        self.assertFalse((custom/installer.DOMAIN).exists())
        self.assertTrue((custom/'.whatsapp-cloud-install-staging'/'manifest.json').exists())
        with self.assertRaises(ValueError):self.install()

    def test_even_hash_approved_zip_rejects_extra_paths_and_changed_contents(self):
        for name,content,mode in (('../outside',b'x',0o100644),
                                  (installer.PREFIX+'escape',b'x',0o120777),
                                  (installer.PREFIX+'__init__.py',b'changed',0o100644)):
            buffer=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(self.archive)) as source,zipfile.ZipFile(buffer,'w') as target:
                for item in source.infolist():
                    if item.filename!=name:target.writestr(item,source.read(item.filename))
                entry=zipfile.ZipInfo(name);entry.external_attr=mode<<16;target.writestr(entry,content)
            data=buffer.getvalue()
            with self.subTest(name=name),self.assertRaises(ValueError):
                installer.verified_files(data,hashlib.sha256(data).hexdigest())
