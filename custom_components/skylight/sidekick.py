"""Run Skylight Sidekick (AI) jobs and wait for them to finish.

A Sidekick job is an "auto creation intent": POST it, then poll its status
until it settles. The web app polls with backoff (300 ms doubling, capped at
2 s); we do the same, bounded by a timeout.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import logging
from typing import Any

from .api import SkylightAPI
from .const import SIDEKICK_FAILED_STATUSES, SIDEKICK_PENDING_STATUSES

_LOGGER = logging.getLogger(__name__)


@dataclass
class SidekickResult:
    intent_id: str
    engine: str
    status: str
    finished: bool
    failed: bool
    attributes: dict[str, Any] = field(default_factory=dict)
    created_items: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "engine": self.engine,
            "status": self.status,
            "finished": self.finished,
            "failed": self.failed,
            "error": self.attributes.get("error") or self.attributes.get("error_message"),
            "created_items": self.created_items,
        }


def _intent(doc: dict) -> tuple[str, dict]:
    data = (doc or {}).get("data") or {}
    return str(data.get("id") or ""), data.get("attributes") or {}


def _flatten_items(doc: dict) -> list[dict[str, Any]]:
    out = []
    for item in (doc or {}).get("data") or []:
        attrs = item.get("attributes") or {}
        out.append({"id": str(item.get("id")), "type": item.get("type"), **attrs})
    return out


async def async_run_intent(
    api: SkylightAPI,
    frame_id: str,
    body: dict[str, Any],
    *,
    timeout: float,
    attachment: tuple[bytes, str] | None = None,
    sleep=asyncio.sleep,
) -> SidekickResult:
    """Create an intent, upload its attachment if any, and wait for it."""
    engine = str(body.get("engine"))
    created = await api.create_intent(frame_id, body)
    intent_id, attrs = _intent(created)
    if not intent_id:
        raise ValueError("Skylight didn't return a Sidekick job id")

    if attachment is not None:
        put_url = attrs.get("attachment_put_url")
        if not put_url:
            raise ValueError("Skylight didn't return an upload URL for the photo")
        await api.put_presigned(put_url, attachment[0], attachment[1])

    status = str(attrs.get("status") or "pending")
    delay = 0.3
    waited = 0.0
    while status in SIDEKICK_PENDING_STATUSES and waited < timeout:
        await sleep(delay)
        waited += delay
        delay = min(delay * 2, 2.0)
        _, attrs = _intent(await api.get_intent(frame_id, intent_id))
        status = str(attrs.get("status") or status)

    finished = status not in SIDEKICK_PENDING_STATUSES
    failed = status in SIDEKICK_FAILED_STATUSES
    items: list[dict[str, Any]] = []
    if finished and not failed:
        try:
            items = _flatten_items(await api.get_intent_items(frame_id, intent_id))
        except Exception as err:
            _LOGGER.debug("Reading Sidekick items for %s failed: %s", intent_id, err)
    return SidekickResult(
        intent_id=intent_id,
        engine=engine,
        status=status,
        finished=finished,
        failed=failed,
        attributes=attrs,
        created_items=items,
    )
