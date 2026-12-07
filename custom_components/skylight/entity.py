"""Base entity classes."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import SkylightError
from .const import DOMAIN
from .data import SkylightRuntime


def frame_device_info(runtime: SkylightRuntime) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, runtime.frame_id)},
        name=runtime.frame_name,
        manufacturer="Skylight",
        model="Calendar",
    )


class SkylightEntity(CoordinatorEntity):
    """An entity on the frame's device."""

    _attr_has_entity_name = True

    def __init__(self, runtime: SkylightRuntime, coordinator, key: str) -> None:
        super().__init__(coordinator)
        self.runtime = runtime
        self._attr_unique_id = f"{runtime.frame_id}_{key}"
        self._attr_device_info = frame_device_info(runtime)

    @property
    def api(self):
        return self.runtime.api

    @property
    def frame_id(self) -> str:
        return self.runtime.frame_id

    async def _call_only(self, what: str, awaitable: Awaitable[Any]) -> Any:
        """Run an API call and turn failures into readable errors."""
        try:
            return await awaitable
        except SkylightError as err:
            raise HomeAssistantError(f"Skylight couldn't {what}: {err}") from err

    async def _call(self, what: str, awaitable: Awaitable[Any], *refresh) -> Any:
        """Run an API call, turn failures into readable errors, then refresh."""
        result = await self._call_only(what, awaitable)
        for coordinator in refresh or (self.coordinator,):
            await coordinator.async_request_refresh()
        return result
