"""Candidate HA config-entry lifecycle; trusted installer binding is still required.

No credentials, file paths or authority are accepted from config-entry data/options.
This module does not register a config flow or install a custom integration.
"""
from copy import deepcopy
from functools import partial
import platform as host_platform

from cloud_operator_bootstrap import DIRECTORY, load_review_bootstrap

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError
from ha_integration import OperatorIntegration, async_load_operator_integration

DOMAIN='whatsapp_cloud_setup'
_BINDINGS_KEY='whatsapp_cloud_setup_trusted_entry_bindings'


def _entry(entry):
    if (not isinstance(entry,ConfigEntry) or entry.domain!=DOMAIN or entry.version!=1
            or entry.data or entry.options):raise ValueError()


def register_entry_bindings(hass,entry,bindings):
    """Loop-only trusted installer hook. Registration performs no I/O or setup."""
    _entry(entry)
    if type(bindings) is not dict:raise ValueError('Invalid trusted entry bindings')
    registry=hass.data.setdefault(_BINDINGS_KEY,{})
    if type(registry) is not dict or entry.entry_id in registry:raise ValueError('Entry binding already registered')
    frozen=dict(bindings)
    for key in ('snapshot','bindings','inspection_configuration','inspection_target_configuration','recovery_device_jids','backup_configuration'):
        if key in frozen:frozen[key]=deepcopy(frozen[key])
    for key in ('standby_bindings','standby_callbacks'):
        if frozen.get(key) is not None:frozen[key]={role:dict(value) for role,value in frozen[key].items()}
    if frozen.get('standby_clients') is not None:frozen['standby_clients']=dict(frozen['standby_clients'])
    if frozen.get('recovery_clients') is not None:frozen['recovery_clients']=dict(frozen['recovery_clients'])
    if frozen.get('recovery_reviewed') is not None:frozen['recovery_reviewed']=deepcopy(frozen['recovery_reviewed'])
    if frozen.get('recovery_other_tokens') is not None:frozen['recovery_other_tokens']=tuple(frozen['recovery_other_tokens'])
    registry[entry.entry_id]=frozen
    def remove():
        if registry.get(entry.entry_id) is frozen:del registry[entry.entry_id]
    return remove


async def async_setup_entry(hass,entry,*,frontend_directory=None):
    """Retain runtime ownership on the entry; no implicit consent or retries."""
    try:
        _entry(entry)
        if getattr(entry,'runtime_data',None) is not None:raise ValueError()
        registry=hass.data.get(_BINDINGS_KEY,{})
        if type(registry) is not dict:raise ValueError()
        if entry.entry_id in registry:
            bindings=registry[entry.entry_id]
        else:
            # The location is fixed by the integration, never an entry option.
            architecture={'aarch64':'arm64','arm64':'arm64','x86_64':'amd64','AMD64':'amd64'}.get(host_platform.machine())
            bindings=await hass.async_add_executor_job(partial(load_review_bootstrap,
                hass.config.path(DIRECTORY),entry.unique_id,platform=architecture))
        owner=await async_load_operator_integration(hass,frontend_directory=frontend_directory,**bindings)
        entry.runtime_data=owner
    except Exception:
        # Generic initialization failures include retained cleanup ownership, so
        # retrying blindly would be unsafe. The operator must review/reload.
        raise ConfigEntryError('WhatsApp setup unavailable; review private provisioning and runtime ownership') from None


async def async_unload_entry(hass,entry):
    """Await cleanup before releasing runtime data; failed cleanup retains owner."""
    try:
        # Changed options must not prevent cleanup of the already-owned runtime.
        if not isinstance(entry,ConfigEntry) or entry.domain!=DOMAIN:raise ValueError()
        owner=getattr(entry,'runtime_data',None)
        if owner is None:return
        if type(owner) is not OperatorIntegration or owner._hass is not hass:raise ValueError()
        await owner.async_unload()
        entry.runtime_data=None
    except Exception:
        raise HomeAssistantError('WhatsApp setup cleanup incomplete; ownership retained') from None
