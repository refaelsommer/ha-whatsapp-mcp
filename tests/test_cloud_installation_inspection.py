from pathlib import Path
import sys
import unittest
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).parents[1]/'scripts'))
from cloud_installation_inspection import RemoteInstallationInspection


class RemoteInspectionTests(unittest.TestCase):
    def test_copies_trusted_bindings_and_collects_fresh_without_startup_requests(self):
        request,docker=Mock(),Mock();bindings={'person-a':{'slug':'fixture'}};images={'person-a':{'image_id':'reviewed'}}
        expected={'person-a':'bundle'};profiles={'person-a':'a'*64};preserve=Mock()
        with patch('cloud_installation_inspection.open_preservation_collector',return_value=preserve) as load,patch('cloud_installation_inspection.collect_rollout_review') as collect:
            provider=RemoteInstallationInspection('/private',request,docker,bindings,images,
                platform='arm64',expected_profiles=profiles,expected_bundles=expected,target_bundle='target')
            request.assert_not_called();collect.assert_not_called()
            bindings['person-a']['slug']='changed';images['person-a']['image_id']='changed';expected['person-a']='changed'
            provider();provider()
            self.assertEqual(collect.call_count,2)
            args=collect.call_args
            self.assertEqual(args.args[2]['person-a']['slug'],'fixture')
            self.assertEqual(args.args[3]['person-a']['image_id'],'reviewed')
            self.assertEqual(args.kwargs['expected_bundles']['person-a'],'bundle')
            self.assertIs(args.kwargs['preservation'],preserve)

    def test_missing_bindings_do_not_fall_back_or_collect(self):
        with patch('cloud_installation_inspection.open_preservation_collector',side_effect=ValueError('unavailable')),patch('cloud_installation_inspection.collect_rollout_review') as collect:
            with self.assertRaises(ValueError):RemoteInstallationInspection('/private',Mock(),Mock(),{}, {},
                platform='arm64',expected_profiles={},expected_bundles={},target_bundle='target')
            collect.assert_not_called()


if __name__=='__main__':unittest.main()
