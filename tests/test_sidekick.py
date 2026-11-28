"""Sidekick job runner."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.skylight.sidekick import async_run_intent


def _api(statuses: list[str], attrs: dict | None = None) -> MagicMock:
    api = MagicMock()
    api.create_intent = AsyncMock(
        return_value={"data": {"id": "77", "attributes": {"status": statuses[0], **(attrs or {})}}}
    )
    api.get_intent = AsyncMock(
        side_effect=[{"data": {"id": "77", "attributes": {"status": s}}} for s in statuses[1:]]
    )
    api.get_intent_items = AsyncMock(
        return_value={"data": [{"id": "9", "type": "meal_recipe", "attributes": {"summary": "Tacos"}}]}
    )
    api.put_presigned = AsyncMock()
    return api


async def _no_sleep(_):
    return None


async def test_polls_until_done() -> None:
    api = _api(["pending", "processing", "completed"])
    result = await async_run_intent(api, "100", {"engine": "recipe_importer"}, timeout=60, sleep=_no_sleep)
    assert result.finished and not result.failed and result.status == "completed"
    assert result.created_items == [{"id": "9", "type": "meal_recipe", "summary": "Tacos"}]
    assert api.get_intent.await_count == 2


async def test_failure_is_reported() -> None:
    api = _api(["pending", "failed"])
    result = await async_run_intent(api, "100", {"engine": "recipe_importer"}, timeout=60, sleep=_no_sleep)
    assert result.failed and result.created_items == []


async def test_timeout_leaves_job_running() -> None:
    api = _api(["pending"] * 50)
    result = await async_run_intent(api, "100", {"engine": "create_a_recipe"}, timeout=1, sleep=_no_sleep)
    assert not result.finished and result.status == "pending"


async def test_photo_is_uploaded_to_presigned_url() -> None:
    api = _api(["pending", "completed"], {"attachment_put_url": "https://s3/put"})
    await async_run_intent(
        api,
        "100",
        {"engine": "recipe_importer", "ext": "jpg"},
        timeout=10,
        attachment=(b"img", "image/jpeg"),
        sleep=_no_sleep,
    )
    api.put_presigned.assert_awaited_once_with("https://s3/put", b"img", "image/jpeg")


async def test_photo_without_upload_url_fails() -> None:
    api = _api(["pending"])
    with pytest.raises(ValueError, match="upload URL"):
        await async_run_intent(
            api,
            "100",
            {"engine": "recipe_importer"},
            timeout=10,
            attachment=(b"x", "image/jpeg"),
            sleep=_no_sleep,
        )
