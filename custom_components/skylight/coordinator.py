"""Data update coordinators, one per kind of Skylight data."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import SkylightAPI, SkylightAuthError, SkylightError
from .const import (
    CALENDAR_DAYS_AHEAD,
    CALENDAR_DAYS_BACK,
    CHORES_DAYS_AHEAD,
    DOMAIN,
    LIST_REFRESH_DELAY,
    MEALS_DAYS_AHEAD,
    MEALS_DAYS_BACK,
)
from .models import (
    Chore,
    Event,
    MealSitting,
    MealSlot,
    Member,
    Points,
    Recipe,
    Reward,
    SkylightList,
    SourceCalendar,
    TaskBoxItem,
    parse_chores,
    parse_events,
    parse_list_items,
    parse_lists,
    parse_meal_sittings,
    parse_meal_slots,
    parse_members,
    parse_plus_access,
    parse_recipes,
    parse_reward_points,
    parse_rewards,
    parse_source_calendars,
    parse_task_box,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)
_T = TypeVar("_T")


class SkylightCoordinator(DataUpdateCoordinator[_T], Generic[_T]):
    """Shared error handling: auth problems start reauth, the rest are retries."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: SkylightAPI,
        frame_id: str,
        name: str,
        interval: int,
        features: dict[str, Any],
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {name} {frame_id}",
            update_interval=timedelta(seconds=interval),
        )
        self.api = api
        self.frame_id = frame_id
        self._features = features

    def feature_enabled(self, feature: str) -> bool:
        """Frame app toggles. Fails open when Skylight doesn't say."""
        entry = self._features.get(feature)
        if not isinstance(entry, dict):
            return True
        return bool(entry.get("enabled", True))

    async def _async_update_data(self) -> _T:
        try:
            return await self._fetch()
        except SkylightAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SkylightError as err:
            raise UpdateFailed(str(err)) from err

    async def _fetch(self) -> _T:
        raise NotImplementedError


async def _optional(coro, what: str, default):
    """Fetch something non-essential; auth errors still propagate."""
    try:
        return await coro
    except SkylightAuthError:
        raise
    except SkylightError as err:
        _LOGGER.debug("Skylight %s fetch failed: %s", what, err)
        return default


# ── Calendar ────────────────────────────────────────────────────────────


@dataclass
class CalendarData:
    events: list[Event]
    source_calendars: list[SourceCalendar]


class CalendarCoordinator(SkylightCoordinator[CalendarData]):
    async def _fetch(self) -> CalendarData:
        today = dt_util.now().date()
        tz = self.hass.config.time_zone or "UTC"
        events_doc = await self.api.get_calendar_events(
            self.frame_id,
            (today - timedelta(days=CALENDAR_DAYS_BACK)).isoformat(),
            (today + timedelta(days=CALENDAR_DAYS_AHEAD)).isoformat(),
            tz,
        )
        sources_doc = await _optional(self.api.get_source_calendars(self.frame_id), "source calendars", {})
        return CalendarData(parse_events(events_doc), parse_source_calendars(sources_doc))


# ── Family: members, chores, task box, rewards ──────────────────────────


@dataclass
class FamilyData:
    members: list[Member]
    chores: list[Chore] | None
    task_box: list[TaskBoxItem] | None
    rewards: list[Reward] | None
    points: dict[str, Points] | None

    def member(self, member_id: str | None) -> Member | None:
        return next((m for m in self.members if m.id == member_id), None)


class FamilyCoordinator(SkylightCoordinator[FamilyData]):
    async def _fetch(self) -> FamilyData:
        today = dt_util.now().date()
        members = parse_members(await self.api.get_categories(self.frame_id))
        chores = task_box = rewards = points = None
        if self.feature_enabled("chores"):
            chores_doc, task_doc = await asyncio.gather(
                _optional(
                    self.api.get_chores(
                        self.frame_id,
                        today.isoformat(),
                        (today + timedelta(days=CHORES_DAYS_AHEAD)).isoformat(),
                    ),
                    "chores",
                    None,
                ),
                _optional(self.api.get_task_box(self.frame_id), "task box", None),
            )
            chores = parse_chores(chores_doc) if chores_doc is not None else None
            task_box = parse_task_box(task_doc) if task_doc is not None else None
        if self.feature_enabled("rewards"):
            since = (dt_util.now() - timedelta(days=30)).isoformat()
            rewards_doc, points_doc = await asyncio.gather(
                _optional(self.api.get_rewards(self.frame_id, since), "rewards", None),
                _optional(self.api.get_reward_points(self.frame_id), "points", None),
            )
            rewards = parse_rewards(rewards_doc) if rewards_doc is not None else None
            points = parse_reward_points(points_doc) if points_doc is not None else None
        return FamilyData(members, chores, task_box, rewards, points)


# ── Lists ───────────────────────────────────────────────────────────────


class ListsCoordinator(SkylightCoordinator[dict[str, SkylightList]]):
    """All lists. Changes show at once, and only the changed list is reloaded.

    Reloading every list after each tick made ticking slow, and Home Assistant's
    refresh cooldown could hide a second tick for several seconds.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._list_timers: dict[str, CALLBACK_TYPE] = {}

    def get_list(self, list_id: str) -> SkylightList | None:
        return (self.data or {}).get(list_id)

    def changed_locally(self, list_id: str) -> None:
        """Show a change already made to the loaded data, then reload that list soon."""
        self.async_update_listeners()
        self.schedule_list_refresh(list_id)

    def schedule_list_refresh(self, list_id: str, delay: float = LIST_REFRESH_DELAY) -> None:
        """Reload one list after ``delay`` seconds; another change restarts the wait."""
        if cancel := self._list_timers.pop(list_id, None):
            cancel()

        @callback
        def _start(_now: Any) -> None:
            self._list_timers.pop(list_id, None)
            self.hass.async_create_background_task(
                self.async_refresh_list(list_id), f"{self.name} list {list_id}"
            )

        self._list_timers[list_id] = async_call_later(self.hass, delay, _start)

    def cancel_list_refreshes(self) -> None:
        for cancel in self._list_timers.values():
            cancel()
        self._list_timers.clear()

    async def async_shutdown(self) -> None:
        self.cancel_list_refreshes()
        await super().async_shutdown()

    async def async_refresh_list(self, list_id: str) -> None:
        """Reload one list's items. A failure keeps what's shown."""
        try:
            doc = await self.api.get_list(self.frame_id, list_id)
        except SkylightError as err:
            _LOGGER.debug("Skylight list %s reload failed: %s", list_id, err)
            return
        lst = self.get_list(list_id)
        if lst is None:
            return
        lst.items = parse_list_items(doc)
        self.async_update_listeners()

    async def _fetch(self) -> dict[str, SkylightList]:
        lists = parse_lists(await self.api.get_lists(self.frame_id))

        async def _items(lst: SkylightList) -> None:
            doc = await _optional(self.api.get_list(self.frame_id, lst.id), f"list {lst.id}", None)
            if doc is None and self.data and lst.id in self.data:
                lst.items = self.data[lst.id].items  # keep last good items
            elif doc is not None:
                lst.items = parse_list_items(doc)

        await asyncio.gather(*(_items(lst) for lst in lists))
        return {lst.id: lst for lst in lists}


# ── Meals and recipes ───────────────────────────────────────────────────


@dataclass
class MealsData:
    slots: list[MealSlot]
    sittings: list[MealSitting]
    recipes: dict[str, Recipe] = field(default_factory=dict)
    sidekick_available: bool | None = None

    def slot(self, slot_id: str | None) -> MealSlot | None:
        return next((s for s in self.slots if s.id == slot_id), None)

    def sittings_on(self, day: str) -> list[MealSitting]:
        return [s for s in self.sittings if day in s.instances and not s.draft]


class MealsCoordinator(SkylightCoordinator[MealsData]):
    async def _fetch(self) -> MealsData:
        if not self.feature_enabled("meal_planning"):
            return MealsData([], [], {})
        today = dt_util.now().date()
        slots_doc, sittings_doc, recipes_doc, plus_doc = await asyncio.gather(
            self.api.get_meal_categories(self.frame_id),
            self.api.get_meal_sittings(
                self.frame_id,
                (today - timedelta(days=MEALS_DAYS_BACK)).isoformat(),
                (today + timedelta(days=MEALS_DAYS_AHEAD)).isoformat(),
            ),
            self.api.get_recipes(self.frame_id),
            _optional(self.api.get_plus_access(), "Plus status", None),
        )
        sittings, sideloaded = parse_meal_sittings(sittings_doc)
        recipes = {r.id: r for r in parse_recipes(recipes_doc)}
        for rid, recipe in sideloaded.items():
            recipes.setdefault(rid, recipe)
        return MealsData(parse_meal_slots(slots_doc), sittings, recipes, parse_plus_access(plus_doc))


# ── Device settings ─────────────────────────────────────────────────────


@dataclass
class DeviceData:
    device_id: str
    attributes: dict[str, Any]


class DeviceCoordinator(SkylightCoordinator[DeviceData]):
    async def _fetch(self) -> DeviceData:
        devices = await self.api.get_devices(self.frame_id)
        if not devices:
            raise UpdateFailed("This frame reports no device")
        return DeviceData(devices[0]["id"], devices[0]["attributes"])


# ── Photos ──────────────────────────────────────────────────────────────


class PhotosCoordinator(SkylightCoordinator[list[dict[str, Any]]]):
    async def _fetch(self) -> list[dict[str, Any]]:
        doc = await _optional(self.api.get_messages(self.frame_id), "photos", {})
        return [m for m in (doc or {}).get("data", []) or [] if isinstance(m, dict)]
