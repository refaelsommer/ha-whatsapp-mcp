import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
import cloud_review_installation as cli
from cloud_artifact_check import COMPONENTS


class ReviewCommandTests(unittest.TestCase):
    def invoke(self,raw):
        output=io.StringIO()
        with patch.object(sys,'stdin',io.TextIOWrapper(io.BytesIO(raw))),patch.object(sys,'stdout',output):
            code=cli.main()
        return code,output.getvalue()

    def test_private_configuration_wires_existing_collectors_without_exposing_it(self):
        with tempfile.TemporaryDirectory() as root:
            config=dict(supervisor_token='PRIVATE',bindings={r:dict(slug='fixture_'+r,repository='repo') for r in COMPONENTS},
                roots={},features={},key_directory=str(Path(root).resolve()),traversable_directories=False,
                docker=dict(socket_path='/private/engine.sock',owner_uid=0,api_version='v1.47',timeout=2,
                    bindings={r:dict(container_id='a'*64,image_id='sha256:'+'b'*64) for r in COMPONENTS}),
                platform='arm64',expected_bundles={r:'reviewed' for r in COMPONENTS},target_bundle='target')
            with patch.object(cli,'load_key',return_value=b'k'*32),patch.object(cli,'SupervisorInventoryTransport') as supervisor,patch.object(cli,'DockerInspectionTransport') as docker,patch.object(cli,'collect_preservation') as preserve,patch.object(cli,'collect_rollout_review') as review:
                def collect(request,inspection,bindings,image_bindings,**kw):
                    self.assertIs(request,supervisor.return_value);self.assertIs(inspection,docker.return_value)
                    self.assertEqual(bindings,config['bindings'])
                    self.assertEqual(image_bindings,config['docker']['bindings'])
                    kw['preservation']()
                    return dict(rollout={'result':'plan_prepared'},execution_authorized=False)
                review.side_effect=collect
                code,raw=self.invoke(json.dumps(config).encode())
                self.assertEqual(code,0);self.assertNotIn('PRIVATE',raw)
                preserve.assert_called_once_with(supervisor.return_value,config['bindings'],{}, {},b'k'*32,traversable_directories=False)

    def test_bad_private_input_is_generic_before_transports(self):
        for raw in (b'PRIVATE',b'x'*32769,b'{"docker":{},"docker":{}}'):
            with patch.object(cli,'SupervisorInventoryTransport') as transport:
                code,result=self.invoke(raw)
                self.assertEqual(code,2);transport.assert_not_called()
                self.assertNotIn('PRIVATE',result)
