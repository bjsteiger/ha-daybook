"""Find the Frame TV, Frame of Mind and weather entities."""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er


def find_tv(hass: HomeAssistant, preferred: str | None = None) -> str | None:
    if preferred and hass.states.get(preferred):
        return preferred
    reg = er.async_get(hass)
    tvs = [e for e in reg.entities.values() if e.platform == "samsungtv_smart" and e.domain == "media_player"]
    # prefer a TV that has an Art Mode switch
    for e in tvs:
        if find_art_switch(hass, e.entity_id):
            return e.entity_id
    return tvs[0].entity_id if tvs else None


def find_art_switch(hass: HomeAssistant, tv: str) -> str | None:
    reg = er.async_get(hass)
    ent = reg.async_get(tv)
    if not ent or not ent.device_id:
        return None
    for e in er.async_entries_for_device(reg, ent.device_id):
        if e.domain == "switch" and e.entity_id.endswith("art_mode"):
            return e.entity_id
    return None


def find_frame_of_mind(hass: HomeAssistant) -> str | None:
    reg = er.async_get(hass)
    for e in reg.entities.values():
        if e.platform == "frame_of_mind" and e.domain == "sensor":
            st = hass.states.get(e.entity_id)
            if st and "artwork_id" in st.attributes:
                return e.entity_id
    return None


def find_daily_change_time(hass: HomeAssistant) -> str | None:
    reg = er.async_get(hass)
    for e in reg.entities.values():
        if e.platform == "frame_of_mind" and e.domain == "time" and "daily_change" in e.entity_id:
            return e.entity_id
    return None


def find_weather(hass: HomeAssistant, preferred: str | None = None) -> str | None:
    if preferred and hass.states.get(preferred):
        return preferred
    ids = sorted(hass.states.async_entity_ids("weather"))
    return ids[0] if ids else None
