"""Owned HA setup panel and fixed in-memory public frontend assets.

No directory is exposed. The module bytes are public code; protected configuration
and operation results remain behind the existing administrator command handlers.
"""
from copy import deepcopy
from aiohttp import web
from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import CoreState

from cloud_frontend_assets import load_frontend_assets
from cloud_installation_inspection import RemoteInstallationInspection

PANEL_PATH='whatsapp-cloud-setup'
_ASSETS_KEY='whatsapp_cloud_setup_frontend_assets'


class FrontendAssets(HomeAssistantView):
    url='/api/whatsapp_cloud_setup/assets/{revision}/{filename}'
    name='whatsapp_cloud_setup:frontend_assets'
    requires_auth=False  # Only reviewed public JavaScript, never state/config.

    def __init__(self):
        self._revisions={}

    def retain(self,assets):
        revision=assets['revision'];modules=dict(assets['modules'])
        current=self._revisions.get(revision)
        if current is not None:
            if current[0]!=modules:raise ValueError('Frontend revision mismatch')
            self._revisions[revision]=(current[0],current[1]+1)
        else:self._revisions[revision]=(modules,1)
        return revision

    def release(self,revision):
        current=self._revisions[revision]
        if current[1]==1:del self._revisions[revision]
        else:self._revisions[revision]=(current[0],current[1]-1)

    async def get(self,request,revision,filename):
        current=self._revisions.get(revision)
        if current is None or filename not in current[0]:raise web.HTTPNotFound()
        return web.Response(body=current[0][filename],content_type='text/javascript',charset='utf-8',
            headers={'Cache-Control':'public, max-age=31536000, immutable','X-Content-Type-Options':'nosniff'})


class PanelOwner:
    def __init__(self,hass,panel,assets,revision):
        self._hass,self._panel,self._assets,self._revision=hass,panel,assets,revision
        self._closed=False

    def close(self):
        if self._closed:return
        # Never remove a replacement belonging to another integration.
        if self._hass.data.get(frontend.DATA_PANELS,{}).get(PANEL_PATH) is self._panel:
            frontend.async_remove_panel(self._hass,PANEL_PATH)
        self._assets.release(self._revision)
        self._closed=True


async def async_register_operator_panel(hass,directory,inspection,*,active):
    if type(inspection) is not RemoteInstallationInspection or not callable(active) or not active():
        raise ValueError('Active bound inspection required')
    bound=deepcopy(inspection._bindings)
    assets=await hass.async_add_executor_job(load_frontend_assets,directory)
    if (not active() or hass.state in (CoreState.stopping,CoreState.final_write,CoreState.stopped)
            or frontend.async_panel_exists(hass,PANEL_PATH)):
        raise ValueError('Setup panel unavailable or already registered')
    view=hass.data.get(_ASSETS_KEY)
    if view is None:
        view=FrontendAssets()
        hass.http.register_view(view)
        hass.data[_ASSETS_KEY]=view
    elif type(view) is not FrontendAssets:raise ValueError('Unknown frontend asset owner')
    revision=view.retain(assets)
    try:
        await panel_custom.async_register_panel(hass,frontend_url_path=PANEL_PATH,
            webcomponent_name='wa-cloud-setup-review',sidebar_title='WhatsApp cloud setup',
            sidebar_icon='mdi:whatsapp',module_url='/api/whatsapp_cloud_setup/assets/'+revision+'/panel.mjs',
            require_admin=True,config_panel_domain='whatsapp_cloud_setup',
            config={'bindings':bound,'coordinator_enabled':True})
        panel=hass.data[frontend.DATA_PANELS][PANEL_PATH]
        return PanelOwner(hass,panel,view,revision)
    except BaseException:
        view.release(revision)
        raise
