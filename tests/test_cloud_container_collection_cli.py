import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_container_collection_cli as cli
from cloud_artifact_check import COMPONENTS


class CollectionCliTests(unittest.TestCase):
    def request(self):
        return dict(platform='arm64',expected_bundle='reviewed',bindings={role:dict(
            container_id=str(i)*64,image_id='sha256:'+str(i+3)*64,
            container_name='/fixture_'+role,expected_started_at='2026-12-04T10:00:00Z')
            for i,role in enumerate(COMPONENTS,1)})

    def invoke(self,raw,argv=None):
        output=io.StringIO()
        stdin=io.TextIOWrapper(io.BytesIO(raw))
        with patch.object(sys,'stdin',stdin),patch.object(sys,'stdout',output):
            code=cli.main(argv or ['--socket-path','/private/engine.sock','--socket-owner-uid','0',
                                   '--api-version','v1.47'])
        return code,json.loads(output.getvalue())

    def test_explicit_configuration_and_binding_forwarding(self):
        request=self.request()
        with patch.object(cli,'DockerInspectionTransport') as transport,patch.object(cli,'collect_stopped_bundle') as collect:
            collect.return_value=dict(result='fixture',source_authenticated=False,execution_authorized=False)
            code,result=self.invoke(json.dumps(request).encode())
            self.assertEqual(code,0);self.assertFalse(result['execution_authorized'])
            self.assertEqual(transport.call_args.args[0],'/private/engine.sock')
            self.assertEqual(transport.call_args.kwargs,dict(owner_uid=0,api_version='v1.47',timeout=10))
            self.assertEqual(collect.call_args.args,(transport.return_value,))
            self.assertEqual(collect.call_args.kwargs,request)

    def test_invalid_input_never_constructs_transport(self):
        for raw in (b'',b'x'*16385,b'{"platform":1,"platform":2}',b'{"value":NaN}',
                    b'{"bindings":{}}',b'PRIVATE_SECRET'):
            with patch.object(cli,'DockerInspectionTransport') as transport:
                code,result=self.invoke(raw)
                self.assertEqual(code,2);transport.assert_not_called()
                self.assertNotIn('PRIVATE',json.dumps(result))

    def test_collector_and_argument_errors_are_redacted(self):
        with patch.object(cli,'DockerInspectionTransport',side_effect=OSError('PRIVATE_SECRET')):
            code,result=self.invoke(json.dumps(self.request()).encode())
            self.assertEqual(code,2);self.assertNotIn('PRIVATE',json.dumps(result))
        code,result=self.invoke(b'PRIVATE_SECRET',['--unknown','PRIVATE_SECRET'])
        self.assertEqual(code,2);self.assertFalse(result['source_authenticated'])

    def test_real_cli_process_does_not_echo_private_input(self):
        path=Path(cli.__file__)
        result=subprocess.run([sys.executable,str(path),'--socket-path','/private/fixture',
            '--socket-owner-uid','0','--api-version','v1.47'],input=b'PRIVATE_SECRET',capture_output=True)
        self.assertEqual(result.returncode,2)
        self.assertEqual(result.stderr,b'')
        self.assertNotIn(b'PRIVATE_SECRET',result.stdout)
        self.assertFalse(json.loads(result.stdout)['execution_authorized'])

    def test_running_mode_requires_per_role_expectations_and_routes_only_to_running_collector(self):
        request=self.request()
        del request['expected_bundle']
        request['expected_bundles']={role:'reviewed' for role in COMPONENTS}
        args=['--mode','running','--socket-path','/private/engine.sock',
              '--socket-owner-uid','0','--api-version','v1.47']
        with patch.object(cli,'DockerInspectionTransport') as transport,patch.object(cli,'collect_running_images') as running,patch.object(cli,'collect_stopped_bundle') as stopped:
            running.return_value=dict(result='fixture',execution_authorized=False)
            code,result=self.invoke(json.dumps(request).encode(),args)
            self.assertEqual(code,0)
            self.assertEqual(running.call_args.kwargs,request)
            stopped.assert_not_called()
        with patch.object(cli,'DockerInspectionTransport') as transport:
            code,_=self.invoke(json.dumps(self.request()).encode(),args)
            self.assertEqual(code,2);transport.assert_not_called()
