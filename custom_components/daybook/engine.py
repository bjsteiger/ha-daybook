"""Daybook engine: watches the calendar and the painting, draws the board and puts it on the Frame."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import io
import logging
import os
from typing import Any, Callable

from PIL import Image

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event as HAEvent, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later, async_track_state_change_event, async_track_time_change, async_track_time_interval,
)
from homeassistant.helpers.storage import STORAGE_DIR, Store
from homeassistant.util import dt as dt_util

from . import render as R
from .const import CONF_CALENDARS, CONF_TV, CONF_WEATHER, DEFAULTS, DOMAIN, EVENTS_REFRESH_MINUTES, IMAGE_NAME, LOOKAHEAD_DAYS
from .discovery import find_art_switch, find_daily_change_time, find_frame_of_mind, find_tv, find_weather
from .schedule import Event, board_for, signature, window

_LOGGER = logging.getLogger(__name__)

# Frame of Mind updates its sensor before it uploads the painting (about 25 s). From 0.4.1 it fires
# EVENT_DISPLAYED once the painting is on the TV, and Daybook draws then. The wait below is only a
# fallback: the full minute for older versions, longer once the event has been seen (it should win).
EVENT_DISPLAYED = "frame_of_mind_artwork_displayed"
PAINTING_SETTLE = timedelta(seconds=60)
PAINTING_SETTLE_WITH_EVENT = timedelta(seconds=180)

# HA weather condition -> Meteocons (line) icon, day and night
ICONS = {
    "clear-night": ("clear-night", "clear-night"), "cloudy": ("overcast", "overcast"),
    "exceptional": ("not-available", "not-available"), "fog": ("fog", "fog"), "hail": ("hail", "hail"),
    "lightning": ("thunderstorms", "thunderstorms"), "lightning-rainy": ("thunderstorms-rain", "thunderstorms-rain"),
    "partlycloudy": ("partly-cloudy-day", "partly-cloudy-night"), "pouring": ("extreme-rain", "extreme-rain"),
    "rainy": ("rain", "rain"), "snowy": ("snow", "snow"), "snowy-rainy": ("sleet", "sleet"),
    "sunny": ("clear-day", "clear-night"), "windy": ("wind", "wind"), "windy-variant": ("wind", "wind"),
}

CONDITIONS = {
    "clear-night": "Clear", "cloudy": "Cloudy", "exceptional": "Unusual", "fog": "Fog", "hail": "Hail",
    "lightning": "Storms", "lightning-rainy": "Storms", "partlycloudy": "Partly cloudy", "pouring": "Heavy rain",
    "rainy": "Rain", "snowy": "Snow", "snowy-rainy": "Sleet", "sunny": "Sunny", "windy": "Windy",
    "windy-variant": "Windy",
}


class DaybookEngine:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.opts = {**DEFAULTS, **entry.options}
        self.enabled = True
        self.status = "starting"
        self.detail: dict[str, Any] = {}
        self.preview: bytes | None = None
        self.preview_updated: datetime | None = None
        self._events: list[Event] = []
        self._ahead: list[Event] = []      # timed meetings after today, for the agenda's next day
        self._weather: str | None = None
        self._weather_icon: str | None = None
        self._sig: tuple | None = None
        self._ours: str | None = None        # our content id on the TV
        self._art: str | None = None         # Frame of Mind's content id to go back to
        self._art_for: str | None = None     # the artwork_id that content id belongs to
        self._settle_until: datetime | None = None
        self._settle_unsub: Callable | None = None
        self._has_displayed_event = False
        self._lock = asyncio.Lock()
        self._unsubs: list[Callable] = []
        self._listeners: list[Callable] = []
        self._store = Store(hass, 1, f"{DOMAIN}.state")
        self.tv = find_tv(hass, self.opts.get(CONF_TV))
        self.art_switch = find_art_switch(hass, self.tv) if self.tv else None
        self.fom = find_frame_of_mind(hass)
        self.art_change = find_daily_change_time(hass)
        self.weather_entity = find_weather(hass, self.opts.get(CONF_WEATHER))

    # ---------- lifecycle ----------

    async def async_start(self) -> None:
        saved = await self._store.async_load() or {}
        await self.hass.async_add_executor_job(self._remove_old_media_copy)
        self._ours, self._art, self._art_for = saved.get("ours"), saved.get("art"), saved.get("art_for")
        watch = [e for e in [self.fom, self.tv, self.art_switch, *self.opts[CONF_CALENDARS]] if e]
        self._unsubs += [
            async_track_time_interval(self.hass, self._refresh_cb, timedelta(minutes=EVENTS_REFRESH_MINUTES)),
            async_track_time_change(self.hass, self._tick_cb, second=5),
            async_track_state_change_event(self.hass, watch, self._state_cb),
            self.hass.bus.async_listen(EVENT_DISPLAYED, self._displayed_cb),
        ]
        await self.async_refresh_data()
        self.hass.async_create_task(self.async_update(force=True))

    async def async_stop(self) -> None:
        if self._settle_unsub:
            self._settle_unsub()
            self._settle_unsub = None
        for u in self._unsubs:
            u()
        self._unsubs.clear()

    @property
    def events(self) -> list[Event]:
        return list(self._events)

    @property
    def ahead(self) -> list[Event]:
        return list(self._ahead)

    @property
    def calendars(self) -> list[str]:
        return list(self.opts[CONF_CALENDARS])

    async def async_refresh(self) -> None:
        """Re-read the calendars now and update the board and the agenda sensor."""
        await self.async_refresh_data()
        await self.async_update(force=True)

    def add_listener(self, cb: Callable) -> Callable:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    @callback
    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()

    async def _save(self) -> None:
        await self._store.async_save({"ours": self._ours, "art": self._art, "art_for": self._art_for})

    # ---------- triggers ----------

    async def _refresh_cb(self, _now) -> None:
        await self.async_refresh_data()
        await self.async_update()

    async def _tick_cb(self, _now) -> None:
        if _now.hour == 0 and _now.minute == 0:
            await self.async_refresh_data()
        await self.async_update()

    async def _state_cb(self, event: HAEvent) -> None:
        eid = event.data["entity_id"]
        if eid == self.fom:
            old, new = event.data.get("old_state"), event.data.get("new_state")
            if old and new and old.attributes.get("artwork_id") == new.attributes.get("artwork_id"):
                return  # same painting, only other attributes changed
            self._settle()
            return
        if eid in self.opts[CONF_CALENDARS]:
            await self.async_refresh_data()
        await self.async_update()

    async def _displayed_cb(self, event: HAEvent) -> None:
        """Frame of Mind says its painting is on the TV now: draw over it without waiting."""
        self._has_displayed_event = True
        if self._settle_unsub:
            self._settle_unsub()
            self._settle_unsub = None
        self._settle_until = None
        await self.async_update(force=True)

    @callback
    def _settle(self) -> None:
        """A new painting: let Frame of Mind finish putting it on the TV, then draw over it."""
        wait = PAINTING_SETTLE_WITH_EVENT if self._has_displayed_event else PAINTING_SETTLE
        self._settle_until = dt_util.now() + wait
        if self._settle_unsub:
            self._settle_unsub()

        async def _go(_now) -> None:
            self._settle_unsub = None
            self._settle_until = None
            await self.async_update(force=True)

        self._settle_unsub = async_call_later(self.hass, wait.total_seconds() + 2, _go)
        self.status = "waiting_for_painting"
        self._notify()

    async def async_set_enabled(self, on: bool) -> None:
        self.enabled = on
        await self.async_update(force=True)

    # ---------- data ----------

    async def async_refresh_data(self) -> None:
        now = dt_util.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        far = start + timedelta(days=1 + LOOKAHEAD_DAYS)
        events: list[Event] = []
        ahead: list[Event] = []
        try:
            resp = await self.hass.services.async_call(
                "calendar", "get_events",
                {"start_date_time": start.isoformat(), "end_date_time": far.isoformat()},
                target={"entity_id": self.opts[CONF_CALENDARS]}, blocking=True, return_response=True)
            seen = set()
            for cal in (resp or {}).values():
                for ev in cal.get("events", []):
                    s, e = ev.get("start", ""), ev.get("end", "")
                    if "T" not in s:          # all-day
                        continue
                    sd, ed = dt_util.as_local(dt_util.parse_datetime(s)), dt_util.as_local(dt_util.parse_datetime(e))
                    key = (ev.get("summary"), sd)
                    if key in seen:
                        continue
                    seen.add(key)
                    item = Event(ev.get("summary") or "Busy", sd, ed, (ev.get("location") or "").strip())
                    (events if sd < end else ahead).append(item)
        except Exception as err:  # keep the last good copy
            _LOGGER.warning("Daybook could not read calendars: %s", err)
            return
        self._events = events
        self._ahead = ahead
        self._weather = await self._read_weather()
        self._weather_icon = self._icon_for()

    def _icon_for(self) -> str | None:
        st = self.hass.states.get(self.weather_entity) if self.weather_entity else None
        if not st:
            return None
        sun = self.hass.states.get("sun.sun")
        night = bool(sun and sun.state == "below_horizon")
        day_night = ICONS.get(st.state, ("not-available", "not-available"))
        return day_night[1] if night else day_night[0]

    async def _read_weather(self) -> str | None:
        ent = self.weather_entity
        st = self.hass.states.get(ent) if ent else None
        if not st or st.state in ("unavailable", "unknown"):
            return None
        temp = st.attributes.get("temperature")
        text = f"{round(temp)}°  " if temp is not None else ""
        text += CONDITIONS.get(st.state, st.state.replace("-", " ").capitalize())
        try:
            resp = await self.hass.services.async_call(
                "weather", "get_forecasts", {"type": "daily"}, target={"entity_id": ent},
                blocking=True, return_response=True)
            day = (resp or {}).get(ent, {}).get("forecast", [])[0]
            hi, lo = day.get("temperature"), day.get("templow")
            if hi is not None and lo is not None:
                text += f" · H {round(hi)}° L {round(lo)}°"
        except Exception:  # forecast is optional
            pass
        return text

    # ---------- TV ----------

    async def _tv(self, service: str, data: dict) -> dict:
        resp = await self.hass.services.async_call(
            "samsungtv_smart", service, data, target={"entity_id": self.tv},
            blocking=True, return_response=True)
        return (resp or {}).get(self.tv, {}) or {}

    def _tv_showing_art(self) -> bool:
        tv = self.hass.states.get(self.tv) if self.tv else None
        if not tv or tv.state != "on":
            return False
        if self.art_switch:
            sw = self.hass.states.get(self.art_switch)
            return bool(sw and sw.state == "on")
        return True

    async def _restore_painting(self) -> None:
        """Put Frame of Mind's painting back on screen."""
        fom = self.hass.states.get(self.fom) if self.fom else None
        art_id = fom.attributes.get("artwork_id") if fom else None
        if self._art and self._art_for and self._art_for == art_id:
            try:
                await self._tv("art_select_image", {"content_id": self._art, "show": True, "wake": False})
                return
            except Exception as err:
                _LOGGER.debug("Daybook could not reselect %s: %s", self._art, err)
        if art_id:  # we don't know (or lost) its content id: let Frame of Mind show it itself
            await self.hass.services.async_call(
                "frame_of_mind", "show", {"artwork_id": art_id}, blocking=True)

    async def _hide(self) -> None:
        if not self._ours:
            return
        if self._tv_showing_art():
            try:
                cur = (await self._tv("art_get_current", {})).get("current", {}).get("content_id")
                if cur == self._ours:
                    await self._restore_painting()
                await self._tv("art_delete", {"content_id": self._ours})
            except Exception as err:
                _LOGGER.warning("Daybook could not remove its image: %s", err)
                return
            self._ours, self._sig = None, None
            await self._save()

    # ---------- main ----------

    async def async_update(self, force: bool = False) -> None:
        async with self._lock:
            try:
                await self._update(force)
            except Exception as err:
                _LOGGER.exception("Daybook update failed")
                self.status, self.detail = "error", {"error": str(err)}
            self._notify()

    async def _update(self, force: bool) -> None:
        now = dt_util.now()
        art_change = self.hass.states.get(self.art_change).state if self.art_change and self.hass.states.get(self.art_change) else None
        win = window(self._events, now, self.opts, art_change)
        self.detail = {"window_start": win.start, "window_end": win.end, "events_today": len(self._events)}

        if not self.enabled or not win.active(now):
            await self._hide()
            self.status = "off" if not self.enabled else ("waiting" if win.start and now < win.start else "hidden")
            return
        if not self._tv_showing_art():
            self.status = "tv_off"
            return
        if self._settle_until and now < self._settle_until:
            self.status = "waiting_for_painting"
            return

        fom = self.hass.states.get(self.fom) if self.fom else None
        if not fom:
            self.status = "no_painting"
            return
        board = board_for(self._events, now, self._weather, self._icon_for())
        sig = (fom.attributes.get("artwork_id"), signature(board))
        if sig == self._sig and not force:
            self.status = "showing"
            return

        # what's on screen now? if it isn't ours, that's the painting to go back to
        cur = (await self._tv("art_get_current", {})).get("current", {}).get("content_id")
        if cur and cur != self._ours:
            self._art, self._art_for = cur, fom.attributes.get("artwork_id")
        if sig == self._sig and cur == self._ours:
            self.status = "showing"
            return

        pic = fom.attributes.get("entity_picture", "")
        if not pic.startswith("/local/"):
            self.status = "no_painting"
            return
        path = self._painting_path(pic)
        if path is None:
            self.status = "no_painting"
            return
        colors = list(fom.attributes.get("colors") or [])
        result = await self.hass.async_add_executor_job(self._draw, path, colors, board)
        out_path = await self.hass.async_add_executor_job(self._write, result.image)

        up = await self._tv("art_upload", {"file_path": out_path, "file_type": "jpg", "matte_id": "none", "show": True})
        new_id = up.get("content_id")
        if not new_id:
            raise RuntimeError(f"upload failed: {up}")
        old, self._ours, self._sig = self._ours, new_id, sig
        await self._save()
        if old and old != new_id:
            try:
                await self._tv("art_delete", {"content_id": old})
            except Exception as err:
                _LOGGER.warning("Daybook could not delete %s: %s", old, err)

        self.preview = await self.hass.async_add_executor_job(self._small, result.image)
        self.preview_updated = now
        self.status = "showing"
        self.detail.update({"content_id": new_id, "band": result.scrim, "ink_contrast": result.ink_contrast,
                            "muted_contrast": result.muted_contrast, "painting": fom.state})

    def _painting_path(self, pic: str) -> str | None:
        """The painting's file under /config/www, refusing anything that points outside it."""
        www = os.path.realpath(self.hass.config.path("www"))
        rel = pic.split("?")[0][len("/local/"):]
        path = os.path.realpath(os.path.join(www, rel))
        if not path.startswith(www + os.sep) or not path.lower().endswith((".jpg", ".jpeg", ".png")):
            _LOGGER.warning("Daybook ignored a painting path outside /config/www: %s", pic)
            return None
        return path

    # ---------- executor ----------

    @staticmethod
    def _draw(path: str, colors: list[str], board) -> R.Result:
        with Image.open(path) as img:
            if img.width * img.height > 60_000_000:  # far past any 4K painting
                raise ValueError(f"painting too large: {img.width}x{img.height}")
            return R.render(img, colors, board)

    def _write(self, img: Image.Image) -> str:
        """Save the board in HA's private storage folder (not served on the web, not in the Media browser)."""
        folder = self.hass.config.path(STORAGE_DIR, DOMAIN)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        path = os.path.join(folder, IMAGE_NAME)
        tmp = path + ".part"
        img.save(tmp, "JPEG", quality=92)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        return path

    def _remove_old_media_copy(self) -> None:
        """Versions before 0.1.11 saved the board in /media/daybook; take it away."""
        for media in self.hass.config.media_dirs.values():
            folder = os.path.join(media, DOMAIN)
            old = os.path.join(folder, IMAGE_NAME)
            try:
                if os.path.isfile(old):
                    os.remove(old)
                if os.path.isdir(folder) and not os.listdir(folder):
                    os.rmdir(folder)
            except OSError as err:
                _LOGGER.debug("Daybook could not remove %s: %s", old, err)

    @staticmethod
    def _small(img: Image.Image) -> bytes:
        buf = io.BytesIO()
        img.resize((1920, 1080)).save(buf, "JPEG", quality=85)
        return buf.getvalue()
