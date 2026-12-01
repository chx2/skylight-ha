"""Skylight actions."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest

from custom_components.skylight.const import DOMAIN, EVENT_SIDEKICK_DONE

from . import payloads as p
from .conftest import calls


async def _call(hass: HomeAssistant, service: str, data: dict, response: bool = False):
    return await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=response)


async def test_set_event_assignees_recurring(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/7002-1767018600", json={})
    await _call(hass, "set_event_assignees", {"event_id": "7002-1767018600", "assignees": ["alex", "Sam"]})
    body = calls(aioclient_mock, "PUT", "/calendar_events/7002-1767018600")[0][2]
    assert body["category_ids"] == [p.ALEX, p.SAM] and body["apply_to"] == "all"


async def test_set_event_assignees_errors(hass: HomeAssistant, setup_integration) -> None:
    with pytest.raises(ServiceValidationError, match="Valid: Alex, Sam"):
        await _call(hass, "set_event_assignees", {"event_id": "7001", "assignees": ["Nobody"]})
    with pytest.raises(ServiceValidationError, match="isn't loaded"):
        await _call(hass, "set_event_assignees", {"event_id": "nope", "assignees": ["Alex"]})


async def test_list_recipes(hass: HomeAssistant, setup_integration) -> None:
    resp = await _call(hass, "list_recipes", {}, response=True)
    tacos = next(r for r in resp["recipes"] if r["name"] == "Tacos")
    assert tacos["meal_slot"] == "Dinner" and tacos["instructions"][0] == "Brown the beef."


async def test_create_recipe_composes_description(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/meals/recipes", json={"data": {"id": "777"}})
    resp = await _call(
        hass,
        "create_recipe",
        {
            "name": "Pancakes",
            "ingredients": ["Flour", "Milk"],
            "instructions": ["Mix", "Fry"],
            "meal_slot": "breakfast",
        },
        response=True,
    )
    assert resp == {"recipe_id": "777"}
    body = calls(aioclient_mock, "POST", "/meals/recipes")[0][2]
    assert body["description"] == "Ingredients:\n- Flour\n- Milk\n\nInstructions:\n1. Mix\n2. Fry"
    assert body["meal_category_id"] == p.BREAKFAST


async def test_update_recipe_keeps_other_section(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.patch(f"{p.FRAME}/meals/recipes/{p.RECIPE_TACOS}", json={})
    await _call(hass, "update_recipe", {"recipe": "tacos", "ingredients": ["Chicken", "Tortillas"]})
    body = calls(aioclient_mock, "PATCH", f"/meals/recipes/{p.RECIPE_TACOS}")[0][2]
    assert "- Chicken" in body["description"] and "1. Brown the beef." in body["description"]
    assert body["summary"] == "Tacos"


async def test_unknown_recipe(hass: HomeAssistant, setup_integration) -> None:
    with pytest.raises(ServiceValidationError, match="No recipe"):
        await _call(hass, "delete_recipe", {"recipe": "Lasagne"})


async def test_add_to_default_grocery(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    path = f"/meals/recipes/{p.RECIPE_TACOS}/add_to_grocery_list"
    aioclient_mock.post(f"{p.FRAME}{path}", json={})
    await _call(hass, "add_recipe_to_grocery_list", {"recipe": "Tacos"})
    assert calls(aioclient_mock, "POST", path)


async def test_add_selected_ingredients_to_a_list(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/lists/L1/list_items", json={})
    resp = await _call(
        hass,
        "add_recipe_to_grocery_list",
        {"recipe": "Tacos", "list_entity_id": "todo.family_grocery", "only": ["tortilla", "SALSA"]},
        response=True,
    )
    assert resp["added"] == ["8 tortillas", "Salsa"]
    assert [c[2]["label"] for c in calls(aioclient_mock, "POST", "/lists/L1/list_items")] == [
        "8 tortillas",
        "Salsa",
    ]


async def test_add_to_non_skylight_list_rejected(hass: HomeAssistant, setup_integration) -> None:
    with pytest.raises(ServiceValidationError):
        await _call(
            hass,
            "add_recipe_to_grocery_list",
            {"recipe": "Tacos", "list_entity_id": "todo.family_recipe_box"},
        )


async def test_plan_meal(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/meals/sittings", json={})
    await _call(
        hass,
        "plan_meal",
        {"date": "2026-12-04", "meal_slot": "Dinner", "recipe": "Tacos", "assignees": ["Sam"]},
    )
    body = calls(aioclient_mock, "POST", "/meals/sittings")[0][2]
    assert body == {
        "date": "2026-12-04",
        "meal_category_id": p.DINNER,
        "add_to_grocery_list": False,
        "meal_recipe_id": p.RECIPE_TACOS,
        "profile_ids": [p.SAM],
        "summary": "",
    }
    with pytest.raises(ServiceValidationError, match="Valid: Breakfast, Lunch, Dinner"):
        await _call(hass, "plan_meal", {"date": "2026-12-04", "meal_slot": "Brunch", "name": "Eggs"})
    with pytest.raises(ServiceValidationError, match="recipe or a name"):
        await _call(hass, "plan_meal", {"date": "2026-12-04", "meal_slot": "Dinner"})


async def test_import_recipe_from_url(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(
        f"{p.FRAME}/auto_creation_intents", json={"data": {"id": "55", "attributes": {"status": "completed"}}}
    )
    aioclient_mock.get(
        f"{p.FRAME}/auto_creation_intents/55/created_items",
        json={"data": [{"id": "900", "type": "meal_recipe", "attributes": {"summary": "Pho"}}]},
    )
    fired = []
    hass.bus.async_listen(EVENT_SIDEKICK_DONE, fired.append)
    resp = await _call(
        hass,
        "import_recipe_from_url",
        {"url": "https://example.com/pho", "meal_slot": "Dinner"},
        response=True,
    )
    await hass.async_block_till_done()
    body = calls(aioclient_mock, "POST", "/auto_creation_intents")[0][2]
    assert body["engine"] == "recipe_importer" and body["content_url"] == "https://example.com/pho"
    assert body["meal_category_id"] == p.DINNER and body["draft_first"] is False
    assert resp["status"] == "completed" and resp["created_items"][0]["summary"] == "Pho"
    assert fired and fired[0].data["intent_id"] == "55"


async def test_sidekick_failure_raises(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(
        f"{p.FRAME}/auto_creation_intents",
        json={"data": {"id": "56", "attributes": {"status": "failed", "error": "Not a recipe"}}},
    )
    with pytest.raises(HomeAssistantError, match="Not a recipe"):
        await _call(hass, "import_recipe_from_url", {"url": "https://example.com/x"}, response=True)


async def test_generate_meal_plan_dates(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(
        f"{p.FRAME}/auto_creation_intents", json={"data": {"id": "57", "attributes": {"status": "completed"}}}
    )
    aioclient_mock.get(f"{p.FRAME}/auto_creation_intents/57/created_items", json={"data": []})
    await _call(
        hass,
        "generate_meal_plan",
        {"meal_slot": "Dinner", "start_date": "2026-12-01", "days": 3, "servings": 4},
        response=True,
    )
    body = calls(aioclient_mock, "POST", "/auto_creation_intents")[0][2]
    assert body["engine"] == "meal_sittings_generator"
    assert body["engine_inputs"]["meal_sitting_dates"] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert body["engine_inputs"]["meal_mouths_to_feed"] == 4


async def test_create_chore_with_reward(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/chores/create_multiple", json={"data": [{"id": "880"}, {"id": "881"}]})
    await _call(
        hass,
        "create_chore",
        {
            "summary": "Bins",
            "assignees": ["Alex", "Sam"],
            "start": "2026-12-05",
            "start_time": "17:30",
            "reward_points": 3,
            "emoji": "🗑️",
            "rrule": "FREQ=WEEKLY",
        },
    )
    body = calls(aioclient_mock, "POST", "/chores/create_multiple")[0][2]
    assert body["category_ids"] == [p.ALEX, p.SAM] and body["start_time"] == "17:30"
    assert body["reward_points"] == 3 and body["emoji_icon"] == "🗑️"
    assert body["recurrence_set"] == ["RRULE:FREQ=WEEKLY"]
    # Stars and emoji go with the chore, so there's nothing to change afterwards.
    assert not [c for c in aioclient_mock.mock_calls if c[0].upper() == "PUT"]


async def test_update_chore_reassigns(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    # The whole id says which occurrence to change.
    chore = "801-2026-11-27-1400"
    aioclient_mock.put(f"{p.FRAME}/chores/{chore}", json={})
    await _call(hass, "update_chore", {"chore_id": chore, "assignees": ["Alex"], "apply_to": "future"})
    body = calls(aioclient_mock, "PUT", f"/chores/{chore}")[0][2]
    assert body == {"apply_to": "future", "category_ids": [p.ALEX]}


async def test_complete_chore_occurrence(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.put(f"{p.FRAME}/chores/801/completions", json={})
    await _call(
        hass,
        "complete_chore",
        {"chore_id": "801-2026-11-27-1400", "assignee": "Sam", "completed_on": "2026-11-27"},
    )
    body = calls(aioclient_mock, "PUT", "/chores/801/completions")[0][2]
    assert body["instance_date"] == "2026-11-27" and body["instance_time"] == "14:00"
    assert body["category_id"] == p.SAM


async def test_create_reward_and_list(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/rewards", json={})
    aioclient_mock.post(f"{p.FRAME}/lists", json={})
    await _call(
        hass, "create_reward", {"name": "Zoo", "points": 50, "assignees": ["Alex", "Sam"], "repeatable": True}
    )
    body = calls(aioclient_mock, "POST", "/rewards")[0][2]
    assert body["category_ids"] == [p.ALEX, p.SAM] and body["respawn_on_redemption"] is True
    await _call(hass, "create_list", {"name": "Hardware", "kind": "shopping"})
    assert calls(aioclient_mock, "POST", "/lists")[0][2] == {"label": "Hardware", "kind": "shopping"}


async def test_upload_media_requires_allowed_path(hass: HomeAssistant, setup_integration) -> None:
    with pytest.raises(ServiceValidationError, match="allowlist"):
        await _call(hass, "upload_media", {"file_path": "/etc/passwd.jpg"})


async def test_buttons_use_selected_recipe(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    path = f"/meals/recipes/{p.RECIPE_BAGELS}/add_to_grocery_list"
    aioclient_mock.post(f"{p.FRAME}{path}", json={})
    aioclient_mock.post(f"{p.FRAME}/meals/sittings", json={})
    with pytest.raises(ServiceValidationError, match="Pick a recipe"):
        await hass.services.async_call(
            "button",
            "press",
            target={"entity_id": "button.family_add_ingredients_to_grocery_list"},
            blocking=True,
        )
    await hass.services.async_call(
        "select",
        "select_option",
        {"option": "Bagels"},
        target={"entity_id": "select.family_recipe"},
        blocking=True,
    )
    await hass.services.async_call(
        "select",
        "select_option",
        {"option": "Breakfast"},
        target={"entity_id": "select.family_meal_slot"},
        blocking=True,
    )
    assert hass.states.get("select.family_recipe").attributes["ingredients"] == ["Bagels", "Cream cheese"]
    await hass.services.async_call(
        "button",
        "press",
        target={"entity_id": "button.family_add_ingredients_to_grocery_list"},
        blocking=True,
    )
    await hass.services.async_call(
        "button", "press", target={"entity_id": "button.family_plan_recipe_for_today"}, blocking=True
    )
    assert calls(aioclient_mock, "POST", path)
    assert calls(aioclient_mock, "POST", "/meals/sittings")[0][2]["meal_category_id"] == p.BREAKFAST


async def test_device_controls(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.patch(f"{p.FRAME}/devices/D1", json={})
    await hass.services.async_call(
        "number", "set_value", {"value": 120}, target={"entity_id": "number.family_brightness"}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_off", target={"entity_id": "switch.family_sleep_mode"}, blocking=True
    )
    await hass.services.async_call(
        "time",
        "set_value",
        {"time": "21:15:00"},
        target={"entity_id": "time.family_sleeps_at"},
        blocking=True,
    )
    bodies = [c[2] for c in calls(aioclient_mock, "PATCH", "/devices/D1")]
    assert bodies == [{"brightness": 120}, {"sleep_mode_on": False}, {"sleeps_at": "21:15"}]
