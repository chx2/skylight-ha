"""Buttons acting on the recipe chosen in the recipe select."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .data import SkylightConfigEntry, SkylightRuntime
from .entity import SkylightEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkylightConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities([AddIngredientsButton(runtime), PlanTodayButton(runtime)])


class _RecipeButton(SkylightEntity, ButtonEntity):
    def _recipe(self):
        data = self.runtime.meals.data
        recipe = data.recipes.get(self.runtime.selected_recipe_id or "") if data else None
        if recipe is None:
            raise ServiceValidationError("Pick a recipe in the Recipe select first")
        return recipe


class AddIngredientsButton(_RecipeButton):
    _attr_translation_key = "add_ingredients"
    _attr_icon = "mdi:cart-plus"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "add_ingredients")

    async def async_press(self) -> None:
        recipe = self._recipe()
        await self._call(
            "add the ingredients",
            self.api.add_recipe_to_grocery_list(self.frame_id, recipe.id),
            self.runtime.lists,
        )


class PlanTodayButton(_RecipeButton):
    _attr_translation_key = "plan_today"
    _attr_icon = "mdi:calendar-plus"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "plan_today")

    async def async_press(self) -> None:
        recipe = self._recipe()
        data = self.runtime.meals.data
        slots = [s for s in data.slots if s.enabled] if data else []
        slot = next((s for s in slots if s.id == self.runtime.selected_slot_id), None) or next(
            (s for s in slots if s.name.casefold() == "dinner"), slots[-1] if slots else None
        )
        if slot is None:
            raise ServiceValidationError("This frame has no meal slots")
        await self._call(
            "plan the meal",
            self.api.create_meal_sitting(
                self.frame_id,
                date=dt_util.now().date().isoformat(),
                meal_category_id=slot.id,
                recipe_id=recipe.id,
            ),
        )
