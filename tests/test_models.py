"""Parsing helpers (no Home Assistant needed)."""

from __future__ import annotations

from datetime import date

import pytest

from custom_components.skylight import models as m
from custom_components.skylight.chore_ids import split_chore_uid

from . import payloads as p

TODAY = date(2026, 11, 27)


def test_members_skip_calendars_and_emails() -> None:
    members = m.parse_members(p.categories())
    assert [x.name for x in members] == ["Alex", "Sam"]


def test_resolve_members() -> None:
    members = m.parse_members(p.categories())
    assert m.resolve_members(members, ["alex", p.SAM, "ALEX"]) == [p.ALEX, p.SAM]
    with pytest.raises(ValueError, match="Valid: Alex, Sam"):
        m.resolve_members(members, ["Nobody"])
    dupes = [m.Member("1", "Pat"), m.Member("2", "pat")]
    with pytest.raises(ValueError, match="more than one"):
        m.resolve_members(dupes, ["Pat"])


def test_events_assignees_recurrence_all_day() -> None:
    dentist, soccer = m.parse_events(p.calendar_events(TODAY))
    assert dentist.category_ids == (p.ALEX,)
    assert not dentist.recurring and dentist.rrule is None
    assert soccer.recurring and soccer.rrule == "FREQ=WEEKLY;BYDAY=SA"
    assert soccer.all_day
    assert soccer.start == TODAY and (soccer.end - soccer.start).days == 1


def test_events_skip_incomplete() -> None:
    assert m.parse_events({"data": [{"id": "1", "attributes": {"summary": "x"}}]}) == []


@pytest.mark.parametrize(
    ("description", "names"),
    [("Bring card", ["Alex"]), ("", ["Alex", "Sam"]), ("Line 1\nLine 2", [])],
)
def test_assignee_footer_round_trip(description: str, names: list[str]) -> None:
    shown = m.add_assignee_footer(description, names)
    if names:
        assert "Assigned to: " + ", ".join(names) in shown
    assert m.strip_assignee_footer(shown) == description


def test_meal_slots_are_read_from_the_frame() -> None:
    """The old integration hardcoded slot ids; ours come from the API."""
    slots = m.parse_meal_slots(p.meal_categories())
    assert [(s.id, s.name) for s in slots] == [
        (p.BREAKFAST, "Breakfast"),
        (p.LUNCH, "Lunch"),
        (p.DINNER, "Dinner"),
    ]
    start, end = slots[2].window(TODAY)
    assert (start.hour, start.minute, end.hour) == (17, 30, 19)
    assert m.MealSlot("9", "Second breakfast", 0, True).window(TODAY) is None


def test_meal_sittings_and_sideloaded_recipes() -> None:
    sittings, recipes = m.parse_meal_sittings(p.meal_sittings(TODAY))
    tacos, cereal = sittings
    assert tacos.recipe_id == p.RECIPE_TACOS and tacos.category_id == p.DINNER
    assert tacos.title(recipes) == "Tacos"
    assert cereal.title(recipes) == "Cereal" and cereal.recurring
    assert len(cereal.instances) == 2


def test_recipe_ingredients_and_instructions() -> None:
    recipe = m.parse_recipes(p.recipes())[1]
    assert recipe.summary == "Tacos"
    assert recipe.ingredients == ["1 lb ground beef", "8 tortillas", "Salsa"]
    assert recipe.instructions == ["Brown the beef.", "Fill the tortillas."]
    assert recipe.category_id == p.DINNER


def test_ingredient_parser_variants() -> None:
    text = "Serves 4\n\nINGREDIENT\n• flour\n* sugar\n2) eggs\n\nDirections:\nMix\n"
    assert m.parse_ingredients(text) == ["flour", "sugar", "eggs"]
    assert m.parse_instructions(text) == ["Mix"]
    assert m.parse_ingredients("no sections here") == []


def test_build_description_round_trips() -> None:
    text = m.build_recipe_description(["a", "b"], ["do x", "do y"], "Notes here")
    assert m.parse_ingredients(text) == ["a", "b"]
    assert m.parse_instructions(text) == ["do x", "do y"]
    assert text.startswith("Notes here")


def test_chores() -> None:
    feed, piano, car = m.parse_chores(p.chores(TODAY))
    assert feed.assignee_id == p.ALEX and not feed.complete and feed.reward_points == 2
    assert piano.complete and piano.start_time == "14:00"
    assert car.assignee_id is None and car.up_for_grabs


def test_rewards_points_lists_task_box() -> None:
    assert m.parse_rewards(p.rewards())[0].member_id == p.ALEX
    points = m.parse_reward_points(p.reward_points())
    assert points[p.ALEX].current == 15 and points[p.ALEX].lifetime == 40
    assert m.parse_lists(p.lists())[0].kind == "shopping"
    items = m.parse_list_items(p.list_detail())
    assert [(i.label, i.completed) for i in items] == [("Milk", False), ("Eggs", True)]
    assert m.parse_task_box(p.task_box())[0].emoji == "🧹"


@pytest.mark.parametrize(
    ("uid", "expected"),
    [
        ("12345", ("12345", None, None)),
        ("12345-2026-11-04", ("12345", "2026-11-04", None)),
        ("12345-2026-11-04-1400", ("12345", "2026-11-04", "14:00")),
        ("abc-2026-11-04", ("abc-2026-11-04", None, None)),
    ],
)
def test_chore_uid(uid: str, expected: tuple) -> None:
    assert tuple(split_chore_uid(uid)) == expected


def test_parse_new_list_item() -> None:
    item = m.parse_new_list_item(
        {
            "data": {
                "id": 9,
                "type": "list_item",
                "attributes": {"label": "Bread", "status": "pending", "position": 3},
            }
        }
    )
    assert (item.id, item.label, item.completed, item.position) == ("9", "Bread", False, 3.0)
    # Anything else isn't taken for the new item.
    assert m.parse_new_list_item({}) is None
    assert m.parse_new_list_item(None) is None
    assert m.parse_new_list_item({"data": {"id": "L1", "type": "list"}}) is None
