"""Synthetic files -> Supervisor snapshots -> HMAC collection -> rollout gate.

Disposable Linux root container only; networking disabled by the CI invocation.
No actual Supervisor, account data, tokens, image observations or live operations.
"""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0,'/verification/scripts')
from cloud_artifact_check import CATALOG,COMPONENTS
import cloud_collect_preservation as command
from cloud_preservation_collection import PreservationCollectionError
from cloud_preservation_key import initialize_key
from cloud_protected_inventory import source_inventory,FEATURES
from cloud_rollout_journal import RolloutJournal,RolloutError
from supervisor_preservation import BOOL_FIELDS,NULLABLE_FIELDS


def main(platform):
    if sys.platform!='linux' or os.geteuid()!=0 or platform not in ('arm64','amd64'):
        raise RuntimeError('Disposable Linux root container required')
    bindings={r:dict(slug='fixture_'+r.replace('-','_'),repository='fixture_repo') for r in COMPONENTS}
    with tempfile.TemporaryDirectory(prefix='preservation-pipeline-') as directory:
        base=Path(directory);roots={};inventories={}
        key_directory=base/'operator';key_directory.mkdir(mode=0o700)
        key=initialize_key(key_directory)
        features={r:{} if r=='gateway' else dict.fromkeys(FEATURES,True) for r in COMPONENTS}
        for role in COMPONENTS:
            root=base/role;root.mkdir(mode=0o755);root.chmod(0o755);roots[role]=root
            inventory=source_inventory(role,features[role])
            inventories[role]=inventory
            for alias,item in inventory.items():
                path=root/item['path'];path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                path.write_bytes(('PRIVATE_SYNTHETIC_'+role+'_'+alias).encode())
                os.chown(path,item['owner'],item['owner']);path.chmod(0o644 if item['public'] else 0o600)
        requests=[]
        def request(method,path,payload):
            assert method=='GET' and payload is None
            role=next(r for r in COMPONENTS if path=='/addons/'+bindings[r]['slug']+'/info')
            requests.append(role)
            value=dict(**bindings[role],options={'token':'PRIVATE_SYNTHETIC_OPTION_'+role,'allow_send':False},
                **dict.fromkeys(BOOL_FIELDS,False),**dict.fromkeys(NULLABLE_FIELDS,None),boot='auto',network={})
            return json.dumps({'result':'ok','data':value}).encode()
        root_bindings={r:dict(path=str(roots[r]),owner=0) for r in COMPONENTS}
        def collect():
            report=command.collect(request,bindings,root_bindings,features,key,traversable_directories=True)
            assert not report['source_authenticated'] and not report['snapshot_complete'] and not report['execution_authorized']
            assert 'PRIVATE_SYNTHETIC' not in json.dumps(report)
            return report['components']
        baseline=collect();assert requests==list(COMPONENTS)*2
        private_request=dict(supervisor_token='PRIVATE_SYNTHETIC_'+('x'*32),bindings=bindings,
            roots=root_bindings,features=features,key_directory=str(key_directory),traversable_directories=True)
        def invoke(value):
            class Input:buffer=io.BytesIO(json.dumps(value).encode())
            output=io.StringIO()
            with patch.object(command.sys,'stdin',Input()),patch.object(command.sys,'stdout',output),\
                 patch.object(command,'SupervisorInventoryTransport',return_value=request):
                code=command.main()
            text=output.getvalue()
            assert 'PRIVATE_SYNTHETIC' not in text and key.hex() not in text
            return code,json.loads(text)
        code,report=invoke(private_request)
        assert code==0 and report['components']==baseline and not report['execution_authorized']
        assert requests==list(COMPONENTS)*4
        bad=json.loads(json.dumps(private_request));bad['roots']['person-b']=bad['roots']['person-a']
        before=len(requests);code,report=invoke(bad)
        assert code==2 and not report['execution_authorized'] and len(requests)==before
        key_path=key_directory/'preservation.key';saved=key_directory/'saved.key';key_path.rename(saved)
        try:
            code,report=invoke(private_request)
            assert code==2 and not key_path.exists() and len(requests)==before
        finally:saved.rename(key_path)
        bundles=json.loads(CATALOG.read_text())['bundles'];target=bundles[-1]
        plan=dict(target_bundle=target['id'],components={r:dict(installed_version=bundles[0]['components'][r]['version'],
            store_version=target['components'][r]['version'],available=True) for r in COMPONENTS})
        journal_bindings={r:dict(slug=bindings[r]['slug'],**baseline[r]) for r in COMPONENTS}
        journal=RolloutJournal(base/'journal',plan,journal_bindings,platform)
        try:
            for index,role in enumerate(COMPONENTS):
                path=roots[role]/inventories[role]['effective_options' if role=='gateway' else 'cloud_token']['path']
                original=path.read_bytes();path.write_bytes(b'PRIVATE_SYNTHETIC_CHANGED')
                changed=collect();assert changed[role]!=baseline[role]
                assert all(changed[r]==baseline[r] for r in COMPONENTS if r!=role)
                observation=dict(slug=bindings[role]['slug'],**changed[role],artifact=journal.expected[role]['before'],
                    healthy=True,available=True,store_version=target['components'][role]['version'])
                try:journal.claim(role,observation)
                except RolloutError:pass
                else:raise AssertionError('Changed protected file accepted for rollout')
                assert journal.status()['components'][index]['state']=='pending'
                path.write_bytes(original);restored=collect();assert restored==baseline
                observation.update(restored[role]);assert journal.claim(role,observation)['execution_authorized'] is False
                job='fixture_job_'+str(index)
                journal.record_job(role,job);journal.record_result(role,job,'succeeded')
                observation['artifact']=journal.expected[role]['after'];journal.verify(role,observation)
            # Permission drift is a collection failure, not an absent file.
            token=roots['person-b']/'cloud/token';token.chmod(0o644)
            try:collect()
            except PreservationCollectionError:pass
            else:raise AssertionError('Exposed private token accepted')
            token.chmod(0o600)
        finally:journal.close()
        for file in (base/'journal').iterdir():
            if file.is_file():assert b'PRIVATE_SYNTHETIC' not in file.read_bytes() and key not in file.read_bytes()
    print('Three-component private-stdin/key/root preservation, drift rejection and redacted journal PASS')


if __name__=='__main__':main(sys.argv[1])
