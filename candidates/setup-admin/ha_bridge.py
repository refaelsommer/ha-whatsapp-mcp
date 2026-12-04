"""Uninstalled HA 2026.12 command bridge; trusted integration setup only.

The caller provides an already bound server controller. This module does not
load credentials, construct grants, install apps or run anything at startup.
"""
from functools import partial

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import callback

from cloud_rollout_admin import RolloutAdminController

DOMAIN = 'whatsapp_cloud_setup'
READS = ('review', 'status')
WRITES = ('approve', 'revoke', 'advance', 'reconcile')


@callback
def register(hass, controller):
    if type(controller) is not RolloutAdminController:
        raise ValueError('Bound setup controller required')
    names = [DOMAIN + '/' + action for action in READS + WRITES]
    if any(name in hass.data.get('websocket_api', {}) for name in names):
        raise ValueError('Setup command already registered')

    def command(action):
        read_only = action in READS
        schema = {probatio.Required('type'): DOMAIN + '/' + action}
        if not read_only:
            schema.update({probatio.Required('plan_fingerprint'): str,
                           probatio.Required('approval_id'): str})

        @websocket_api.require_admin
        @websocket_api.ws_require_user(only_owner=not read_only, allow_system_user=False)
        @websocket_api.websocket_command(schema)
        @websocket_api.async_response
        async def handle(hass, connection, message):
            expected = {'id', 'type'} if read_only else {'id','type','plan_fingerprint','approval_id'}
            if set(message) != expected:
                connection.send_error(message['id'], 'invalid_format', 'Unexpected setup arguments')
                return
            # Never obtain actor identity, scope or provider flags from JSON.
            actor_id = connection.user.id
            if read_only:
                work = partial(getattr(controller, action), actor_id=actor_id)
            else:
                request = {key:message[key] for key in ('plan_fingerprint','approval_id')}
                work = partial(controller.dispatch, action, request, actor_id=actor_id)
            try:
                result = await hass.async_add_executor_job(work)
            except Exception:
                connection.send_error(message['id'], 'setup_unavailable',
                    'Setup request unavailable; inspect persisted status before retrying')
                return
            connection.send_result(message['id'], result)
        return handle

    # Prepare all handlers before registering any, so schema/import errors cannot
    # leave only some of the six commands exposed.
    handlers = [command(action) for action in READS + WRITES]
    for handler in handlers:
        websocket_api.async_register_command(hass, handler)
