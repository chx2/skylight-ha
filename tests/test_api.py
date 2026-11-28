"""API client against Home Assistant's mocked HTTP layer."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.skylight.api import (
    SkylightAPI,
    SkylightAPIError,
    SkylightAuthError,
    exchange_authorization_code,
    sigv4_headers,
)
from custom_components.skylight.const import OAUTH_URL

from . import payloads as p


@pytest.fixture
async def session(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    s = aioclient_mock.create_session(hass.loop)
    yield s
    await s.close()


def sequence(aioclient_mock: AiohttpClientMocker, method: str, url: str, replies: list[dict]) -> None:
    """Answer successive calls to one URL with successive replies."""
    queue = list(replies)

    async def _next(m, u, data):
        reply = queue.pop(0)
        return AiohttpClientMockResponse(m, u, **reply)

    getattr(aioclient_mock, method)(url, side_effect=_next)


def sent(aioclient_mock: AiohttpClientMocker, method: str, url: str) -> list[tuple]:
    return [
        c
        for c in aioclient_mock.mock_calls
        if c[0].upper() == method and URL(str(c[1])).with_query(None) == URL(url)
    ]


async def test_refreshes_token_on_401(session, aioclient_mock) -> None:
    saved = AsyncMock()
    api = SkylightAPI(session, "old", "r1", "fp", token_update_cb=saved)
    sequence(aioclient_mock, "get", f"{p.API}/frames", [{"status": 401}, {"json": p.frames()}])
    aioclient_mock.post(OAUTH_URL, json={"access_token": "new", "refresh_token": "r2"})
    assert await api.get_frames() == [{"id": p.FRAME_ID, "name": "Family"}]
    gets = sent(aioclient_mock, "GET", f"{p.API}/frames")
    assert gets[0][3]["Authorization"] == "Bearer old"
    assert gets[1][3]["Authorization"] == "Bearer new"
    form = sent(aioclient_mock, "POST", OAUTH_URL)[0][2]
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "r1"
    saved.assert_awaited_once_with("new", "r2")
    assert api.refresh_token == "r2"


async def test_auth_error_when_refresh_rejected(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "old", "r1")
    aioclient_mock.get(f"{p.API}/frames", status=401)
    aioclient_mock.post(OAUTH_URL, status=401, text="nope")
    with pytest.raises(SkylightAuthError):
        await api.get_frames()


async def test_auth_error_when_still_401(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "old", "r1")
    aioclient_mock.get(f"{p.API}/frames", status=401)
    aioclient_mock.post(OAUTH_URL, json={"access_token": "new"})
    with pytest.raises(SkylightAuthError):
        await api.get_frames()
    assert len(sent(aioclient_mock, "GET", f"{p.API}/frames")) == 2


async def test_api_error_carries_status(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "t", "r")
    aioclient_mock.post(f"{p.FRAME}/meals/recipes", status=422, text='{"errors":["bad"]}')
    with pytest.raises(SkylightAPIError) as err:
        await api.create_recipe(p.FRAME_ID, "X")
    assert err.value.status == 422


async def test_etag_cache(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "t", "r")
    sequence(
        aioclient_mock,
        "get",
        f"{p.API}/frames",
        [{"json": p.frames(), "headers": {"ETag": 'W/"1"'}}, {"status": 304}],
    )
    assert await api.get_frames() == await api.get_frames()
    assert sent(aioclient_mock, "GET", f"{p.API}/frames")[1][3]["If-None-Match"] == 'W/"1"'


async def test_meal_sitting_summary_blank_with_recipe(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "t", "r")
    aioclient_mock.post(f"{p.FRAME}/meals/sittings", json={})
    await api.create_meal_sitting(
        p.FRAME_ID, date="2026-12-01", meal_category_id=p.DINNER, recipe_id=p.RECIPE_TACOS, summary="ignored"
    )
    await api.create_meal_sitting(
        p.FRAME_ID, date="2026-12-01", meal_category_id=p.DINNER, summary="Leftovers"
    )
    with_recipe, free = (c[2] for c in sent(aioclient_mock, "POST", f"{p.FRAME}/meals/sittings"))
    assert with_recipe["summary"] == "" and with_recipe["meal_recipe_id"] == p.RECIPE_TACOS
    assert free["summary"] == "Leftovers" and "meal_recipe_id" not in free


async def test_event_update_and_delete_scopes(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "t", "r")
    url = f"{p.FRAME}/calendar_events/7002-1767018600"
    aioclient_mock.put(url, json={})
    aioclient_mock.delete(url, json={})
    await api.update_calendar_event(p.FRAME_ID, "7002-1767018600", {"category_ids": [p.ALEX]}, "one")
    await api.delete_calendar_event(p.FRAME_ID, "7002-1767018600", "future")
    assert sent(aioclient_mock, "PUT", url)[0][2] == {"category_ids": [p.ALEX], "apply_to": "one"}
    assert sent(aioclient_mock, "DELETE", url)[0][1].query["apply_to"] == "future"


async def test_chore_completion_bodies(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "t", "r")
    url = f"{p.FRAME}/chores/801/completions"
    aioclient_mock.put(url, json={})
    await api.set_chore_completion(
        p.FRAME_ID,
        "801",
        complete=True,
        completed_on="2026-11-27",
        instance_date="2026-11-27",
        instance_time="14:00",
        category_id=p.SAM,
    )
    await api.set_chore_completion(
        p.FRAME_ID, "801", complete=False, completed_on="2026-11-27", category_id=p.SAM
    )
    done, undone = (c[2] for c in sent(aioclient_mock, "PUT", url))
    assert done == {
        "status": "complete",
        "instance_date": "2026-11-27",
        "instance_time": "14:00",
        "completed_on": "2026-11-27",
        "category_id": p.SAM,
    }
    assert undone == {"status": "pending"}


async def test_grocery_and_recipe_delete(session, aioclient_mock) -> None:
    api = SkylightAPI(session, "t", "r")
    grocery = f"{p.FRAME}/meals/recipes/{p.RECIPE_TACOS}/add_to_grocery_list"
    aioclient_mock.post(grocery, json={})
    aioclient_mock.delete(f"{p.FRAME}/meals/recipes/{p.RECIPE_TACOS}", json={})
    await api.add_recipe_to_grocery_list(p.FRAME_ID, p.RECIPE_TACOS)
    await api.delete_recipe(p.FRAME_ID, p.RECIPE_TACOS, include_meals=True)
    assert sent(aioclient_mock, "POST", grocery)[0][2] == {"draft": False}
    delete = sent(aioclient_mock, "DELETE", f"{p.FRAME}/meals/recipes/{p.RECIPE_TACOS}")[0]
    assert delete[1].query["apply_to_sittings"] == "true"


async def test_code_exchange(session, aioclient_mock) -> None:
    aioclient_mock.post(OAUTH_URL, json={"access_token": "a", "refresh_token": "b"})
    tokens = await exchange_authorization_code(session, "CODE", "VERIFIER", "fp")
    body = sent(aioclient_mock, "POST", OAUTH_URL)[0][2]
    assert tokens == {"access_token": "a", "refresh_token": "b"}
    assert body["code"] == "CODE" and body["code_verifier"] == "VERIFIER"
    assert body["grant_type"] == "authorization_code"


async def test_code_exchange_needs_refresh_token(session, aioclient_mock) -> None:
    aioclient_mock.post(OAUTH_URL, json={"access_token": "a"})
    with pytest.raises(SkylightAuthError):
        await exchange_authorization_code(session, "CODE", "V", "fp")


def test_sigv4_is_deterministic_and_signs_sdk_headers() -> None:
    args = (
        "PUT",
        "https://b.s3.us-east-1.amazonaws.com/k/x.jpg?x-id=PutObject",
        "image/jpeg",
        b"data",
        "AK",
        "SK",
        "TOK",
        "us-east-1",
    )
    kw = {"now": datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC), "invocation_id": "inv"}
    one, two = sigv4_headers(*args, **kw), sigv4_headers(*args, **kw)
    assert one == two
    auth = one["Authorization"]
    assert auth.startswith("AWS4-HMAC-SHA256 Credential=AK/20260102/us-east-1/s3/aws4_request")
    assert "SignedHeaders=amz-sdk-invocation-id;amz-sdk-request;content-type;host;if-none-match;" in auth
    assert one["x-amz-date"] == "20260102T030405Z"
    assert "host" not in one
