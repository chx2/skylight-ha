"""Async client for Skylight's (unofficial) cloud API.

Request shapes are taken from Skylight's own web app bundle and from captured
traffic. Every body here is flat JSON (no JSON:API envelope) because that is
what the web app sends. Where a shape is still unverified it says so.

Kept free of Home Assistant imports so it can be tested on its own.

Portions adapted from earlier MIT-licensed work; see NOTICE.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
import hashlib
import hmac
import json as _json
import logging
from typing import Any
from urllib.parse import quote, urlparse
import uuid

import aiohttp
from yarl import URL

from .const import (
    API_VERSION,
    BASE_URL,
    CHORE_STATUS_COMPLETE,
    CHORE_STATUS_PENDING,
    CLIENT_ID,
    OAUTH_REDIRECT_URI,
    OAUTH_SCOPE,
    OAUTH_URL,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)

TokenUpdateCallback = Callable[[str, str], Awaitable[None]]

_TIMEOUT = aiohttp.ClientTimeout(total=20)
_UPLOAD_TIMEOUT = aiohttp.ClientTimeout(total=120)


class SkylightError(Exception):
    """Base error."""


class SkylightAuthError(SkylightError):
    """Authentication failed and could not be recovered by refreshing."""


class SkylightAPIError(SkylightError):
    """Skylight answered with an error."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class SkylightConnectionError(SkylightError):
    """Skylight couldn't be reached."""


def _compact(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Drop ``None`` values."""
    return {k: v for k, v in fields.items() if v is not None}


def _device_fields(fingerprint: str) -> dict[str, str]:
    return {
        "skylight_api_client_device_fingerprint": fingerprint,
        "skylight_api_client_device_platform": "web",
        "skylight_api_client_device_name": "home-assistant",
        "skylight_api_client_device_os_version": "unknown",
        "skylight_api_client_device_app_version": "unknown",
        "skylight_api_client_device_hardware": "3",
    }


async def _post_token(session: aiohttp.ClientSession, payload: dict[str, str]) -> dict:
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    try:
        async with session.post(OAUTH_URL, data=payload, headers=headers, timeout=_TIMEOUT) as resp:
            text = await resp.text()
            if resp.status in (400, 401, 403):
                raise SkylightAuthError(f"Token request rejected ({resp.status})")
            if resp.status != 200:
                raise SkylightAPIError(f"Token endpoint error ({resp.status}): {text[:200]}", resp.status)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise SkylightConnectionError(f"Couldn't reach Skylight: {err}") from err
    data = _json.loads(text)
    if not data.get("access_token"):
        raise SkylightAuthError("Token response had no access_token")
    return data


async def exchange_authorization_code(
    session: aiohttp.ClientSession,
    code: str,
    code_verifier: str,
    device_fingerprint: str,
) -> dict[str, str]:
    """Exchange an OAuth authorization code (PKCE) for tokens."""
    data = await _post_token(
        session,
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": CLIENT_ID,
            "redirect_uri": OAUTH_REDIRECT_URI,
            "code_verifier": code_verifier,
            "scope": OAUTH_SCOPE,
            "source": "js-mobile",
            **_device_fields(device_fingerprint),
        },
    )
    if not data.get("refresh_token"):
        raise SkylightAuthError("Token response had no refresh_token")
    return {"access_token": data["access_token"], "refresh_token": data["refresh_token"]}


def sigv4_headers(
    method: str,
    url: str,
    content_type: str,
    body: bytes,
    access_key: str,
    secret_key: str,
    session_token: str,
    region: str,
    *,
    now: datetime | None = None,
    invocation_id: str | None = None,
) -> dict[str, str]:
    """AWS SigV4 headers for Skylight's photo S3 bucket.

    The bucket policy requires the aws-sdk-js headers below to be *signed*,
    otherwise S3 answers 403.
    """
    parsed = urlparse(url)
    now = now or datetime.now(tz=UTC)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()
    invocation_id = invocation_id or str(uuid.uuid4())
    user_agent = (
        "aws-sdk-js/3.928.0 ua/2.1 os/Windows lang/js md/browser#Firefox_unknown api/s3#3.928.0 m/a,b,E,e"
    )
    to_sign = {
        "amz-sdk-invocation-id": invocation_id,
        "amz-sdk-request": "attempt=1; max=3",
        "content-type": content_type,
        "host": parsed.netloc,
        "if-none-match": "*",
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "x-amz-security-token": session_token,
        "x-amz-user-agent": user_agent,
    }
    canonical_headers = "".join(f"{k}:{v}\n" for k, v in sorted(to_sign.items()))
    signed = ";".join(sorted(to_sign))
    query = parsed.query
    canonical_qs = (
        "&".join(
            f"{quote(k, safe='')}={quote(v, safe='')}"
            for k, v in sorted((p.split("=", 1) + [""])[:2] for p in query.split("&") if p)
        )
        if query
        else ""
    )
    canonical_request = "\n".join(
        [method, parsed.path or "/", canonical_qs, canonical_headers, signed, payload_hash]
    )
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode()).hexdigest(),
        ]
    )

    def _h(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode(), hashlib.sha256).digest()

    key = _h(_h(_h(_h(f"AWS4{secret_key}".encode(), date_stamp), region), "s3"), "aws4_request")
    signature = hmac.new(key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    headers = {k: v for k, v in to_sign.items() if k != "host"}
    headers["Content-Type"] = headers.pop("content-type")
    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed}, Signature={signature}"
    )
    return headers


class SkylightAPI:
    """Skylight API client bound to one account."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        access_token: str,
        refresh_token: str,
        device_fingerprint: str = "",
        token_update_cb: TokenUpdateCallback | None = None,
    ) -> None:
        self._session = session
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._fingerprint = device_fingerprint
        self._token_update_cb = token_update_cb
        self._etags: dict[str, tuple[str, str]] = {}

    @property
    def access_token(self) -> str:
        return self._access_token

    @property
    def refresh_token(self) -> str:
        return self._refresh_token

    # ── Transport ──────────────────────────────────────────────────────

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        cacheable: bool = False,
        _retry: bool = True,
    ) -> Any:
        url = URL(f"{BASE_URL}/api{path}")
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._access_token}",
            "User-Agent": USER_AGENT,
            "Skylight-Api-Version": API_VERSION,
        }
        clean_params = _compact(params or {}) or None
        cache_key: str | None = None
        if cacheable and method == "GET":
            cache_key = str(url.with_query(clean_params or {}))
            if cached := self._etags.get(cache_key):
                headers["If-None-Match"] = cached[0]
        try:
            async with self._session.request(
                method,
                url,
                headers=headers,
                params=clean_params,
                json=json_body,
                timeout=_TIMEOUT,
            ) as resp:
                status = resp.status
                text = await resp.text()
                etag = resp.headers.get("ETag")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SkylightConnectionError(f"{method} {path}: {err}") from err

        if status == 304 and cache_key and cache_key in self._etags:
            text = self._etags[cache_key][1]
            return _json.loads(text) if text else {}
        if status == 401 and _retry:
            await self.async_refresh_tokens()
            return await self._request(
                method,
                path,
                params=params,
                json_body=json_body,
                cacheable=cacheable,
                _retry=False,
            )
        if status == 401:
            raise SkylightAuthError("Skylight rejected the refreshed token")
        if status >= 400:
            _LOGGER.debug(
                "Skylight %s %s -> %s; sent=%s; got=%s",
                method,
                path,
                status,
                _json.dumps(json_body) if json_body is not None else "<none>",
                text[:500],
            )
            raise SkylightAPIError(f"{method} {path} -> {status}: {text[:200]}", status)
        if cache_key and etag:
            if len(self._etags) >= 64:
                self._etags.clear()
            self._etags[cache_key] = (etag, text)
        return _json.loads(text) if text else {}

    async def async_refresh_tokens(self) -> None:
        """Refresh the access token and report the new pair."""
        data = await _post_token(
            self._session,
            {
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
                "client_id": CLIENT_ID,
                "scope": OAUTH_SCOPE,
                "source": "web",
                **_device_fields(self._fingerprint),
            },
        )
        self._access_token = data["access_token"]
        self._refresh_token = data.get("refresh_token") or self._refresh_token
        if self._token_update_cb is not None:
            try:
                await self._token_update_cb(self._access_token, self._refresh_token)
            except Exception:
                _LOGGER.exception("Saving refreshed Skylight tokens failed")

    # ── Frames and devices ──────────────────────────────────────────────

    async def get_frames(self) -> list[dict[str, str]]:
        data = await self._request("GET", "/frames", cacheable=True)
        out = []
        for item in data.get("data", []) or []:
            if (fid := item.get("id")) is None:
                continue
            attrs = item.get("attributes") or {}
            name = attrs.get("household_name") or attrs.get("name") or f"Skylight {fid}"
            out.append({"id": str(fid), "name": name})
        return out

    async def get_plus_access(self) -> dict:
        """Skylight Plus status for the account. Response attributes are UNVERIFIED."""
        return await self._request("GET", "/plus_access", cacheable=True)

    async def get_frame(self, frame_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}", cacheable=True)

    async def get_devices(self, frame_id: str) -> list[dict]:
        resp = await self._request("GET", f"/frames/{frame_id}/devices", cacheable=True)
        return [
            {"id": str(d["id"]), "attributes": d.get("attributes") or {}}
            for d in resp.get("data", []) or []
            if d.get("id") is not None
        ]

    async def patch_device(self, frame_id: str, device_id: str, attributes: dict) -> dict:
        return await self._request("PATCH", f"/frames/{frame_id}/devices/{device_id}", json_body=attributes)

    # ── Calendar ────────────────────────────────────────────────────────

    async def get_calendar_events(self, frame_id: str, date_min: str, date_max: str, tz: str) -> dict:
        return await self._request(
            "GET",
            f"/frames/{frame_id}/calendar_events",
            params={
                "date_min": date_min,
                "date_max": date_max,
                "timezone": tz,
                "include": "categories,calendar_account",
            },
        )

    async def get_source_calendars(self, frame_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}/source_calendars", cacheable=True)

    async def get_categories(self, frame_id: str) -> dict:
        return await self._request(
            "GET",
            f"/frames/{frame_id}/categories",
            params={"include_profiles": "true"},
            cacheable=True,
        )

    async def create_calendar_event(self, frame_id: str, body: dict) -> dict:
        """Create an event.

        Body keys (web app): summary, kind, category_ids, starts_at, ends_at,
        all_day, rrule (list of ``RRULE:...``), location, description,
        emoji_icon, calendar_id + calendar_account_id (both needed to land on a
        synced Google/iCloud calendar), timezone, countdown_enabled.
        """
        payload = {"kind": "standard", **_compact(body)}
        return await self._request("POST", f"/frames/{frame_id}/calendar_events", json_body=payload)

    async def update_calendar_event(
        self, frame_id: str, event_id: str, body: dict, apply_to: str | None = None
    ) -> dict:
        payload = dict(body)
        if apply_to:
            payload["apply_to"] = apply_to
        return await self._request("PUT", f"/frames/{frame_id}/calendar_events/{event_id}", json_body=payload)

    async def delete_calendar_event(self, frame_id: str, event_id: str, apply_to: str | None = None) -> None:
        """Delete an event, or some of a repeating one.

        Other clients have seen this work live for one-off events, and for
        ``apply_to=all`` with an occurrence's id (the reply is
        ``{"meta": {"destroyed_id": ...}}``). "one" and "future" are the web
        app's other values, and are UNVERIFIED for events. Skylight rejects
        ``apply_to`` for one-off meals and chores, so it's left out for one-off
        events too.
        """
        await self._request(
            "DELETE",
            f"/frames/{frame_id}/calendar_events/{event_id}",
            params={"apply_to": apply_to},
        )

    # ── Lists ───────────────────────────────────────────────────────────

    async def get_lists(self, frame_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}/lists")

    async def get_list(self, frame_id: str, list_id: str) -> dict:
        return await self._request(
            "GET", f"/frames/{frame_id}/lists/{list_id}", params={"include": "list_items"}
        )

    async def create_list(self, frame_id: str, label: str, kind: str, color: str | None = None) -> dict:
        return await self._request(
            "POST",
            f"/frames/{frame_id}/lists",
            json_body=_compact({"label": label, "kind": kind, "color": color}),
        )

    async def delete_list(self, frame_id: str, list_id: str) -> None:
        await self._request("DELETE", f"/frames/{frame_id}/lists/{list_id}")

    async def add_list_item(
        self, frame_id: str, list_id: str, label: str, section: str | None = None
    ) -> dict:
        return await self._request(
            "POST",
            f"/frames/{frame_id}/lists/{list_id}/list_items",
            json_body=_compact({"label": label, "section": section}),
        )

    async def update_list_item(self, frame_id: str, list_id: str, item_id: str, attrs: dict) -> dict:
        return await self._request(
            "PUT",
            f"/frames/{frame_id}/lists/{list_id}/list_items/{item_id}",
            json_body=attrs,
        )

    async def delete_list_item(self, frame_id: str, list_id: str, item_id: str) -> None:
        await self._request("DELETE", f"/frames/{frame_id}/lists/{list_id}/list_items/{item_id}")

    # ── Chores and Task Box ─────────────────────────────────────────────

    async def get_chores(self, frame_id: str, after: str, before: str) -> dict:
        return await self._request(
            "GET",
            f"/frames/{frame_id}/chores",
            params={
                "after": after,
                "before": before,
                "include_late": "true",
                "include_up_for_grabs": "true",
            },
        )

    async def create_chores(
        self,
        frame_id: str,
        summary: str,
        start: str,
        category_ids: list[str],
        *,
        description: str | None = None,
        start_time: str | None = None,
        routine: bool = False,
        up_for_grabs: bool = False,
        recurrence_set: str | None = None,
        recurring_until: str | None = None,
        renewal_interval: int | None = None,
        renewal_unit: str | None = None,
        reward_points: int | None = None,
        emoji: str | None = None,
    ) -> dict:
        """Create one chore per category (``chores/create_multiple``).

        Captured body: every key up to ``category_ids`` is sent, nulls included.
        ``recurrence_set`` is a list of ``RRULE:...``, and stars and emoji are
        only there when set. Other clients have seen both work live.
        """
        if recurrence_set and not recurrence_set.upper().startswith("RRULE:"):
            recurrence_set = f"RRULE:{recurrence_set}"
        return await self._request(
            "POST",
            f"/frames/{frame_id}/chores/create_multiple",
            json_body={
                "start": start,
                "up_for_grabs": up_for_grabs,
                "routine": routine,
                "start_time": start_time,
                "recurrence_set": [recurrence_set] if recurrence_set else None,
                "renewal_interval": renewal_interval,
                "renewal_unit": renewal_unit,
                "recurring_until": recurring_until,
                "summary": summary,
                "description": description,
                "category_ids": [str(c) for c in category_ids],
                **_compact({"reward_points": reward_points, "emoji_icon": emoji}),
            },
        )

    async def update_chore(
        self,
        frame_id: str,
        chore_id: str,
        attributes: dict,
        *,
        apply_to: str | None = None,
        category_ids: list[str] | None = None,
    ) -> dict:
        """Change a chore.

        With ``apply_to``, ``chore_id`` must be the whole id from the chore
        list: its date is what says which occurrence is meant.
        """
        body = dict(attributes)
        if apply_to:
            body["apply_to"] = apply_to
        if category_ids is not None:
            body["category_ids"] = [str(c) for c in category_ids]
        return await self._request("PUT", f"/frames/{frame_id}/chores/{chore_id}", json_body=body)

    async def set_chore_completion(
        self,
        frame_id: str,
        chore_id: str,
        *,
        complete: bool,
        completed_on: str | None = None,
        instance_date: str | None = None,
        instance_time: str | None = None,
        category_id: str | None = None,
    ) -> dict:
        """Tick or un-tick a chore (``PUT chores/{series}/completions``).

        ``category_id`` says who did an up-for-grabs chore, and is required to
        complete one. Other clients report that Skylight rejects it (422) for a
        chore that's assigned to someone.
        """
        body = _compact(
            {
                "status": CHORE_STATUS_COMPLETE if complete else CHORE_STATUS_PENDING,
                "instance_date": instance_date,
                "instance_time": instance_time,
                "completed_on": completed_on if complete else None,
                "category_id": category_id if complete else None,
            }
        )
        return await self._request("PUT", f"/frames/{frame_id}/chores/{chore_id}/completions", json_body=body)

    async def delete_chore(self, frame_id: str, chore_id: str, apply_to: str | None = None) -> None:
        """Delete a chore.

        ``apply_to`` is required for repeating chores and rejected (400) for
        others. As with updates, the whole id says which occurrence is meant.
        """
        await self._request(
            "DELETE",
            f"/frames/{frame_id}/chores/{chore_id}",
            params={"apply_to": apply_to},
        )

    async def get_task_box(self, frame_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}/task_box/items")

    async def create_task_box_item(self, frame_id: str, attrs: dict) -> dict:
        return await self._request("POST", f"/frames/{frame_id}/task_box/items", json_body=_compact(attrs))

    async def update_task_box_item(self, frame_id: str, item_id: str, attrs: dict) -> dict:
        return await self._request(
            "PATCH",
            f"/frames/{frame_id}/task_box/items/{item_id}",
            json_body={"id": item_id, **attrs},
        )

    async def delete_task_box_item(self, frame_id: str, item_id: str) -> None:
        await self._request("DELETE", f"/frames/{frame_id}/task_box/items/{item_id}")

    # ── Rewards ─────────────────────────────────────────────────────────

    async def get_reward_points(self, frame_id: str) -> Any:
        return await self._request("GET", f"/frames/{frame_id}/reward_points")

    async def get_rewards(self, frame_id: str, redeemed_at_min: str | None = None) -> dict:
        return await self._request(
            "GET",
            f"/frames/{frame_id}/rewards",
            params={"redeemed_at_min": redeemed_at_min},
        )

    async def create_reward(self, frame_id: str, body: dict) -> dict:
        """Create a reward per member. INFERRED flat body with ``category_ids``."""
        return await self._request("POST", f"/frames/{frame_id}/rewards", json_body=_compact(body))

    async def update_reward(self, frame_id: str, reward_id: str, body: dict) -> dict:
        return await self._request("PATCH", f"/frames/{frame_id}/rewards/{reward_id}", json_body=body)

    async def delete_reward(self, frame_id: str, reward_id: str) -> None:
        await self._request("DELETE", f"/frames/{frame_id}/rewards/{reward_id}")

    async def redeem_reward(self, frame_id: str, reward_id: str) -> dict:
        return await self._request("POST", f"/frames/{frame_id}/rewards/{reward_id}/redeem")

    async def unredeem_reward(self, frame_id: str, reward_id: str) -> dict:
        return await self._request("POST", f"/frames/{frame_id}/rewards/{reward_id}/unredeem")

    # ── Meals ───────────────────────────────────────────────────────────

    async def get_meal_categories(self, frame_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}/meals/categories")

    async def get_meal_sittings(self, frame_id: str, date_min: str, date_max: str) -> dict:
        return await self._request(
            "GET",
            f"/frames/{frame_id}/meals/sittings",
            params={
                "date_min": date_min,
                "date_max": date_max,
                "include": "meal_category,meal_recipe,profiles",
            },
        )

    async def create_meal_sitting(
        self,
        frame_id: str,
        *,
        date: str,
        meal_category_id: str,
        recipe_id: str | None = None,
        summary: str | None = None,
        description: str | None = None,
        note: str | None = None,
        rrule: str | None = None,
        add_to_grocery_list: bool = False,
        profile_ids: list[str] | None = None,
    ) -> dict:
        """Plan a meal. With a recipe, ``summary`` must be blank (live 422)."""
        body: dict[str, Any] = {
            "date": date,
            "meal_category_id": str(meal_category_id),
            "add_to_grocery_list": add_to_grocery_list,
            **_compact(
                {
                    "meal_recipe_id": recipe_id,
                    "description": description,
                    "note": note,
                    "rrule": rrule,
                    "profile_ids": profile_ids,
                }
            ),
        }
        body["summary"] = "" if recipe_id else (summary or "")
        return await self._request("POST", f"/frames/{frame_id}/meals/sittings", json_body=body)

    async def update_meal_sitting(
        self,
        frame_id: str,
        sitting_id: str,
        instance_date: str,
        body: dict,
        apply_to: str | None = None,
    ) -> dict:
        return await self._request(
            "PATCH",
            f"/frames/{frame_id}/meals/sittings/{sitting_id}/instances/{instance_date}",
            params={"apply_to": apply_to},
            json_body=body,
        )

    async def delete_meal_sitting(
        self,
        frame_id: str,
        sitting_id: str,
        instance_date: str,
        apply_to: str | None = None,
    ) -> None:
        await self._request(
            "DELETE",
            f"/frames/{frame_id}/meals/sittings/{sitting_id}/instances/{instance_date}",
            params={"apply_to": apply_to},
        )

    # ── Recipes ─────────────────────────────────────────────────────────

    async def get_recipes(self, frame_id: str) -> dict:
        return await self._request(
            "GET", f"/frames/{frame_id}/meals/recipes", params={"include": "meal_category"}
        )

    async def get_recipe(self, frame_id: str, recipe_id: str) -> dict:
        return await self._request(
            "GET",
            f"/frames/{frame_id}/meals/recipes/{recipe_id}",
            params={"include": "meal_category"},
        )

    async def create_recipe(
        self,
        frame_id: str,
        summary: str,
        description: str | None = None,
        meal_category_id: str | None = None,
    ) -> dict:
        return await self._request(
            "POST",
            f"/frames/{frame_id}/meals/recipes",
            params={"include": "meal_category"},
            json_body={
                "summary": summary,
                "description": description or "",
                "meal_category_id": meal_category_id,
            },
        )

    async def update_recipe(self, frame_id: str, recipe_id: str, body: dict) -> dict:
        return await self._request(
            "PATCH",
            f"/frames/{frame_id}/meals/recipes/{recipe_id}",
            params={"include": "meal_category"},
            json_body=body,
        )

    async def delete_recipe(self, frame_id: str, recipe_id: str, include_meals: bool = False) -> None:
        await self._request(
            "DELETE",
            f"/frames/{frame_id}/meals/recipes/{recipe_id}",
            params={"apply_to_sittings": "true" if include_meals else None},
        )

    async def add_recipe_to_grocery_list(self, frame_id: str, recipe_id: str, draft: bool = False) -> dict:
        """Let Skylight parse the recipe's ingredients onto the default grocery list."""
        return await self._request(
            "POST",
            f"/frames/{frame_id}/meals/recipes/{recipe_id}/add_to_grocery_list",
            json_body={"draft": draft},
        )

    # ── Sidekick (auto creation intents) ────────────────────────────────

    async def create_intent(self, frame_id: str, body: dict) -> dict:
        return await self._request(
            "POST", f"/frames/{frame_id}/auto_creation_intents", json_body=_compact(body)
        )

    async def get_intent(self, frame_id: str, intent_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}/auto_creation_intents/{intent_id}")

    async def get_intent_items(self, frame_id: str, intent_id: str) -> dict:
        return await self._request(
            "GET", f"/frames/{frame_id}/auto_creation_intents/{intent_id}/created_items"
        )

    async def approve_intent(self, frame_id: str, intent_id: str) -> dict:
        return await self._request(
            "POST", f"/frames/{frame_id}/auto_creation_intents/{intent_id}/approve_draft"
        )

    async def undo_intent(self, frame_id: str, intent_id: str) -> dict:
        return await self._request("POST", f"/frames/{frame_id}/auto_creation_intents/{intent_id}/undo")

    async def put_presigned(self, url: str, data: bytes, content_type: str) -> None:
        """Upload to a presigned S3 URL (Sidekick photo attachments)."""
        try:
            async with self._session.put(
                url,
                data=data,
                headers={"Content-Type": content_type},
                timeout=_UPLOAD_TIMEOUT,
            ) as resp:
                if resp.status not in (200, 204):
                    text = await resp.text()
                    raise SkylightAPIError(
                        f"Attachment upload failed {resp.status}: {text[:200]}", resp.status
                    )
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SkylightConnectionError(f"Attachment upload: {err}") from err

    # ── Photos ──────────────────────────────────────────────────────────

    async def get_messages(self, frame_id: str) -> dict:
        return await self._request("GET", f"/frames/{frame_id}/messages", params={"page_token": "__START__"})

    async def upload_media(
        self,
        frame_ids: list[str],
        file_data: bytes,
        ext: str,
        content_type: str,
        caption: str = "",
    ) -> dict:
        """Cloud credentials -> signed S3 PUT -> register the upload."""
        creds_resp = await self._request("GET", "/messages/cloud_upload_credentials")
        info = creds_resp["data"]
        creds = info["credentials"]
        bucket, region = info["bucket"], info["region"]
        key = f"{info['key_prefix'].rstrip('/')}/{uuid.uuid4()}.{ext}"
        s3_url = f"https://{bucket}.s3.{region}.amazonaws.com/{key}?x-id=PutObject"
        headers = sigv4_headers(
            "PUT",
            s3_url,
            content_type,
            file_data,
            creds["access_key_id"],
            creds["secret_access_key"],
            creds["session_token"],
            region,
        )
        headers["Content-Length"] = str(len(file_data))
        try:
            async with self._session.put(
                s3_url, data=file_data, headers=headers, timeout=_UPLOAD_TIMEOUT
            ) as resp:
                if resp.status not in (200, 204):
                    text = await resp.text()
                    raise SkylightAPIError(f"S3 upload failed {resp.status}: {text[:200]}")
                etag = (resp.headers.get("ETag") or "").strip('"')
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SkylightConnectionError(f"S3 upload: {err}") from err
        return await self._request(
            "POST",
            "/messages/uploads",
            json_body={
                "file_upload": {"bucket": bucket, "etag": f'"{etag}"', "key": key},
                "frame_ids": [str(f) for f in frame_ids],
                "caption": caption,
                "ext": ext,
            },
        )
