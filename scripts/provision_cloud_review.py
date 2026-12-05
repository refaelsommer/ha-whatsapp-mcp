"""Provision one private HA review from explicit trusted inputs on stdin.

Local operator command only. Existing private provider configuration must already
exist. No credentials, live requests, permission changes or installations occur.
Partial failures retain state for review; this command never overwrites a setup.
"""
import json
import copy
from pathlib import Path
import sys

from cloud_artifact_check import unique_pairs
from cloud_operator_bootstrap import DIRECTORY, _parent, initialize_review_bootstrap
from cloud_operator_inspection_config import open_operator_inspection, initialize_inspection_configuration, review_inspection_pair
from cloud_rollout_journal import RolloutJournal, identifier, rollout_spec
from cloud_observation_service import _private_directory
from cloud_maintenance_provision import _sync

STATE_DIRECTORY='whatsapp_cloud_setup_state'
FIELDS={'version','ha_config_directory','entry_unique_id','snapshot','bindings','platform','inspection_configuration'}


def provision_review(document):
    """Create fresh local review state only, with the bootstrap as final marker."""
    journal=None
    try:
        document=copy.deepcopy(document)
        if (type(document) is not dict or type(document.get('version')) is not int or document['version'] not in (1,2)
                or set(document)!=(FIELDS if document['version']==1 else FIELDS|{'inspection_target_configuration'})
                or not identifier(document['entry_unique_id'])
                or type(document['ha_config_directory']) is not str):raise ValueError()
        root=Path(document['ha_config_directory'])
        if not root.is_absolute():raise ValueError()
        parent_identity=_parent(root)
        state=root/STATE_DIRECTORY;bootstrap=root/DIRECTORY
        for path in (state,bootstrap):
            try:path.lstat()
            except FileNotFoundError:continue
            raise ValueError()  # Includes partial state and dangling links.
        snapshot,bindings,platform=document['snapshot'],document['bindings'],document['platform']
        rollout_spec(snapshot,bindings,platform)
        target=None
        if document['version']==2:
            _,target,_,_=review_inspection_pair(document['inspection_configuration'],document['inspection_target_configuration'],
                snapshot=snapshot,bindings=bindings,platform=platform)
        # Validate all existing private providers before creating any output.
        # Construction performs local reads only, never a remote inspection.
        open_operator_inspection(document['inspection_configuration'],snapshot=snapshot,
                                 bindings=bindings,platform=platform)
        if _parent(root)!=parent_identity:raise ValueError()
        state.mkdir(mode=0o700);_sync(root);state_identity=_private_directory(state)
        stage=state/'staging';stage.mkdir(mode=0o700);_sync(state);_private_directory(stage)
        journal_path=state/'journal'
        journal=RolloutJournal(journal_path,snapshot,bindings,platform)
        journal.close();journal=None
        descriptor=state/'inspection'
        digest=initialize_inspection_configuration(descriptor,document['inspection_configuration'],
            snapshot=snapshot,bindings=bindings,platform=platform)
        target_bootstrap={}
        if target is not None:
            target_descriptor=state/'target-inspection'
            target_digest=initialize_inspection_configuration(target_descriptor,target,
                snapshot=snapshot,bindings=bindings,platform=platform)
            target_bootstrap=dict(inspection_target_directory=target_descriptor,inspection_target_digest=target_digest)
        if _parent(root)!=parent_identity or _private_directory(state)!=state_identity:raise ValueError()
        initialize_review_bootstrap(bootstrap,entry_unique_id=document['entry_unique_id'],
            journal_directory=journal_path,staging_directory=stage,platform=platform,
            inspection_directory=descriptor,inspection_digest=digest,**target_bootstrap)
        return dict(result='review_provisioned',integration_installed=False,entry_registered=False,
                    execution_authorized=False,live_scope_authorized=False)
    except Exception:
        raise ValueError('Review provisioning unavailable; inspect retained private state before retrying') from None
    finally:
        if journal is not None:journal.close()


def main():
    try:
        raw=sys.stdin.buffer.read(65537)
        if not 0<len(raw)<=65536:raise ValueError()
        result=provision_review(json.loads(raw.decode('utf-8'),object_pairs_hook=unique_pairs))
        print(json.dumps(result,sort_keys=True))
        return 0
    except Exception:
        print(json.dumps(dict(result='review_provisioning_unavailable',execution_authorized=False,
                              live_scope_authorized=False)))
        return 2


if __name__=='__main__':raise SystemExit(main())
