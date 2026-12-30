"""Turn the agenda on or off."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.restore_state import RestoreEntity

from .entity import DaybookEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DaybookSwitch(entry.runtime_data)])


class DaybookSwitch(DaybookEntity, SwitchEntity, RestoreEntity):
    _attr_icon = "mdi:calendar-today"

    def __init__(self, engine) -> None:
        super().__init__(engine, "show_agenda")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state == "off":
            self.engine.enabled = False

    @property
    def is_on(self) -> bool:
        return self.engine.enabled

    async def async_turn_on(self, **kwargs) -> None:
        await self.engine.async_set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.engine.async_set_enabled(False)
