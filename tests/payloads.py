"""Skylight API payloads shaped like the captured responses."""

from __future__ import annotations

from datetime import date, timedelta

FRAME_ID = "100"
API = "https://app.ourskylight.com/api"
FRAME = f"{API}/frames/{FRAME_ID}"

ALEX, SAM = "11", "12"
DINNER, BREAKFAST, LUNCH = "901", "902", "903"
RECIPE_TACOS, RECIPE_BAGELS = "501", "502"

TACOS_DESCRIPTION = (
    "Ingredients:\n- 1 lb ground beef\n- 8 tortillas\n- Salsa\n\n"
    "Instructions:\n1. Brown the beef.\n2. Fill the tortillas."
)


def frames() -> dict:
    return {
        "data": [
            {"id": FRAME_ID, "type": "frame", "attributes": {"household_name": "Family", "name": "fam-123"}}
        ]
    }


def frame() -> dict:
    return {"data": {"id": FRAME_ID, "attributes": {"household_name": "Family", "feature_bundle": {}}}}


def categories() -> dict:
    return {
        "data": [
            {
                "id": ALEX,
                "type": "category",
                "attributes": {"label": "Alex", "linked_to_profile": True, "color": "#f00"},
            },
            {"id": SAM, "type": "category", "attributes": {"label": "Sam", "linked_to_profile": True}},
            {
                "id": "13",
                "type": "category",
                "attributes": {"label": "US Holidays", "linked_to_profile": False},
            },
            {
                "id": "14",
                "type": "category",
                "attributes": {"label": "me@example.com", "linked_to_profile": True},
            },
        ]
    }


def calendar_events(today: date) -> dict:
    d = today.isoformat()
    return {
        "data": [
            {
                "id": "7001",
                "type": "calendar_event",
                "attributes": {
                    "summary": "Dentist",
                    "starts_at": f"{d}T23:00:00.000+00:00",
                    "ends_at": f"{d}T23:45:00.000+00:00",
                    "all_day": False,
                    "description": "Bring card",
                    "location": "Clinic",
                    "calendar_id": "family@example.com",
                    "recurring": False,
                    "editable": True,
                },
                "relationships": {"categories": {"data": [{"id": ALEX, "type": "category"}]}},
            },
            {
                "id": "7002-1767018600",
                "type": "calendar_event",
                "attributes": {
                    "summary": "Soccer",
                    "starts_at": f"{d}T00:00:00.000+00:00",
                    "ends_at": f"{d}T00:00:00.000+00:00",
                    "all_day": True,
                    "rrule": ["RRULE:FREQ=WEEKLY;BYDAY=SA"],
                    "recurring": True,
                    "calendar_id": "family@example.com",
                },
                "relationships": {"categories": {"data": [{"id": SAM, "type": "category"}]}},
            },
        ]
    }


def source_calendars() -> dict:
    return {
        "data": [
            {
                "id": "300",
                "type": "source_calendar",
                "attributes": {"label": "Family Google", "source_id": "family@example.com", "editable": True},
                "relationships": {"calendar_account": {"data": {"id": "400", "type": "calendar_account"}}},
            },
            {
                "id": "301",
                "type": "source_calendar",
                "attributes": {"label": "Holidays", "source_id": "holidays", "editable": False},
            },
        ]
    }


def chores(today: date) -> dict:
    d = today.isoformat()
    return {
        "data": [
            {
                "id": "800",
                "attributes": {
                    "summary": "Feed cat",
                    "status": "pending",
                    "start": d,
                    "reward_points": 2,
                    "emoji_icon": "🐱",
                },
                "relationships": {"category": {"data": {"id": ALEX, "type": "category"}}},
            },
            {
                "id": f"801-{d}-1400",
                "attributes": {
                    "summary": "Piano",
                    "status": "complete",
                    "start": d,
                    "start_time": "14:00",
                    "completed_on": d,
                },
                "relationships": {"category": {"data": {"id": SAM, "type": "category"}}},
            },
            {
                "id": "802",
                "attributes": {"summary": "Wash car", "status": "pending", "start": d, "up_for_grabs": True},
                "relationships": {"category": {"data": None}},
            },
        ]
    }


def task_box() -> dict:
    return {
        "data": [
            {
                "id": "850",
                "type": "task_box_item",
                "attributes": {"summary": "Tidy room", "emoji_icon": "🧹", "reward_points": 1},
            }
        ]
    }


def rewards() -> dict:
    return {
        "data": [
            {
                "id": "600",
                "type": "reward",
                "attributes": {
                    "name": "Ice cream",
                    "point_value": 10,
                    "emoji_icon": "🍦",
                    "redeemed_at": None,
                },
                "relationships": {"category": {"data": {"id": ALEX, "type": "category"}}},
            }
        ]
    }


def reward_points() -> list:
    return [
        {"category_id": int(ALEX), "current_point_balance": 15, "lifetime_points_earned": 40},
        {"category_id": int(SAM), "current_point_balance": 3, "lifetime_points_earned": 3},
    ]


def lists() -> dict:
    return {"data": [{"id": "L1", "type": "list", "attributes": {"label": "Grocery", "kind": "shopping"}}]}


def list_detail() -> dict:
    return {
        "data": {"id": "L1", "type": "list"},
        "included": [
            {
                "id": "LI1",
                "type": "list_item",
                "attributes": {"label": "Milk", "status": "pending", "position": 1},
            },
            {
                "id": "LI2",
                "type": "list_item",
                "attributes": {"label": "Eggs", "status": "completed", "position": 2},
            },
        ],
    }


def meal_categories() -> dict:
    return {
        "data": [
            {
                "id": BREAKFAST,
                "type": "meal_category",
                "attributes": {"label": "Breakfast", "position": 0, "enabled": True},
            },
            {
                "id": LUNCH,
                "type": "meal_category",
                "attributes": {"label": "Lunch", "position": 1, "enabled": True},
            },
            {
                "id": DINNER,
                "type": "meal_category",
                "attributes": {"label": "Dinner", "position": 2, "enabled": True},
            },
        ]
    }


def meal_sittings(today: date) -> dict:
    return {
        "data": [
            {
                "id": "1001",
                "type": "meal_sitting",
                "attributes": {
                    "summary": "",
                    "note": "Extra salsa",
                    "recurring": False,
                    "instances": [today.isoformat()],
                },
                "relationships": {
                    "meal_category": {"data": {"id": DINNER, "type": "meal_category"}},
                    "meal_recipe": {"data": {"id": RECIPE_TACOS, "type": "meal_recipe"}},
                },
            },
            {
                "id": "1002",
                "type": "meal_sitting",
                "attributes": {
                    "summary": "Cereal",
                    "recurring": True,
                    "rrule": "FREQ=DAILY",
                    "instances": [today.isoformat(), (today + timedelta(days=1)).isoformat()],
                },
                "relationships": {
                    "meal_category": {"data": {"id": BREAKFAST, "type": "meal_category"}},
                    "meal_recipe": {"data": None},
                },
            },
        ],
        "included": [
            {"id": DINNER, "type": "meal_category", "attributes": {"label": "Dinner"}},
            {
                "id": RECIPE_TACOS,
                "type": "meal_recipe",
                "attributes": {"summary": "Tacos", "description": TACOS_DESCRIPTION},
            },
        ],
    }


def recipes() -> dict:
    return {
        "data": [
            {
                "id": RECIPE_TACOS,
                "type": "meal_recipe",
                "attributes": {"summary": "Tacos", "description": TACOS_DESCRIPTION},
                "relationships": {"meal_category": {"data": {"id": DINNER, "type": "meal_category"}}},
            },
            {
                "id": RECIPE_BAGELS,
                "type": "meal_recipe",
                "attributes": {"summary": "Bagels", "description": "Ingredients:\n- Bagels\n- Cream cheese"},
                "relationships": {"meal_category": {"data": {"id": BREAKFAST, "type": "meal_category"}}},
            },
        ]
    }


def devices() -> dict:
    return {
        "data": [
            {
                "id": "D1",
                "type": "device",
                "attributes": {
                    "brightness": 200,
                    "slideshow_speed": 30,
                    "sleep_mode_on": True,
                    "sleeps_at": "22:00",
                    "wakes_at": "07:00",
                    "currently_sleeping": False,
                    "show_caption": True,
                },
            }
        ]
    }


def messages() -> dict:
    return {
        "data": [
            {
                "id": "M1",
                "type": "message",
                "attributes": {
                    "asset_url": "https://cdn.example.com/p1.jpg",
                    "caption": "Beach",
                    "created_at": "2026-11-01T10:00:00Z",
                },
            }
        ]
    }


def register_all(aioclient_mock, today: date) -> None:
    """Register every GET the integration makes during setup."""
    routes = {
        "": frame(),
        "/categories": categories(),
        "/chores": chores(today),
        "/task_box/items": task_box(),
        "/rewards": rewards(),
        "/reward_points": reward_points(),
        "/calendar_events": calendar_events(today),
        "/source_calendars": source_calendars(),
        "/lists": lists(),
        "/lists/L1": list_detail(),
        "/meals/categories": meal_categories(),
        "/meals/sittings": meal_sittings(today),
        "/meals/recipes": recipes(),
        "/devices": devices(),
        "/messages": messages(),
    }
    for path, body in routes.items():
        aioclient_mock.get(f"{FRAME}{path}", json=body)
    aioclient_mock.get(f"{API}/frames", json=frames())
    aioclient_mock.get(
        f"{API}/plus_access",
        json={"data": {"id": "1", "type": "plus_access", "attributes": {"active": True}}},
    )
