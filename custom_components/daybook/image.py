"""The last board Daybook drew."""
from __future__ import annotations

from homeassistant.components.image import ImageEntity

from .entity import DaybookEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([DaybookPreview(hass, entry.runtime_data)])


class DaybookPreview(DaybookEntity, ImageEntity):
    _attr_content_type = "image/jpeg"

    def __init__(self, hass, engine) -> None:
        DaybookEntity.__init__(self, engine, "preview")
        ImageEntity.__init__(self, hass)

    @property
    def image_last_updated(self):
        return self.engine.preview_updated

    async def async_image(self) -> bytes | None:
        return self.engine.preview
