"""Skylight actions (services)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
import mimetypes
from pathlib import Path
from typing import Any

from homeassistant.components.file_upload import process_uploaded_file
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
from .calendar import ha_to_skylight, split_meal_id
from .chore_ids import split_chore_uid
from .const import (
    APPLY_TO_ALL,
    APPLY_TO_FUTURE,
    APPLY_TO_ONE,
    CALENDAR_DAYS_AHEAD,
    CALENDAR_DAYS_BACK,
    CONF_SIDEKICK_TIMEOUT,
    DEFAULT_SIDEKICK_TIMEOUT,
    DOMAIN,
    ENGINE_CREATE_RECIPE,
    ENGINE_MEAL_PLAN,
    ENGINE_RECIPE_IMPORTER,
    EVENT_SIDEKICK_DONE,
    MEALS_DAYS_AHEAD,
    MEALS_DAYS_BACK,
)
from .data import SkylightRuntime
from .models import (
    Chore,
    Event,
    ListItem,
    MealSitting,
    MealSlot,
    Member,
    Recipe,
    Reward,
    SourceCalendar,
    build_recipe_description,
    event_in_calendar,
    is_occurrence_id,
    parse_events,
    parse_meal_sittings,
    resolve_members,
)
from .sidekick import async_run_intent

ATTR_ENTRY = "config_entry_id"
APPLY_TO = vol.In([APPLY_TO_ONE, APPLY_TO_FUTURE, APPLY_TO_ALL])
MEDIA_EXTS = {"jpg", "jpeg", "png", "gif", "heic", "heif", "webp", "mp4", "mov", "m4v"}
PHOTO_EXTS = {"jpg", "jpeg", "png", "heic", "heif", "webp"}
MAX_CALENDAR_DAYS = 62
EVENT_TIMES = ("start_date_time", "end_date_time", "start_date", "end_date")
EVENT_TIMES_HELP = "Give start_date_time and end_date_time, or start_date and end_date for an all-day event"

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
    return _read_path(path, allowed)


def _read_path(path: Path, allowed: set[str]) -> tuple[bytes, str, str]:
    ext = path.suffix.lower().lstrip(".")
    if ext not in allowed:
        raise ServiceValidationError(f"Unsupported file type .{ext}")
    if not path.is_file():
        raise ServiceValidationError(f"{path} doesn't exist")
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return path.read_bytes(), "jpg" if ext == "jpeg" else ext, ctype


def _read_upload(hass: HomeAssistant, file_id: str, allowed: set[str]) -> tuple[bytes, str, str]:
    """Read (and discard) a file sent to Home Assistant's upload endpoint."""
    try:
        with process_uploaded_file(hass, file_id) as path:
            return _read_path(path, allowed)
    except ValueError as err:
        raise ServiceValidationError("That upload has expired; choose the photo again") from err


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


def _loaded(start: date, end: date, back: int, ahead: int) -> bool:
    """Whether [start, end) is inside the polled window.

    A day is trimmed from each side because the window moves at midnight, but
    the data only moves at the next refresh.
    """
    today = dt_util.now().date()
    return start > today - timedelta(days=back) and end <= today + timedelta(days=ahead - 1)


def _event_dict(ev: Event, sources: list[SourceCalendar]) -> dict[str, Any]:
    def wire(value: date | datetime) -> str:
        return (dt_util.as_local(value) if isinstance(value, datetime) else value).isoformat()

    source = next((s for s in sources if event_in_calendar(ev, s)), None)
    return {
        "id": ev.id,
        "summary": ev.summary,
        "emoji": ev.emoji,
        "start": wire(ev.start),
        "end": wire(ev.end),
        "all_day": ev.all_day,
        "description": ev.description,
        "location": ev.location,
        "recurring": ev.recurring,
        "assignee_ids": list(ev.category_ids),
        "calendar_id": source.id if source else None,
        "editable": ev.editable and not (source and source.read_only),
    }


def _overlaps(ev: Event, start: date, end: date) -> bool:
    """Whether any local day of the event is in [start, end)."""
    if isinstance(ev.start, datetime) and isinstance(ev.end, datetime):
        first = dt_util.as_local(ev.start).date()
        # Ending at exactly midnight doesn't use the next day.
        last = dt_util.as_local(ev.end - timedelta(microseconds=1)).date()
    else:
        first, last = ev.start, ev.end - timedelta(days=1)
    return first < end and max(first, last) >= start


async def _meals_between(rt: SkylightRuntime, start: date, end: date) -> list[dict[str, Any]]:
    data = rt.meals.data
    if data is None or not rt.meals.feature_enabled("meal_planning"):
        return []
    sittings: list[MealSitting] = data.sittings
    recipes = data.recipes
    if not _loaded(start, end, MEALS_DAYS_BACK, MEALS_DAYS_AHEAD):
        doc = await _guard(
            "load the meals",
            rt.api.get_meal_sittings(rt.frame_id, start.isoformat(), (end - timedelta(days=1)).isoformat()),
        )
        sittings, sideloaded = parse_meal_sittings(doc)
        recipes = {**sideloaded, **recipes}
    out = []
    for sitting in sittings:
        if sitting.draft:
            continue
        slot = data.slot(sitting.category_id)
        out.extend(
            {
                "id": f"{sitting.id}_{day}",
                "date": day,
                "slot": slot.name if slot else None,
                "name": sitting.title(recipes),
                "recipe_id": sitting.recipe_id,
                "note": sitting.note,
                "recurring": sitting.recurring,
            }
            for day in sitting.instances
            if start.isoformat() <= day < end.isoformat()
        )
    return out


async def _get_calendar(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    start: date = call.data.get("start_date") or dt_util.now().date()
    end: date = call.data.get("end_date") or start + timedelta(days=7)
    if not 0 < (end - start).days <= MAX_CALENDAR_DAYS:
        raise ServiceValidationError(f"Ask for between 1 and {MAX_CALENDAR_DAYS} days")
    data = rt.calendar.data
    sources = data.source_calendars if data else []
    if data and _loaded(start, end, CALENDAR_DAYS_BACK, CALENDAR_DAYS_AHEAD):
        events = data.events
    else:
        doc = await _guard(
            "load the calendar",
            rt.api.get_calendar_events(
                rt.frame_id, start.isoformat(), end.isoformat(), hass.config.time_zone
            ),
        )
        events = parse_events(doc)
    members = rt.family.data.members if rt.family.data else []
    return {
        "members": [{"id": m.id, "name": m.name, "color": m.color} for m in members],
        "calendars": [
            {"id": s.id, "name": s.name, "accepts_new_events": s.accepts_new_events} for s in sources
        ],
        "meal_slots": _slot_names(rt),
        "events": [_event_dict(e, sources) for e in events if _overlaps(e, start, end)],
        "meals": await _meals_between(rt, start, end) if call.data["include_meals"] else [],
    }


def _find_calendar(sources: list[SourceCalendar], ref: str) -> SourceCalendar:
    key = ref.strip().casefold()
    usable = [s for s in sources if s.accepts_new_events]
    matches = [s for s in usable if s.id == ref] or [s for s in usable if s.name.casefold() == key]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise ServiceValidationError(f"Several calendars are named '{ref}'; use its id")
    valid = ", ".join(s.name for s in usable) or "none"
    raise ServiceValidationError(f"Can't add events to calendar '{ref}'. Valid: {valid}")


def _event_times(d: dict[str, Any]) -> dict[str, Any]:
    """The start and end as Home Assistant event fields, or nothing if neither is given."""
    given = {k for k in EVENT_TIMES if k in d}
    if not given:
        return {}
    if given == {"start_date_time", "end_date_time"}:
        tz = dt_util.get_default_time_zone()
        start, end = (
            v if v.tzinfo else v.replace(tzinfo=tz) for v in (d["start_date_time"], d["end_date_time"])
        )
    elif given == {"start_date", "end_date"}:
        start, end = d["start_date"], d["end_date"]
    else:
        raise ServiceValidationError(EVENT_TIMES_HELP)
    if end <= start:
        raise ServiceValidationError("The event has to end after it starts")
    return {"dtstart": start, "dtend": end}


async def _create_event(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    d = call.data
    times = _event_times(d)
    if not times:
        raise ServiceValidationError(EVENT_TIMES_HELP)
    fields: dict[str, Any] = {"summary": d["summary"], **times}
    fields.update({k: d[k] for k in ("description", "location", "rrule") if d.get(k)})
    body = ha_to_skylight(fields)
    body["timezone"] = hass.config.time_zone
    if d.get("assignees"):
        body["category_ids"] = _members(rt, d["assignees"])
    if d.get("calendar"):
        source = _find_calendar(rt.calendar.data.source_calendars if rt.calendar.data else [], d["calendar"])
        body["calendar_id"] = source.source_id
        body["calendar_account_id"] = source.account_id
    resp = await _guard("create the event", rt.api.create_calendar_event(rt.frame_id, body))
    # Not async_request_refresh: its cooldown could let the card reload old data.
    await rt.calendar.async_refresh()
    created = (resp or {}).get("data")
    return {"event_id": str(created["id"]) if isinstance(created, dict) and created.get("id") else None}


def _event_repeats(rt: SkylightRuntime, event_id: str) -> bool:
    # The calendar card can show events outside the polled window, so the event
    # might not be loaded. Its id still says whether it's a repeating event.
    data = rt.calendar.data
    event = next((e for e in (data.events if data else []) if e.id == event_id), None)
    return event.recurring if event else is_occurrence_id(event_id)


async def _update_event(hass: HomeAssistant, call: ServiceCall) -> None:
    """Change the given fields of an event and leave the rest alone.

    Unverified: the request follows Skylight's web app and hasn't been seen
    working live. That includes Skylight keeping the fields left out, and how it
    moves a series when ``apply_to`` is "future" or "all" and the times change.
    """
    rt = _entry_runtime(hass, call)
    d = call.data
    event_id = d["event_id"]
    fields = _event_times(d)
    fields.update({k: d[k] for k in ("summary", "description", "location", "rrule") if k in d})
    body = ha_to_skylight(fields)
    if "assignees" in d:
        body["category_ids"] = _members(rt, d["assignees"])
    if not body:
        raise ServiceValidationError("Give at least one thing to change")
    apply_to = d.get("apply_to") or (APPLY_TO_ONE if _event_repeats(rt, event_id) else None)
    if "rrule" in d and apply_to == APPLY_TO_ONE:
        raise ServiceValidationError("To change how an event repeats, set apply_to to future or all")
    body["timezone"] = hass.config.time_zone
    await _guard("update the event", rt.api.update_calendar_event(rt.frame_id, event_id, body, apply_to))
    # Not async_request_refresh: its cooldown could let the card reload old data.
    await rt.calendar.async_refresh()


async def _delete_event(hass: HomeAssistant, call: ServiceCall) -> None:
    """Delete an event. ``delete_calendar_event`` says what's unverified."""
    rt = _entry_runtime(hass, call)
    event_id = call.data["event_id"]
    # Unless told otherwise, delete as little as possible.
    apply_to = call.data.get("apply_to", APPLY_TO_ONE) if _event_repeats(rt, event_id) else None
    await _guard("delete the event", rt.api.delete_calendar_event(rt.frame_id, event_id, apply_to))
    # Not async_request_refresh: its cooldown could let the card reload old data.
    await rt.calendar.async_refresh()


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


def _slot_names(rt: SkylightRuntime) -> list[str]:
    return [s.name for s in rt.meals.data.slots if s.enabled] if rt.meals.data else []


async def _list_recipes(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    rt = _entry_runtime(hass, call)
    data = rt.meals.data
    recipes = data.recipes.values() if data else []
    return {
        "recipes": [_recipe_dict(r, rt) for r in sorted(recipes, key=lambda r: r.summary.casefold())],
        "meal_slots": _slot_names(rt),
        "sidekick_available": data.sidekick_available if data else None,
    }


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
    # Not async_request_refresh: its cooldown could let the card reload old data.
    await rt.meals.async_refresh()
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
    # Not async_request_refresh: its cooldown could let the card reload old data.
    await rt.meals.async_refresh()


async def _delete_recipe(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    recipe = _recipe(rt, call.data["recipe"])
    await _guard(
        "delete the recipe",
        rt.api.delete_recipe(rt.frame_id, recipe.id, call.data.get("include_planned_meals", False)),
    )
    # Not async_request_refresh: its cooldown could let the card reload old data.
    await rt.meals.async_refresh()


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
    # Not async_request_refresh: its cooldown could let the cards reload old data.
    await rt.meals.async_refresh()


async def _find_sitting(rt: SkylightRuntime, sitting_id: str, day: str) -> MealSitting:
    data = rt.meals.data
    sittings = data.sittings if data else []
    if all(s.id != sitting_id for s in sittings):
        # The calendar card can show meals outside the polled window. Unlike an
        # event's, a meal's id doesn't say whether it repeats, so look it up.
        sittings, _ = parse_meal_sittings(
            await _guard("load the meal", rt.api.get_meal_sittings(rt.frame_id, day, day))
        )
    sitting = next((s for s in sittings if s.id == sitting_id), None)
    if sitting is None:
        raise ServiceValidationError(f"There's no planned meal with the id {sitting_id}_{day}")
    return sitting


async def _update_meal(hass: HomeAssistant, call: ServiceCall) -> None:
    """Change the given fields of a planned meal and leave the rest alone.

    Unverified: the request follows Skylight's web app and hasn't been seen
    working live. That includes Skylight keeping the fields left out.
    """
    rt = _entry_runtime(hass, call)
    d = call.data
    sitting_id, day = split_meal_id(d["meal_id"])
    body: dict[str, Any] = {}
    if "date" in d:
        body["date"] = d["date"].isoformat()
    if "meal_slot" in d:
        body["meal_category_id"] = _slot(rt, d["meal_slot"]).id
    # A meal has a recipe or a name, so setting one clears the other.
    if "recipe" in d:
        body.update(meal_recipe_id=_recipe(rt, d["recipe"]).id, summary="")
    elif "name" in d:
        body.update(meal_recipe_id=None, summary=d["name"])
    if "note" in d:
        body["note"] = d["note"]
    if not body:
        raise ServiceValidationError("Give at least one thing to change")
    sitting = await _find_sitting(rt, sitting_id, day)
    apply_to = d.get("apply_to") or (APPLY_TO_ONE if sitting.recurring else None)
    if "date" in body and apply_to in (APPLY_TO_FUTURE, APPLY_TO_ALL):
        # How Skylight would move the other meals isn't known, so don't risk losing any.
        raise ServiceValidationError("To move a repeating meal to another day, set apply_to to one")
    await _guard("update the meal", rt.api.update_meal_sitting(rt.frame_id, sitting_id, day, body, apply_to))
    # Not async_request_refresh: its cooldown could let the cards reload old data.
    await rt.meals.async_refresh()


async def _run_sidekick(
    hass: HomeAssistant,
    call: ServiceCall,
    rt: SkylightRuntime,
    body: dict[str, Any],
    attachment: tuple[bytes, str] | None = None,
) -> ServiceResponse:
    try:
        result = await _guard(
            "run Sidekick",
            async_run_intent(rt.api, rt.frame_id, body, timeout=_timeout(hass, call), attachment=attachment),
        )
    except ValueError as err:  # Skylight's answer had no job id or upload URL
        raise HomeAssistantError(f"Skylight couldn't run Sidekick: {err}") from err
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
    if ("file_path" in call.data) == ("upload_id" in call.data):
        raise ServiceValidationError("Give either file_path or upload_id")
    if "upload_id" in call.data:
        read, ref = _read_upload, call.data["upload_id"]
    else:
        read, ref = _read_file, call.data["file_path"]
    data, ext, ctype = await hass.async_add_executor_job(read, hass, ref, PHOTO_EXTS)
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


async def _get_chores(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Return what's already loaded, without sending a request to Skylight."""
    rt = _entry_runtime(hass, call)
    data = rt.family.data
    points = (data.points if data else None) or {}

    def member_dict(m: Member) -> dict[str, Any]:
        stars = points.get(m.id)
        return {
            "id": m.id,
            "name": m.name,
            "color": m.color,
            "stars": stars.current if stars else None,
            "lifetime_stars": stars.lifetime if stars else None,
        }

    def chore_dict(c: Chore) -> dict[str, Any]:
        return {
            "id": c.id,
            "summary": c.summary,
            "description": c.description,
            "emoji": c.emoji,
            "stars": c.reward_points,
            "complete": c.complete,
            "date": c.start,
            "time": c.start_time[:5] if c.start_time else None,
            "assignee_id": c.assignee_id,
            "up_for_grabs": c.up_for_grabs,
            "routine": c.routine,
            "recurring": c.recurring,
        }

    def reward_dict(r: Reward) -> dict[str, Any]:
        return {
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "emoji": r.emoji,
            "points": r.points,
            "member_id": r.member_id,
            "repeatable": r.respawn,
            "redeemed_at": r.redeemed_at,
        }

    # None, rather than an empty list, means they're turned off or didn't load.
    chores, rewards = (data.chores, data.rewards) if data else (None, None)
    return {
        "members": [member_dict(m) for m in (data.members if data else [])],
        "chores": None if chores is None else [chore_dict(c) for c in chores],
        "rewards": None if rewards is None else [reward_dict(r) for r in rewards],
    }


def _chore_repeats(rt: SkylightRuntime, chore_id: str) -> bool | None:
    """None if there's no telling: it isn't loaded, and its id has no date."""
    uid = split_chore_uid(chore_id)
    chores = (rt.family.data.chores if rt.family.data else None) or []
    chore = next((c for c in chores if split_chore_uid(c.id).series == uid.series), None)
    if chore:
        return chore.recurring
    return True if uid.instance_date else None


async def _create_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    d = call.data
    ids = _members(rt, d.get("assignees", []))
    up = d.get("up_for_grabs", not ids)
    if not ids and not up:
        raise ServiceValidationError("Give assignees, or set up_for_grabs")
    if bool(d.get("renewal_interval")) != bool(d.get("renewal_unit")):
        raise ServiceValidationError("renewal_interval and renewal_unit go together")
    await _guard(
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
            reward_points=d.get("reward_points"),
            emoji=d.get("emoji"),
        ),
    )
    # Not async_request_refresh: its cooldown could let the card reload old data.
    # The same goes for the other chore and reward actions.
    await rt.family.async_refresh()


async def _update_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    """Change the given fields of a chore and leave the rest alone.

    Unverified: changing only some of a repeating chore, and assigning a chore
    that was up for grabs.
    """
    rt = _entry_runtime(hass, call)
    d = call.data
    body: dict[str, Any] = {k: d[k] for k in ("summary", "description", "reward_points") if k in d}
    if "emoji" in d:
        body["emoji_icon"] = d["emoji"] or None
    if "start" in d:
        body["start"] = d["start"].isoformat()
    if "start_time" in d:
        body["start_time"] = d["start_time"].strftime("%H:%M") if d["start_time"] else None
    ids = _members(rt, d["assignees"]) if "assignees" in d else None
    if "up_for_grabs" in d:
        body["up_for_grabs"] = d["up_for_grabs"]
        if d["up_for_grabs"]:
            if ids:
                raise ServiceValidationError("Give assignees or turn on up_for_grabs, not both")
            # Skylight ignores up_for_grabs unless the assignee is cleared too.
            body["category_id"] = None
            ids = None
        elif not ids:
            raise ServiceValidationError("Give assignees to turn off up_for_grabs")
    if not body and ids is None:
        raise ServiceValidationError("Nothing to change")
    apply_to = d.get("apply_to") if _chore_repeats(rt, d["chore_id"]) is not False else None
    # Without apply_to, the series id changes the whole series.
    chore_id = d["chore_id"] if apply_to else split_chore_uid(d["chore_id"]).series
    await _guard(
        "update the chore",
        rt.api.update_chore(rt.frame_id, chore_id, body, apply_to=apply_to, category_ids=ids),
    )
    await rt.family.async_refresh()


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
    await rt.family.async_refresh()


async def _delete_chore(hass: HomeAssistant, call: ServiceCall) -> None:
    """Delete a chore. Deleting only some of a repeating one is unverified."""
    rt = _entry_runtime(hass, call)
    chore_id = call.data["chore_id"]
    apply_to = call.data.get("apply_to")
    repeats = _chore_repeats(rt, chore_id)
    if repeats is not None:
        apply_to = (apply_to or APPLY_TO_ALL) if repeats else None
    await _guard("delete the chore", rt.api.delete_chore(rt.frame_id, chore_id, apply_to))
    await rt.family.async_refresh()


async def _create_list(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    await _guard(
        "create the list",
        rt.api.create_list(
            rt.frame_id, call.data["name"], call.data.get("kind", "to_do"), call.data.get("color")
        ),
    )
    await rt.lists.async_request_refresh()


async def _get_lists(hass: HomeAssistant, call: ServiceCall) -> ServiceResponse:
    """Return what's already loaded, without sending a request to Skylight."""
    rt = _entry_runtime(hass, call)
    reg = er.async_get(hass)

    def item_dict(i: ListItem) -> dict[str, Any]:
        return {"id": i.id, "label": i.label, "completed": i.completed, "section": i.section}

    return {
        "lists": [
            {
                "id": lst.id,
                "name": lst.name,
                "kind": lst.kind,
                "color": lst.color,
                "default_grocery": lst.default_grocery,
                # None until Home Assistant has added the list's entity.
                "entity_id": reg.async_get_entity_id("todo", DOMAIN, f"{rt.frame_id}_list_{lst.id}"),
                "items": [item_dict(i) for i in lst.items],
            }
            for lst in (rt.lists.data or {}).values()
        ]
    }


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
    await rt.family.async_refresh()


async def _update_reward(hass: HomeAssistant, call: ServiceCall) -> None:
    """Change the given fields of a reward and leave the rest alone.

    Unverified: the request follows Skylight's web app and hasn't been seen
    working live. That includes Skylight keeping the fields left out.
    """
    rt = _entry_runtime(hass, call)
    d = call.data
    body: dict[str, Any] = {k: d[k] for k in ("name", "description") if k in d}
    if "points" in d:
        body["point_value"] = d["points"]
    if "repeatable" in d:
        body["respawn_on_redemption"] = d["repeatable"]
    if "emoji" in d:
        body["emoji_icon"] = d["emoji"] or None
    if not body:
        raise ServiceValidationError("Give at least one thing to change")
    await _guard("update the reward", rt.api.update_reward(rt.frame_id, d["reward_id"], body))
    await rt.family.async_refresh()


async def _redeem_reward(hass: HomeAssistant, call: ServiceCall) -> None:
    """Spend stars on a reward, or undo it. Unverified on a real frame."""
    rt = _entry_runtime(hass, call)
    reward_id = call.data["reward_id"]
    if call.data["undo"]:
        await _guard("undo redeeming the reward", rt.api.unredeem_reward(rt.frame_id, reward_id))
    else:
        await _guard("redeem the reward", rt.api.redeem_reward(rt.frame_id, reward_id))
    await rt.family.async_refresh()


async def _delete_reward(hass: HomeAssistant, call: ServiceCall) -> None:
    """Delete a reward. Unverified on a real frame."""
    rt = _entry_runtime(hass, call)
    await _guard("delete the reward", rt.api.delete_reward(rt.frame_id, call.data["reward_id"]))
    await rt.family.async_refresh()


async def _upload_media(hass: HomeAssistant, call: ServiceCall) -> None:
    rt = _entry_runtime(hass, call)
    data, ext, ctype = await hass.async_add_executor_job(_read_file, hass, call.data["file_path"], MEDIA_EXTS)
    await _guard(
        "upload the file",
        rt.api.upload_media([rt.frame_id], data, ext, ctype, call.data.get("caption", "")),
    )
    await rt.photos.async_request_refresh()


SERVICES: dict[str, tuple[vol.Schema, Callable, SupportsResponse]] = {
    "get_calendar": (
        vol.Schema(
            {
                **BASE,
                vol.Optional("start_date"): cv.date,
                vol.Optional("end_date"): cv.date,
                vol.Optional("include_meals", default=True): cv.boolean,
            }
        ),
        _get_calendar,
        SupportsResponse.ONLY,
    ),
    "create_event": (
        vol.Schema(
            {
                **BASE,
                vol.Required("summary"): vol.All(cv.string, vol.Length(min=1)),
                vol.Optional("start_date_time"): cv.datetime,
                vol.Optional("end_date_time"): cv.datetime,
                vol.Optional("start_date"): cv.date,
                vol.Optional("end_date"): cv.date,
                vol.Optional("assignees"): STR_LIST,
                vol.Optional("calendar"): cv.string,
                vol.Optional("location"): cv.string,
                vol.Optional("description"): cv.string,
                vol.Optional("rrule"): cv.string,
            }
        ),
        _create_event,
        SupportsResponse.OPTIONAL,
    ),
    "update_event": (
        vol.Schema(
            {
                **BASE,
                vol.Required("event_id"): cv.string,
                vol.Optional("summary"): vol.All(cv.string, vol.Length(min=1)),
                vol.Optional("start_date_time"): cv.datetime,
                vol.Optional("end_date_time"): cv.datetime,
                vol.Optional("start_date"): cv.date,
                vol.Optional("end_date"): cv.date,
                vol.Optional("assignees"): STR_LIST,
                vol.Optional("location"): cv.string,
                vol.Optional("description"): cv.string,
                vol.Optional("rrule"): cv.string,
                vol.Optional("apply_to"): APPLY_TO,
            }
        ),
        _update_event,
        SupportsResponse.NONE,
    ),
    "delete_event": (
        vol.Schema({**BASE, vol.Required("event_id"): cv.string, vol.Optional("apply_to"): APPLY_TO}),
        _delete_event,
        SupportsResponse.NONE,
    ),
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
    "update_meal": (
        vol.Schema(
            {
                **BASE,
                vol.Required("meal_id"): cv.string,
                vol.Optional("date"): cv.date,
                vol.Optional("meal_slot"): cv.string,
                vol.Exclusive("recipe", "meal"): cv.string,
                vol.Exclusive("name", "meal"): vol.All(cv.string, vol.Length(min=1)),
                vol.Optional("note"): cv.string,
                vol.Optional("apply_to"): APPLY_TO,
            }
        ),
        _update_meal,
        SupportsResponse.NONE,
    ),
    "import_recipe_from_url": (
        vol.Schema({**BASE, vol.Required("url"): cv.url, vol.Optional("meal_slot"): cv.string}),
        _import_recipe_url,
        SupportsResponse.OPTIONAL,
    ),
    "import_recipe_from_photo": (
        vol.Schema(
            {
                **BASE,
                vol.Optional("file_path"): cv.string,
                vol.Optional("upload_id"): cv.string,
                vol.Optional("meal_slot"): cv.string,
            }
        ),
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
    "get_chores": (vol.Schema(BASE), _get_chores, SupportsResponse.ONLY),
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
                vol.Optional("up_for_grabs"): cv.boolean,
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
    "get_lists": (vol.Schema(BASE), _get_lists, SupportsResponse.ONLY),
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
    "update_reward": (
        vol.Schema(
            {
                **BASE,
                vol.Required("reward_id"): cv.string,
                vol.Optional("name"): vol.All(cv.string, vol.Length(min=1)),
                vol.Optional("points"): vol.All(vol.Coerce(int), vol.Range(1, 10000)),
                vol.Optional("description"): cv.string,
                vol.Optional("emoji"): cv.string,
                vol.Optional("repeatable"): cv.boolean,
            }
        ),
        _update_reward,
        SupportsResponse.NONE,
    ),
    "redeem_reward": (
        vol.Schema(
            {**BASE, vol.Required("reward_id"): cv.string, vol.Optional("undo", default=False): cv.boolean}
        ),
        _redeem_reward,
        SupportsResponse.NONE,
    ),
    "delete_reward": (
        vol.Schema({**BASE, vol.Required("reward_id"): cv.string}),
        _delete_reward,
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
