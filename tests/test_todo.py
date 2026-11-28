"""To-do lists: recipes, chores, rewards, lists, Task Box."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
import pytest

from custom_components.skylight.todo import parse_reward_summary

from . import payloads as p
from .conftest import calls


async def _items(hass: HomeAssistant, entity_id: str) -> list[dict]:
    resp = await hass.services.async_call(
        "todo", "get_items", target={"entity_id": entity_id}, blocking=True, return_response=True
    )
    return resp[entity_id]["items"]


async def _todo(hass: HomeAssistant, service: str, entity_id: str, **data) -> None:
    await hass.services.async_call("todo", service, data, target={"entity_id": entity_id}, blocking=True)


async def test_recipe_box_lists_recipes(hass: HomeAssistant, setup_integration) -> None:
    items = await _items(hass, "todo.family_recipe_box")
    assert [i["summary"] for i in items] == ["Bagels", "Tacos"]
    assert "8 tortillas" in items[1]["description"]


async def test_ticking_recipe_adds_to_grocery(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    path = f"/meals/recipes/{p.RECIPE_TACOS}/add_to_grocery_list"
    aioclient_mock.post(f"{p.FRAME}{path}", json={})
    await _todo(hass, "update_item", "todo.family_recipe_box", item="Tacos", status="completed")
    assert len(calls(aioclient_mock, "POST", path)) == 1
    tacos = next(i for i in await _items(hass, "todo.family_recipe_box") if i["summary"] == "Tacos")
    assert tacos["status"] == "needs_action"
    # The grocery list is refreshed straight away.
    assert len(calls(aioclient_mock, "GET", "/lists")) >= 2


async def test_create_and_edit_recipe(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/meals/recipes", json={})
    aioclient_mock.patch(f"{p.FRAME}/meals/recipes/{p.RECIPE_BAGELS}", json={})
    await _todo(hass, "add_item", "todo.family_recipe_box", item="Soup", description="Ingredients:\n- Water")
    assert calls(aioclient_mock, "POST", "/meals/recipes")[0][2]["summary"] == "Soup"
    await _todo(hass, "update_item", "todo.family_recipe_box", item="Bagels", rename="Everything bagels")
    body = calls(aioclient_mock, "PATCH", f"/meals/recipes/{p.RECIPE_BAGELS}")[0][2]
    assert body["summary"] == "Everything bagels"
    assert body["description"].startswith("Ingredients:") and body["meal_category_id"] == p.BREAKFAST


async def test_delete_recipe(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.delete(f"{p.FRAME}/meals/recipes/{p.RECIPE_TACOS}", json={})
    await _todo(hass, "remove_item", "todo.family_recipe_box", item=["Tacos"])
    assert calls(aioclient_mock, "DELETE", f"/meals/recipes/{p.RECIPE_TACOS}")


async def test_complete_member_chore_credits_member(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/chores/800/completions", json={})
    items = await _items(hass, "todo.family_alex_chores")
    assert items[0]["summary"] == "🐱 Feed cat (⭐2)"
    await _todo(hass, "update_item", "todo.family_alex_chores", item="800", status="completed")
    body = calls(aioclient_mock, "PUT", "/chores/800/completions")[0][2]
    assert body["status"] == "complete" and body["category_id"] == p.ALEX
    assert "instance_date" not in body
    assert not calls(aioclient_mock, "PUT", "/chores/800")


async def test_rename_chore_keeps_emoji_and_stars_out(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/chores/800", json={})
    await _todo(hass, "update_item", "todo.family_alex_chores", item="800", rename="🐱 Feed the cat (⭐2)")
    assert calls(aioclient_mock, "PUT", "/chores/800")[0][2] == {"summary": "Feed the cat"}


async def test_add_chore_with_time(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/chores/create_multiple", json={})
    await _todo(
        hass, "add_item", "todo.family_alex_chores", item="Walk dog", due_datetime="2026-12-01 08:30:00"
    )
    body = calls(aioclient_mock, "POST", "/chores/create_multiple")[0][2]
    assert body["category_ids"] == [p.ALEX] and body["start"] == "2026-12-01"
    assert body["start_time"] == "08:30" and body["up_for_grabs"] is False


async def test_up_for_grabs(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    assert [i["summary"] for i in await _items(hass, "todo.family_up_for_grabs_chores")] == ["Wash car"]
    aioclient_mock.post(f"{p.FRAME}/chores/create_multiple", json={})
    await _todo(hass, "add_item", "todo.family_up_for_grabs_chores", item="Rake leaves")
    body = calls(aioclient_mock, "POST", "/chores/create_multiple")[0][2]
    assert body["up_for_grabs"] is True and body["category_ids"] == []


async def test_rewards(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/rewards", json={})
    aioclient_mock.post(f"{p.FRAME}/rewards/600/redeem", json={})
    assert (await _items(hass, "todo.family_alex_rewards"))[0]["summary"] == "🍦 Ice cream · 10⭐"
    await _todo(hass, "update_item", "todo.family_alex_rewards", item="600", status="completed")
    assert calls(aioclient_mock, "POST", "/rewards/600/redeem")
    await _todo(hass, "add_item", "todo.family_alex_rewards", item="Movie night · 20")
    body = calls(aioclient_mock, "POST", "/rewards")[0][2]
    assert body["name"] == "Movie night" and body["point_value"] == 20 and body["category_ids"] == [p.ALEX]
    with pytest.raises(ServiceValidationError):
        await _todo(hass, "add_item", "todo.family_alex_rewards", item="No price")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ice cream · 10", ("Ice cream", 10)),
        ("Ice cream (10)", ("Ice cream", 10)),
        ("Ice cream - 10 stars", ("Ice cream", 10)),
        ("Ice cream 10⭐", ("Ice cream", 10)),
        ("Ice cream", ("Ice cream", None)),
    ],
)
def test_parse_reward_summary(text: str, expected: tuple) -> None:
    assert parse_reward_summary(text) == expected


async def test_list_items(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI1", json={})
    aioclient_mock.post(f"{p.FRAME}/lists/L1/list_items", json={})
    assert hass.states.get("todo.family_grocery").state == "1"
    await _todo(hass, "update_item", "todo.family_grocery", item="Milk", status="completed")
    assert calls(aioclient_mock, "PUT", "/lists/L1/list_items/LI1")[0][2] == {
        "label": "Milk",
        "status": "completed",
    }
    await _todo(hass, "add_item", "todo.family_grocery", item="Bread")
    assert calls(aioclient_mock, "POST", "/lists/L1/list_items")[0][2] == {"label": "Bread"}


async def test_task_box_tick_is_ignored(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    before = len(aioclient_mock.mock_calls)
    await _todo(hass, "update_item", "todo.family_task_box", item="850", status="completed")
    assert len(aioclient_mock.mock_calls) == before
