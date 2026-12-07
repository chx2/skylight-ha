"""Turn Skylight's JSON:API payloads into plain dataclasses.

No Home Assistant imports, so these can be unit tested directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
import re
from typing import Any

from dateutil.parser import isoparse

from .chore_ids import split_chore_uid
from .const import CHORE_COMPLETE_STATUSES, MEAL_SLOT_WINDOWS


def _rel_id(resource: dict, name: str) -> str | None:
    data = ((resource.get("relationships") or {}).get(name) or {}).get("data")
    if isinstance(data, dict) and data.get("id") is not None:
        return str(data["id"])
    return None


def _rel_ids(resource: dict, name: str) -> list[str]:
    data = ((resource.get("relationships") or {}).get(name) or {}).get("data")
    if isinstance(data, list):
        return [str(d["id"]) for d in data if isinstance(d, dict) and d.get("id") is not None]
    if isinstance(data, dict) and data.get("id") is not None:
        return [str(data["id"])]
    return []


def _data(doc: Any) -> list[dict]:
    if isinstance(doc, list):
        return [d for d in doc if isinstance(d, dict)]
    if isinstance(doc, dict):
        data = doc.get("data")
        if isinstance(data, list):
            return [d for d in data if isinstance(d, dict)]
        if isinstance(data, dict):
            return [data]
    return []


def _included(doc: Any, type_: str) -> list[dict]:
    if not isinstance(doc, dict):
        return []
    return [i for i in doc.get("included") or [] if i.get("type") == type_]


# ── Family members (categories) ─────────────────────────────────────────


@dataclass(frozen=True)
class Member:
    """A family member profile (a Skylight 'category' linked to a profile)."""

    id: str
    name: str
    color: str | None = None
    picture: str | None = None


def parse_members(doc: Any) -> list[Member]:
    """Family-member categories only (skips holiday/calendar categories)."""
    out: list[Member] = []
    for c in _data(doc):
        attrs = c.get("attributes") or {}
        if not attrs.get("linked_to_profile"):
            continue
        label = (attrs.get("label") or "").strip()
        if not label or "@" in label:
            continue
        out.append(
            Member(
                id=str(c.get("id")),
                name=label,
                color=attrs.get("color"),
                picture=attrs.get("profile_pic_url"),
            )
        )
    return out


def resolve_members(members: list[Member], names_or_ids: list[str]) -> list[str]:
    """Map names (case-insensitive) or ids to member ids. Raises ValueError."""
    by_id = {m.id: m for m in members}
    by_name: dict[str, list[Member]] = {}
    for m in members:
        by_name.setdefault(m.name.casefold(), []).append(m)
    out: list[str] = []
    for raw in names_or_ids:
        key = str(raw).strip()
        if key in by_id:
            out.append(key)
            continue
        matches = by_name.get(key.casefold(), [])
        if len(matches) == 1:
            out.append(matches[0].id)
        elif len(matches) > 1:
            raise ValueError(f"'{key}' matches more than one family member")
        else:
            valid = ", ".join(sorted(m.name for m in members)) or "none"
            raise ValueError(f"Unknown family member '{key}'. Valid: {valid}")
    return list(dict.fromkeys(out))


# ── Calendar ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class SourceCalendar:
    id: str
    name: str
    source_id: str | None
    account_id: str | None
    editable: bool
    default_for_new_events: bool
    # Only when Skylight says so. ``editable`` is also False when it doesn't say.
    read_only: bool

    @property
    def accepts_new_events(self) -> bool:
        return bool(self.editable and self.source_id and self.account_id)


def parse_source_calendars(doc: Any) -> list[SourceCalendar]:
    out: list[SourceCalendar] = []
    for sc in _data(doc):
        attrs = sc.get("attributes") or {}
        out.append(
            SourceCalendar(
                id=str(sc.get("id")),
                name=attrs.get("label")
                or attrs.get("name")
                or attrs.get("source_id")
                or f"Calendar {sc.get('id')}",
                source_id=attrs.get("source_id"),
                account_id=_rel_id(sc, "calendar_account"),
                editable=bool(attrs.get("editable")),
                default_for_new_events=bool(attrs.get("default_for_new_events")),
                read_only=attrs.get("editable") is False,
            )
        )
    return out


def parse_plus_access(doc: Any) -> bool | None:
    """Whether the account has Skylight Plus, or None when Skylight doesn't say.

    The response shape hasn't been seen live, so only an explicit ``active``
    boolean counts. Anything else is "unknown", which callers treat as allowed.
    """
    data = doc.get("data") if isinstance(doc, dict) else None
    attrs = data.get("attributes") if isinstance(data, dict) else None
    active = attrs.get("active") if isinstance(attrs, dict) else None
    return active if isinstance(active, bool) else None


@dataclass(frozen=True)
class Event:
    id: str
    summary: str
    start: datetime | date
    end: datetime | date
    all_day: bool
    description: str
    location: str
    rrule: str | None
    recurring: bool
    category_ids: tuple[str, ...]
    calendar_id: str | None
    source_calendar_id: str | None
    editable: bool
    emoji: str | None


_OCCURRENCE_ID = re.compile(r"^\d+-\d+$")


def is_occurrence_id(event_id: str) -> bool:
    """Whether ``event_id`` is one occurrence of a repeating event."""
    return bool(_OCCURRENCE_ID.match(event_id))


def _rrule_string(raw: Any) -> str | None:
    lines = raw if isinstance(raw, list) else [raw] if isinstance(raw, str) else []
    for line in lines:
        if isinstance(line, str) and line.upper().startswith("RRULE:"):
            return line[6:]
        if isinstance(line, str) and line.upper().startswith("FREQ="):
            return line
    return None


def parse_events(doc: Any) -> list[Event]:
    out: list[Event] = []
    for ev in _data(doc):
        attrs = ev.get("attributes") or {}
        starts, ends = attrs.get("starts_at"), attrs.get("ends_at")
        if not starts or not ends or ev.get("id") is None:
            continue
        try:
            start_dt, end_dt = isoparse(starts), isoparse(ends)
        except (ValueError, TypeError):
            continue
        all_day = bool(attrs.get("all_day"))
        start: datetime | date = start_dt
        end: datetime | date = end_dt
        if all_day:
            start = start_dt.date()
            end = end_dt.date()
            if end <= start:
                end = start + timedelta(days=1)
        event_id = str(ev["id"])
        out.append(
            Event(
                id=event_id,
                summary=attrs.get("summary") or "Event",
                start=start,
                end=end,
                all_day=all_day,
                description=attrs.get("description") or "",
                location=attrs.get("location") or "",
                rrule=_rrule_string(attrs.get("rrule")),
                recurring=bool(attrs.get("recurring")) or is_occurrence_id(event_id),
                category_ids=tuple(_rel_ids(ev, "categories")),
                calendar_id=attrs.get("calendar_id"),
                source_calendar_id=_rel_id(ev, "source_calendar"),
                editable=attrs.get("editable", True) is not False,
                emoji=attrs.get("emoji_icon"),
            )
        )
    return out


def event_in_calendar(event: Event, source: SourceCalendar) -> bool:
    """Whether ``event`` came from the connected calendar ``source``."""
    if event.source_calendar_id:
        return event.source_calendar_id == source.id
    return bool(source.source_id) and event.calendar_id == source.source_id


ASSIGNEE_FOOTER_PREFIX = "Assigned to: "
_FOOTER_RE = re.compile(r"(?:\n\n)?—\s*Assigned to: [^\n]*\s*$")


def add_assignee_footer(description: str, names: list[str]) -> str:
    if not names:
        return description
    footer = f"— {ASSIGNEE_FOOTER_PREFIX}{', '.join(names)}"
    return f"{description}\n\n{footer}" if description else footer


def strip_assignee_footer(description: str | None) -> str:
    """Remove the read-only footer we add, so it never gets saved back."""
    if not description:
        return ""
    return _FOOTER_RE.sub("", description).rstrip()


# ── Meals and recipes ───────────────────────────────────────────────────


@dataclass(frozen=True)
class MealSlot:
    id: str
    name: str
    position: int
    enabled: bool
    color: str | None = None

    @property
    def key(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.name.casefold()).strip("_") or self.id

    def window(self, day: date) -> tuple[datetime, datetime] | None:
        """Default naive start/end for this slot on ``day``, if the name is known."""
        win = MEAL_SLOT_WINDOWS.get(self.name.casefold())
        if win is None:
            return None
        start, end = (time.fromisoformat(t) for t in win)
        return datetime.combine(day, start), datetime.combine(day, end)


def parse_meal_slots(doc: Any) -> list[MealSlot]:
    out = []
    for c in _data(doc):
        attrs = c.get("attributes") or {}
        out.append(
            MealSlot(
                id=str(c.get("id")),
                name=attrs.get("label") or f"Meal {c.get('id')}",
                position=int(attrs.get("position") or 0),
                enabled=attrs.get("enabled", True) is not False,
                color=attrs.get("color"),
            )
        )
    out.sort(key=lambda s: (s.position, s.name))
    return out


@dataclass(frozen=True)
class Recipe:
    id: str
    summary: str
    description: str
    category_id: str | None

    @property
    def ingredients(self) -> list[str]:
        return parse_ingredients(self.description)

    @property
    def instructions(self) -> list[str]:
        return parse_instructions(self.description)


def _recipe_from(resource: dict) -> Recipe:
    attrs = resource.get("attributes") or {}
    return Recipe(
        id=str(resource.get("id")),
        summary=attrs.get("summary") or "Recipe",
        description=attrs.get("description") or "",
        category_id=_rel_id(resource, "meal_category")
        or (str(attrs["meal_category_id"]) if attrs.get("meal_category_id") else None),
    )


def parse_recipes(doc: Any) -> list[Recipe]:
    out = [_recipe_from(r) for r in _data(doc) if r.get("id") is not None]
    out.sort(key=lambda r: r.summary.casefold())
    return out


@dataclass(frozen=True)
class MealSitting:
    id: str
    summary: str
    description: str
    note: str
    rrule: str | None
    recurring: bool
    instances: tuple[str, ...]
    category_id: str | None
    recipe_id: str | None
    profile_ids: tuple[str, ...]
    draft: bool = False

    def title(self, recipes: dict[str, Recipe]) -> str:
        if self.recipe_id and self.recipe_id in recipes:
            return recipes[self.recipe_id].summary
        return self.summary or "Meal"


def parse_meal_sittings(doc: Any) -> tuple[list[MealSitting], dict[str, Recipe]]:
    """Sittings plus any recipes sideloaded with them."""
    sittings = []
    for s in _data(doc):
        attrs = s.get("attributes") or {}
        instances = attrs.get("instances") or []
        if not instances and isinstance(attrs.get("date"), str):
            instances = [attrs["date"][:10]]
        sittings.append(
            MealSitting(
                id=str(s.get("id")),
                summary=attrs.get("summary") or "",
                description=attrs.get("description") or "",
                note=attrs.get("note") or "",
                rrule=_rrule_string(attrs.get("rrule")),
                recurring=bool(attrs.get("recurring")),
                instances=tuple(str(i)[:10] for i in instances),
                category_id=_rel_id(s, "meal_category"),
                recipe_id=_rel_id(s, "meal_recipe"),
                profile_ids=tuple(_rel_ids(s, "profiles")),
                draft=bool(attrs.get("draft")),
            )
        )
    recipes = {r["id"]: _recipe_from(r) for r in _included(doc, "meal_recipe") if r.get("id")}
    return sittings, {str(k): v for k, v in recipes.items()}


_SECTION_RE = re.compile(r"^\s*(ingredients?|instructions?|directions?|method|steps?)\s*:?\s*$", re.I)
_BULLET_RE = re.compile(r"^\s*(?:[-*•·]|\d+[.)])\s*")


def _section(description: str, names: tuple[str, ...]) -> list[str]:
    lines = (description or "").splitlines()
    out: list[str] = []
    active = False
    for line in lines:
        m = _SECTION_RE.match(line)
        if m:
            active = m.group(1).casefold().startswith(names)
            continue
        if active:
            text = _BULLET_RE.sub("", line).strip()
            if text:
                out.append(text)
    return out


def parse_ingredients(description: str) -> list[str]:
    """Lines under an 'Ingredients:' heading, without bullets."""
    return _section(description, ("ingredient",))


def parse_instructions(description: str) -> list[str]:
    return _section(description, ("instruction", "direction", "method", "step"))


def build_recipe_description(
    ingredients: list[str] | None,
    instructions: list[str] | None,
    notes: str | None = None,
) -> str:
    """Compose a description in the layout Skylight's own recipes use.

    Notes go first: anything after a section heading is read as part of that
    section, so notes at the end would come back as an extra step.
    """
    parts: list[str] = []
    if notes and notes.strip():
        parts.append(notes.strip())
    if ingredients:
        parts.append("Ingredients:\n" + "\n".join(f"- {i}" for i in ingredients))
    if instructions:
        parts.append("Instructions:\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(instructions, 1)))
    return "\n\n".join(parts)


# ── Chores, task box, rewards ───────────────────────────────────────────


@dataclass(frozen=True)
class Chore:
    id: str
    summary: str
    description: str
    emoji: str | None
    status: str
    complete: bool
    reward_points: int | None
    start: str | None
    start_time: str | None
    assignee_id: str | None
    up_for_grabs: bool
    routine: bool
    rrule: str | None
    recurring: bool


def parse_chores(doc: Any) -> list[Chore]:
    out = []
    for c in _data(doc):
        attrs = c.get("attributes") or {}
        status = str(attrs.get("status") or "pending")
        complete = status in CHORE_COMPLETE_STATUSES or bool(
            attrs.get("completed_on") or attrs.get("completed_at")
        )
        start = attrs.get("start") or attrs.get("date")
        assignee = _rel_id(c, "category") or (str(attrs["category_id"]) if attrs.get("category_id") else None)
        recurring = attrs.get("recurring")
        if not isinstance(recurring, bool):  # only repeating chores have a date in their id
            recurring = split_chore_uid(str(c.get("id"))).instance_date is not None
        out.append(
            Chore(
                id=str(c.get("id")),
                summary=attrs.get("summary") or "Chore",
                description=attrs.get("description") or "",
                emoji=attrs.get("emoji_icon"),
                status=status,
                complete=complete,
                reward_points=attrs.get("reward_points"),
                start=str(start)[:10] if start else None,
                start_time=attrs.get("start_time"),
                assignee_id=assignee,
                up_for_grabs=bool(attrs.get("up_for_grabs")) or assignee is None,
                routine=bool(attrs.get("routine")),
                rrule=_rrule_string(attrs.get("recurrence_set") or attrs.get("rrule")),
                recurring=recurring,
            )
        )
    return out


@dataclass(frozen=True)
class TaskBoxItem:
    id: str
    summary: str
    emoji: str | None
    reward_points: int | None
    routine: bool


def parse_task_box(doc: Any) -> list[TaskBoxItem]:
    out = []
    for t in _data(doc):
        attrs = t.get("attributes") or t
        out.append(
            TaskBoxItem(
                id=str(t.get("id")),
                summary=attrs.get("summary") or "Task",
                emoji=attrs.get("emoji_icon"),
                reward_points=attrs.get("reward_points"),
                routine=bool(attrs.get("routine")),
            )
        )
    return out


@dataclass(frozen=True)
class Reward:
    id: str
    name: str
    description: str
    emoji: str | None
    points: int
    redeemed_at: str | None
    respawn: bool
    member_id: str | None


def parse_rewards(doc: Any) -> list[Reward]:
    out = []
    for r in _data(doc):
        attrs = r.get("attributes") or {}
        out.append(
            Reward(
                id=str(r.get("id")),
                name=attrs.get("name") or "Reward",
                description=attrs.get("description") or "",
                emoji=attrs.get("emoji_icon"),
                points=int(attrs.get("point_value") or 0),
                redeemed_at=attrs.get("redeemed_at"),
                respawn=bool(attrs.get("respawn_on_redemption")),
                member_id=_rel_id(r, "category"),
            )
        )
    return out


@dataclass(frozen=True)
class Points:
    current: int
    lifetime: int


def parse_reward_points(doc: Any) -> dict[str, Points]:
    rows = doc if isinstance(doc, list) else _data(doc)
    out: dict[str, Points] = {}
    for row in rows:
        attrs = row.get("attributes") or row
        cid = attrs.get("category_id") or row.get("id")
        if cid is None:
            continue
        out[str(cid)] = Points(
            current=int(attrs.get("current_point_balance") or 0),
            lifetime=int(attrs.get("lifetime_points_earned") or 0),
        )
    return out


# ── Lists ───────────────────────────────────────────────────────────────


@dataclass
class ListItem:
    id: str
    label: str
    completed: bool
    position: float
    section: str | None = None


@dataclass
class SkylightList:
    id: str
    name: str
    kind: str | None
    color: str | None
    default_grocery: bool = False
    items: list[ListItem] = field(default_factory=list)


def parse_lists(doc: Any) -> list[SkylightList]:
    out = []
    for item in _data(doc):
        attrs = item.get("attributes") or {}
        out.append(
            SkylightList(
                id=str(item.get("id")),
                name=attrs.get("label") or f"List {item.get('id')}",
                kind=attrs.get("kind"),
                color=attrs.get("color"),
                default_grocery=bool(attrs.get("default_grocery_list") or attrs.get("default_grocery")),
            )
        )
    return out


def _list_item(raw: dict) -> ListItem:
    attrs = raw.get("attributes") or {}
    return ListItem(
        id=str(raw.get("id")),
        label=attrs.get("label") or "",
        completed=str(attrs.get("status") or "") == "completed",
        position=float(attrs.get("position") or 0),
        section=attrs.get("section"),
    )


def parse_list_items(doc: Any) -> list[ListItem]:
    out = [_list_item(inc) for inc in _included(doc, "list_item")]
    out.sort(key=lambda i: i.position)
    return out


def parse_new_list_item(doc: Any) -> ListItem | None:
    """The item in the reply to adding one, or None if the reply isn't one.

    UNVERIFIED: what Skylight sends back after adding an item hasn't been seen live.
    """
    for raw in _data(doc):
        if raw.get("id") and raw.get("type") in (None, "list_item"):
            return _list_item(raw)
    return None
