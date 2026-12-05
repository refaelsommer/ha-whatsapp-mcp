"""Build an uninstalled HA custom-integration candidate around the operator library."""
import argparse
import hashlib
import io
import json
import os
import zipfile

from build_cloud_operator import build as build_operator, PACKAGE
from build_cloud_admin_panel import frontend_modules

DOMAIN='whatsapp_cloud_setup'
PREFIX='custom_components/'+DOMAIN+'/'


def build():
    files={}
    with zipfile.ZipFile(io.BytesIO(build_operator())) as source:
        for name in source.namelist():
            if name.startswith(PACKAGE+'/'):files[PREFIX+name]=source.read(name)
        files[PREFIX+'operator-bundle.json']=source.read('operator-bundle.json')
    frontend_revision,modules=frontend_modules()
    for name,data in modules.items():
        files[PREFIX+'frontend/'+frontend_revision+'/'+name]=data
    frontend_manifest=dict(revision=frontend_revision,entrypoint='panel.mjs',
        sha256={name:hashlib.sha256(data).hexdigest() for name,data in sorted(modules.items())})
    files[PREFIX+'frontend-manifest.json']=(json.dumps(frontend_manifest,sort_keys=True,indent=2)+'\n').encode()
    manifest=dict(domain=DOMAIN,name='WhatsApp Cloud Setup',version='0.0.1',config_flow=True,
                  documentation='https://github.com/refaelsommer/ha-whatsapp-mcp',
                  codeowners=[],dependencies=['frontend'],requirements=[],iot_class='local_push',integration_type='service',single_config_entry=True)
    files[PREFIX+'manifest.json']=(json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()
    # Confirmation creates only a provisioned read-only entry, never authority.
    files[PREFIX+'config_flow.py']=b'''"""Create an empty review entry for an explicitly provisioned private bootstrap."""
from functools import partial
import platform
from homeassistant.config_entries import ConfigFlow
from .whatsapp_cloud_operator.cloud_operator_bootstrap import DIRECTORY, review_bootstrap_identity

class WhatsAppSetupFlow(ConfigFlow, domain='whatsapp_cloud_setup'):
    VERSION=1
    MINOR_VERSION=1

    async def async_step_user(self, user_input=None):
        if user_input is not None and (type(user_input) is not dict or user_input):
            return self.async_abort(reason='private_provisioning_required')
        try:
            architecture={'aarch64':'arm64','arm64':'arm64','x86_64':'amd64','AMD64':'amd64'}.get(platform.machine())
            reviewed=await self.hass.async_add_executor_job(partial(review_bootstrap_identity,
                self.hass.config.path(DIRECTORY),platform=architecture))
        except Exception:
            return self.async_abort(reason='private_provisioning_required')
        previous=getattr(self,'_review_binding',None)
        if previous is not None and previous!=reviewed:
            return self.async_abort(reason='private_provisioning_changed')
        await self.async_set_unique_id(reviewed['unique_id'])
        self._abort_if_unique_id_configured()
        self._review_binding=reviewed
        if user_input is None or previous is None:
            return self.async_show_form(step_id='user')
        return self.async_create_entry(title='WhatsApp Cloud Setup',data={})
'''
    strings=dict(title='WhatsApp Cloud Setup',config=dict(
        step=dict(user=dict(title='Open installation review',description=
            'Open the prepared Person A and Person B installation review. This does not update apps, approve maintenance, change WhatsApp permissions or send messages.')),
        abort=dict(private_provisioning_required='Private installation preparation is missing or invalid. Complete the installer preparation before adding this integration.',
                   private_provisioning_changed='The prepared installation changed. Start setup again to review the current configuration.',
                   already_configured='This installation review is already configured.')))
    for name in ('strings.json','translations/en.json'):
        files[PREFIX+name]=(json.dumps(strings,sort_keys=True,indent=2)+'\n').encode()
    files[PREFIX+'__init__.py']=b'''"""Candidate integration; private installer provisioning is required before setup."""
from pathlib import Path
from .whatsapp_cloud_operator.ha_config_entry import async_setup_entry as setup_entry, async_unload_entry

async def async_setup_entry(hass, entry):
    return await setup_entry(hass,entry,frontend_directory=Path(__file__).parent)

async def async_setup(hass, config):
    if config.get('whatsapp_cloud_setup'):
        raise ValueError('YAML provisioning is not supported')
    return True
'''
    report=dict(schema_version=1,domain=DOMAIN,installed=False,execution_authorized=False,
                provisioning_required=True,config_flow_available=True,frontend_revision=frontend_revision,
                panel_registered=False,panel_registration_available=True,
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
