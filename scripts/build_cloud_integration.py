"""Build an uninstalled HA custom-integration candidate around the operator library."""
import argparse
import hashlib
import io
import json
import os
import zipfile

from build_cloud_operator import build as build_operator, PACKAGE

DOMAIN='whatsapp_cloud_setup'
PREFIX='custom_components/'+DOMAIN+'/'


def build():
    files={}
    with zipfile.ZipFile(io.BytesIO(build_operator())) as source:
        for name in source.namelist():
            if name.startswith(PACKAGE+'/'):files[PREFIX+name]=source.read(name)
        files[PREFIX+'operator-bundle.json']=source.read('operator-bundle.json')
    manifest=dict(domain=DOMAIN,name='WhatsApp Cloud Setup',version='0.0.1',config_flow=False,
                  documentation='https://github.com/refaelsommer/ha-whatsapp-mcp',
                  codeowners=[],dependencies=[],requirements=[],iot_class='local_push',integration_type='service',single_config_entry=True)
    files[PREFIX+'manifest.json']=(json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
    # Core imports config_flow even for an installer-created existing entry, to
    # resolve its schema version. This handler cannot create an entry or consent.
    files[PREFIX+'config_flow.py']=b'''"""Version handler for privately provisioned entries; user setup is not ready."""
from homeassistant.config_entries import ConfigFlow

class WhatsAppSetupFlow(ConfigFlow, domain='whatsapp_cloud_setup'):
    VERSION=1
    MINOR_VERSION=1

    async def async_step_user(self, user_input=None):
        return self.async_abort(reason='private_provisioning_required')
'''
    files[PREFIX+'__init__.py']=b'''"""Candidate integration; private installer provisioning is required before setup."""
from .whatsapp_cloud_operator.ha_config_entry import async_setup_entry, async_unload_entry

async def async_setup(hass, config):
    if config.get('whatsapp_cloud_setup'):
        raise ValueError('YAML provisioning is not supported')
    return True
'''
    report=dict(schema_version=1,domain=DOMAIN,installed=False,execution_authorized=False,
                provisioning_required=True,config_flow_available=False,
                sha256={name:hashlib.sha256(data).hexdigest() for name,data in sorted(files.items())})
    files['integration-candidate.json']=(json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
    output=io.BytesIO()
    with zipfile.ZipFile(output,'w') as archive:
        for name,data in sorted(files.items()):
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0));info.external_attr=0o100644<<16
            info.compress_type=zipfile.ZIP_DEFLATED;archive.writestr(info,data)
    return output.getvalue()


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    try:
        data=build();fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(data)
        print('HA integration candidate prepared; not installed or provisioned.')
    except Exception:
        print('Integration candidate unavailable; verify source and a new output path.')
        return 2
    return 0


if __name__=='__main__':raise SystemExit(main())
