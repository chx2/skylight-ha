"""Shared base for frame settings (brightness, sleep schedule, ...)."""

from __future__ import annotations

from typing import Any

from homeassistant.exceptions import HomeAssistantError

from .data import SkylightRuntime
from .entity import SkylightEntity


class DeviceSettingEntity(SkylightEntity):
    """One key on ``/frames/{f}/devices/{d}``. Hidden when the frame lacks it."""

    def __init__(self, runtime: SkylightRuntime, description) -> None:
        super().__init__(runtime, runtime.device, description.key)
        self.entity_description = description

    @property
    def _attrs(self) -> dict[str, Any]:
        data = self.runtime.device.data
        return data.attributes if data else {}

    @property
    def _value(self) -> Any:
        return self._attrs.get(self.entity_description.key)

    @property
    def available(self) -> bool:
        return super().available and self.entity_description.key in self._attrs

    async def _patch(self, value: Any) -> None:
        data = self.runtime.device.data
        if not data:
            raise HomeAssistantError("The frame's settings haven't loaded yet")
        await self._call(
            f"set {self.entity_description.key}",
            self.api.patch_device(self.frame_id, data.device_id, {self.entity_description.key: value}),
        )


def supported(runtime: SkylightRuntime, descriptions):
    """Only descriptions whose key the frame reports (or all, if not loaded)."""
    data = runtime.device.data
    if not data:
        return list(descriptions)
    return [d for d in descriptions if d.key in data.attributes]
