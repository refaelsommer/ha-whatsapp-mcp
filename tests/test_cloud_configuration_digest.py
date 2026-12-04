import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_configuration_digest import configuration_digest,ConfigurationDigestError
from cloud_artifact_check import CATALOG,COMPONENTS
from cloud_rollout_journal import RolloutJournal,RolloutError

KEY=b'fixture-only-key-not-a-secret-001'


def snapshot(component='person-a'):
    return dict(component=component,slug='fixture_'+component.replace('-','_'),repository='fixture_repository',
                options=dict(allow_send=True,allowed_recipients=['fixture-recipient'],runtime_token='PRIVATE_TOKEN'),
                system_options=dict(boot='auto',auto_update=False,watchdog=True),
                protected_state=dict(tunnel_identity='fixture-tunnel-'+component,protected_config='PRIVATE_CONFIG'))


def encoded(value):
    return json.dumps(value,ensure_ascii=False).encode()


class ConfigurationDigestTests(unittest.TestCase):
    def test_object_order_and_whitespace_do_not_change_fingerprint(self):
        value=snapshot()
        self.assertEqual(configuration_digest(encoded(value),KEY),
                         configuration_digest(json.dumps(value,sort_keys=True,indent=4).encode(),KEY))
        self.assertRegex(configuration_digest(encoded(value),KEY),r'^[a-f0-9]{64}$')

    def test_account_key_permissions_and_tunnel_changes_are_detected(self):
        original=configuration_digest(encoded(snapshot()),KEY)
        self.assertNotEqual(original,configuration_digest(encoded(snapshot('person-b')),KEY))
        self.assertNotEqual(original,configuration_digest(encoded(snapshot()),b'x'*32))
        for section,name,value in [('options','allow_send',False),('options','allowed_recipients',['other']),
                                  ('options','runtime_token','CHANGED'),('system_options','auto_update',True),
                                  ('protected_state','tunnel_identity','other'),('protected_state','protected_config','changed')]:
            changed=snapshot();changed[section][name]=value
            self.assertNotEqual(original,configuration_digest(encoded(changed),KEY))

    def test_array_order_and_value_types_are_preserved(self):
        first=snapshot();first['options']['list']=['one','two']
        second=copy.deepcopy(first);second['options']['list'].reverse()
        self.assertNotEqual(configuration_digest(encoded(first),KEY),configuration_digest(encoded(second),KEY))
        first['options']['list']=1;second['options']['list']=True
        self.assertNotEqual(configuration_digest(encoded(first),KEY),configuration_digest(encoded(second),KEY))

    def test_empty_redacted_maps_missing_fields_and_unknown_fields_are_rejected(self):
        for field in ('options','system_options','protected_state'):
            value=snapshot();value[field]={}
            with self.assertRaises(ConfigurationDigestError):configuration_digest(encoded(value),KEY)
        for field in snapshot():
            value=snapshot();del value[field]
            with self.assertRaises(ConfigurationDigestError):configuration_digest(encoded(value),KEY)
        value=snapshot();value['version']='unapproved-extra'
        with self.assertRaises(ConfigurationDigestError):configuration_digest(encoded(value),KEY)

    def test_ambiguous_json_limits_and_errors_never_echo_secrets(self):
        raw=encoded(snapshot())
        cases=[raw.replace(b'"allow_send": true',b'"allow_send": true, "allow_send": false'),
               raw.replace(b'true',b'NaN'),raw.replace(b'true',b'1e999'),raw.replace(b'true',b'9223372036854775808'),
               raw.decode().encode('utf-16'),b' '*1048577,b'PRIVATE_TOKEN']
        value=snapshot();value['options']['bad']='\ud800';cases.append(json.dumps(value).encode())
        value=snapshot();value['options']['many']=[None]*10001;cases.append(encoded(value))
        value=snapshot();deep=[]
        for _ in range(34):deep=[deep]
        value['options']['deep']=deep;cases.append(encoded(value))
        for raw in cases:
            with self.assertRaises(ConfigurationDigestError) as caught:configuration_digest(raw,KEY)
            self.assertNotIn('PRIVATE',str(caught.exception))
        for key in (b'',b'x'*31,b'x'*65,'PRIVATE_KEY',None):
            with self.assertRaises(ConfigurationDigestError):configuration_digest(encoded(snapshot()),key)

    def test_journal_uses_digest_to_block_actual_recipient_drift(self):
        bundles=json.loads(CATALOG.read_text())['bundles']
        plan=dict(target_bundle=bundles[-1]['id'],components={role:dict(
            installed_version=bundles[0]['components'][role]['version'],store_version=bundles[-1]['components'][role]['version'],
            available=True) for role in COMPONENTS})
        bindings={role:dict(slug=snapshot(role)['slug'],configuration_digest=configuration_digest(encoded(snapshot(role)),KEY)) for role in COMPONENTS}
        with tempfile.TemporaryDirectory() as root:
            journal=RolloutJournal(Path(root)/'journal',plan,bindings,'arm64')
            try:
                altered=snapshot();altered['options']['allowed_recipients'].append('UNAPPROVED')
                observation=dict(bindings['person-a'],artifact=journal.expected['person-a']['before'],healthy=True,
                                 available=True,store_version=bundles[-1]['components']['person-a']['version'])
                observation['configuration_digest']=configuration_digest(encoded(altered),KEY)
                with self.assertRaises(RolloutError):journal.claim('person-a',observation)
                self.assertEqual(journal.status()['components'][0]['state'],'pending')
                self.assertNotIn('PRIVATE',json.dumps(journal.status()))
                observation['configuration_digest']=bindings['person-a']['configuration_digest']
                journal.claim('person-a',observation)
            finally:journal.close()
            for path in (Path(root)/'journal').iterdir():
                self.assertNotIn(b'PRIVATE_TOKEN',path.read_bytes())
                self.assertNotIn(KEY,path.read_bytes())
