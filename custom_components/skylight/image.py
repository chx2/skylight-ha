"""Latest photo sent to the frame by this account."""

from __future__ import annotations

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .data import SkylightConfigEntry, SkylightRuntime
from .entity import SkylightEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: SkylightConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([LatestPhoto(hass, entry.runtime_data)])


def photo_url(item: dict | None) -> str | None:
    if not item:
        return None
    attrs = item.get("attributes") or item
    return attrs.get("asset_url") or attrs.get("url") or attrs.get("image_url") or attrs.get("thumbnail_url")


class LatestPhoto(SkylightEntity, ImageEntity):
    _attr_translation_key = "latest_photo"
    _attr_content_type = "image/jpeg"

    def __init__(self, hass: HomeAssistant, runtime: SkylightRuntime) -> None:
        SkylightEntity.__init__(self, runtime, runtime.photos, "latest_photo")
        ImageEntity.__init__(self, hass)
        self._sync()

    def _latest(self) -> dict | None:
        items = self.runtime.photos.data or []
        return items[0] if items else None

    def _sync(self) -> None:
        url = photo_url(self._latest())
        if url != self._attr_image_url:
            self._attr_image_last_updated = dt_util.utcnow()
            self._cached_image = None
        self._attr_image_url = url

    def _handle_coordinator_update(self) -> None:
        self._sync()
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self) -> dict:
        item = self._latest()
        if not item:
            return {}
        attrs = item.get("attributes") or {}
        return {
            "id": item.get("id"),
            "caption": attrs.get("caption"),
            "created_at": attrs.get("created_at"),
            "thumbnail_url": attrs.get("thumbnail_url"),
        }
