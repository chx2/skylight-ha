"""To-do lists: recipes, chores, rewards, lists, Task Box."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.skylight.const import LIST_REFRESH_DELAY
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


async def test_complete_assigned_chore_doesnt_say_who(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/chores/800/completions", json={})
    items = await _items(hass, "todo.family_alex_chores")
    assert items[0]["summary"] == "🐱 Feed cat (⭐2)"
    await _todo(hass, "update_item", "todo.family_alex_chores", item="800", status="completed")
    body = calls(aioclient_mock, "PUT", "/chores/800/completions")[0][2]
    assert body["status"] == "complete"
    # Skylight already knows, and rejects category_id for an assigned chore.
    assert "category_id" not in body
    assert "instance_date" not in body
    assert not calls(aioclient_mock, "PUT", "/chores/800")


async def test_complete_claimed_chore_credits_member(
    hass: HomeAssistant, aioclient_mock, config_entry
) -> None:
    # Up for grabs, but on Alex's list. The first matching mock wins.
    today = dt_util.now().date()
    doc = p.chores(today)
    doc["data"][0]["attributes"]["up_for_grabs"] = True
    aioclient_mock.get(f"{p.FRAME}/chores", json=doc)
    p.register_all(aioclient_mock, today)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    aioclient_mock.put(f"{p.FRAME}/chores/800/completions", json={})
    await _todo(hass, "update_item", "todo.family_alex_chores", item="800", status="completed")
    assert calls(aioclient_mock, "PUT", "/chores/800/completions")[0][2]["category_id"] == p.ALEX


async def test_delete_one_off_chore(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.delete(f"{p.FRAME}/chores/800", text="")
    await _todo(hass, "remove_item", "todo.family_alex_chores", item=["800"])
    sent = calls(aioclient_mock, "DELETE", "/chores/800")
    assert len(sent) == 1 and "apply_to" not in sent[0][1].query


async def test_clearing_completed_chores_keeps_the_series(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    chore = f"801-{dt_util.now().date().isoformat()}-1400"
    aioclient_mock.delete(f"{p.FRAME}/chores/{chore}", text="")
    await _todo(hass, "remove_completed_items", "todo.family_sam_chores")
    deletes = [c for c in aioclient_mock.mock_calls if c[0].upper() == "DELETE"]
    assert [(c[1].path.rsplit("/", 1)[1], dict(c[1].query)) for c in deletes] == [
        (chore, {"apply_to": "one"})
    ]


async def test_delete_several_days_of_a_chore(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    # Neither is loaded, but the date in each id means the chore repeats.
    uids = ["801-2026-12-01-1400", "801-2026-12-02-1400"]
    for uid in uids:
        aioclient_mock.delete(f"{p.FRAME}/chores/{uid}", text="")
    entity = hass.data["entity_components"]["todo"].get_entity("todo.family_sam_chores")
    await entity.async_delete_todo_items(uids)
    for uid in uids:
        sent = calls(aioclient_mock, "DELETE", f"/chores/{uid}")
        assert len(sent) == 1 and dict(sent[0][1].query) == {"apply_to": "one"}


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


async def _after_list_delay(hass: HomeAssistant) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=LIST_REFRESH_DELAY + 1))
    await hass.async_block_till_done()


async def test_list_tick_shows_at_once_and_reloads_one_list(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI1", json={})
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI2", json={})
    lists_before = len(calls(aioclient_mock, "GET", "/lists"))
    list_before = len(calls(aioclient_mock, "GET", "/lists/L1"))
    await _todo(hass, "update_item", "todo.family_grocery", item="LI1", status="completed")
    await _todo(hass, "update_item", "todo.family_grocery", item="LI2", status="needs_action")
    # Shown straight away, without reloading anything.
    assert hass.states.get("todo.family_grocery").state == "1"
    assert {i["uid"]: i["status"] for i in await _items(hass, "todo.family_grocery")} == {
        "LI1": "completed",
        "LI2": "needs_action",
    }
    assert len(calls(aioclient_mock, "GET", "/lists/L1")) == list_before
    # A few seconds later, only that list is reloaded, once for both ticks.
    await _after_list_delay(hass)
    assert len(calls(aioclient_mock, "GET", "/lists/L1")) == list_before + 1
    assert len(calls(aioclient_mock, "GET", "/lists")) == lists_before
    # The fake Skylight didn't keep the ticks, so the reload shows its items again.
    assert {i["uid"]: i["status"] for i in await _items(hass, "todo.family_grocery")} == {
        "LI1": "needs_action",
        "LI2": "completed",
    }


async def test_list_rename_and_delete_show_at_once(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI1", json={})
    aioclient_mock.delete(f"{p.FRAME}/lists/L1/list_items/LI2", status=204)
    await _todo(hass, "update_item", "todo.family_grocery", item="LI1", rename="Oat milk")
    await _todo(hass, "remove_item", "todo.family_grocery", item=["LI2"])
    assert [(i["uid"], i["summary"]) for i in await _items(hass, "todo.family_grocery")] == [
        ("LI1", "Oat milk")
    ]


async def test_list_add_uses_skylights_reply(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(
        f"{p.FRAME}/lists/L1/list_items",
        json={
            "data": {"id": "LI9", "type": "list_item", "attributes": {"label": "Bread", "status": "pending"}}
        },
    )
    await _todo(hass, "add_item", "todo.family_grocery", item="Bread")
    items = await _items(hass, "todo.family_grocery")
    assert [(i["uid"], i["summary"]) for i in items][-1] == ("LI9", "Bread")
    assert hass.states.get("todo.family_grocery").state == "2"


async def test_list_add_without_a_reply_waits_for_the_reload(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/lists/L1/list_items", json={})
    list_before = len(calls(aioclient_mock, "GET", "/lists/L1"))
    await _todo(hass, "add_item", "todo.family_grocery", item="Bread")
    assert len(await _items(hass, "todo.family_grocery")) == 2
    await _after_list_delay(hass)
    assert len(calls(aioclient_mock, "GET", "/lists/L1")) == list_before + 1


async def test_list_tick_that_fails_changes_nothing(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI1", status=500, text="nope")
    with pytest.raises(HomeAssistantError, match="couldn't update the item"):
        await _todo(hass, "update_item", "todo.family_grocery", item="LI1", status="completed")
    assert hass.states.get("todo.family_grocery").state == "1"


async def test_list_reload_that_fails_keeps_the_items(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI1", json={})
    await _todo(hass, "update_item", "todo.family_grocery", item="LI1", status="completed")
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{p.FRAME}/lists/L1", status=500, text="nope")
    await _after_list_delay(hass)
    assert hass.states.get("todo.family_grocery").state == "0"


async def test_list_reload_is_cancelled_on_unload(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/lists/L1/list_items/LI1", json={})
    await _todo(hass, "update_item", "todo.family_grocery", item="LI1", status="completed")
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    before = len(calls(aioclient_mock, "GET", "/lists/L1"))
    await _after_list_delay(hass)
    assert len(calls(aioclient_mock, "GET", "/lists/L1")) == before


async def test_task_box_tick_is_ignored(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    before = len(aioclient_mock.mock_calls)
    await _todo(hass, "update_item", "todo.family_task_box", item="850", status="completed")
    assert len(aioclient_mock.mock_calls) == before
