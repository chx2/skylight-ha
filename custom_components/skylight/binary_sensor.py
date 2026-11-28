"""Whether the frame's screen is asleep right now."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import SkylightConfigEntry
from .device import DeviceSettingEntity, supported

PARALLEL_UPDATES = 0

SENSORS = (
    BinarySensorEntityDescription(
        key="currently_sleeping", translation_key="screen_asleep", icon="mdi:monitor-off"
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SkylightConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    async_add_entities(ScreenAsleep(runtime, d) for d in supported(runtime, SENSORS))


class ScreenAsleep(DeviceSettingEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        v = self._value
        return None if v is None else bool(v)
