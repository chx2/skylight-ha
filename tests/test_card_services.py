"""Actions behind the dashboard cards: calendar, event creation, Sidekick status and uploads."""

from __future__ import annotations

from datetime import timedelta
from io import BytesIO

from aiohttp import FormData
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest

from custom_components.skylight.const import DOMAIN
from custom_components.skylight.models import parse_events, parse_plus_access, parse_source_calendars
from custom_components.skylight.services import _event_dict

from . import payloads as p
from .conftest import calls


async def _call(hass: HomeAssistant, service: str, data: dict, response: bool = True):
    return await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=response)


# ── get_calendar ────────────────────────────────────────────────────────


async def test_get_calendar(hass: HomeAssistant, aioclient_mock, setup_integration) -> None:
    today = dt_util.now().date()
    before = len(calls(aioclient_mock, "GET", "/calendar_events"))
    resp = await _call(
        hass,
        "get_calendar",
        {"start_date": today - timedelta(days=2), "end_date": today + timedelta(days=3)},
    )
    assert [(m["id"], m["name"]) for m in resp["members"]] == [(p.ALEX, "Alex"), (p.SAM, "Sam")]
    assert {c["name"]: c["accepts_new_events"] for c in resp["calendars"]} == {
        "Family Google": True,
        "Holidays": False,
    }
    # Every category on the frame, including Lunch, which has nothing planned.
    assert resp["meal_slots"] == ["Breakfast", "Lunch", "Dinner"]
    events = {e["summary"]: e for e in resp["events"]}
    assert events["Dentist"]["assignee_ids"] == [p.ALEX]
    assert events["Dentist"]["calendar_id"] == "300"
    # No "Assigned to" footer: the card gets the people separately.
    assert events["Dentist"]["description"] == "Bring card"
    assert events["Soccer"]["all_day"] and "T" not in events["Soccer"]["start"]
    # Soccer doesn't say whether it's editable, so it is.
    assert events["Dentist"]["editable"] is True and events["Soccer"]["editable"] is True
    meals = [m for m in resp["meals"] if m["date"] == today.isoformat()]
    assert {(m["slot"], m["name"]) for m in meals} == {("Dinner", "Tacos"), ("Breakfast", "Cereal")}
    # Inside the polled window, so nothing new was requested.
    assert len(calls(aioclient_mock, "GET", "/calendar_events")) == before


async def test_get_calendar_without_meals(hass: HomeAssistant, setup_integration) -> None:
    resp = await _call(hass, "get_calendar", {"include_meals": False})
    assert resp["meals"] == []


async def test_get_calendar_leaves_out_other_days(hass: HomeAssistant, setup_integration) -> None:
    start = dt_util.now().date() + timedelta(days=5)
    resp = await _call(hass, "get_calendar", {"start_date": start})
    assert resp["events"] == [] and resp["meals"] == []


async def test_get_calendar_fetches_outside_the_polled_window(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    start = dt_util.now().date() + timedelta(days=200)
    events_before = len(calls(aioclient_mock, "GET", "/calendar_events"))
    meals_before = len(calls(aioclient_mock, "GET", "/meals/sittings"))
    await _call(hass, "get_calendar", {"start_date": start, "end_date": start + timedelta(days=42)})
    assert len(calls(aioclient_mock, "GET", "/calendar_events")) == events_before + 1
    assert len(calls(aioclient_mock, "GET", "/meals/sittings")) == meals_before + 1


@pytest.mark.parametrize("days", [0, -1, 63])
async def test_get_calendar_rejects_bad_ranges(hass: HomeAssistant, setup_integration, days: int) -> None:
    start = dt_util.now().date()
    with pytest.raises(ServiceValidationError, match="62 days"):
        await _call(hass, "get_calendar", {"start_date": start, "end_date": start + timedelta(days=days)})


# ── create_event ────────────────────────────────────────────────────────


async def test_create_event_for_several_people(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/calendar_events", json={"data": {"id": "9001"}})
    refreshes = len(calls(aioclient_mock, "GET", "/calendar_events"))
    resp = await _call(
        hass,
        "create_event",
        {
            "summary": "Picnic",
            "start_date_time": "2026-12-05 12:00:00",
            "end_date_time": "2026-12-05 14:00:00",
            "assignees": ["alex", p.SAM],
            "calendar": "family google",
            "location": "Park",
            "rrule": "FREQ=WEEKLY",
        },
    )
    assert resp == {"event_id": "9001"}
    body = calls(aioclient_mock, "POST", "/calendar_events")[0][2]
    assert body["category_ids"] == [p.ALEX, p.SAM]
    assert body["calendar_id"] == "family@example.com" and body["calendar_account_id"] == "400"
    # A time without an offset is in Home Assistant's time zone.
    local = dt_util.parse_datetime("2026-12-05 12:00:00").replace(tzinfo=dt_util.get_default_time_zone())
    assert body["starts_at"] == local.isoformat() and body["all_day"] is False
    assert body["rrule"] == ["RRULE:FREQ=WEEKLY"] and body["location"] == "Park"
    assert len(calls(aioclient_mock, "GET", "/calendar_events")) == refreshes + 1


async def test_create_all_day_event_for_nobody(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/calendar_events", json={})
    resp = await _call(
        hass,
        "create_event",
        {"summary": "Trip", "start_date": "2026-12-05", "end_date": "2026-12-07", "assignees": []},
    )
    assert resp == {"event_id": None}
    body = calls(aioclient_mock, "POST", "/calendar_events")[0][2]
    assert body["all_day"] is True
    assert (body["starts_at"], body["ends_at"]) == ("2026-12-05", "2026-12-07")
    assert "category_ids" not in body and "calendar_id" not in body


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "Give start_date_time"),
        ({"start_date": "2026-12-05", "end_date_time": "2026-12-05 10:00"}, "Give start_date_time"),
        ({"start_date": "2026-12-05", "end_date": "2026-12-05"}, "end after"),
        ({"start_date": "2026-12-05", "end_date": "2026-12-06", "assignees": ["Nobody"]}, "Valid: Alex, Sam"),
        ({"start_date": "2026-12-05", "end_date": "2026-12-06", "calendar": "Holidays"}, "Family Google"),
    ],
)
async def test_create_event_rejects_bad_input(
    hass: HomeAssistant, aioclient_mock, setup_integration, fields: dict, message: str
) -> None:
    with pytest.raises(ServiceValidationError, match=message):
        await _call(hass, "create_event", {"summary": "X", **fields})
    assert not calls(aioclient_mock, "POST", "/calendar_events")


# ── update_event ────────────────────────────────────────────────────────


async def test_update_event_only_sends_what_changed(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/7001", json={})
    refreshes = len(calls(aioclient_mock, "GET", "/calendar_events"))
    await _call(hass, "update_event", {"event_id": "7001", "summary": "Orthodontist"}, response=False)
    body = calls(aioclient_mock, "PUT", "/calendar_events/7001")[0][2]
    assert body == {"summary": "Orthodontist", "timezone": hass.config.time_zone}
    assert len(calls(aioclient_mock, "GET", "/calendar_events")) == refreshes + 1


async def test_update_event_changes_and_clears_fields(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/7001", json={})
    await _call(
        hass,
        "update_event",
        {
            "event_id": "7001",
            "start_date_time": "2026-12-05 12:00:00",
            "end_date_time": "2026-12-05 14:00:00",
            "assignees": [],
            "location": "",
            "description": "",
            "rrule": "FREQ=WEEKLY",
        },
        response=False,
    )
    body = calls(aioclient_mock, "PUT", "/calendar_events/7001")[0][2]
    tz = dt_util.get_default_time_zone()
    assert body == {
        "starts_at": dt_util.parse_datetime("2026-12-05 12:00:00").replace(tzinfo=tz).isoformat(),
        "ends_at": dt_util.parse_datetime("2026-12-05 14:00:00").replace(tzinfo=tz).isoformat(),
        "all_day": False,
        "category_ids": [],
        "location": "",
        "description": "",
        "rrule": ["RRULE:FREQ=WEEKLY"],
        "timezone": hass.config.time_zone,
    }


async def test_update_event_to_all_day_for_other_people(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/7001", json={})
    await _call(
        hass,
        "update_event",
        {
            "event_id": "7001",
            "start_date": "2026-12-05",
            "end_date": "2026-12-06",
            "assignees": ["sam", p.ALEX],
        },
        response=False,
    )
    body = calls(aioclient_mock, "PUT", "/calendar_events/7001")[0][2]
    assert (body["starts_at"], body["ends_at"], body["all_day"]) == ("2026-12-05", "2026-12-06", True)
    assert body["category_ids"] == [p.SAM, p.ALEX]


@pytest.mark.parametrize(
    ("event_id", "fields", "expected"),
    [
        ("7002-1767018600", {}, "one"),
        ("7002-1767018600", {"apply_to": "future"}, "future"),
        ("7002-1767018600", {"apply_to": "all", "rrule": ""}, "all"),
        # Not loaded: the calendar card can show events outside the polled window.
        ("8001-1790000000", {}, "one"),
        ("8002", {}, None),
    ],
)
async def test_update_event_scope(
    hass: HomeAssistant,
    aioclient_mock,
    setup_integration,
    event_id: str,
    fields: dict,
    expected: str | None,
) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/{event_id}", json={})
    await _call(hass, "update_event", {"event_id": event_id, "summary": "X", **fields}, response=False)
    body = calls(aioclient_mock, "PUT", f"/calendar_events/{event_id}")[0][2]
    assert body.get("apply_to") == expected
    if "rrule" in fields:
        assert body["rrule"] is None


@pytest.mark.parametrize(
    ("event_id", "fields", "message"),
    [
        ("7001", {}, "at least one thing"),
        ("7001", {"start_date": "2026-12-05"}, "Give start_date_time"),
        ("7001", {"start_date": "2026-12-05", "end_date": "2026-12-05"}, "end after"),
        ("7001", {"assignees": ["Nobody"]}, "Valid: Alex, Sam"),
        ("7002-1767018600", {"rrule": "FREQ=DAILY"}, "set apply_to"),
    ],
)
async def test_update_event_rejects_bad_input(
    hass: HomeAssistant, aioclient_mock, setup_integration, event_id: str, fields: dict, message: str
) -> None:
    with pytest.raises(ServiceValidationError, match=message):
        await _call(hass, "update_event", {"event_id": event_id, **fields}, response=False)
    assert not calls(aioclient_mock, "PUT", "/calendar_events")


async def test_update_event_reports_skylight_errors(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.put(f"{p.FRAME}/calendar_events/7001", status=422, json={"errors": ["no"]})
    with pytest.raises(HomeAssistantError, match="couldn't update the event"):
        await _call(hass, "update_event", {"event_id": "7001", "summary": "X"}, response=False)


@pytest.mark.parametrize(
    ("event_editable", "source_editable", "expected"),
    [
        (None, None, True),  # Skylight doesn't say
        (True, True, True),
        (False, True, False),
        (None, False, False),
        (True, False, False),
    ],
)
def test_event_editable(event_editable: bool | None, source_editable: bool | None, expected: bool) -> None:
    def attrs(editable: bool | None, **other) -> dict:
        return other if editable is None else {**other, "editable": editable}

    event = attrs(
        event_editable,
        starts_at="2026-12-05",
        ends_at="2026-12-06",
        all_day=True,
        calendar_id="cal",
    )
    events = parse_events({"data": [{"id": "1", "attributes": event}]})
    sources = parse_source_calendars(
        {"data": [{"id": "300", "attributes": attrs(source_editable, source_id="cal")}]}
    )
    assert _event_dict(events[0], sources)["editable"] is expected


# ── Sidekick status ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("doc", "expected"),
    [
        ({"data": {"attributes": {"active": True}}}, True),
        ({"data": {"attributes": {"active": False}}}, False),
        ({"data": {"attributes": {"active": "yes"}}}, None),
        ({"data": {"attributes": {}}}, None),
        ({"data": []}, None),
        ([], None),
        (None, None),
    ],
)
def test_parse_plus_access(doc, expected) -> None:
    assert parse_plus_access(doc) is expected


async def test_list_recipes_reports_slots_and_sidekick(hass: HomeAssistant, setup_integration) -> None:
    resp = await _call(hass, "list_recipes", {})
    assert resp["meal_slots"] == ["Breakfast", "Lunch", "Dinner"]
    assert resp["sidekick_available"] is True


async def test_plus_status_failure_doesnt_break_recipes(
    hass: HomeAssistant, aioclient_mock, config_entry
) -> None:
    # The first matching mock wins, so this one replaces the default.
    aioclient_mock.get(f"{p.API}/plus_access", status=404, text="nope")
    p.register_all(aioclient_mock, dt_util.now().date())
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    resp = await _call(hass, "list_recipes", {})
    assert len(resp["recipes"]) == 2 and resp["sidekick_available"] is None


# ── Photo uploads ───────────────────────────────────────────────────────


async def _upload(hass_client, name: str, content: bytes) -> str:
    client = await hass_client()
    form = FormData()
    form.add_field("file", BytesIO(content), filename=name)
    resp = await client.post("/api/file_upload", data=form)
    assert resp.status == 200
    return (await resp.json())["file_id"]


async def test_import_uploaded_photo(
    hass: HomeAssistant, aioclient_mock, hass_client, setup_integration
) -> None:
    upload_id = await _upload(hass_client, "card.jpeg", b"photo")
    aioclient_mock.post(
        f"{p.FRAME}/auto_creation_intents",
        json={
            "data": {
                "id": "61",
                "attributes": {"status": "completed", "attachment_put_url": "https://s3.example.com/put"},
            }
        },
    )
    aioclient_mock.put("https://s3.example.com/put", json={})
    aioclient_mock.get(f"{p.FRAME}/auto_creation_intents/61/created_items", json={"data": []})
    resp = await _call(hass, "import_recipe_from_photo", {"upload_id": upload_id})
    assert resp["finished"]
    assert calls(aioclient_mock, "POST", "/auto_creation_intents")[0][2]["ext"] == "jpg"
    put = next(c for c in aioclient_mock.mock_calls if c[0].upper() == "PUT")
    assert put[2] == b"photo" and put[3]["Content-Type"] == "image/jpeg"
    # Uploads are single use.
    with pytest.raises(ServiceValidationError, match="expired"):
        await _call(hass, "import_recipe_from_photo", {"upload_id": upload_id})


async def test_uploaded_file_must_be_a_photo(
    hass: HomeAssistant, aioclient_mock, hass_client, setup_integration
) -> None:
    upload_id = await _upload(hass_client, "notes.txt", b"text")
    with pytest.raises(ServiceValidationError, match=r"Unsupported file type \.txt"):
        await _call(hass, "import_recipe_from_photo", {"upload_id": upload_id})
    assert not calls(aioclient_mock, "POST", "/auto_creation_intents")


@pytest.mark.parametrize("data", [{}, {"file_path": "/config/www/a.jpg", "upload_id": "x"}])
async def test_photo_needs_exactly_one_source(hass: HomeAssistant, setup_integration, data: dict) -> None:
    with pytest.raises(ServiceValidationError, match="either file_path or upload_id"):
        await _call(hass, "import_recipe_from_photo", data)


async def test_sidekick_without_a_job_id_is_a_clear_error(
    hass: HomeAssistant, aioclient_mock, setup_integration
) -> None:
    aioclient_mock.post(f"{p.FRAME}/auto_creation_intents", json={"data": {}})
    with pytest.raises(HomeAssistantError, match="couldn't run Sidekick"):
        await _call(hass, "generate_recipe", {"prompt": "soup"})
