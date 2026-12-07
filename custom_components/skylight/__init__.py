"""Skylight integration for Home Assistant."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import SkylightAPI, SkylightAuthError, SkylightError
from .const import (
    CONF_ACCESS_TOKEN,
    CONF_CALENDAR_INTERVAL,
    CONF_DEVICE_FINGERPRINT,
    CONF_DEVICE_INTERVAL,
    CONF_FAMILY_INTERVAL,
    CONF_FRAME_ID,
    CONF_FRAME_NAME,
    CONF_LISTS_INTERVAL,
    CONF_MEALS_INTERVAL,
    CONF_PHOTOS_INTERVAL,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    FRONTEND_CARD_FILE,
    FRONTEND_URL_BASE,
    SCAN_INTERVAL_OPTIONS,
)
from .coordinator import (
    CalendarCoordinator,
    DeviceCoordinator,
    FamilyCoordinator,
    ListsCoordinator,
    MealsCoordinator,
    PhotosCoordinator,
)
from .data import SkylightConfigEntry, SkylightRuntime
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.IMAGE,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
    Platform.TODO,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register actions and the dashboard cards once."""
    async_setup_services(hass)
    await _async_register_frontend(hass)
    return True


async def _async_register_frontend(hass: HomeAssistant) -> None:
    if getattr(hass, "http", None) is None or "frontend" not in hass.config.components:
        _LOGGER.debug("Frontend not loaded; Skylight cards not registered")
        return
    integration = await async_get_integration(hass, DOMAIN)
    path = Path(__file__).parent / "frontend"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(FRONTEND_URL_BASE, str(path), cache_headers=False)]
    )
    add_extra_js_url(hass, f"{FRONTEND_URL_BASE}/{FRONTEND_CARD_FILE}?v={integration.version}")


async def async_setup_entry(hass: HomeAssistant, entry: SkylightConfigEntry) -> bool:
    data = entry.data
    frame_id: str = data[CONF_FRAME_ID]
    frame_name: str = data.get(CONF_FRAME_NAME) or f"Skylight {frame_id}"

    async def _save_tokens(access: str, refresh: str) -> None:
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, CONF_ACCESS_TOKEN: access, CONF_REFRESH_TOKEN: refresh},
        )

    api = SkylightAPI(
        async_get_clientsession(hass),
        data[CONF_ACCESS_TOKEN],
        data[CONF_REFRESH_TOKEN],
        data.get(CONF_DEVICE_FINGERPRINT, ""),
        token_update_cb=_save_tokens,
    )

    try:
        frame = await api.get_frame(frame_id)
    except SkylightAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except SkylightError as err:
        raise ConfigEntryNotReady(str(err)) from err
    features: dict[str, Any] = ((frame.get("data") or {}).get("attributes") or {}).get("feature_bundle") or {}

    def interval(key: str) -> int:
        return int(entry.options.get(key, SCAN_INTERVAL_OPTIONS[key]))

    def make(cls, name: str, key: str):
        return cls(hass, entry, api, frame_id, name, interval(key), features)

    runtime = SkylightRuntime(
        api=api,
        frame_id=frame_id,
        frame_name=frame_name,
        calendar=make(CalendarCoordinator, "calendar", CONF_CALENDAR_INTERVAL),
        family=make(FamilyCoordinator, "family", CONF_FAMILY_INTERVAL),
        lists=make(ListsCoordinator, "lists", CONF_LISTS_INTERVAL),
        meals=make(MealsCoordinator, "meals", CONF_MEALS_INTERVAL),
        device=make(DeviceCoordinator, "device", CONF_DEVICE_INTERVAL),
        photos=make(PhotosCoordinator, "photos", CONF_PHOTOS_INTERVAL),
    )

    # The family coordinator names members for every other platform, so it
    # has to succeed. The rest may fail without blocking setup.
    await runtime.family.async_config_entry_first_refresh()
    await asyncio.gather(
        runtime.calendar.async_config_entry_first_refresh(),
        runtime.lists.async_config_entry_first_refresh(),
    )
    for optional in (runtime.meals, runtime.device, runtime.photos):
        await optional.async_refresh()

    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    entry.async_on_unload(runtime.lists.cancel_list_refreshes)
    return True


async def _async_options_updated(hass: HomeAssistant, entry: SkylightConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: SkylightConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: SkylightConfigEntry) -> bool:
    """Adopt entries from an earlier Skylight integration (config version 2)."""
    if entry.version > 3:
        return False
    if entry.version < 3:
        frame_id = entry.data.get(CONF_FRAME_ID)
        if not frame_id:
            return False
        registry = er.async_get(hass)
        for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
            if reg_entry.unique_id.startswith("skylight_"):
                registry.async_remove(reg_entry.entity_id)
        hass.config_entries.async_update_entry(entry, unique_id=str(frame_id), version=3)
        _LOGGER.info("Migrated Skylight entry %s; old entities were replaced", entry.title)
    return True
