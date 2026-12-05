"""Uninstalled HA lifecycle wiring; trusted provisioning remains external."""
import asyncio
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CoreState
from ha_operator import OperatorManager
from ha_panel import async_register_operator_panel

_KEY = 'whatsapp_cloud_setup_integration_owner'
_STOPPING = 'whatsapp_cloud_setup_shutdown_seen'


class OperatorIntegration:
    def __init__(self, hass):
        self._hass = hass
        self.manager = OperatorManager(hass)
        self.runtime = None
        self.closed = False
        self._unload_task = None
        self._unsubscribe = None
        self._panel = None

    def listen(self):
        async def stop(event):
            self._hass.data[_STOPPING] = True
            await self.async_unload()
        # Keep listener removal under the same unload owner. A one-shot listener
        # removes itself before dispatch, so calling its unsubscribe from unload
        # double-removes it on a real Core STOP. Repeated callbacks simply await
        # the existing shared unload task.
        self._unsubscribe = self._hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, stop)

    async def async_unload(self):
        """Drain before removing ownership; failed unload prevents replacement."""
        if self._unload_task is None:
            async def unload():
                if self._panel is not None:
                    self._panel.close()
                    self._panel = None
                await self.manager.async_stop()
                if self._unsubscribe is not None:
                    self._unsubscribe()
                    self._unsubscribe = None
                if self._hass.data.get(_KEY) is self:
                    del self._hass.data[_KEY]
                self.closed = True
            self._unload_task = asyncio.create_task(unload())
        await asyncio.shield(self._unload_task)


async def async_load_operator_integration(hass, *, frontend_directory=None, **bindings):
    """One explicitly provisioned owner per load; no automatic consent or rollout.

    A config-entry implementation must retain this owner and await async_unload.
    A new load may start only after the old owner was successfully drained.
    """
    if (_KEY in hass.data or hass.data.get(_STOPPING)
            or hass.state in (CoreState.stopping, CoreState.final_write, CoreState.stopped)):
        raise ValueError('Operator integration already loaded or stopping')
    owner = OperatorIntegration(hass)
    hass.data[_KEY] = owner
    try:
        owner.listen()
        owner.runtime = await owner.manager.async_start(**bindings)
        inspection = owner.runtime._state.controller._inspection
        if frontend_directory is not None and inspection is not None:
            owner._panel = await async_register_operator_panel(hass,frontend_directory,inspection,
                active=lambda: not owner.closed and not owner.manager._stopping and hass.data.get(_KEY) is owner)
        return owner
    except BaseException:
        cleanup = asyncio.create_task(owner.async_unload())
        cleanup.add_done_callback(lambda task: None if task.cancelled() else task.exception())
        await asyncio.shield(cleanup)
        raise
