"""Frame sleep schedule."""

from __future__ import annotations

from datetime import time as dt_time

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import SkylightConfigEntry
from .device import DeviceSettingEntity, supported

PARALLEL_UPDATES = 1

TIMES = (
    TimeEntityDescription(
        key="sleeps_at",
        translation_key="sleeps_at",
        icon="mdi:power-sleep",
        entity_category=EntityCategory.CONFIG,
    ),
    TimeEntityDescription(
        key="wakes_at",
        translation_key="wakes_at",
        icon="mdi:weather-sunny",
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SkylightConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    async_add_entities(DeviceTime(runtime, d) for d in supported(runtime, TIMES))


class DeviceTime(DeviceSettingEntity, TimeEntity):
    @property
    def native_value(self) -> dt_time | None:
        raw = self._value
        if not isinstance(raw, str):
            return None
        try:
            return dt_time.fromisoformat(raw[:5])
        except ValueError:
            return None

    async def async_set_value(self, value: dt_time) -> None:
        await self._patch(value.strftime("%H:%M"))
