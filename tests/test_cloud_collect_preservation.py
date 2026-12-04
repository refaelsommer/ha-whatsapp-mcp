import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_collect_preservation as command
from cloud_artifact_check import COMPONENTS
from cloud_protected_inventory import FEATURES
from supervisor_preservation import BOOL_FIELDS,NULLABLE_FIELDS


class CollectPreservationTests(unittest.TestCase):
    def test_joined_provider_uses_explicit_roots_and_emits_no_private_values(self):
        with tempfile.TemporaryDirectory() as directory:
            roots={};bindings={r:dict(slug='fixture_'+r.replace('-','_'),repository='fixture_repo') for r in COMPONENTS}
            features={r:{} if r=='gateway' else dict.fromkeys(FEATURES,False) for r in COMPONENTS}
            for role in COMPONENTS:
                path=Path(directory)/role;path.mkdir(mode=0o700);roots[role]=dict(path=str(path.resolve()),owner=os.getuid())
            calls=[]
            def request(method,path,payload):
                calls.append(path);role=next(r for r in COMPONENTS if path=='/addons/'+bindings[r]['slug']+'/info')
                info=dict(**bindings[role],options={'token':'PRIVATE_TOKEN'},**dict.fromkeys(BOOL_FIELDS,False),
                          **dict.fromkeys(NULLABLE_FIELDS,None),boot='auto',network={})
                return json.dumps({'result':'ok','data':info}).encode()
            with patch.object(command,'fingerprint_files',return_value={'files':{'fixture':{'state':'absent'}}}) as files:
                report=command.collect(request,bindings,roots,features,b'x'*32)
                self.assertEqual(files.call_count,6);self.assertEqual(len(calls),6)
                self.assertEqual([str(c.args[0]) for c in files.call_args_list],[roots[r]['path'] for r in COMPONENTS]*2)
                self.assertNotIn('PRIVATE',json.dumps(report));self.assertFalse(report['execution_authorized'])
            calls.clear()
            def replace_root(path,*args,**kwargs):
                path.rename(path.with_name(path.name+'-old'));path.mkdir(mode=0o700)
                return {'files':{'fixture':{'state':'absent'}}}
            with patch.object(command,'fingerprint_files',side_effect=replace_root):
                with self.assertRaises(ValueError):command.collect(request,bindings,roots,features,b'x'*32)
            calls.clear()
            roots['person-b']=dict(roots['person-a'])
            with self.assertRaises(ValueError):command.collect(request,bindings,roots,features,b'x'*32)
            self.assertFalse(calls)

    def test_overlapping_and_symlink_roots_fail_before_io(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();child=root/'nested';child.mkdir(mode=0o700)
            other=root/'other';other.mkdir(mode=0o700)
            bindings={r:dict(slug='fixture_'+r.replace('-','_'),repository='fixture_repo') for r in COMPONENTS}
            features={r:{} if r=='gateway' else dict.fromkeys(FEATURES,False) for r in COMPONENTS}
            roots={r:dict(path=str(p),owner=os.getuid()) for r,p in zip(COMPONENTS,(root,child,other))}
            with patch.object(command,'fingerprint_files') as files:
                with self.assertRaises(ValueError):command.collect(lambda *a:self.fail('network I/O'),bindings,roots,features,b'x'*32)
                link=root/'link';link.symlink_to(child);roots['person-a']['path']=str(link)
                with self.assertRaises(ValueError):command.collect(lambda *a:self.fail('network I/O'),bindings,roots,features,b'x'*32)
                files.assert_not_called()

    def test_cli_invalid_private_input_returns_generic_error_without_transport(self):
        for raw in (b'PRIVATE_TOKEN',b'{"supervisor_token":"PRIVATE_TOKEN","supervisor_token":"other"}',b'x'*16385):
            class Input:buffer=io.BytesIO(raw)
            output=io.StringIO()
            with patch.object(command.sys,'stdin',Input()),patch.object(command.sys,'stdout',output),patch.object(command,'SupervisorInventoryTransport') as transport:
                self.assertEqual(command.main(),2);transport.assert_not_called()
            self.assertNotIn('PRIVATE',output.getvalue());self.assertFalse(json.loads(output.getvalue())['execution_authorized'])
