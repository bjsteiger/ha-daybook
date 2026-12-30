"""Setup and options for Daybook."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_CALENDARS, CONF_END_MODE, CONF_END_OFFSET, CONF_END_TIME, CONF_START_MODE,
    CONF_START_OFFSET, CONF_START_TIME, CONF_TV, CONF_WEATHER, DEFAULTS, DOMAIN,
    END_AFTER_LAST, END_FIXED, START_BEFORE_FIRST, START_FIXED,
)
from .discovery import find_frame_of_mind, find_tv


def _schema(values: dict[str, Any], advanced: bool) -> vol.Schema:
    v = {**DEFAULTS, **values}
    minutes = selector.NumberSelector(selector.NumberSelectorConfig(
        min=0, max=240, step=5, unit_of_measurement="min", mode=selector.NumberSelectorMode.BOX))
    fields: dict = {
        vol.Required(CONF_CALENDARS, default=v.get(CONF_CALENDARS, [])): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="calendar", multiple=True)),
        vol.Required(CONF_START_MODE, default=v[CONF_START_MODE]): selector.SelectSelector(
            selector.SelectSelectorConfig(options=[START_BEFORE_FIRST, START_FIXED], translation_key="start_mode")),
        vol.Required(CONF_START_OFFSET, default=v[CONF_START_OFFSET]): minutes,
        vol.Required(CONF_START_TIME, default=v[CONF_START_TIME]): selector.TimeSelector(),
        vol.Required(CONF_END_MODE, default=v[CONF_END_MODE]): selector.SelectSelector(
            selector.SelectSelectorConfig(options=[END_AFTER_LAST, END_FIXED], translation_key="end_mode")),
        vol.Required(CONF_END_OFFSET, default=v[CONF_END_OFFSET]): minutes,
        vol.Required(CONF_END_TIME, default=v[CONF_END_TIME]): selector.TimeSelector(),
    }
    if advanced:
        fields[vol.Optional(CONF_TV, description={"suggested_value": v.get(CONF_TV)})] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="media_player", integration="samsungtv_smart"))
        fields[vol.Optional(CONF_WEATHER, description={"suggested_value": v.get(CONF_WEATHER)})] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="weather"))
    return vol.Schema(fields)


class DaybookConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if find_tv(self.hass) is None:
            return self.async_abort(reason="no_tv")
        if find_frame_of_mind(self.hass) is None:
            return self.async_abort(reason="no_frame_of_mind")
        errors = {}
        if user_input is not None:
            if not user_input.get(CONF_CALENDARS):
                errors[CONF_CALENDARS] = "no_calendars"
            else:
                return self.async_create_entry(title="Daybook for Frame of Mind", data={}, options=user_input)
        return self.async_show_form(step_id="user", data_schema=_schema(user_input or {}, False), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return DaybookOptionsFlow()


class DaybookOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        errors = {}
        if user_input is not None:
            if not user_input.get(CONF_CALENDARS):
                errors[CONF_CALENDARS] = "no_calendars"
            else:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init", data_schema=_schema(user_input or dict(self.config_entry.options), True), errors=errors)
