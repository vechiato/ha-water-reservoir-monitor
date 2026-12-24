"""UK Water Reservoir Monitor: reservoir levels, one device per country."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from . import dashboard, history
from .const import DOMAIN
from .coordinator import STALE_ISSUE, EnglandCoordinator, england_store

PLATFORMS = [Platform.SENSOR]
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    entry.runtime_data = coordinator = EnglandCoordinator(hass, entry)
    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    try:
        dashboard.register(hass, entry)
    except Exception:  # sensors must keep working if HA internals change
        _LOGGER.exception("Could not register the UK Reservoirs dashboard")
    if history.pending(entry):
        entry.async_create_background_task(hass, history.async_import_history(hass, entry), "reservoir_history")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    dashboard.remove(hass)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await england_store(hass).async_remove()
    ir.async_delete_issue(hass, DOMAIN, STALE_ISSUE)
