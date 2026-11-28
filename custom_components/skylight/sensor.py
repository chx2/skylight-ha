"""Sensors: today's meal per slot, star balances, and diagnostic counts."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .data import SkylightConfigEntry, SkylightRuntime
from .entity import SkylightEntity
from .models import Chore

PARALLEL_UPDATES = 0
NOTHING_PLANNED = "Nothing planned"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkylightConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities(
        [
            MealsTodaySensor(runtime),
            ChoresTodaySensor(runtime, None),
            TaskBoxCountSensor(runtime),
        ]
    )
    seen_slots: set[str] = set()
    seen_members: set[str] = set()

    @callback
    def _add_slots() -> None:
        data = runtime.meals.data
        new = [MealSlotSensor(runtime, s.id) for s in (data.slots if data else []) if s.id not in seen_slots]
        seen_slots.update(e.slot_id for e in new)
        if new:
            async_add_entities(new)

    @callback
    def _add_members() -> None:
        fam = runtime.family.data
        if not fam:
            return
        new: list[SensorEntity] = []
        for m in fam.members:
            if m.id in seen_members:
                continue
            seen_members.add(m.id)
            new.append(ChoresTodaySensor(runtime, m.id))
            if fam.points is not None:
                new.append(StarsSensor(runtime, m.id))
        if new:
            async_add_entities(new)

    _add_slots()
    _add_members()
    entry.async_on_unload(runtime.meals.async_add_listener(_add_slots))
    entry.async_on_unload(runtime.family.async_add_listener(_add_members))


def _today() -> str:
    return dt_util.now().date().isoformat()


def _meal_rows(runtime: SkylightRuntime, slot_id: str | None = None) -> list[dict[str, Any]]:
    data = runtime.meals.data
    if not data:
        return []
    rows = []
    for s in data.sittings_on(_today()):
        if slot_id is not None and s.category_id != slot_id:
            continue
        recipe = data.recipes.get(s.recipe_id or "")
        slot = data.slot(s.category_id)
        rows.append(
            {
                "sitting_id": s.id,
                "slot": slot.name if slot else None,
                "slot_id": s.category_id,
                "title": s.title(data.recipes),
                "note": s.note or None,
                "recipe_id": s.recipe_id,
                "recipe_description": recipe.description if recipe else None,
                "ingredients": recipe.ingredients if recipe else [],
                "instructions": recipe.instructions if recipe else [],
            }
        )
    return rows


class MealSlotSensor(SkylightEntity, SensorEntity):
    """What's planned for one meal slot today (state = meal names)."""

    _attr_translation_key = "meal_slot_today"
    _attr_icon = "mdi:silverware-fork-knife"

    def __init__(self, runtime: SkylightRuntime, slot_id: str) -> None:
        super().__init__(runtime, runtime.meals, f"meal_today_{slot_id}")
        self.slot_id = slot_id
        slot = runtime.meals.data.slot(slot_id) if runtime.meals.data else None
        self._attr_translation_placeholders = {"slot": slot.name if slot else slot_id}

    @property
    def available(self) -> bool:
        data = self.runtime.meals.data
        return super().available and bool(data and data.slot(self.slot_id))

    @property
    def native_value(self) -> str:
        rows = _meal_rows(self.runtime, self.slot_id)
        return ", ".join(r["title"] for r in rows)[:255] if rows else NOTHING_PLANNED

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"slot_id": self.slot_id, "meals": _meal_rows(self.runtime, self.slot_id)}


class StarsSensor(SkylightEntity, SensorEntity):
    _attr_translation_key = "stars"
    _attr_icon = "mdi:star-circle"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "stars"

    def __init__(self, runtime: SkylightRuntime, member_id: str) -> None:
        super().__init__(runtime, runtime.family, f"stars_{member_id}")
        self.member_id = member_id
        m = runtime.family.data.member(member_id) if runtime.family.data else None
        self._attr_translation_placeholders = {"name": m.name if m else member_id}

    @property
    def _points(self):
        fam = self.runtime.family.data
        return (fam.points or {}).get(self.member_id) if fam else None

    @property
    def native_value(self) -> int | None:
        p = self._points
        return p.current if p else 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        p = self._points
        return {"lifetime_stars": p.lifetime if p else 0, "member_id": self.member_id}


class MealsTodaySensor(SkylightEntity, SensorEntity):
    _attr_translation_key = "meals_today"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:food"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "meals_today")

    @property
    def native_value(self) -> int:
        return len(_meal_rows(self.runtime))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"meals": _meal_rows(self.runtime)}


def _chore_row(c: Chore, runtime: SkylightRuntime) -> dict[str, Any]:
    fam = runtime.family.data
    m = fam.member(c.assignee_id) if fam else None
    return {
        "id": c.id,
        "summary": c.summary,
        "emoji": c.emoji,
        "complete": c.complete,
        "reward_points": c.reward_points,
        "start_time": c.start_time,
        "assignee_id": c.assignee_id,
        "assignee": m.name if m else None,
    }


class ChoresTodaySensor(SkylightEntity, SensorEntity):
    """Chores due today (whole frame, or one member)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:broom"

    def __init__(self, runtime: SkylightRuntime, member_id: str | None) -> None:
        super().__init__(
            runtime, runtime.family, f"chores_today_{member_id}" if member_id else "chores_today"
        )
        self.member_id = member_id
        if member_id:
            m = runtime.family.data.member(member_id) if runtime.family.data else None
            self._attr_translation_key = "member_chores_today"
            self._attr_translation_placeholders = {"name": m.name if m else member_id}
        else:
            self._attr_translation_key = "chores_today"

    def _today(self) -> list[Chore]:
        fam = self.runtime.family.data
        today = _today()
        return [
            c
            for c in ((fam.chores if fam else None) or [])
            if (c.start or today) <= today and (self.member_id is None or c.assignee_id == self.member_id)
        ]

    @property
    def native_value(self) -> int:
        return len(self._today())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        chores = self._today()
        return {
            "remaining": sum(not c.complete for c in chores),
            "chores": [_chore_row(c, self.runtime) for c in chores],
        }


class TaskBoxCountSensor(SkylightEntity, SensorEntity):
    _attr_translation_key = "task_box_count"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:package-variant"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.family, "task_box_count")

    @property
    def native_value(self) -> int:
        fam = self.runtime.family.data
        return len((fam.task_box if fam else None) or [])
