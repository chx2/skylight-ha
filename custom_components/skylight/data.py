"""Runtime data stored on the config entry."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry

from .api import SkylightAPI
from .coordinator import (
    CalendarCoordinator,
    DeviceCoordinator,
    FamilyCoordinator,
    ListsCoordinator,
    MealsCoordinator,
    PhotosCoordinator,
)


@dataclass
class SkylightRuntime:
    api: SkylightAPI
    frame_id: str
    frame_name: str
    calendar: CalendarCoordinator
    family: FamilyCoordinator
    lists: ListsCoordinator
    meals: MealsCoordinator
    device: DeviceCoordinator
    photos: PhotosCoordinator
    selected_recipe_id: str | None = None
    selected_slot_id: str | None = None

    @property
    def coordinators(self) -> tuple:
        return (
            self.calendar,
            self.family,
            self.lists,
            self.meals,
            self.device,
            self.photos,
        )


type SkylightConfigEntry = ConfigEntry[SkylightRuntime]
