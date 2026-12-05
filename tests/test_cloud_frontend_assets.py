import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_frontend_assets as assets
from build_cloud_admin_panel import frontend_modules
from build_cloud_integration import build, PREFIX


class FrontendAssetTests(unittest.TestCase):
    def setUp(self):
        self.temp=self.enterContext(tempfile.TemporaryDirectory())
        self.root=Path(self.temp).resolve();self.root.chmod(0o755)
        self.revision,self.modules=frontend_modules()
        self.target=self.root/'frontend'/self.revision;self.target.mkdir(parents=True)
        for name,data in self.modules.items():(self.target/name).write_bytes(data)
        self.manifest=dict(revision=self.revision,entrypoint='panel.mjs',sha256={n:hashlib.sha256(d).hexdigest() for n,d in self.modules.items()})
        self.path=self.root/'frontend-manifest.json';self.path.write_text(json.dumps(self.manifest))

    def test_bounded_whitelist_returns_bytes_without_exposing_extra_files(self):
        (self.target/'private.txt').write_text('not-public')
        loaded=assets.load_frontend_assets(self.root)
        self.assertEqual(loaded,dict(revision=self.revision,modules=self.modules))
        self.assertNotIn('not-public',repr(loaded))
        (self.target/'panel.mjs').write_text('later modification')
        self.assertEqual(loaded['modules']['panel.mjs'],self.modules['panel.mjs'])

    def test_actual_integration_archive_uses_same_verified_frontend(self):
        with tempfile.TemporaryDirectory() as folder:
            with zipfile.ZipFile(io.BytesIO(build())) as archive:archive.extractall(folder)
            loaded=assets.load_frontend_assets(Path(folder).resolve()/PREFIX)
        self.assertEqual(loaded,dict(revision=self.revision,modules=self.modules))

    def test_changed_module_or_manifest_denied(self):
        path=self.target/'panel.mjs';path.write_bytes(self.modules['panel.mjs']+b' ')
        with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)
        path.write_bytes(self.modules['panel.mjs'])
        for change in ({'entrypoint':'../private'}, {'revision':'../private'},
                       {'sha256':dict(self.manifest['sha256'],**{'private.txt':'0'*64})},
                       {'sha256':dict(self.manifest['sha256'],**{'panel.mjs':'0'*64})}):
            value=copy.deepcopy(self.manifest);value.update(change);self.path.write_text(json.dumps(value))
            with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)

    def test_symlink_hardlink_and_writable_assets_are_not_repaired(self):
        path=self.target/'panel.mjs';saved=self.target/'saved'
        path.rename(saved);path.symlink_to(saved)
        with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)
        path.unlink();os.link(saved,path)
        with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)
        path.unlink();saved.rename(path);path.chmod(0o666)
        with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)
        self.assertEqual(path.stat().st_mode&0o777,0o666)
        self.assertEqual(path.read_bytes(),self.modules['panel.mjs'])

    def test_directory_alias_and_oversized_file_denied(self):
        original=self.target;alias=self.root/'alias';original.rename(alias);original.symlink_to(alias,target_is_directory=True)
        with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)
        original.unlink();alias.rename(original)
        path=self.target/'panel.mjs'
        with path.open('wb') as stream:stream.truncate(assets.MAX_MODULE_BYTES+1)
        with self.assertRaises(ValueError):assets.load_frontend_assets(self.root)

    def test_second_pass_detects_changed_asset(self):
        read=assets._read;count=0
        def changed(path,limit):
            nonlocal count
            result=read(path,limit);count+=1
            if count==5:(self.target/'panel.mjs').write_bytes(self.modules['panel.mjs']+b' ')
            return result
        with patch.object(assets,'_read',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'^Packaged setup frontend unavailable or inconsistent$'):
                assets.load_frontend_assets(self.root)
