"""Shared fixtures."""

from __future__ import annotations

from homeassistant.const import CONF_EMAIL
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.skylight.const import (
    CONF_ACCESS_TOKEN,
    CONF_DEVICE_FINGERPRINT,
    CONF_FRAME_ID,
    CONF_FRAME_NAME,
    CONF_REFRESH_TOKEN,
    DOMAIN,
)

from . import payloads as p


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Let Home Assistant load custom_components/skylight."""
    return


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        version=3,
        unique_id=p.FRAME_ID,
        title="Family",
        data={
            CONF_ACCESS_TOKEN: "access",
            CONF_REFRESH_TOKEN: "refresh",
            CONF_DEVICE_FINGERPRINT: "fp",
            CONF_FRAME_ID: p.FRAME_ID,
            CONF_FRAME_NAME: "Family",
            CONF_EMAIL: "user@example.com",
        },
    )


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry: MockConfigEntry
) -> MockConfigEntry:
    p.register_all(aioclient_mock, dt_util.now().date())
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


def calls(aioclient_mock: AiohttpClientMocker, method: str, path: str) -> list[tuple]:
    """Requests made to ``FRAME + path`` (query string ignored)."""
    target = f"{p.FRAME}{path}"
    return [
        c
        for c in aioclient_mock.mock_calls
        if c[0].upper() == method.upper() and str(c[1]).split("?")[0] == target
    ]
