"""Calendars: family (combined), per source, per family member, and meal plan."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta
import re
from typing import Any

from homeassistant.components.calendar import (
    CalendarEntity,
    CalendarEntityFeature,
    CalendarEvent,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import (
    APPLY_TO_ALL,
    APPLY_TO_FUTURE,
    APPLY_TO_ONE,
    CONF_PERSON_CALENDARS,
)
from .data import SkylightConfigEntry, SkylightRuntime
from .entity import SkylightEntity
from .models import (
    Event,
    MealSitting,
    MealSlot,
    Recipe,
    add_assignee_footer,
    event_in_calendar,
    strip_assignee_footer,
)

PARALLEL_UPDATES = 1
FULL_EDIT = (
    CalendarEntityFeature.CREATE_EVENT
    | CalendarEntityFeature.UPDATE_EVENT
    | CalendarEntityFeature.DELETE_EVENT
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkylightConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities([FamilyCalendar(runtime), MealPlanCalendar(runtime)])

    seen_sources: set[str] = set()
    seen_members: set[str] = set()
    person_calendars = entry.options.get(CONF_PERSON_CALENDARS, True)

    @callback
    def _add_sources() -> None:
        new = [
            SourceCalendar(runtime, sc.id)
            for sc in (runtime.calendar.data.source_calendars if runtime.calendar.data else [])
            if sc.id not in seen_sources
        ]
        seen_sources.update(e.source_id for e in new)
        if new:
            async_add_entities(new)

    @callback
    def _add_members() -> None:
        if not person_calendars or not runtime.family.data:
            return
        new = [MemberCalendar(runtime, m.id) for m in runtime.family.data.members if m.id not in seen_members]
        seen_members.update(e.member_id for e in new)
        if new:
            async_add_entities(new)

    _add_sources()
    _add_members()
    entry.async_on_unload(runtime.calendar.async_add_listener(_add_sources))
    entry.async_on_unload(runtime.family.async_add_listener(_add_members))


# ── Helpers ─────────────────────────────────────────────────────────────


def _as_local(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        return (
            dt_util.as_local(value) if value.tzinfo else value.replace(tzinfo=dt_util.get_default_time_zone())
        )
    return datetime.combine(value, datetime.min.time(), dt_util.get_default_time_zone())


def _in_range(start: date | datetime, end: date | datetime, lo: datetime, hi: datetime) -> bool:
    return _as_local(start) < hi and _as_local(end) > lo


def _current_or_next(events: Iterable[CalendarEvent]) -> CalendarEvent | None:
    now = dt_util.now()
    best: CalendarEvent | None = None
    for ev in events:
        start, end = _as_local(ev.start), _as_local(ev.end)
        if end <= now:
            continue
        if best is None or start < _as_local(best.start):
            best = ev
    return best


def _scope(event_recurring: bool, recurrence_id: str | None, recurrence_range: str | None) -> str | None:
    """HA's recurrence arguments -> Skylight ``apply_to``."""
    if not event_recurring:
        return None
    if recurrence_range and "FUTURE" in recurrence_range.upper():
        return APPLY_TO_FUTURE
    if recurrence_id:
        return APPLY_TO_ONE
    return APPLY_TO_ALL


def _wire_time(value: date | datetime) -> str:
    if isinstance(value, datetime):
        return _as_local(value).isoformat()
    return value.isoformat()


def ha_to_skylight(fields: dict[str, Any]) -> dict[str, Any]:
    """Map HA event fields onto Skylight's flat event body."""
    out: dict[str, Any] = {}
    if "summary" in fields:
        out["summary"] = fields["summary"] or "Event"
    if "description" in fields:
        out["description"] = strip_assignee_footer(fields.get("description"))
    if "location" in fields:
        out["location"] = fields.get("location") or ""
    if (start := fields.get("dtstart")) is not None:
        out["starts_at"] = _wire_time(start)
        out["all_day"] = not isinstance(start, datetime)
    if (end := fields.get("dtend")) is not None:
        out["ends_at"] = _wire_time(end)
    if "rrule" in fields:
        rule = fields.get("rrule")
        out["rrule"] = [rule if rule.upper().startswith("RRULE:") else f"RRULE:{rule}"] if rule else None
    return out


# ── Skylight calendar entities ──────────────────────────────────────────


class _EventCalendar(SkylightEntity, CalendarEntity):
    """Common behaviour for calendars built from Skylight events."""

    def __init__(self, runtime: SkylightRuntime, key: str) -> None:
        super().__init__(runtime, runtime.calendar, key)

    def _matches(self, event: Event) -> bool:
        return True

    def _events(self) -> list[Event]:
        data = self.runtime.calendar.data
        return [e for e in (data.events if data else []) if self._matches(e)]

    def _member_names(self, ids: Iterable[str]) -> list[str]:
        family = self.runtime.family.data
        return [m.name for i in ids if family and (m := family.member(i))]

    def _to_ha(self, ev: Event) -> CalendarEvent:
        return CalendarEvent(
            start=ev.start,
            end=ev.end,
            summary=f"{ev.emoji} {ev.summary}" if ev.emoji else ev.summary,
            description=add_assignee_footer(ev.description, self._member_names(ev.category_ids)),
            location=ev.location or None,
            uid=ev.id,
            recurrence_id=ev.id if ev.recurring else None,
            rrule=ev.rrule if ev.recurring else None,
        )

    @property
    def event(self) -> CalendarEvent | None:
        return _current_or_next(self._to_ha(e) for e in self._events())

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        ev = self._next_raw()
        if ev is None:
            return None
        return {
            "event_id": ev.id,
            "assignee_ids": list(ev.category_ids),
            "assignees": self._member_names(ev.category_ids),
        }

    def _next_raw(self) -> Event | None:
        now = dt_util.now()
        upcoming = [e for e in self._events() if _as_local(e.end) > now]
        return min(upcoming, key=lambda e: _as_local(e.start), default=None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [self._to_ha(e) for e in self._events() if _in_range(e.start, e.end, start_date, end_date)]

    def _find(self, uid: str) -> Event:
        data = self.runtime.calendar.data
        for ev in data.events if data else []:
            if ev.id == uid:
                return ev
        raise ServiceValidationError(f"Skylight event {uid} isn't loaded")

    def _create_extras(self) -> dict[str, Any]:
        return {}

    async def async_create_event(self, **kwargs: Any) -> None:
        body = ha_to_skylight(kwargs)
        if not body.get("starts_at") or not body.get("ends_at"):
            raise ServiceValidationError("A Skylight event needs a start and an end")
        body["timezone"] = self.hass.config.time_zone
        body.update(self._create_extras())
        await self._call("create the event", self.api.create_calendar_event(self.frame_id, body))

    async def async_update_event(
        self,
        uid: str,
        event: dict[str, Any],
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        current = self._find(uid)
        body = ha_to_skylight(event)
        body["timezone"] = self.hass.config.time_zone
        # Keep assignees (HA's dialog can't show them) and the emoji.
        body["category_ids"] = list(current.category_ids)
        if current.emoji and body.get("summary", "").startswith(current.emoji):
            body["summary"] = body["summary"][len(current.emoji) :].strip()
            body["emoji_icon"] = current.emoji
        await self._call(
            "update the event",
            self.api.update_calendar_event(
                self.frame_id,
                uid,
                body,
                _scope(current.recurring, recurrence_id, recurrence_range),
            ),
        )

    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        current = self._find(uid)
        await self._call(
            "delete the event",
            self.api.delete_calendar_event(
                self.frame_id, uid, _scope(current.recurring, recurrence_id, recurrence_range)
            ),
        )


class FamilyCalendar(_EventCalendar):
    """Every event on the frame. New events go to Skylight's default calendar."""

    _attr_translation_key = "family"
    _attr_supported_features = FULL_EDIT

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, "calendar")


class SourceCalendar(_EventCalendar):
    """One connected calendar (Skylight's own, Google, iCloud, feed)."""

    def __init__(self, runtime: SkylightRuntime, source_id: str) -> None:
        super().__init__(runtime, f"calendar_source_{source_id}")
        self.source_id = source_id
        self._attr_name = self._source.name if self._source else f"Calendar {source_id}"

    @property
    def _source(self):
        data = self.runtime.calendar.data
        return next((s for s in (data.source_calendars if data else []) if s.id == self.source_id), None)

    @property
    def available(self) -> bool:
        return super().available and self._source is not None

    @property
    def supported_features(self) -> CalendarEntityFeature:
        src = self._source
        if not src or not src.editable:
            return CalendarEntityFeature(0)
        if src.source_id and src.account_id:
            return FULL_EDIT
        return CalendarEntityFeature.UPDATE_EVENT | CalendarEntityFeature.DELETE_EVENT

    def _matches(self, event: Event) -> bool:
        src = self._source
        return src is not None and event_in_calendar(event, src)

    def _create_extras(self) -> dict[str, Any]:
        src = self._source
        if src and src.source_id and src.account_id:
            return {"calendar_id": src.source_id, "calendar_account_id": src.account_id}
        return {}


class MemberCalendar(_EventCalendar):
    """Events assigned to one family member. New events are assigned to them."""

    _attr_translation_key = "member"
    _attr_supported_features = FULL_EDIT

    def __init__(self, runtime: SkylightRuntime, member_id: str) -> None:
        super().__init__(runtime, f"calendar_member_{member_id}")
        self.member_id = member_id
        member = runtime.family.data.member(member_id) if runtime.family.data else None
        self._attr_translation_placeholders = {"name": member.name if member else member_id}

    @property
    def available(self) -> bool:
        fam = self.runtime.family.data
        return super().available and bool(fam and fam.member(self.member_id))

    def _matches(self, event: Event) -> bool:
        return self.member_id in event.category_ids

    def _create_extras(self) -> dict[str, Any]:
        return {"category_ids": [self.member_id]}


# ── Meal plan ───────────────────────────────────────────────────────────

RECIPE_MARKER = "\n\n— Recipe —\n"
_SLOT_PREFIX = re.compile(r"^\s*([^:]{1,40}):\s*(.+)$")


def parse_meal_summary(
    summary: str, slots: list[MealSlot], start: date | datetime | None
) -> tuple[MealSlot, str]:
    """Work out the slot and meal name from a calendar summary.

    ``"Dinner: Tacos"`` picks the Dinner slot. Otherwise a timed event picks the
    slot whose usual window contains its start, and an all-day event goes to
    Dinner (or the last slot).
    """
    enabled = [s for s in slots if s.enabled] or slots
    if not enabled:
        raise ServiceValidationError("This frame has no meal slots")
    if m := _SLOT_PREFIX.match(summary or ""):
        for slot in enabled:
            if slot.name.casefold() == m.group(1).strip().casefold():
                return slot, m.group(2).strip()
    name = (summary or "").strip()
    if isinstance(start, datetime):
        local = _as_local(start)
        for slot in enabled:
            win = slot.window(local.date())
            if win and win[0].time() <= local.time() < win[1].time():
                return slot, name
    for slot in enabled:
        if slot.name.casefold() == "dinner":
            return slot, name
    return enabled[-1], name


def match_recipe(name: str, recipes: dict[str, Recipe]) -> Recipe | None:
    key = name.strip().casefold()
    return next((r for r in recipes.values() if r.summary.strip().casefold() == key), None)


def split_meal_id(meal_id: str) -> tuple[str, str]:
    """``"<sitting id>_<YYYY-MM-DD>"`` -> sitting id and day."""
    sitting_id, _, day = meal_id.partition("_")
    try:
        day = date.fromisoformat(day).isoformat()
    except ValueError:
        day = ""
    if not sitting_id or not day:
        raise ServiceValidationError(f"Not a planned meal's id: {meal_id}")
    return sitting_id, day


class MealPlanCalendar(SkylightEntity, CalendarEntity):
    """Planned meals. Create = plan a meal; summary 'Dinner: Tacos' picks the slot.

    When the meal name matches a recipe in the Recipe Box, the meal is linked to
    that recipe.
    """

    _attr_translation_key = "meal_plan"
    _attr_supported_features = FULL_EDIT

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "meal_plan")

    @property
    def _data(self):
        return self.runtime.meals.data

    def _occurrences(self) -> list[tuple[MealSitting, str, CalendarEvent]]:
        data = self._data
        if not data:
            return []
        out = []
        for sitting in data.sittings:
            if sitting.draft:
                continue
            slot = data.slot(sitting.category_id)
            title = sitting.title(data.recipes)
            label = f"{slot.name}: {title}" if slot else title
            recipe = data.recipes.get(sitting.recipe_id or "")
            description = sitting.note
            if recipe and recipe.description:
                description = f"{description}{RECIPE_MARKER}{recipe.description}".lstrip()
            for day_s in sitting.instances:
                try:
                    day = date.fromisoformat(day_s)
                except ValueError:
                    continue
                window = slot.window(day) if slot else None
                if window:
                    tz = dt_util.get_default_time_zone()
                    start: date | datetime = window[0].replace(tzinfo=tz)
                    end: date | datetime = window[1].replace(tzinfo=tz)
                else:
                    start, end = day, day + timedelta(days=1)
                out.append(
                    (
                        sitting,
                        day_s,
                        CalendarEvent(
                            start=start,
                            end=end,
                            summary=label,
                            description=description or None,
                            uid=f"{sitting.id}_{day_s}",
                            recurrence_id=day_s if sitting.recurring else None,
                            rrule=sitting.rrule if sitting.recurring else None,
                        ),
                    )
                )
        return out

    @property
    def event(self) -> CalendarEvent | None:
        return _current_or_next(ev for _, _, ev in self._occurrences())

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        return [ev for _, _, ev in self._occurrences() if _in_range(ev.start, ev.end, start_date, end_date)]

    def _body(self, fields: dict[str, Any]) -> dict[str, Any]:
        data = self._data
        if not data:
            raise HomeAssistantError("Meal data isn't loaded yet")
        start = fields.get("dtstart")
        slot, name = parse_meal_summary(fields.get("summary") or "", data.slots, start)
        note = (fields.get("description") or "").split(RECIPE_MARKER, 1)[0].strip()
        recipe = match_recipe(name, data.recipes)
        day = _as_local(start).date() if isinstance(start, datetime) else start
        body: dict[str, Any] = {
            "date": day.isoformat() if day else None,
            "meal_category_id": slot.id,
            "note": note,
        }
        if recipe:
            body.update(meal_recipe_id=recipe.id, summary="")
        else:
            body.update(meal_recipe_id=None, summary=name)
        if "rrule" in fields:
            body["rrule"] = fields.get("rrule") or None
        return body

    def _sitting(self, sitting_id: str) -> MealSitting | None:
        data = self._data
        return next((s for s in (data.sittings if data else []) if s.id == sitting_id), None)

    async def async_create_event(self, **kwargs: Any) -> None:
        body = self._body(kwargs)
        if not body["date"]:
            raise ServiceValidationError("A meal needs a date")
        await self._call(
            "plan the meal",
            self.api.create_meal_sitting(
                self.frame_id,
                date=body["date"],
                meal_category_id=body["meal_category_id"],
                recipe_id=body.get("meal_recipe_id"),
                summary=body.get("summary"),
                note=body.get("note") or None,
                rrule=body.get("rrule"),
            ),
        )

    async def async_update_event(
        self,
        uid: str,
        event: dict[str, Any],
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        sitting_id, day = split_meal_id(uid)
        sitting = self._sitting(sitting_id)
        body = self._body(event)
        await self._call(
            "update the meal",
            self.api.update_meal_sitting(
                self.frame_id,
                sitting_id,
                day,
                body,
                _scope(bool(sitting and sitting.recurring), recurrence_id, recurrence_range),
            ),
        )

    async def async_delete_event(
        self,
        uid: str,
        recurrence_id: str | None = None,
        recurrence_range: str | None = None,
    ) -> None:
        sitting_id, day = split_meal_id(uid)
        sitting = self._sitting(sitting_id)
        await self._call(
            "remove the meal",
            self.api.delete_meal_sitting(
                self.frame_id,
                sitting_id,
                day,
                _scope(bool(sitting and sitting.recurring), recurrence_id, recurrence_range),
            ),
        )
