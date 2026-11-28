"""Frame on/off settings."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import SkylightConfigEntry
from .device import DeviceSettingEntity, supported

PARALLEL_UPDATES = 1

SWITCHES = (
    SwitchEntityDescription(key="sleep_mode_on", translation_key="sleep_mode", icon="mdi:sleep"),
    SwitchEntityDescription(
        key="nightlight",
        translation_key="night_light",
        icon="mdi:weather-night",
        entity_category=EntityCategory.CONFIG,
    ),
    SwitchEntityDescription(
        key="show_caption",
        translation_key="show_caption",
        icon="mdi:closed-caption-outline",
        entity_category=EntityCategory.CONFIG,
    ),
    SwitchEntityDescription(
        key="show_heart",
        translation_key="show_heart",
        icon="mdi:heart-outline",
        entity_category=EntityCategory.CONFIG,
    ),
    SwitchEntityDescription(
        key="blur_effect",
        translation_key="blur_effect",
        icon="mdi:blur",
        entity_category=EntityCategory.CONFIG,
    ),
    SwitchEntityDescription(
        key="start_sound",
        translation_key="start_sound",
        icon="mdi:volume-high",
        entity_category=EntityCategory.CONFIG,
    ),
    SwitchEntityDescription(
        key="side_by_side",
        translation_key="side_by_side",
        icon="mdi:view-split-vertical",
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SkylightConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    async_add_entities(DeviceSwitch(runtime, d) for d in supported(runtime, SWITCHES))


class DeviceSwitch(DeviceSettingEntity, SwitchEntity):
    @property
    def is_on(self) -> bool | None:
        v = self._value
        return None if v is None else bool(v)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._patch(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._patch(False)
