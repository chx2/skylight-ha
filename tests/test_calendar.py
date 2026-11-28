"""Calendar and meal-plan entities."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.skylight.calendar import ha_to_skylight, parse_meal_summary
from custom_components.skylight.models import parse_meal_slots

from . import payloads as p
from .conftest import calls


async def _events(hass: HomeAssistant, entity_id: str) -> list[dict]:
    now = dt_util.now()
    resp = await hass.services.async_call(
        "calendar",
        "get_events",
        {"start_date_time": now - timedelta(days=2), "end_date_time": now + timedelta(days=3)},
        target={"entity_id": entity_id},
        blocking=True,
        return_response=True,
    )
    return resp[entity_id]["events"]


async def test_family_calendar_shows_assignees(hass: HomeAssistant, setup_integration) -> None:
    events = await _events(hass, "calendar.family_calendar")
    dentist = next(e for e in events if e["summary"] == "Dentist")
    assert dentist["description"].startswith("Bring card")
    assert dentist["description"].endswith("Assigned to: Alex")
    assert dentist["location"] == "Clinic"
    soccer = next(e for e in events if e["summary"] == "Soccer")
    assert "T" not in soccer["start"]  # all-day


async def test_member_calendar_filters(hass: HomeAssistant, setup_integration) -> None:
    assert [e["summary"] for e in await _events(hass, "calendar.family_alex_calendar")] == ["Dentist"]
    assert [e["summary"] for e in await _events(hass, "calendar.family_sam_calendar")] == ["Soccer"]


async def test_create_on_member_calendar_assigns(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/calendar_events", json={})
    start = dt_util.now().replace(microsecond=0) + timedelta(days=1)
    await hass.services.async_call(
        "calendar",
        "create_event",
        {"summary": "Haircut", "start_date_time": start, "end_date_time": start + timedelta(hours=1)},
        target={"entity_id": "calendar.family_alex_calendar"},
        blocking=True,
    )
    body = calls(aioclient_mock, "POST", "/calendar_events")[0][2]
    assert body["category_ids"] == [p.ALEX]
    assert body["summary"] == "Haircut" and body["all_day"] is False
    assert body["timezone"] == hass.config.time_zone and body["kind"] == "standard"


async def test_create_on_synced_source_calendar(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/calendar_events", json={})
    day = dt_util.now().date() + timedelta(days=2)
    await hass.services.async_call(
        "calendar",
        "create_event",
        {"summary": "Trip", "start_date": day, "end_date": day + timedelta(days=1)},
        target={"entity_id": "calendar.family_family_google"},
        blocking=True,
    )
    body = calls(aioclient_mock, "POST", "/calendar_events")[0][2]
    assert body["calendar_id"] == "family@example.com" and body["calendar_account_id"] == "400"
    assert body["all_day"] is True and body["starts_at"] == day.isoformat()


async def test_read_only_source_has_no_edit(hass: HomeAssistant, setup_integration) -> None:
    assert hass.states.get("calendar.family_holidays").attributes.get("supported_features", 0) == 0


async def test_update_keeps_assignees_and_strips_footer(
    hass: HomeAssistant, aioclient_mock, hass_ws_client, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/7001", json={})
    today = dt_util.now().date().isoformat()
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id(
        {
            "type": "calendar/event/update",
            "entity_id": "calendar.family_calendar",
            "uid": "7001",
            "event": {
                "summary": "Dentist (moved)",
                "dtstart": f"{today}T16:00:00-08:00",
                "dtend": f"{today}T17:00:00-08:00",
                "description": "Bring card\n\n— Assigned to: Alex",
            },
        }
    )
    assert (await ws.receive_json())["success"]
    body = calls(aioclient_mock, "PUT", "/calendar_events/7001")[0][2]
    assert body["description"] == "Bring card"
    assert body["category_ids"] == [p.ALEX]
    assert "apply_to" not in body


async def test_delete_recurring_this_and_future(
    hass: HomeAssistant, aioclient_mock, hass_ws_client, setup_integration
) -> None:
    aioclient_mock.delete(f"{p.FRAME}/calendar_events/7002-1767018600", json={})
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id(
        {
            "type": "calendar/event/delete",
            "entity_id": "calendar.family_calendar",
            "uid": "7002-1767018600",
            "recurrence_id": "7002-1767018600",
            "recurrence_range": "THISANDFUTURE",
        }
    )
    assert (await ws.receive_json())["success"]
    call = calls(aioclient_mock, "DELETE", "/calendar_events/7002-1767018600")[0]
    assert call[1].query["apply_to"] == "future"


async def test_meal_plan_events(hass: HomeAssistant, setup_integration) -> None:
    events = await _events(hass, "calendar.family_meal_plan")
    summaries = sorted(e["summary"] for e in events)
    assert summaries == ["Breakfast: Cereal", "Breakfast: Cereal", "Dinner: Tacos"]
    tacos = next(e for e in events if e["summary"] == "Dinner: Tacos")
    assert "Extra salsa" in tacos["description"] and "8 tortillas" in tacos["description"]
    assert "T17:30:00" in tacos["start"]


async def test_meal_plan_create_links_recipe(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/meals/sittings", json={})
    day = dt_util.now().date() + timedelta(days=1)
    await hass.services.async_call(
        "calendar",
        "create_event",
        {
            "summary": "Lunch: bagels",
            "start_date": day,
            "end_date": day + timedelta(days=1),
            "description": "Toasted",
        },
        target={"entity_id": "calendar.family_meal_plan"},
        blocking=True,
    )
    body = calls(aioclient_mock, "POST", "/meals/sittings")[0][2]
    assert body["meal_category_id"] == p.LUNCH
    assert body["meal_recipe_id"] == p.RECIPE_BAGELS and body["summary"] == ""
    assert body["date"] == day.isoformat() and body["note"] == "Toasted"


async def test_meal_plan_free_text_by_time(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    aioclient_mock.post(f"{p.FRAME}/meals/sittings", json={})
    start = (dt_util.now() + timedelta(days=1)).replace(hour=18, minute=0, second=0, microsecond=0)
    await hass.services.async_call(
        "calendar",
        "create_event",
        {"summary": "Pizza night", "start_date_time": start, "end_date_time": start + timedelta(hours=1)},
        target={"entity_id": "calendar.family_meal_plan"},
        blocking=True,
    )
    body = calls(aioclient_mock, "POST", "/meals/sittings")[0][2]
    assert body["meal_category_id"] == p.DINNER and body["summary"] == "Pizza night"
    assert "meal_recipe_id" not in body


async def test_meal_plan_delete_one_occurrence(
    hass: HomeAssistant, aioclient_mock, hass_ws_client, setup_integration
) -> None:
    today = dt_util.now().date().isoformat()
    path = f"/meals/sittings/1002/instances/{today}"
    aioclient_mock.delete(f"{p.FRAME}{path}", json={})
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id(
        {
            "type": "calendar/event/delete",
            "entity_id": "calendar.family_meal_plan",
            "uid": f"1002_{today}",
            "recurrence_id": today,
        }
    )
    assert (await ws.receive_json())["success"]
    assert calls(aioclient_mock, "DELETE", path)[0][1].query["apply_to"] == "one"


def test_parse_meal_summary_rules() -> None:
    slots = parse_meal_slots(p.meal_categories())
    assert parse_meal_summary("breakfast: Eggs", slots, None)[0].name == "Breakfast"
    assert parse_meal_summary("Note: not a slot", slots, None) == (slots[2], "Note: not a slot")
    assert parse_meal_summary("Soup", slots, None)[0].name == "Dinner"


def test_ha_to_skylight_rrule_prefix() -> None:
    assert ha_to_skylight({"rrule": "FREQ=DAILY"})["rrule"] == ["RRULE:FREQ=DAILY"]
    assert ha_to_skylight({"rrule": ""})["rrule"] is None
