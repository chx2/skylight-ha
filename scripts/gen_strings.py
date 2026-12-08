"""Generate services.yaml and strings.json / translations/en.json.

Run from the repository root: python scripts/gen_strings.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "skylight"

ENTRY = ("Frame", "Which Skylight frame to use. Only needed when several are set up.", False, {"config_entry": {"integration": "skylight"}})
TEXT = {"text": {}}
MULTI = {"text": {"multiple": True}}
BOOL = {"boolean": {}}
DATE = {"date": {}}
TIME = {"time": {}}
DATETIME = {"datetime": {}}
APPLY = {"select": {"options": ["one", "future", "all"], "translation_key": "apply_to"}}


def num(lo, hi):
    return {"number": {"min": lo, "max": hi, "mode": "box"}}


RECIPE = ("Recipe", "Recipe name (exact, any case) or id.", True, TEXT)
SLOT = ("Meal slot", "Meal slot name as shown in Skylight (e.g. Dinner).", False, TEXT)

SERVICES = {
    "get_calendar": ("Get calendar", "Return events with who they're for, planned meals, meal slots, family members and connected calendars. Used by the Skylight calendar card.", {
        "start_date": ("Start date", "First day. Default: today.", False, DATE),
        "end_date": ("End date", "The day after the last day. Default: a week after the start. At most 62 days.", False, DATE),
        "include_meals": ("Include meals", "Also return planned meals. Default: on.", False, BOOL),
    }),
    "create_event": ("Create event", "Add a calendar event and choose who it's for.", {
        "summary": ("Title", "Event name.", True, TEXT),
        "start_date_time": ("Start time", "For a timed event. Use with End time.", False, DATETIME),
        "end_date_time": ("End time", "For a timed event.", False, DATETIME),
        "start_date": ("Start date", "For an all-day event. Use with End date.", False, DATE),
        "end_date": ("End date", "For an all-day event: the day after the last day.", False, DATE),
        "assignees": ("Assignees", "Family member names or ids.", False, MULTI),
        "calendar": ("Calendar", "Name or id of a connected calendar. Default: your Skylight default calendar.", False, TEXT),
        "location": ("Location", "Where it is.", False, TEXT),
        "description": ("Description", "Notes.", False, {"text": {"multiline": True}}),
        "rrule": ("Repeat rule", "iCalendar RRULE, e.g. FREQ=WEEKLY.", False, TEXT),
    }),
    "update_event": ("Update event", "Change a calendar event. Fields left out stay the same.", {
        "event_id": ("Event ID", "The event's id (the id in get_calendar, or the uid in calendar.get_events).", True, TEXT),
        "summary": ("Title", "New name.", False, TEXT),
        "start_date_time": ("Start time", "For a timed event. Use with End time.", False, DATETIME),
        "end_date_time": ("End time", "For a timed event.", False, DATETIME),
        "start_date": ("Start date", "For an all-day event. Use with End date.", False, DATE),
        "end_date": ("End date", "For an all-day event: the day after the last day.", False, DATE),
        "assignees": ("Assignees", "Family member names or ids. Replaces who it's for. An empty list un-assigns everyone.", False, MULTI),
        "location": ("Location", "New location. Empty text removes it.", False, TEXT),
        "description": ("Description", "New notes. Empty text removes them.", False, {"text": {"multiline": True}}),
        "rrule": ("Repeat rule", "iCalendar RRULE, e.g. FREQ=WEEKLY. Empty text stops it repeating. If the event already repeats, set Apply to as well.", False, TEXT),
        "apply_to": ("Apply to", "For repeating events: this one, this and future, or all. Default: this one.", False, APPLY),
    }),
    "delete_event": ("Delete event", "Permanently delete a calendar event. Events on a connected Google or iCloud calendar are deleted there too.", {
        "event_id": ("Event ID", "The event's id (the id in get_calendar, or the uid in calendar.get_events).", True, TEXT),
        "apply_to": ("Apply to", "For repeating events: this one, this and future, or all. Default: this one.", False, APPLY),
    }),
    "set_event_assignees": ("Set event assignees", "Change which family members a calendar event belongs to. The calendar dialog can't show assignees, so use this.", {
        "event_id": ("Event ID", "The event's id (event_id attribute of a Skylight calendar, or the uid in calendar.get_events).", True, TEXT),
        "assignees": ("Assignees", "Family member names or ids. An empty list un-assigns everyone.", True, MULTI),
        "apply_to": ("Apply to", "For repeating events: this one, this and future, or all. Default: all.", False, APPLY),
    }),
    "list_recipes": ("List recipes", "Return every recipe with parsed ingredients and instructions, plus the meal slots and whether Sidekick is available.", {}),
    "create_recipe": ("Create recipe", "Add a recipe to the Recipe Box.", {
        "name": ("Name", "Recipe name.", True, TEXT),
        "ingredients": ("Ingredients", "One ingredient per entry.", False, MULTI),
        "instructions": ("Instructions", "One step per entry.", False, MULTI),
        "description": ("Description", "Free text. With ingredients/instructions it's added as notes; alone it's the whole recipe text.", False, {"text": {"multiline": True}}),
        "meal_slot": SLOT,
    }),
    "update_recipe": ("Update recipe", "Change a recipe. Fields left out stay the same.", {
        "recipe": RECIPE,
        "name": ("Name", "New name.", False, TEXT),
        "ingredients": ("Ingredients", "Replaces the ingredient list.", False, MULTI),
        "instructions": ("Instructions", "Replaces the steps.", False, MULTI),
        "description": ("Description", "Replaces the whole text (or the notes, with ingredients/instructions).", False, {"text": {"multiline": True}}),
        "meal_slot": SLOT,
    }),
    "delete_recipe": ("Delete recipe", "Permanently delete a recipe.", {
        "recipe": RECIPE,
        "include_planned_meals": ("Also remove planned meals", "Also delete meals planned with this recipe.", False, BOOL),
    }),
    "add_recipe_to_grocery_list": ("Add recipe to grocery list", "Add a recipe's ingredients to a list.", {
        "recipe": RECIPE,
        "list_entity_id": ("List", "Leave empty to let Skylight add them to its default grocery list. Pick a Skylight list to add the parsed 'Ingredients:' lines yourself.", False, {"entity": {"domain": "todo", "integration": "skylight"}}),
        "only": ("Only these", "With a list chosen: only ingredients containing one of these words.", False, MULTI),
    }),
    "plan_meal": ("Plan meal", "Put a recipe (or a named meal) in a meal slot.", {
        "date": ("Date", "Day of the meal.", True, DATE),
        "meal_slot": ("Meal slot", "Meal slot name (e.g. Dinner).", True, TEXT),
        "recipe": ("Recipe", "Recipe name or id. Leave empty and use Name for a meal without a recipe.", False, TEXT),
        "name": ("Name", "Meal name when no recipe is used.", False, TEXT),
        "note": ("Note", "Note shown with the meal.", False, TEXT),
        "rrule": ("Repeat rule", "iCalendar RRULE, e.g. FREQ=WEEKLY;BYDAY=FR.", False, TEXT),
        "assignees": ("For", "Family members this meal is for.", False, MULTI),
        "add_to_grocery_list": ("Add ingredients to grocery list", "Also add the recipe's ingredients.", False, BOOL),
    }),
    "update_meal": ("Update meal", "Change a planned meal. Fields left out stay the same.", {
        "meal_id": ("Meal ID", "The planned meal's id (the id in get_calendar, or the uid in calendar.get_events).", True, TEXT),
        "date": ("Date", "New day. For a repeating meal, this only works when Apply to is this one.", False, DATE),
        "meal_slot": SLOT,
        "recipe": ("Recipe", "Recipe name or id. Replaces the current meal. Use this or Name.", False, TEXT),
        "name": ("Name", "A meal that isn't in the Recipe Box. Replaces the current meal. Use this or Recipe.", False, TEXT),
        "note": ("Note", "New note. Empty text removes it.", False, TEXT),
        "apply_to": ("Apply to", "For repeating meals: this one, this and future, or all. Default: this one.", False, APPLY),
    }),
    "import_recipe_from_url": ("Import recipe from URL (Sidekick)", "Sidekick reads a recipe web page and adds it to the Recipe Box. Needs Skylight Plus.", {
        "url": ("URL", "Address of the recipe page.", True, {"text": {"type": "url"}}),
        "meal_slot": SLOT,
    }),
    "import_recipe_from_photo": ("Import recipe from photo (Sidekick)", "Sidekick reads a photo of a recipe (cookbook, card). Needs Skylight Plus.", {
        "file_path": ("File path", "Image path on the Home Assistant machine, in an allowed folder such as /config/www. Use this or Upload.", False, TEXT),
        "upload_id": ("Upload", "A photo uploaded to Home Assistant. Use this or File path.", False, {"file": {"accept": "image/*"}}),
        "meal_slot": SLOT,
    }),
    "generate_recipe": ("Generate recipe (Sidekick)", "Ask Sidekick to write a recipe. Needs Skylight Plus.", {
        "prompt": ("Prompt", "What you'd like, e.g. 'quick vegetarian pasta'.", True, TEXT),
        "meal_slot": SLOT,
        "servings": ("Servings", "How many people.", False, num(1, 30)),
        "dish_traits": ("Traits", "e.g. kid-friendly, 30 minutes, dairy-free.", False, MULTI),
    }),
    "generate_meal_plan": ("Generate meal plan (Sidekick)", "Ask Sidekick to plan meals for several days. Needs Skylight Plus.", {
        "meal_slot": ("Meal slot", "Slot to fill (e.g. Dinner).", True, TEXT),
        "start_date": ("Start date", "First day. Default: today.", False, DATE),
        "days": ("Days", "How many days (1-14).", False, num(1, 14)),
        "servings": ("Servings", "How many people.", False, num(1, 30)),
        "prompt": ("Prompt", "Extra guidance for Sidekick.", False, TEXT),
        "recipe_source": ("Recipe source", "Generate new recipes, or use the Recipe Box.", False, {"select": {"options": ["generate", "recipe_box"], "translation_key": "recipe_source"}}),
        "add_to_grocery_list": ("Add ingredients to grocery list", "Also add the ingredients.", False, BOOL),
    }),
    "get_chores": ("Get chores and rewards", "Return family members with their stars, chores and rewards. Used by the Skylight chores and rewards card.", {}),
    "create_chore": ("Create chore", "Add a chore (one per assignee) or an up-for-grabs chore.", {
        "summary": ("Summary", "Chore name.", True, TEXT),
        "assignees": ("Assignees", "Family member names or ids.", False, MULTI),
        "up_for_grabs": ("Up for grabs", "Anyone can claim it.", False, BOOL),
        "start": ("Start", "First day. Default: today.", False, DATE),
        "start_time": ("Time", "Time of day.", False, TIME),
        "description": ("Description", "Details.", False, TEXT),
        "routine": ("Routine", "Show as a routine.", False, BOOL),
        "rrule": ("Repeat rule", "iCalendar RRULE.", False, TEXT),
        "until": ("Repeat until", "Last day of the repeat.", False, DATE),
        "renewal_interval": ("Repeat after completion every", "Number of units after it's completed.", False, num(1, 365)),
        "renewal_unit": ("Renewal unit", "day, week or month.", False, {"select": {"options": ["day", "week", "month"], "translation_key": "renewal_unit"}}),
        "reward_points": ("Stars", "Stars awarded.", False, num(0, 1000)),
        "emoji": ("Emoji", "Icon.", False, TEXT),
    }),
    "update_chore": ("Update chore", "Change a chore, including who it's assigned to.", {
        "chore_id": ("Chore ID", "The id in get_chores, or in a chores list's attributes.", True, TEXT),
        "summary": ("Summary", "New name.", False, TEXT),
        "description": ("Description", "Details.", False, TEXT),
        "start": ("Start", "Day.", False, DATE),
        "start_time": ("Time", "Time of day.", False, TIME),
        "assignees": ("Assignees", "Family member names or ids. If it's up for grabs, turn Up for grabs off too.", False, MULTI),
        "up_for_grabs": ("Up for grabs", "On: anyone can claim it. Off: assign it to someone with Assignees.", False, BOOL),
        "reward_points": ("Stars", "Stars awarded (0 removes).", False, num(0, 1000)),
        "emoji": ("Emoji", "Icon. Empty text removes it.", False, TEXT),
        "apply_to": ("Apply to", "For repeating chores. Needs the id of one occurrence. Default: the whole series.", False, APPLY),
    }),
    "complete_chore": ("Complete chore", "Complete (or un-complete) a chore, crediting a family member.", {
        "chore_id": ("Chore ID", "Occurrence id exactly as listed.", True, TEXT),
        "assignee": ("Credit to", "Who did it. Needed for up-for-grabs chores. Leave empty if the chore is assigned to someone.", False, TEXT),
        "completed_on": ("Completed on", "Default: today.", False, DATE),
        "undo": ("Undo", "Mark it not done instead.", False, BOOL),
    }),
    "delete_chore": ("Delete chore", "Permanently delete a chore.", {
        "chore_id": ("Chore ID", "The id in get_chores, or in a chores list's attributes.", True, TEXT),
        "apply_to": ("Apply to", "For repeating chores. To delete only some of them, use the id of one occurrence. Default: the whole series.", False, APPLY),
    }),
    "create_list": ("Create list", "Create a Skylight list.", {
        "name": ("Name", "List name.", True, TEXT),
        "kind": ("Kind", "to_do or shopping.", False, {"select": {"options": ["to_do", "shopping"], "translation_key": "list_kind"}}),
        "color": ("Color", "Hex color like #A8D4D3.", False, TEXT),
    }),
    "get_lists": ("Get lists", "Return the frame's lists and their items, with each list's to-do entity. Used by the Skylight lists card.", {}),
    "delete_list": ("Delete list", "Permanently delete a Skylight list and its items.", {
        "list_entity_id": ("List", "The list's to-do entity.", True, {"entity": {"domain": "todo", "integration": "skylight"}}),
    }),
    "create_reward": ("Create reward", "Add a reward bought with stars (one per family member).", {
        "name": ("Name", "Reward name.", True, TEXT),
        "points": ("Stars", "Cost in stars.", True, num(1, 10000)),
        "assignees": ("For", "Family member names or ids.", True, MULTI),
        "description": ("Description", "Details.", False, TEXT),
        "emoji": ("Emoji", "Icon.", False, TEXT),
        "repeatable": ("Repeatable", "Comes back after it's redeemed.", False, BOOL),
    }),
    "update_reward": ("Update reward", "Change a reward. Fields left out stay the same.", {
        "reward_id": ("Reward ID", "The id in get_chores.", True, TEXT),
        "name": ("Name", "New name.", False, TEXT),
        "points": ("Stars", "New cost in stars.", False, num(1, 10000)),
        "description": ("Description", "New details. Empty text removes them.", False, TEXT),
        "emoji": ("Emoji", "Icon. Empty text removes it.", False, TEXT),
        "repeatable": ("Repeatable", "Comes back after it's redeemed.", False, BOOL),
    }),
    "redeem_reward": ("Redeem reward", "Spend a family member's stars on a reward, or undo it.", {
        "reward_id": ("Reward ID", "The id in get_chores.", True, TEXT),
        "undo": ("Undo", "Give the stars back instead.", False, BOOL),
    }),
    "delete_reward": ("Delete reward", "Permanently delete a reward.", {
        "reward_id": ("Reward ID", "The id in get_chores.", True, TEXT),
    }),
    "upload_media": ("Upload photo or video", "Send a photo or short video to the frame.", {
        "file_path": ("File path", "Path on the Home Assistant machine, in an allowed folder such as /config/www.", True, TEXT),
        "caption": ("Caption", "Shown on Skylight Plus.", False, TEXT),
    }),
}

SELECTOR_TRANSLATIONS = {
    "apply_to": {"one": "This one only", "future": "This and future", "all": "All"},
    "recipe_source": {"generate": "Generate new recipes", "recipe_box": "Use my Recipe Box"},
    "renewal_unit": {"day": "Days", "week": "Weeks", "month": "Months"},
    "list_kind": {"to_do": "To-do", "shopping": "Shopping"},
}

ENTITIES = {
    "calendar": {
        "family": {"name": "Calendar"},
        "member": {"name": "{name} calendar"},
        "meal_plan": {"name": "Meal plan"},
    },
    "todo": {
        "member_chores": {"name": "{name} chores"},
        "up_for_grabs": {"name": "Up-for-grabs chores"},
        "task_box": {"name": "Task Box"},
        "recipe_box": {"name": "Recipe Box"},
        "member_rewards": {"name": "{name} rewards"},
    },
    "sensor": {
        "meal_slot_today": {"name": "{slot} today"},
        "stars": {"name": "{name} stars"},
        "meals_today": {"name": "Meals today"},
        "chores_today": {"name": "Chores today"},
        "member_chores_today": {"name": "{name} chores today"},
        "task_box_count": {"name": "Task Box items"},
    },
    "select": {"recipe": {"name": "Recipe"}, "meal_slot": {"name": "Meal slot"}},
    "button": {
        "add_ingredients": {"name": "Add ingredients to grocery list"},
        "plan_today": {"name": "Plan recipe for today"},
    },
    "switch": {
        "sleep_mode": {"name": "Sleep mode"},
        "night_light": {"name": "Night light"},
        "show_caption": {"name": "Show captions"},
        "show_heart": {"name": "Show heart"},
        "blur_effect": {"name": "Blur effect"},
        "start_sound": {"name": "Start sound"},
        "side_by_side": {"name": "Side by side"},
    },
    "number": {
        "brightness": {"name": "Brightness"},
        "slideshow_speed": {"name": "Slideshow speed"},
        "nightlight_brightness": {"name": "Night light brightness"},
        "sleep_sound_volume": {"name": "Sleep sound volume"},
    },
    "time": {"sleeps_at": {"name": "Sleeps at"}, "wakes_at": {"name": "Wakes at"}},
    "binary_sensor": {"screen_asleep": {"name": "Screen asleep"}},
    "image": {"latest_photo": {"name": "Latest photo"}},
}

CONFIG = {
    "step": {
        "user": {
            "title": "Sign in to Skylight",
            "description": "Use the email and password you use in the Skylight app. The password is only sent to Skylight and isn't stored.",
            "data": {"email": "Email", "password": "Password"},
        },
        "browser": {
            "title": "Sign in with your browser",
            "description": "Signing in directly didn't work. Open [this link]({auth_url}), sign in, then copy the address of the page you land on (or just its code) and paste it below within about 30 seconds.",
            "data": {"code": "Address or code"},
        },
        "pick_frame": {"title": "Choose a frame", "data": {"frame_id": "Frame"}},
        "reauth_confirm": {"title": "Sign in again", "description": "Skylight needs you to sign in again."},
    },
    "error": {
        "invalid_auth": "Wrong email or password.",
        "cannot_connect": "Couldn't reach Skylight. Try again.",
        "code_rejected": "Skylight didn't accept the sign-in code. Try again.",
        "invalid_code": "That doesn't look like an address or code.",
        "no_frames": "This account has no frames.",
    },
    "abort": {
        "already_configured": "This frame is already set up.",
        "reauth_successful": "Signed in again.",
        "reconfigure_successful": "Updated.",
        "wrong_account": "That account doesn't own this frame.",
    },
}

OPTIONS = {
    "step": {
        "init": {
            "title": "Skylight options",
            "data": {
                "calendar_scan_interval": "Calendar refresh (seconds)",
                "lists_scan_interval": "Lists refresh (seconds)",
                "family_scan_interval": "Chores and rewards refresh (seconds)",
                "meals_scan_interval": "Meals and recipes refresh (seconds)",
                "device_scan_interval": "Frame settings refresh (seconds)",
                "photos_scan_interval": "Photos refresh (seconds)",
                "person_calendars": "One calendar per family member",
                "sidekick_timeout": "Max wait for Sidekick (seconds)",
            },
        }
    }
}


def yaml_scalar(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def to_yaml(obj, indent=0) -> list[str]:
    pad = "  " * indent
    lines = []
    for k, v in obj.items():
        if isinstance(v, dict) and v:
            lines.append(f"{pad}{k}:")
            lines += to_yaml(v, indent + 1)
        elif isinstance(v, dict):
            lines.append(f"{pad}{k}:")
        elif isinstance(v, list):
            lines.append(f"{pad}{k}:")
            lines += [f"{pad}  - {yaml_scalar(i)}" for i in v]
        else:
            lines.append(f"{pad}{k}: {yaml_scalar(v)}")
    return lines


def main() -> None:
    services_yaml: dict = {}
    services_strings: dict = {}
    for name, (title, desc, fields) in SERVICES.items():
        all_fields = {**fields, "config_entry_id": ENTRY}
        services_yaml[name] = {
            "fields": {
                key: {"required": req, "selector": sel} for key, (_, _, req, sel) in all_fields.items()
            }
        }
        services_strings[name] = {
            "name": title,
            "description": desc,
            "fields": {key: {"name": n, "description": d} for key, (n, d, _, _) in all_fields.items()},
        }
    (ROOT / "services.yaml").write_text(
        "# Generated by scripts/gen_strings.py. Edit that file instead.\n"
        + "\n".join(to_yaml(services_yaml))
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    strings = {
        "config": CONFIG,
        "options": OPTIONS,
        "entity": ENTITIES,
        "selector": {k: {"options": v} for k, v in SELECTOR_TRANSLATIONS.items()},
        "services": services_strings,
    }
    text = json.dumps(strings, indent=2, ensure_ascii=False) + "\n"
    (ROOT / "strings.json").write_text(text, encoding="utf-8", newline="\n")
    (ROOT / "translations").mkdir(exist_ok=True)
    (ROOT / "translations" / "en.json").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
