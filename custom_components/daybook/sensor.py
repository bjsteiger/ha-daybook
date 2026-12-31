"""What Daybook is doing right now."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.util import dt as dt_util

from .entity import DaybookEntity
from .schedule import agenda

STATES = ["starting", "showing", "waiting", "waiting_for_painting", "hidden", "off", "tv_off", "no_painting", "error"]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DaybookStatus(entry.runtime_data), DaybookAgenda(entry.runtime_data)])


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


AGENDA_STATES = ["in_meeting", "free", "done", "clear"]


class DaybookAgenda(DaybookEntity, SensorEntity):
    """Today's Now, Next and Later, for dashboards, automations and Winston."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = AGENDA_STATES
    _attr_icon = "mdi:calendar-today"

    def __init__(self, engine) -> None:
        super().__init__(engine, "agenda")

    def _data(self) -> dict:
        return agenda(self.engine.events, dt_util.now(), self.engine.ahead)

    @property
    def native_value(self) -> str:
        return self._data()["state"]

    @property
    def extra_state_attributes(self) -> dict:
        d = self._data()
        d.pop("state")
        d["calendars"] = list(self.engine.calendars)
        return d
