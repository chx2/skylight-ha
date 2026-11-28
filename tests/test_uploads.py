"""Photo upload and Sidekick photo import (file access + S3)."""

from __future__ import annotations

from pathlib import Path
import re

from homeassistant.core import HomeAssistant

from custom_components.skylight.const import DOMAIN

from . import payloads as p
from .conftest import calls

S3 = "https://bucket.s3.us-east-1.amazonaws.com"


async def test_upload_media(hass: HomeAssistant, aioclient_mock, setup_integration, tmp_path: Path) -> None:
    photo = tmp_path / "beach.JPEG"
    photo.write_bytes(b"\xff\xd8jpeg")
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    aioclient_mock.get(
        f"{p.API}/messages/cloud_upload_credentials",
        json={
            "data": {
                "credentials": {"access_key_id": "AK", "secret_access_key": "SK", "session_token": "TOK"},
                "bucket": "bucket",
                "region": "us-east-1",
                "key_prefix": "uploads/",
            }
        },
    )
    aioclient_mock.put(re.compile(rf"{re.escape(S3)}/uploads/.+\.jpg"), headers={"ETag": '"abc"'})
    aioclient_mock.post(f"{p.API}/messages/uploads", json={"data": {"message_ids": ["M2"]}})
    await hass.services.async_call(
        DOMAIN, "upload_media", {"file_path": str(photo), "caption": "Hi"}, blocking=True
    )
    put = next(c for c in aioclient_mock.mock_calls if c[0].upper() == "PUT")
    assert put[2] == b"\xff\xd8jpeg"
    assert put[3]["Content-Type"] == "image/jpeg" and put[3]["Authorization"].startswith("AWS4-HMAC-SHA256")
    notify = next(c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/messages/uploads"))[2]
    assert notify["ext"] == "jpg" and notify["caption"] == "Hi" and notify["frame_ids"] == [p.FRAME_ID]
    assert notify["file_upload"]["etag"] == '"abc"'


async def test_import_recipe_from_photo(
    hass: HomeAssistant, aioclient_mock, setup_integration, tmp_path: Path
) -> None:
    photo = tmp_path / "card.png"
    photo.write_bytes(b"png")
    hass.config.allowlist_external_dirs = {str(tmp_path)}
    aioclient_mock.post(
        f"{p.FRAME}/auto_creation_intents",
        json={
            "data": {
                "id": "60",
                "attributes": {"status": "pending", "attachment_put_url": "https://s3.example.com/put?sig=1"},
            }
        },
    )
    aioclient_mock.put("https://s3.example.com/put", json={})
    aioclient_mock.get(
        f"{p.FRAME}/auto_creation_intents/60",
        json={"data": {"id": "60", "attributes": {"status": "completed"}}},
    )
    aioclient_mock.get(f"{p.FRAME}/auto_creation_intents/60/created_items", json={"data": []})
    resp = await hass.services.async_call(
        DOMAIN, "import_recipe_from_photo", {"file_path": str(photo)}, blocking=True, return_response=True
    )
    body = calls(aioclient_mock, "POST", "/auto_creation_intents")[0][2]
    assert body["ext"] == "png" and body["created_via"] == "app_photo_picker"
    put = next(c for c in aioclient_mock.mock_calls if c[0].upper() == "PUT")
    assert put[2] == b"png" and put[3]["Content-Type"] == "image/png"
    assert resp["status"] == "completed"
