"""Setup, entities, unload, migration, diagnostics."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skylight.const import CONF_FRAME_ID, DOMAIN, OAUTH_URL
from custom_components.skylight.diagnostics import async_get_config_entry_diagnostics

from . import payloads as p

EXPECTED = [
    "calendar.family_calendar",
    "calendar.family_meal_plan",
    "calendar.family_family_google",
    "calendar.family_holidays",
    "calendar.family_alex_calendar",
    "calendar.family_sam_calendar",
    "todo.family_recipe_box",
    "todo.family_grocery",
    "todo.family_alex_chores",
    "todo.family_up_for_grabs_chores",
    "todo.family_task_box",
    "todo.family_alex_rewards",
    "sensor.family_dinner_today",
    "sensor.family_breakfast_today",
    "sensor.family_lunch_today",
    "sensor.family_alex_stars",
    "sensor.family_meals_today",
    "sensor.family_chores_today",
    "sensor.family_alex_chores_today",
    "sensor.family_task_box_items",
    "select.family_recipe",
    "select.family_meal_slot",
    "button.family_add_ingredients_to_grocery_list",
    "button.family_plan_recipe_for_today",
    "number.family_brightness",
    "number.family_slideshow_speed",
    "switch.family_sleep_mode",
    "switch.family_show_captions",
    "time.family_sleeps_at",
    "time.family_wakes_at",
    "binary_sensor.family_screen_asleep",
    "image.family_latest_photo",
]


async def test_setup_creates_entities(hass: HomeAssistant, setup_integration) -> None:
    assert setup_integration.state is ConfigEntryState.LOADED
    missing = [e for e in EXPECTED if hass.states.get(e) is None]
    assert not missing, f"missing: {missing}; have: {sorted(hass.states.async_entity_ids())}"


async def test_unsupported_settings_not_created(hass: HomeAssistant, setup_integration) -> None:
    # The fixture frame doesn't report a night light.
    assert hass.states.get("switch.family_night_light") is None
    assert hass.states.get("number.family_night_light_brightness") is None


async def test_meal_slot_sensors_use_frame_slot_ids(hass: HomeAssistant, setup_integration) -> None:
    """The bug in the old integration: these were empty on every other frame."""
    dinner = hass.states.get("sensor.family_dinner_today")
    assert dinner.state == "Tacos"
    meal = dinner.attributes["meals"][0]
    assert meal["ingredients"] == ["1 lb ground beef", "8 tortillas", "Salsa"]
    assert meal["note"] == "Extra salsa"
    assert hass.states.get("sensor.family_breakfast_today").state == "Cereal"
    assert hass.states.get("sensor.family_lunch_today").state == "Nothing planned"
    assert hass.states.get("sensor.family_meals_today").state == "2"


async def test_people_and_counts(hass: HomeAssistant, setup_integration) -> None:
    stars = hass.states.get("sensor.family_alex_stars")
    assert stars.state == "15" and stars.attributes["lifetime_stars"] == 40
    assert hass.states.get("sensor.family_chores_today").state == "3"
    alex = hass.states.get("sensor.family_alex_chores_today")
    assert alex.state == "1" and alex.attributes["remaining"] == 1
    # Holiday and e-mail categories aren't people.
    assert hass.states.get("calendar.family_us_holidays_calendar") is None
    assert hass.states.get("todo.family_alex_chores").state == "1"


async def test_device_settings(hass: HomeAssistant, setup_integration) -> None:
    assert hass.states.get("number.family_brightness").state == "200.0"
    assert hass.states.get("switch.family_sleep_mode").state == "on"
    assert hass.states.get("time.family_sleeps_at").state == "22:00:00"
    assert hass.states.get("binary_sensor.family_screen_asleep").state == "off"


async def test_unload(hass: HomeAssistant, setup_integration) -> None:
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    await hass.async_block_till_done()
    assert setup_integration.state is ConfigEntryState.NOT_LOADED


async def test_auth_failure_starts_reauth(hass: HomeAssistant, aioclient_mock, config_entry) -> None:
    aioclient_mock.get(p.FRAME, status=401)
    aioclient_mock.post(OAUTH_URL, status=401, text="revoked")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == SOURCE_REAUTH for f in flows)


async def test_not_ready_when_unreachable(hass: HomeAssistant, aioclient_mock, config_entry) -> None:
    aioclient_mock.get(p.FRAME, status=503)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_migrates_old_entry(hass: HomeAssistant, aioclient_mock) -> None:
    """Entries from an earlier Skylight integration (config VERSION 2)."""
    from homeassistant.util import dt as dt_util

    p.register_all(aioclient_mock, dt_util.now().date())
    old = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=f"skylight_frame_{p.FRAME_ID}",
        data={"access_token": "a", "refresh_token": "r", CONF_FRAME_ID: p.FRAME_ID, "frame_name": "Family"},
    )
    old.add_to_hass(hass)
    registry = er.async_get(hass)
    stale = registry.async_get_or_create(
        "sensor", DOMAIN, f"skylight_{p.FRAME_ID}_meal_slot_9115872", config_entry=old
    )
    assert await hass.config_entries.async_setup(old.entry_id)
    await hass.async_block_till_done()
    assert old.version == 3 and old.unique_id == p.FRAME_ID
    assert registry.async_get(stale.entity_id) is None
    assert hass.states.get("sensor.family_dinner_today").state == "Tacos"


async def test_diagnostics_redacts(hass: HomeAssistant, setup_integration) -> None:
    diag = await async_get_config_entry_diagnostics(hass, setup_integration)
    assert diag["entry"]["access_token"] == "**REDACTED**"
    assert diag["entry"]["email"] == "**REDACTED**"
    text = str(diag)
    assert "refresh'" not in text and "Clinic" not in text
