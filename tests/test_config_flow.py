"""Config, reauth and options flows."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.skylight.auth import SkylightInvalidCredentials, SkylightLoginError
from custom_components.skylight.config_flow import extract_code
from custom_components.skylight.const import (
    CONF_ACCESS_TOKEN,
    CONF_FRAME_ID,
    CONF_PERSON_CALENDARS,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

from . import payloads as p

FLOW = "custom_components.skylight.config_flow"
TOKENS = {"access_token": "A", "refresh_token": "R"}
LOGIN = {CONF_EMAIL: "user@example.com", CONF_PASSWORD: "secret"}


@pytest.fixture(autouse=True)
def no_setup():
    with patch("custom_components.skylight.async_setup_entry", return_value=True):
        yield


@pytest.fixture
def frames(aioclient_mock):
    def _set(body=None):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{p.API}/frames", json=body or p.frames())

    _set()
    return _set


async def test_user_flow_single_frame(hass: HomeAssistant, frames) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    with (
        patch(f"{FLOW}.async_fetch_authorization_code", return_value="CODE") as fetch,
        patch(f"{FLOW}.exchange_authorization_code", return_value=TOKENS) as exchange,
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Family"
    assert result["result"].unique_id == p.FRAME_ID
    data = result["data"]
    assert data[CONF_FRAME_ID] == p.FRAME_ID and data[CONF_ACCESS_TOKEN] == "A"
    assert CONF_PASSWORD not in data
    assert fetch.call_args.kwargs["password"] == "secret"
    assert exchange.call_args.args[1] == "CODE"


async def test_wrong_password(hass: HomeAssistant, frames) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(f"{FLOW}.async_fetch_authorization_code", side_effect=SkylightInvalidCredentials):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["errors"] == {"base": "invalid_auth"}


async def test_browser_fallback(hass: HomeAssistant, frames) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with patch(f"{FLOW}.async_fetch_authorization_code", side_effect=SkylightLoginError("changed")):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["step_id"] == "browser"
    assert "code_challenge=" in result["description_placeholders"]["auth_url"]
    with patch(f"{FLOW}.exchange_authorization_code", return_value=TOKENS) as exchange:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"code": "https://ourskylight.com/welcome?code=XYZ&state=1"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert exchange.call_args.args[1] == "XYZ"


async def test_pick_frame_and_duplicate(hass: HomeAssistant, frames) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=p.FRAME_ID, version=3).add_to_hass(hass)
    frames({"data": [*p.frames()["data"], {"id": "200", "attributes": {"household_name": "Cabin"}}]})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    with (
        patch(f"{FLOW}.async_fetch_authorization_code", return_value="CODE"),
        patch(f"{FLOW}.exchange_authorization_code", return_value=TOKENS),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["step_id"] == "pick_frame"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_FRAME_ID: "200"})
    assert result["type"] is FlowResultType.CREATE_ENTRY and result["title"] == "Cabin"


async def test_reauth_updates_tokens(hass: HomeAssistant, frames, config_entry) -> None:
    config_entry.add_to_hass(hass)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "user"
    with (
        patch(f"{FLOW}.async_fetch_authorization_code", return_value="CODE"),
        patch(
            f"{FLOW}.exchange_authorization_code", return_value={"access_token": "A2", "refresh_token": "R2"}
        ),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_REFRESH_TOKEN] == "R2"


async def test_reauth_other_account(hass: HomeAssistant, frames, config_entry) -> None:
    config_entry.add_to_hass(hass)
    frames({"data": [{"id": "999", "attributes": {"household_name": "Other"}}]})
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    with (
        patch(f"{FLOW}.async_fetch_authorization_code", return_value="CODE"),
        patch(f"{FLOW}.exchange_authorization_code", return_value=TOKENS),
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], LOGIN)
    assert result["reason"] == "wrong_account"


async def test_options(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"calendar_scan_interval": 600, CONF_PERSON_CALENDARS: False, "sidekick_timeout": 90},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert config_entry.options["calendar_scan_interval"] == 600
    assert config_entry.options[CONF_PERSON_CALENDARS] is False


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("abc", "abc"),
        ("code=abc", "abc"),
        ("https://ourskylight.com/welcome?code=abc", "abc"),
        ("?code=abc&x=1", "abc"),
        ("  ", None),
    ],
)
def test_extract_code(raw: str, code: str | None) -> None:
    assert extract_code(raw) == code
