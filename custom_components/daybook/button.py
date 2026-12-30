"""Redraw now."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity

from .entity import DaybookEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DaybookRefresh(entry.runtime_data)])


class DaybookRefresh(DaybookEntity, ButtonEntity):
    _attr_icon = "mdi:refresh"

    def __init__(self, engine) -> None:
        super().__init__(engine, "refresh")

    async def async_press(self) -> None:
        await self.engine.async_refresh_data()
        await self.engine.async_update(force=True)
