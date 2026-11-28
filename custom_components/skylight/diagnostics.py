"""Diagnostics download (tokens and personal details redacted)."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL
from homeassistant.core import HomeAssistant

from .const import CONF_ACCESS_TOKEN, CONF_DEVICE_FINGERPRINT, CONF_REFRESH_TOKEN
from .data import SkylightConfigEntry

TO_REDACT = {
    CONF_ACCESS_TOKEN,
    CONF_REFRESH_TOKEN,
    CONF_DEVICE_FINGERPRINT,
    CONF_EMAIL,
    "picture",
    "location",
    "calendar_id",
    "source_id",
    "account_id",
}


def _plain(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SkylightConfigEntry
) -> dict[str, Any]:
    rt = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "coordinators": {
            c.name: {
                "last_update_success": c.last_update_success,
                "data": async_redact_data(_plain(c.data), TO_REDACT) if c.data is not None else None,
            }
            for c in rt.coordinators
        },
    }
