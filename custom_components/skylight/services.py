"""Skylight actions (services)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, timedelta
import mimetypes
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .api import SkylightError
from .chore_ids import split_chore_uid
from .const import (
    APPLY_TO_ALL,
    APPLY_TO_FUTURE,
    APPLY_TO_ONE,
    CONF_SIDEKICK_TIMEOUT,
    DEFAULT_SIDEKICK_TIMEOUT,
    DOMAIN,
    ENGINE_CREATE_RECIPE,
    ENGINE_MEAL_PLAN,
    ENGINE_RECIPE_IMPORTER,
    EVENT_SIDEKICK_DONE,
)
from .data import SkylightRuntime
from .models import (
    MealSlot,
    Recipe,
    build_recipe_description,
    resolve_members,
)
from .sidekick import async_run_intent

ATTR_ENTRY = "config_entry_id"
APPLY_TO = vol.In([APPLY_TO_ONE, APPLY_TO_FUTURE, APPLY_TO_ALL])
MEDIA_EXTS = {"jpg", "jpeg", "png", "gif", "heic", "heif", "webp", "mp4", "mov", "m4v"}
PHOTO_EXTS = {"jpg", "jpeg", "png", "heic", "heif", "webp"}

BASE = {vol.Optional(ATTR_ENTRY): cv.string}
STR_LIST = vol.All(cv.ensure_list, [cv.string])


def _entry_runtime(hass: HomeAssistant, call: ServiceCall) -> SkylightRuntime:
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
    wanted = call.data.get(ATTR_ENTRY)
    if wanted:
        entries = [e for e in entries if e.entry_id == wanted]
    if not entries:
        raise ServiceValidationError("No loaded Skylight frame matches this action")
    if len(entries) > 1:
        raise ServiceValidationError("Several frames are set up; choose one with config_entry_id")
    return entries[0].runtime_data


def _timeout(hass: HomeAssistant, call: ServiceCall) -> float:
    entry = next(
        e
        for e in hass.config_entries.async_entries(DOMAIN)
        if e.state is ConfigEntryState.LOADED
        and (not call.data.get(ATTR_ENTRY) or e.entry_id == call.data[ATTR_ENTRY])
    )
    return float(entry.options.get(CONF_SIDEKICK_TIMEOUT, DEFAULT_SIDEKICK_TIMEOUT))


async def _guard(what: str, awaitable: Awaitable[Any]) -> Any:
    try:
        return await awaitable
    except SkylightError as err:
        raise HomeAssistantError(f"Skylight couldn't {what}: {err}") from err


def _members(rt: SkylightRuntime, raw: list[str]) -> list[str]:
    try:
        return resolve_members(rt.family.data.members if rt.family.data else [], raw)
    except ValueError as err:
        raise ServiceValidationError(str(err)) from err


def find_recipe(recipes: dict[str, Recipe], ref: str) -> Recipe:
    if ref in recipes:
        return recipes[ref]
    key = ref.strip().casefold()
    matches = [r for r in recipes.values() if r.summary.strip().casefold() == key]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ServiceValidationError(f"Several recipes are named '{ref}'; use its id")
    raise ServiceValidationError(f"No recipe named or numbered '{ref}'")


def find_slot(slots: list[MealSlot], ref: str | None) -> MealSlot | None:
    if ref is None:
        return None
    key = ref.strip().casefold()
    for s in slots:
        if s.id == ref or s.name.casefold() == key:
            return s
    valid = ", ".join(s.name for s in slots) or "none"
    raise ServiceValidationError(f"Unknown meal slot '{ref}'. Valid: {valid}")


def _recipe(rt: SkylightRuntime, ref: str) -> Recipe:
    return find_recipe(rt.meals.data.recipes if rt.meals.data else {}, ref)


def _slot(rt: SkylightRuntime, ref: str | None) -> MealSlot | None:
    return find_slot(rt.meals.data.slots if rt.meals.data else [], ref)


def _read_file(hass: HomeAssistant, file_path: str, allowed: set[str]) -> tuple[bytes, str, str]:
    path = Path(file_path)
    if not hass.config.is_allowed_path(str(path)):
        raise ServiceValidationError(f"{file_path} is not under an allowlist_external_dirs entry")
    ext = path.suffix.lower().lstrip(".")
    if ext not in allowed:
        raise ServiceValidationError(f"Unsupported file type .{ext}")
    if not path.is_file():
        raise ServiceValidationError(f"{file_path} doesn't exist")
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return path.read_bytes(), "jpg" if ext == "jpeg" else ext, ctype


def _recipe_dict(r: Recipe, rt: SkylightRuntime) -> dict[str, Any]:
    slot = rt.meals.data.slot(r.category_id) if rt.meals.data else None
    return {
        "id": r.id,
        "name": r.summary,
        "meal_slot": slot.name if slot else None,
        "ingredients": r.ingredients,
        "instructions": r.instructions,
        "description": r.description,
    }


# ── Handlers ────────────────────────────────────────────────────────────


async def _set_event_assignees(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    ids = _members(rt, call.data["assignees"])
    event_id = call.data["event_id"]
    data = rt.calendar.data
    event = next((e for e in (data.events if data else []) if e.id == event_id), None)
    if event is None:
        raise ServiceValidationError(f"Event {event_id} isn't loaded")
    apply_to = call.data.get("apply_to") or (APPLY_TO_ALL if event.recurring else None)
    await _guard(
        "change the assignees",
        rt.api.update_calendar_event(
            rt.frame_id,
            event_id,
            {"category_ids": ids, "timezone": hass.config.time_zone},
            apply_to,
        ),
    )
    await rt.calendar.async_request_refresh()


async def _list_recipes(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    recipes = rt.meals.data.recipes.values() if rt.meals.data else []
    return {"recipes": [_recipe_dict(r, rt) for r in sorted(recipes, key=lambda r: r.summary.casefold())]}


def _description_from(call: ServiceCall, current: Recipe | None = None) -> str | None:
    data = call.data
    if "description" in data and not any(k in data for k in ("ingredients", "instructions")):
        return data["description"]
    if not any(k in data for k in ("ingredients", "instructions", "description")):
        return None
    ingredients = data.get("ingredients", current.ingredients if current else [])
    instructions = data.get("instructions", current.instructions if current else [])
    return build_recipe_description(ingredients, instructions, data.get("description"))


async def _create_recipe(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    slot = _slot(rt, call.data.get("meal_slot"))
    resp = await _guard(
        "create the recipe",
        rt.api.create_recipe(
            rt.frame_id, call.data["name"], _description_from(call) or "", slot.id if slot else None
        ),
    )
    await rt.meals.async_request_refresh()
    return {"recipe_id": str((resp.get("data") or {}).get("id") or "")}


async def _update_recipe(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    recipe = _recipe(rt, call.data["recipe"])
    slot = _slot(rt, call.data.get("meal_slot"))
    description = _description_from(call, recipe)
    body = {
        "summary": call.data.get("name", recipe.summary),
        "description": recipe.description if description is None else description,
        "meal_category_id": slot.id if slot else recipe.category_id,
    }
    await _guard("update the recipe", rt.api.update_recipe(rt.frame_id, recipe.id, body))
    await rt.meals.async_request_refresh()


async def _delete_recipe(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    recipe = _recipe(rt, call.data["recipe"])
    await _guard(
        "delete the recipe",
        rt.api.delete_recipe(rt.frame_id, recipe.id, call.data.get("include_planned_meals", False)),
    )
    await rt.meals.async_request_refresh()


def _list_id_for(hass: HomeAssistant, rt: SkylightRuntime, entity_id: str) -> str:
    reg = er.async_get(hass).async_get(entity_id)
    prefix = f"{rt.frame_id}_list_"
    if reg is None or reg.platform != DOMAIN or not reg.unique_id.startswith(prefix):
        raise ServiceValidationError(f"{entity_id} isn't a Skylight list on this frame")
    return reg.unique_id[len(prefix) :]


async def _add_recipe_to_grocery_list(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    recipe = _recipe(rt, call.data["recipe"])
    target = call.data.get("list_entity_id")
    if target is None:
        await _guard("add the ingredients", rt.api.add_recipe_to_grocery_list(rt.frame_id, recipe.id))
        added = None
    else:
        list_id = _list_id_for(hass, rt, target)
        wanted = call.data.get("only")
        ingredients = recipe.ingredients
        if wanted:
            keys = [w.casefold() for w in wanted]
            ingredients = [i for i in ingredients if any(k in i.casefold() for k in keys)]
        if not ingredients:
            raise ServiceValidationError(
                f"No ingredients found in '{recipe.summary}' (needs an 'Ingredients:' section)"
            )
        for item in ingredients:
            await _guard("add an ingredient", rt.api.add_list_item(rt.frame_id, list_id, item))
        added = ingredients
    await rt.lists.async_request_refresh()
    return {"recipe_id": recipe.id, "added": added}


async def _plan_meal(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    slot = _slot(rt, call.data["meal_slot"])
    recipe = _recipe(rt, call.data["recipe"]) if call.data.get("recipe") else None
    if recipe is None and not call.data.get("name"):
        raise ServiceValidationError("Give either a recipe or a name")
    await _guard(
        "plan the meal",
        rt.api.create_meal_sitting(
            rt.frame_id,
            date=call.data["date"].isoformat(),
            meal_category_id=slot.id,
            recipe_id=recipe.id if recipe else None,
            summary=call.data.get("name"),
            note=call.data.get("note"),
            rrule=call.data.get("rrule"),
            add_to_grocery_list=call.data.get("add_to_grocery_list", False),
            profile_ids=_members(rt, call.data["assignees"]) if call.data.get("assignees") else None,
        ),
    )
    await rt.meals.async_request_refresh()


async def _run_sidekick(
    hass: HomeAssistant,
    call: ServiceCall,
    rt: SkylightRuntime,
    body: dict[str, Any],
    attachment: tuple[bytes, str] | None = None,
) -> ServiceResponse:
    result = await _guard(
        "run Sidekick",
        async_run_intent(rt.api, rt.frame_id, body, timeout=_timeout(hass, call), attachment=attachment),
    )
    payload = result.as_dict()
    hass.bus.async_fire(EVENT_SIDEKICK_DONE, {"frame_id": rt.frame_id, **payload})
    await rt.meals.async_request_refresh()
    if result.failed:
        raise HomeAssistantError(
            f"Sidekick couldn't finish ({result.status}): {payload.get('error') or 'no details'}"
        )
    return payload


def _sidekick_slot(rt: SkylightRuntime, ref: str | None) -> str | None:
    slot = _slot(rt, ref)
    return slot.id if slot else None


async def _import_recipe_url(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    return await _run_sidekick(
        hass,
        call,
        rt,
        {
            "engine": ENGINE_RECIPE_IMPORTER,
            "text": "",
            "created_via": "app_form",
            "meal_category_id": _sidekick_slot(rt, call.data.get("meal_slot")),
            "content_url": call.data["url"],
            "draft_first": False,
        },
    )


async def _import_recipe_photo(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    data, ext, ctype = await hass.async_add_executor_job(_read_file, hass, call.data["file_path"], PHOTO_EXTS)
    return await _run_sidekick(
        hass,
        call,
        rt,
        {
            "engine": ENGINE_RECIPE_IMPORTER,
            "text": "",
            "ext": ext,
            "created_via": "app_photo_picker",
            "meal_category_id": _sidekick_slot(rt, call.data.get("meal_slot")),
            "draft_first": False,
        },
        attachment=(data, ctype),
    )


async def _generate_recipe(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    return await _run_sidekick(
        hass,
        call,
        rt,
        {
            "engine": ENGINE_CREATE_RECIPE,
            "text": call.data["prompt"],
            "created_via": "app_form",
            "meal_category_id": _sidekick_slot(rt, call.data.get("meal_slot")),
            "engine_inputs": {
                "ingredient_photo_intent_ids": [],
                "dish_traits": call.data.get("dish_traits", []),
                "meal_mouths_to_feed": call.data.get("servings"),
            },
            "draft_first": False,
        },
    )


async def _generate_meal_plan(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    slot = _slot(rt, call.data["meal_slot"])
    start: date = call.data.get("start_date") or dt_util.now().date()
    dates = [(start + timedelta(days=i)).isoformat() for i in range(call.data.get("days", 7))]
    return await _run_sidekick(
        hass,
        call,
        rt,
        {
            "engine": ENGINE_MEAL_PLAN,
            "text": call.data.get("prompt", ""),
            "created_via": "app_form",
            "meal_category_id": slot.id,
            "engine_inputs": {
                "meal_sitting_dates": dates,
                "meal_recipe_source": call.data.get("recipe_source", "generate"),
                "meal_mouths_to_feed": call.data.get("servings"),
                "add_to_grocery_list": call.data.get("add_to_grocery_list", False),
            },
            "draft_first": False,
        },
    )


async def _create_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    d = call.data
    ids = _members(rt, d.get("assignees", []))
    up = d.get("up_for_grabs", not ids)
    if not ids and not up:
        raise ServiceValidationError("Give assignees, or set up_for_grabs")
    if bool(d.get("renewal_interval")) != bool(d.get("renewal_unit")):
        raise ServiceValidationError("renewal_interval and renewal_unit go together")
    resp = await _guard(
        "create the chore",
        rt.api.create_chores(
            rt.frame_id,
            summary=d["summary"],
            start=(d.get("start") or dt_util.now().date()).isoformat(),
            start_time=d["start_time"].strftime("%H:%M") if d.get("start_time") else None,
            category_ids=ids,
            description=d.get("description"),
            routine=d.get("routine", False),
            up_for_grabs=up,
            recurrence_set=d.get("rrule"),
            recurring_until=d["until"].isoformat() if d.get("until") else None,
            renewal_interval=d.get("renewal_interval"),
            renewal_unit=d.get("renewal_unit"),
        ),
    )
    extras = {k: d[k] for k in ("reward_points", "emoji") if k in d}
    if extras:
        body = {"reward_points": extras.get("reward_points"), "emoji_icon": extras.get("emoji")}
        body = {k: v for k, v in body.items() if v is not None}
        for chore in (resp or {}).get("data") or []:
            if chore.get("id"):
                await _guard("set the chore reward", rt.api.update_chore(rt.frame_id, str(chore["id"]), body))
    await rt.family.async_request_refresh()


async def _update_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    d = call.data
    series = split_chore_uid(d["chore_id"]).series
    body: dict[str, Any] = {}
    for src, dst in (
        ("summary", "summary"),
        ("description", "description"),
        ("reward_points", "reward_points"),
        ("emoji", "emoji_icon"),
    ):
        if src in d:
            body[dst] = d[src]
    if "start" in d:
        body["start"] = d["start"].isoformat()
    if "start_time" in d:
        body["start_time"] = d["start_time"].strftime("%H:%M") if d["start_time"] else None
    ids = _members(rt, d["assignees"]) if "assignees" in d else None
    if not body and ids is None:
        raise ServiceValidationError("Nothing to change")
    await _guard(
        "update the chore",
        rt.api.update_chore(rt.frame_id, series, body, apply_to=d.get("apply_to"), category_ids=ids),
    )
    await rt.family.async_request_refresh()


async def _complete_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    uid = split_chore_uid(call.data["chore_id"])
    credit = _members(rt, [call.data["assignee"]])[0] if call.data.get("assignee") else None
    await _guard(
        "complete the chore",
        rt.api.set_chore_completion(
            rt.frame_id,
            uid.series,
            complete=not call.data.get("undo", False),
            completed_on=(call.data.get("completed_on") or dt_util.now().date()).isoformat(),
            instance_date=uid.instance_date,
            instance_time=uid.instance_time,
            category_id=credit,
        ),
    )
    await rt.family.async_request_refresh()


async def _delete_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    await _guard(
        "delete the chore",
        rt.api.delete_chore(
            rt.frame_id, split_chore_uid(call.data["chore_id"]).series, call.data.get("apply_to")
        ),
    )
    await rt.family.async_request_refresh()


async def _create_list(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    await _guard(
        "create the list",
        rt.api.create_list(
            rt.frame_id, call.data["name"], call.data.get("kind", "to_do"), call.data.get("color")
        ),
    )
    await rt.lists.async_request_refresh()


async def _delete_list(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    list_id = _list_id_for(hass, rt, call.data["list_entity_id"])
    await _guard("delete the list", rt.api.delete_list(rt.frame_id, list_id))
    er_reg = er.async_get(hass)
    er_reg.async_remove(call.data["list_entity_id"])
    await rt.lists.async_request_refresh()


async def _create_reward(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    d = call.data
    await _guard(
        "create the reward",
        rt.api.create_reward(
            rt.frame_id,
            {
                "name": d["name"],
                "point_value": d["points"],
                "description": d.get("description"),
                "emoji_icon": d.get("emoji"),
                "respawn_on_redemption": d.get("repeatable", False),
                "category_ids": _members(rt, d["assignees"]),
            },
        ),
    )
    await rt.family.async_request_refresh()


async def _upload_media(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    data, ext, ctype = await hass.async_add_executor_job(_read_file, hass, call.data["file_path"], MEDIA_EXTS)
    await _guard(
        "upload the file",
        rt.api.upload_media([rt.frame_id], data, ext, ctype, call.data.get("caption", "")),
    )
    await rt.photos.async_request_refresh()


SERVICES: dict[str, tuple[vol.Schema, Callable, SupportsResponse]] = {
    "set_event_assignees": (
        vol.Schema(
            {
                **BASE,
                vol.Required("event_id"): cv.string,
                vol.Required("assignees"): STR_LIST,
                vol.Optional("apply_to"): APPLY_TO,
            }
        ),
        _set_event_assignees,
        SupportsResponse.NONE,
    ),
    "list_recipes": (vol.Schema(BASE), _list_recipes, SupportsResponse.ONLY),
    "create_recipe": (
        vol.Schema(
            {
                **BASE,
                vol.Required("name"): cv.string,
                vol.Optional("ingredients"): STR_LIST,
                vol.Optional("instructions"): STR_LIST,
                vol.Optional("description"): cv.string,
                vol.Optional("meal_slot"): cv.string,
            }
        ),
        _create_recipe,
        SupportsResponse.OPTIONAL,
    ),
    "update_recipe": (
        vol.Schema(
            {
                **BASE,
                vol.Required("recipe"): cv.string,
                vol.Optional("name"): cv.string,
                vol.Optional("ingredients"): STR_LIST,
                vol.Optional("instructions"): STR_LIST,
                vol.Optional("description"): cv.string,
                vol.Optional("meal_slot"): cv.string,
            }
        ),
        _update_recipe,
        SupportsResponse.NONE,
    ),
    "delete_recipe": (
        vol.Schema(
            {
                **BASE,
                vol.Required("recipe"): cv.string,
                vol.Optional("include_planned_meals", default=False): cv.boolean,
            }
        ),
        _delete_recipe,
        SupportsResponse.NONE,
    ),
    "add_recipe_to_grocery_list": (
        vol.Schema(
            {
                **BASE,
                vol.Required("recipe"): cv.string,
                vol.Optional("list_entity_id"): cv.entity_id,
                vol.Optional("only"): STR_LIST,
            }
        ),
        _add_recipe_to_grocery_list,
        SupportsResponse.OPTIONAL,
    ),
    "plan_meal": (
        vol.Schema(
            {
                **BASE,
                vol.Required("date"): cv.date,
                vol.Required("meal_slot"): cv.string,
                vol.Optional("recipe"): cv.string,
                vol.Optional("name"): cv.string,
                vol.Optional("note"): cv.string,
                vol.Optional("rrule"): cv.string,
                vol.Optional("assignees"): STR_LIST,
                vol.Optional("add_to_grocery_list", default=False): cv.boolean,
            }
        ),
        _plan_meal,
        SupportsResponse.NONE,
    ),
    "import_recipe_from_url": (
        vol.Schema({**BASE, vol.Required("url"): cv.url, vol.Optional("meal_slot"): cv.string}),
        _import_recipe_url,
        SupportsResponse.OPTIONAL,
    ),
    "import_recipe_from_photo": (
        vol.Schema({**BASE, vol.Required("file_path"): cv.string, vol.Optional("meal_slot"): cv.string}),
        _import_recipe_photo,
        SupportsResponse.OPTIONAL,
    ),
    "generate_recipe": (
        vol.Schema(
            {
                **BASE,
                vol.Required("prompt"): cv.string,
                vol.Optional("meal_slot"): cv.string,
                vol.Optional("servings"): vol.All(vol.Coerce(int), vol.Range(1, 30)),
                vol.Optional("dish_traits"): STR_LIST,
            }
        ),
        _generate_recipe,
        SupportsResponse.OPTIONAL,
    ),
    "generate_meal_plan": (
        vol.Schema(
            {
                **BASE,
                vol.Required("meal_slot"): cv.string,
                vol.Optional("start_date"): cv.date,
                vol.Optional("days", default=7): vol.All(vol.Coerce(int), vol.Range(1, 14)),
                vol.Optional("servings"): vol.All(vol.Coerce(int), vol.Range(1, 30)),
                vol.Optional("prompt"): cv.string,
                vol.Optional("recipe_source"): vol.In(["generate", "recipe_box"]),
                vol.Optional("add_to_grocery_list", default=False): cv.boolean,
            }
        ),
        _generate_meal_plan,
        SupportsResponse.OPTIONAL,
    ),
    "create_chore": (
        vol.Schema(
            {
                **BASE,
                vol.Required("summary"): cv.string,
                vol.Optional("assignees"): STR_LIST,
                vol.Optional("up_for_grabs"): cv.boolean,
                vol.Optional("start"): cv.date,
                vol.Optional("start_time"): cv.time,
                vol.Optional("description"): cv.string,
                vol.Optional("routine"): cv.boolean,
                vol.Optional("rrule"): cv.string,
                vol.Optional("until"): cv.date,
                vol.Optional("renewal_interval"): vol.All(vol.Coerce(int), vol.Range(1, 365)),
                vol.Optional("renewal_unit"): vol.In(["day", "week", "month"]),
                vol.Optional("reward_points"): vol.All(vol.Coerce(int), vol.Range(0, 1000)),
                vol.Optional("emoji"): cv.string,
            }
        ),
        _create_chore,
        SupportsResponse.NONE,
    ),
    "update_chore": (
        vol.Schema(
            {
                **BASE,
                vol.Required("chore_id"): cv.string,
                vol.Optional("summary"): cv.string,
                vol.Optional("description"): cv.string,
                vol.Optional("start"): cv.date,
                vol.Optional("start_time"): vol.Any(None, cv.time),
                vol.Optional("assignees"): STR_LIST,
                vol.Optional("reward_points"): vol.All(vol.Coerce(int), vol.Range(0, 1000)),
                vol.Optional("emoji"): cv.string,
                vol.Optional("apply_to"): APPLY_TO,
            }
        ),
        _update_chore,
        SupportsResponse.NONE,
    ),
    "complete_chore": (
        vol.Schema(
            {
                **BASE,
                vol.Required("chore_id"): cv.string,
                vol.Optional("assignee"): cv.string,
                vol.Optional("completed_on"): cv.date,
                vol.Optional("undo", default=False): cv.boolean,
            }
        ),
        _complete_chore,
        SupportsResponse.NONE,
    ),
    "delete_chore": (
        vol.Schema({**BASE, vol.Required("chore_id"): cv.string, vol.Optional("apply_to"): APPLY_TO}),
        _delete_chore,
        SupportsResponse.NONE,
    ),
    "create_list": (
        vol.Schema(
            {
                **BASE,
                vol.Required("name"): cv.string,
                vol.Optional("kind", default="to_do"): vol.In(["to_do", "shopping"]),
                vol.Optional("color"): cv.string,
            }
        ),
        _create_list,
        SupportsResponse.NONE,
    ),
    "delete_list": (
        vol.Schema({**BASE, vol.Required("list_entity_id"): cv.entity_id}),
        _delete_list,
        SupportsResponse.NONE,
    ),
    "create_reward": (
        vol.Schema(
            {
                **BASE,
                vol.Required("name"): cv.string,
                vol.Required("points"): vol.All(vol.Coerce(int), vol.Range(1, 10000)),
                vol.Required("assignees"): STR_LIST,
                vol.Optional("description"): cv.string,
                vol.Optional("emoji"): cv.string,
                vol.Optional("repeatable", default=False): cv.boolean,
            }
        ),
        _create_reward,
        SupportsResponse.NONE,
    ),
    "upload_media": (
        vol.Schema(
            {**BASE, vol.Required("file_path"): cv.string, vol.Optional("caption", default=""): cv.string}
        ),
        _upload_media,
        SupportsResponse.NONE,
    ),
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    for name, (schema, handler, response) in SERVICES.items():

        async def _handle(call: ServiceCall, _h=handler):
            return await _h(hass, call)

        hass.services.async_register(DOMAIN, name, _handle, schema=schema, supports_response=response)
