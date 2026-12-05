"""Trusted stdin-only maintenance preparation; no consent or service activation."""
import json
from pathlib import Path
import sys

from cloud_account_observation import _decode
from cloud_operator_bootstrap import (DIRECTORY, load_review_bootstrap,
    initialize_maintenance_configuration, initialize_maintenance_selection, _maintenance_bindings)
from cloud_operator_saved_plan import load_saved_plan
from cloud_operator_inspection_config import load_inspection_configuration
from cloud_setup_standby import review_setup_standby, provision_setup_standby


def provision_maintenance(document):
    try:
        fields={'version','ha_config_directory','entry_unique_id','platform','maintenance'}
        if (type(document) is not dict or set(document)!=
                (fields|{'standby'} if document.get('version')==2 else fields)
                or type(document['version']) is not int or document['version'] not in (1,2)
                or type(document['ha_config_directory']) is not str):raise ValueError()
        root=Path(document['ha_config_directory'])/DIRECTORY
        review=load_review_bootstrap(root,document['entry_unique_id'],platform=document['platform'])
        path=root/'maintenance'
        outputs=(path,root/'maintenance-selection.json')
        if document['version']==2:outputs=(*outputs,root/'standby')
        for output in outputs:
            try:output.lstat()
            except FileNotFoundError:continue
            raise ValueError()
        proposal=document['maintenance']
        if document['version']==2:
            if type(proposal) is not dict or 'standby_private_directory' in proposal:raise ValueError()
            # Validate the proposal before any write; the actual provider root is
            # derived locally and is created only after the offline review.
            _maintenance_bindings(dict(proposal,standby_private_directory=str(root)),review)
            saved=load_saved_plan(review['journal_directory'],platform=review['platform'])
            descriptor=load_inspection_configuration(review['inspection_directory'],review['inspection_digest'],
                snapshot=saved['snapshot'],bindings=saved['bindings'],platform=review['platform'])
            profiles=descriptor['expected_profiles']
            review_setup_standby(document['standby'],profiles)
            provision_setup_standby(root/'standby',document['standby'],profiles)
            proposal=dict(proposal,standby_private_directory=str(root/'standby'))
        digest=initialize_maintenance_configuration(path,proposal,review_bindings=review)
        initialize_maintenance_selection(root,entry_unique_id=document['entry_unique_id'],
            platform=document['platform'],maintenance_directory=path,maintenance_digest=digest)
        return dict(result='maintenance_prepared',entry_reloaded=False,consent_recorded=False,
                    execution_authorized=False,live_scope_authorized=False)
    except Exception:
        raise ValueError('Maintenance preparation unavailable; inspect retained private state before retrying') from None


def main():
    try:
        raw=sys.stdin.buffer.read(65537)
        if not 0<len(raw)<=65536:raise ValueError()
        result=provision_maintenance(_decode(raw))
        print(json.dumps(result,sort_keys=True));return 0
    except Exception:
        print(json.dumps(dict(result='maintenance_preparation_unavailable',execution_authorized=False,
                              live_scope_authorized=False)))
        return 2


if __name__=='__main__':raise SystemExit(main())
