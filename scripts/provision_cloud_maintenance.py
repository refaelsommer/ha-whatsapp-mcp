"""Trusted stdin-only maintenance preparation; no consent or service activation."""
import json
from pathlib import Path
import sys

from cloud_account_observation import _decode
from cloud_operator_bootstrap import (DIRECTORY, load_review_bootstrap,
    initialize_maintenance_configuration, initialize_maintenance_selection)


def provision_maintenance(document):
    try:
        if (type(document) is not dict or set(document)!=
                {'version','ha_config_directory','entry_unique_id','platform','maintenance'}
                or type(document['version']) is not int or document['version']!=1
                or type(document['ha_config_directory']) is not str):raise ValueError()
        root=Path(document['ha_config_directory'])/DIRECTORY
        review=load_review_bootstrap(root,document['entry_unique_id'],platform=document['platform'])
        path=root/'maintenance'
        for output in (path,root/'maintenance-selection.json'):
            try:output.lstat()
            except FileNotFoundError:continue
            raise ValueError()
        digest=initialize_maintenance_configuration(path,document['maintenance'],review_bindings=review)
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
