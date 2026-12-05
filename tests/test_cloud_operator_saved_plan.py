import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_artifact_check import CATALOG, COMPONENTS
from cloud_rollout_journal import RolloutJournal
from cloud_operator_saved_plan import load_saved_plan


@unittest.skipUnless(hasattr(sqlite3.Connection,'deserialize'),'SQLite deserialization required')
class SavedOperatorPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.path=self.root/'journal'
        bundles=json.loads(CATALOG.read_text())['bundles']
        self.snapshot=dict(target_bundle=bundles[-1]['id'],components={r:dict(
            installed_version=bundles[0]['components'][r]['version'],
            store_version=bundles[-1]['components'][r]['version'],available=True) for r in COMPONENTS})
        self.bindings={r:dict(slug='fixture_'+r,configuration_digest=str(i)*64) for i,r in enumerate(COMPONENTS)}
        self.owner=RolloutJournal(self.path,self.snapshot,self.bindings,'arm64')
        self.addCleanup(self.owner.close)

    def load(self):return load_saved_plan(self.path,platform='arm64')

    def test_closed_plan_is_reconstructed_without_consent_or_state_changes(self):
        with self.owner.db:
            self.owner.db.execute("UPDATE steps SET state='claimed' WHERE role='person-a'")
        fingerprint=self.owner.fingerprint;self.owner.close()
        before={p.name:p.read_bytes() for p in self.path.iterdir()}
        value=self.load()
        self.assertEqual(value['snapshot'],self.snapshot);self.assertEqual(value['bindings'],self.bindings)
        self.assertEqual(value['plan_fingerprint'],fingerprint)
        self.assertIs(value['execution_authorized'],False);self.assertIs(value['live_scope_authorized'],False)
        self.assertNotIn('approval',value)
        self.assertEqual(before,{p.name:p.read_bytes() for p in self.path.iterdir()})
        reopened=RolloutJournal(self.path,value['snapshot'],value['bindings'],value['platform'])
        try:
            self.assertEqual(reopened.fingerprint,fingerprint)
            self.assertEqual(reopened.db.execute("SELECT state FROM steps WHERE role='person-a'").fetchone()[0],'unknown')
        finally:reopened.close()

    def test_live_owner_missing_directory_and_wrong_platform_are_denied(self):
        with self.assertRaises(ValueError):self.load()
        missing=self.root/'missing'
        with self.assertRaises(ValueError):load_saved_plan(missing,platform='arm64')
        self.assertFalse(missing.exists())
        self.owner.close()
        with self.assertRaises(ValueError):load_saved_plan(self.path,platform='amd64')

    def test_sidecars_are_not_replayed_removed_or_ignored(self):
        self.owner.close()
        for suffix in ('-wal','-shm','-journal'):
            path=self.path/('rollout.sqlite3'+suffix)
            path.write_bytes(b'fixture recovery state');path.chmod(0o600)
            with self.subTest(suffix=suffix),self.assertRaises(ValueError):self.load()
            self.assertEqual(path.read_bytes(),b'fixture recovery state');path.unlink()

    def test_valid_plan_metadata_cannot_hide_lost_operations(self):
        self.owner.close();path=self.path/'rollout.sqlite3';original=path.read_bytes()
        for mutation in ('DELETE FROM steps','DROP TABLE steps',
                         "UPDATE steps SET state='waiting' WHERE role='person-a'"):
            with self.subTest(mutation=mutation):
                path.write_bytes(original);db=sqlite3.connect(path)
                try:db.execute(mutation);db.commit()
                finally:db.close()
                before=path.read_bytes()
                with self.assertRaises(ValueError):self.load()
                self.assertEqual(path.read_bytes(),before)

    def test_unsafe_storage_is_rejected_without_repairs(self):
        self.owner.close()
        for path in (self.path/'owner.lock',self.path/'rollout.sqlite3'):
            original=path.read_bytes();path.chmod(0o644)
            with self.assertRaises(ValueError):self.load()
            self.assertEqual(path.stat().st_mode&0o777,0o644);path.chmod(0o600)
            alias=self.root/'alias';os.link(path,alias)
            with self.assertRaises(ValueError):self.load()
            self.assertEqual(path.read_bytes(),original);alias.unlink()
        self.path.chmod(0o755)
        with self.assertRaises(ValueError):self.load()
        self.assertEqual(self.path.stat().st_mode&0o777,0o755)

    def test_saved_derived_artifacts_cannot_override_reviewed_catalog(self):
        self.owner.close()
        db=sqlite3.connect(self.path/'rollout.sqlite3')
        try:
            value=json.loads(db.execute('SELECT spec FROM binding').fetchone()[0])
            value['expected']['person-a']['after']['revision']='unreviewed'
            db.execute('UPDATE binding SET spec=?',(json.dumps(value,sort_keys=True,separators=(',',':')),));db.commit()
        finally:db.close()
        before=(self.path/'rollout.sqlite3').read_bytes()
        with self.assertRaises(ValueError):self.load()
        self.assertEqual((self.path/'rollout.sqlite3').read_bytes(),before)
