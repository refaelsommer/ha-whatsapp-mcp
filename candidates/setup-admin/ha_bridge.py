"""Uninstalled HA 2026.12 command bridge; trusted integration setup only.

The caller provides an already bound server controller. This module does not
load credentials, construct grants or install apps. Its opt-in startup entry
point reconciles private backup staging without starting downloads or rollouts.
"""
import asyncio
from functools import partial

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import callback

from cloud_rollout_admin import RolloutAdminController

DOMAIN = 'whatsapp_cloud_setup'
READS = ('review', 'status', 'inspect', 'standby_status', 'backup_status')
WRITES = ('approve', 'revoke', 'advance', 'reconcile', 'standby', 'backup_review')


@callback
def register(hass, controller):
    """Register on the HA loop and return an async stop/drain hook.

    The integration must await this hook before closing its controller/journal.
    Cancelling that await does not cancel executor work or make storage safe to
    close; call and await the hook again. No automatic operation is resumed.
    """
    if type(controller) is not RolloutAdminController:
        raise ValueError('Bound setup controller required')
    names = [DOMAIN + '/' + action for action in READS + WRITES]
    if any(name in hass.data.get('websocket_api', {}) for name in names):
        raise ValueError('Setup command already registered')

    stopping = False
    pending = set()

    def completed(future):
        pending.discard(future)
        # A disconnected/cancelled caller may no longer retrieve a worker error.
        if not future.cancelled():
            future.exception()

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
            if stopping:
                connection.send_error(message['id'], 'setup_unavailable', 'Setup is stopping')
                return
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
                future = hass.async_add_executor_job(work)
                pending.add(future)
                future.add_done_callback(completed)
                # Cancelling a connection task cannot stop a running thread.
                # Keep its real completion observable by the drain hook.
                result = await asyncio.shield(future)
            except Exception:
                connection.send_error(message['id'], 'setup_unavailable',
                    'Setup request unavailable; inspect persisted status before retrying')
                return
            connection.send_result(message['id'], result)
        return handle

    # Prepare all handlers before registering any, so schema/import errors cannot
    # leave only some of the commands exposed.
    handlers = [command(action) for action in READS + WRITES]
    for handler in handlers:
        websocket_api.async_register_command(hass, handler)

    registered = {name: hass.data['websocket_api'][name] for name in names}

    async def stop():
        nonlocal stopping
        stopping = True
        registry = hass.data.get('websocket_api', {})
        for name, entry in registered.items():
            # Do not remove commands installed by a later owner of this name.
            if registry.get(name) is entry:
                del registry[name]
        if pending:
            await asyncio.shield(asyncio.gather(*tuple(pending), return_exceptions=True))

    return stop


async def async_register_with_staging(hass, controller, directory):
    """Reconcile explicitly provisioned backup storage before exposing commands.

    The integration must await this at startup. Cancellation leaves no newly
    registered commands; the shielded filesystem worker finishes independently.
    No credentials are loaded and no backup acquisition/rollout is started.
    """
    if type(controller) is not RolloutAdminController:
        raise ValueError('Bound setup controller required')
    from cloud_backup_acquisition import reconcile_backup_staging
    future = hass.async_add_executor_job(reconcile_backup_staging, directory)
    def completed(task):
        if not task.cancelled():
            task.exception()
    future.add_done_callback(completed)
    try:
        await asyncio.shield(future)
    except Exception:
        raise ValueError('Backup staging unavailable; setup was not registered') from None
    return register(hass, controller)
