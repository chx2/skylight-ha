"""Config flow: sign in with email + password (OAuth2 code + PKCE).

Steps:
  user        -> email + password; we sign in on Skylight's hosted page
                 over HTTPS and exchange the resulting code. The password is
                 never stored.
  browser     -> fallback if Skylight's page changes: open the link, sign in,
                 paste back the address you land on (or just its ?code=).
  pick_frame  -> when the account has several frames.
  reauth / reconfigure -> sign in again, email prefilled.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from typing import Any
import urllib.parse as _up

import aiohttp
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import (
    async_create_clientsession,
    async_get_clientsession,
)
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .api import (
    SkylightAPI,
    SkylightAuthError,
    SkylightError,
    exchange_authorization_code,
)
from .auth import (
    SkylightInvalidCredentials,
    SkylightLoginError,
    async_fetch_authorization_code,
)
from .const import (
    CLIENT_ID,
    CONF_ACCESS_TOKEN,
    CONF_DEVICE_FINGERPRINT,
    CONF_FRAME_ID,
    CONF_FRAME_NAME,
    CONF_PERSON_CALENDARS,
    CONF_REFRESH_TOKEN,
    CONF_SIDEKICK_TIMEOUT,
    DEFAULT_SIDEKICK_TIMEOUT,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    OAUTH_AUTHORIZE_URL,
    OAUTH_REDIRECT_URI,
    OAUTH_SCOPE,
    SCAN_INTERVAL_OPTIONS,
)

_LOGGER = logging.getLogger(__name__)
CONF_CODE = "code"


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorize_url(challenge: str) -> str:
    return f"{OAUTH_AUTHORIZE_URL}?" + _up.urlencode(
        {
            "client_id": CLIENT_ID,
            "response_type": "code",
            "scope": OAUTH_SCOPE,
            "redirect_uri": OAUTH_REDIRECT_URI,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "login",
        }
    )


def extract_code(raw: str) -> str | None:
    """Accept a raw code, ``code=...``, or the whole callback URL."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if "://" in raw or raw.startswith("/") or raw.startswith("?"):
        return _up.parse_qs(_up.urlparse(raw).query or raw.lstrip("?")).get("code", [None])[0]
    if raw.lower().startswith("code="):
        return raw.split("=", 1)[1] or None
    return raw


class SkylightConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 3

    def __init__(self) -> None:
        self._verifier = ""
        self._challenge = ""
        self._email = ""
        self._tokens: dict[str, str] = {}
        self._fingerprint = ""
        self._frames: list[dict[str, str]] = []

    def _auth_url(self) -> str:
        if not self._verifier:
            self._verifier, self._challenge = pkce_pair()
        return authorize_url(self._challenge)

    def _is_resign(self) -> bool:
        return self.source in (SOURCE_REAUTH, SOURCE_RECONFIGURE)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            self._email = user_input[CONF_EMAIL].strip()
            self._verifier = ""
            url = self._auth_url()
            session = async_create_clientsession(
                self.hass, auto_cleanup=False, cookie_jar=aiohttp.CookieJar()
            )
            try:
                code = await async_fetch_authorization_code(
                    session,
                    email=self._email,
                    password=user_input[CONF_PASSWORD],
                    authorize_url=url,
                    redirect_uri=OAUTH_REDIRECT_URI,
                )
            except SkylightInvalidCredentials:
                errors["base"] = "invalid_auth"
            except SkylightLoginError as err:
                _LOGGER.warning("Direct Skylight sign-in failed (%s); using browser sign-in", err)
                return await self.async_step_browser()
            except (aiohttp.ClientError, TimeoutError):
                errors["base"] = "cannot_connect"
            else:
                result = await self._async_finish(code, errors)
                if result is not None:
                    return result
                if errors.get("base") == "code_rejected":
                    return await self.async_step_browser()
            finally:
                # Shares HA's connector: detach instead of closing it.
                session.detach()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_EMAIL, default=self._email or vol.UNDEFINED): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
                    ),
                    vol.Required(CONF_PASSWORD): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_browser(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        url = self._auth_url()
        if user_input is not None:
            code = extract_code(user_input.get(CONF_CODE, ""))
            if not code:
                errors[CONF_CODE] = "invalid_code"
            else:
                result = await self._async_finish(code, errors)
                if result is not None:
                    return result
        return self.async_show_form(
            step_id="browser",
            data_schema=vol.Schema({vol.Required(CONF_CODE): str}),
            description_placeholders={"auth_url": url},
            errors=errors,
        )

    async def _async_finish(self, code: str, errors: dict[str, str]) -> ConfigFlowResult | None:
        session = async_get_clientsession(self.hass)
        if self._is_resign():
            entry = (
                self._get_reauth_entry() if self.source == SOURCE_REAUTH else self._get_reconfigure_entry()
            )
            self._fingerprint = entry.data.get(CONF_DEVICE_FINGERPRINT) or secrets.token_hex(16)
        else:
            self._fingerprint = secrets.token_hex(16)
        try:
            self._tokens = await exchange_authorization_code(session, code, self._verifier, self._fingerprint)
        except SkylightAuthError as err:
            _LOGGER.warning("Skylight rejected the sign-in code: %s", err)
            errors["base"] = "code_rejected"
            return None
        except SkylightError:
            errors["base"] = "cannot_connect"
            return None

        api = SkylightAPI(
            session, self._tokens["access_token"], self._tokens["refresh_token"], self._fingerprint
        )
        try:
            self._frames = await api.get_frames()
        except SkylightError:
            errors["base"] = "cannot_connect"
            return None

        if self._is_resign():
            entry = (
                self._get_reauth_entry() if self.source == SOURCE_REAUTH else self._get_reconfigure_entry()
            )
            if entry.data[CONF_FRAME_ID] not in {f["id"] for f in self._frames}:
                return self.async_abort(reason="wrong_account")
            return self.async_update_reload_and_abort(
                entry,
                data_updates={
                    CONF_ACCESS_TOKEN: self._tokens["access_token"],
                    CONF_REFRESH_TOKEN: self._tokens["refresh_token"],
                    CONF_DEVICE_FINGERPRINT: self._fingerprint,
                    CONF_EMAIL: self._email,
                },
            )

        if not self._frames:
            errors["base"] = "no_frames"
            return None
        if len(self._frames) == 1:
            return await self._async_create(self._frames[0])
        return await self.async_step_pick_frame()

    async def async_step_pick_frame(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        configured = {e.unique_id for e in self._async_current_entries()}
        available = [f for f in self._frames if f["id"] not in configured]
        if not available:
            return self.async_abort(reason="already_configured")
        if user_input is not None:
            frame = next(f for f in available if f["id"] == user_input[CONF_FRAME_ID])
            return await self._async_create(frame)
        return self.async_show_form(
            step_id="pick_frame",
            data_schema=vol.Schema(
                {vol.Required(CONF_FRAME_ID): vol.In({f["id"]: f["name"] for f in available})}
            ),
        )

    async def _async_create(self, frame: dict[str, str]) -> ConfigFlowResult:
        await self.async_set_unique_id(frame["id"])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=frame["name"],
            data={
                CONF_ACCESS_TOKEN: self._tokens["access_token"],
                CONF_REFRESH_TOKEN: self._tokens["refresh_token"],
                CONF_DEVICE_FINGERPRINT: self._fingerprint,
                CONF_FRAME_ID: frame["id"],
                CONF_FRAME_NAME: frame["name"],
                CONF_EMAIL: self._email,
            },
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        self._email = entry_data.get(CONF_EMAIL, "")
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_user()

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._email = self._get_reconfigure_entry().data.get(CONF_EMAIL, "")
        return await self.async_step_user()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> SkylightOptionsFlow:
        return SkylightOptionsFlow()


class SkylightOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={
                    k: int(v) if k in SCAN_INTERVAL_OPTIONS or k == CONF_SIDEKICK_TIMEOUT else v
                    for k, v in user_input.items()
                }
            )
        opts = self.config_entry.options
        seconds = NumberSelector(
            NumberSelectorConfig(
                min=MIN_SCAN_INTERVAL,
                max=MAX_SCAN_INTERVAL,
                step=10,
                unit_of_measurement="s",
                mode=NumberSelectorMode.BOX,
            )
        )
        schema: dict = {
            vol.Optional(key, default=opts.get(key, default)): seconds
            for key, default in SCAN_INTERVAL_OPTIONS.items()
        }
        schema[vol.Optional(CONF_PERSON_CALENDARS, default=opts.get(CONF_PERSON_CALENDARS, True))] = (
            BooleanSelector()
        )
        schema[
            vol.Optional(
                CONF_SIDEKICK_TIMEOUT,
                default=opts.get(CONF_SIDEKICK_TIMEOUT, DEFAULT_SIDEKICK_TIMEOUT),
            )
        ] = NumberSelector(
            NumberSelectorConfig(
                min=15, max=600, step=5, unit_of_measurement="s", mode=NumberSelectorMode.BOX
            )
        )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(schema))
