"""Password sign-in on Skylight's hosted page (no browser)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.skylight.auth import (
    SkylightInvalidCredentials,
    SkylightLoginError,
    async_fetch_authorization_code,
)
from custom_components.skylight.config_flow import authorize_url
from custom_components.skylight.const import OAUTH_AUTHORIZE_URL, OAUTH_REDIRECT_URI

SESSION_NEW = "https://app.ourskylight.com/auth/session/new"
SESSION = "https://app.ourskylight.com/auth/session"
FORM = """<html><body>
<form action="/auth/session" method="post">
  <input type="hidden" name="authenticity_token" value="CSRF123">
  <input type="email" name="email"><input type="password" name="password">
</form></body></html>"""


@pytest.fixture
async def session(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker):
    s = aioclient_mock.create_session(hass.loop)
    yield s
    await s.close()


def _redirect(to: str):
    return {"status": 302, "headers": {"Location": to}}


def _route(aioclient_mock, method: str, url: str, replies: list[dict]) -> None:
    queue = list(replies)

    async def _next(m, u, data):
        return AiohttpClientMockResponse(m, u, **queue.pop(0))

    getattr(aioclient_mock, method)(url, side_effect=_next)


async def _login(session, password: str = "pw") -> str:
    return await async_fetch_authorization_code(
        session,
        email="me@example.com",
        password=password,
        authorize_url=authorize_url("CHALLENGE"),
        redirect_uri=OAUTH_REDIRECT_URI,
    )


async def test_signs_in_and_returns_code(session, aioclient_mock) -> None:
    _route(
        aioclient_mock,
        "get",
        OAUTH_AUTHORIZE_URL,
        [_redirect("/auth/session/new"), _redirect(f"{OAUTH_REDIRECT_URI}?code=THECODE")],
    )
    aioclient_mock.get(SESSION_NEW, text=FORM)
    aioclient_mock.post(SESSION, **_redirect("/oauth/authorize?client_id=x"))
    assert await _login(session) == "THECODE"
    form = next(c for c in aioclient_mock.mock_calls if c[0].upper() == "POST")[2]
    assert form == {"authenticity_token": "CSRF123", "email": "me@example.com", "password": "pw"}
    # The redirect URI itself is never requested.
    assert not any(str(c[1]).startswith(OAUTH_REDIRECT_URI) for c in aioclient_mock.mock_calls)


async def test_wrong_password_shows_form_again(session, aioclient_mock) -> None:
    aioclient_mock.get(OAUTH_AUTHORIZE_URL, **_redirect("/auth/session/new"))
    aioclient_mock.get(SESSION_NEW, text=FORM)
    aioclient_mock.post(SESSION, text=FORM)
    with pytest.raises(SkylightInvalidCredentials):
        await _login(session, "wrong")


async def test_page_without_form(session, aioclient_mock) -> None:
    aioclient_mock.get(OAUTH_AUTHORIZE_URL, text="<html>captcha</html>")
    with pytest.raises(SkylightLoginError, match="No sign-in form"):
        await _login(session)


async def test_oauth_error_redirect(session, aioclient_mock) -> None:
    aioclient_mock.get(OAUTH_AUTHORIZE_URL, **_redirect(f"{OAUTH_REDIRECT_URI}?error=access_denied"))
    with pytest.raises(SkylightLoginError, match="access_denied"):
        await _login(session)


async def test_unexpected_final_page(session, aioclient_mock) -> None:
    aioclient_mock.get(OAUTH_AUTHORIZE_URL, **_redirect("/auth/session/new"))
    aioclient_mock.get(SESSION_NEW, text=FORM)
    aioclient_mock.post(SESSION, text="<html>Verify your device</html>")
    with pytest.raises(SkylightLoginError, match="unexpected page"):
        await _login(session)
