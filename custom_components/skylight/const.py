"""Constants for the Skylight integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "skylight"

# Config entry keys
CONF_ACCESS_TOKEN: Final = "access_token"
CONF_REFRESH_TOKEN: Final = "refresh_token"
CONF_DEVICE_FINGERPRINT: Final = "device_fingerprint"
CONF_FRAME_ID: Final = "frame_id"
CONF_FRAME_NAME: Final = "frame_name"

# Options
CONF_CALENDAR_INTERVAL: Final = "calendar_scan_interval"
CONF_LISTS_INTERVAL: Final = "lists_scan_interval"
CONF_FAMILY_INTERVAL: Final = "family_scan_interval"
CONF_MEALS_INTERVAL: Final = "meals_scan_interval"
CONF_DEVICE_INTERVAL: Final = "device_scan_interval"
CONF_PHOTOS_INTERVAL: Final = "photos_scan_interval"
CONF_PERSON_CALENDARS: Final = "person_calendars"
CONF_SIDEKICK_TIMEOUT: Final = "sidekick_timeout"

SCAN_INTERVAL_OPTIONS: Final[dict[str, int]] = {
    CONF_CALENDAR_INTERVAL: 300,
    CONF_LISTS_INTERVAL: 120,
    CONF_FAMILY_INTERVAL: 300,
    CONF_MEALS_INTERVAL: 600,
    CONF_DEVICE_INTERVAL: 600,
    CONF_PHOTOS_INTERVAL: 900,
}
MIN_SCAN_INTERVAL: Final = 30
MAX_SCAN_INTERVAL: Final = 7200
DEFAULT_SIDEKICK_TIMEOUT: Final = 120

# API
BASE_URL: Final = "https://app.ourskylight.com"
OAUTH_URL: Final = f"{BASE_URL}/oauth/token"
OAUTH_AUTHORIZE_URL: Final = f"{BASE_URL}/oauth/authorize"
OAUTH_REDIRECT_URI: Final = "https://ourskylight.com/welcome"
CLIENT_ID: Final = "skylight-mobile"
OAUTH_SCOPE: Final = "everything"
API_VERSION: Final = "2026-05-01"
USER_AGENT: Final = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Data windows
CALENDAR_DAYS_BACK: Final = 14
CALENDAR_DAYS_AHEAD: Final = 60
MEALS_DAYS_BACK: Final = 7
MEALS_DAYS_AHEAD: Final = 28
CHORES_DAYS_AHEAD: Final = 7
# After a list changes, wait this long for more changes, then reload just that list.
LIST_REFRESH_DELAY: Final = 3.0

# Chores: a finished chore is "complete"; list items use "completed".
CHORE_STATUS_COMPLETE: Final = "complete"
CHORE_STATUS_PENDING: Final = "pending"
CHORE_COMPLETE_STATUSES: Final = frozenset({"complete", "completed"})

# Skylight recurrence scopes (calendar events, meal sittings, chores).
APPLY_TO_ONE: Final = "one"
APPLY_TO_FUTURE: Final = "future"
APPLY_TO_ALL: Final = "all"

# Sidekick (auto creation intent) engines.
ENGINE_RECIPE_IMPORTER: Final = "recipe_importer"
ENGINE_CREATE_RECIPE: Final = "create_a_recipe"
ENGINE_MEAL_PLAN: Final = "meal_sittings_generator"
SIDEKICK_PENDING_STATUSES: Final = frozenset(
    {"pending", "queued", "processing", "in_progress", "running", "started", "created"}
)
SIDEKICK_FAILED_STATUSES: Final = frozenset({"failed", "errored", "error", "rejected"})

# Events fired on the HA bus
EVENT_SIDEKICK_DONE: Final = f"{DOMAIN}_sidekick_done"

# Default time windows used to place meal slots on the meal-plan calendar
# when the slot name is recognised. Unknown slots become all-day events.
MEAL_SLOT_WINDOWS: Final[dict[str, tuple[str, str]]] = {
    "breakfast": ("07:00", "09:00"),
    "brunch": ("10:00", "12:00"),
    "lunch": ("12:00", "13:30"),
    "snack": ("15:00", "16:00"),
    "snacks": ("15:00", "16:00"),
    "dinner": ("17:30", "19:30"),
    "supper": ("17:30", "19:30"),
    "dessert": ("19:30", "20:30"),
}

FRONTEND_URL_BASE: Final = "/skylight_static"
FRONTEND_CARD_FILE: Final = "skylight-cards.js"
