"""Selects: pick a recipe and a meal slot for the recipe buttons."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .data import SkylightConfigEntry, SkylightRuntime
from .entity import SkylightEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkylightConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities([RecipeSelect(runtime), MealSlotSelect(runtime)])


def recipe_label(name: str, rid: str, duplicates: set[str]) -> str:
    return f"{name} (#{rid})" if name.casefold() in duplicates else name


class RecipeSelect(SkylightEntity, SelectEntity):
    _attr_translation_key = "recipe"
    _attr_icon = "mdi:chef-hat"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "recipe_select")

    def _labels(self) -> dict[str, str]:
        data = self.runtime.meals.data
        recipes = sorted((data.recipes.values() if data else []), key=lambda r: r.summary.casefold())
        seen: set[str] = set()
        dupes: set[str] = set()
        for r in recipes:
            key = r.summary.casefold()
            (dupes if key in seen else seen).add(key)
        return {recipe_label(r.summary, r.id, dupes): r.id for r in recipes}

    @property
    def options(self) -> list[str]:
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        rid = self.runtime.selected_recipe_id
        return next((label for label, i in self._labels().items() if i == rid), None)

    async def async_select_option(self, option: str) -> None:
        self.runtime.selected_recipe_id = self._labels().get(option)
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict:
        data = self.runtime.meals.data
        r = data.recipes.get(self.runtime.selected_recipe_id or "") if data else None
        if r is None:
            return {}
        return {
            "recipe_id": r.id,
            "ingredients": r.ingredients,
            "instructions": r.instructions,
            "description": r.description,
        }


class MealSlotSelect(SkylightEntity, SelectEntity):
    _attr_translation_key = "meal_slot"
    _attr_icon = "mdi:clock-outline"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "meal_slot_select")

    def _slots(self):
        data = self.runtime.meals.data
        return [s for s in (data.slots if data else []) if s.enabled]

    @property
    def options(self) -> list[str]:
        return [s.name for s in self._slots()]

    @property
    def current_option(self) -> str | None:
        slots = self._slots()
        chosen = next((s for s in slots if s.id == self.runtime.selected_slot_id), None)
        if chosen is None:
            chosen = next((s for s in slots if s.name.casefold() == "dinner"), slots[-1] if slots else None)
        return chosen.name if chosen else None

    async def async_select_option(self, option: str) -> None:
        slot = next((s for s in self._slots() if s.name == option), None)
        self.runtime.selected_slot_id = slot.id if slot else None
        self.async_write_ha_state()
