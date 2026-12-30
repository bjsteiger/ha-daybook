"""What Daybook is doing right now."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity

from .entity import DaybookEntity

STATES = ["starting", "showing", "waiting", "waiting_for_painting", "hidden", "off", "tv_off", "no_painting", "error"]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DaybookStatus(entry.runtime_data)])


class DaybookStatus(DaybookEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES
    _attr_icon = "mdi:calendar-clock"

    def __init__(self, engine) -> None:
        super().__init__(engine, "status")

    @property
    def native_value(self) -> str:
        return self.engine.status

    @property
    def extra_state_attributes(self) -> dict:
        return {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in self.engine.detail.items()}
