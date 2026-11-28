"""Frame numeric settings."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberEntityDescription, NumberMode
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import SkylightConfigEntry
from .device import DeviceSettingEntity, supported

PARALLEL_UPDATES = 1

NUMBERS = (
    NumberEntityDescription(
        key="brightness",
        translation_key="brightness",
        icon="mdi:brightness-6",
        native_min_value=0,
        native_max_value=255,
        native_step=1,
        mode=NumberMode.SLIDER,
    ),
    NumberEntityDescription(
        key="slideshow_speed",
        translation_key="slideshow_speed",
        icon="mdi:timer-outline",
        native_min_value=0,
        native_max_value=240,
        native_step=1,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        entity_category=EntityCategory.CONFIG,
    ),
    NumberEntityDescription(
        key="nightlight_brightness",
        translation_key="nightlight_brightness",
        icon="mdi:lightbulb-night-outline",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.CONFIG,
    ),
    NumberEntityDescription(
        key="sleep_sound_volume",
        translation_key="sleep_sound_volume",
        icon="mdi:volume-medium",
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SkylightConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    async_add_entities(DeviceNumber(runtime, d) for d in supported(runtime, NUMBERS))


class DeviceNumber(DeviceSettingEntity, NumberEntity):
    @property
    def native_value(self) -> float | None:
        try:
            return float(self._value)
        except (TypeError, ValueError):
            return None

    async def async_set_native_value(self, value: float) -> None:
        await self._patch(int(value))
