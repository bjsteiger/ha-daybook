"""Daybook: today's meetings over the painting on a Samsung Frame."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN
from .engine import DaybookEngine

PLATFORMS = [Platform.SWITCH, Platform.SENSOR, Platform.IMAGE, Platform.BUTTON]

type DaybookConfigEntry = ConfigEntry[DaybookEngine]


async def async_setup_entry(hass: HomeAssistant, entry: DaybookConfigEntry) -> bool:
    engine = DaybookEngine(hass, entry)
    entry.runtime_data = engine
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await engine.async_start()
    entry.async_on_unload(entry.add_update_listener(_reload))
    if not hass.services.has_service(DOMAIN, "refresh"):
        async def _refresh(call: ServiceCall) -> None:
            for e in hass.config_entries.async_loaded_entries(DOMAIN):
                await e.runtime_data.async_refresh()
        hass.services.async_register(DOMAIN, "refresh", _refresh)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DaybookConfigEntry) -> bool:
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _reload(hass: HomeAssistant, entry: DaybookConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
