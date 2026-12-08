"""To-do lists: Skylight lists, chores, Task Box, Recipe Box and rewards."""

from __future__ import annotations

from datetime import date, datetime, time
import re

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .chore_ids import split_chore_uid
from .const import APPLY_TO_ONE
from .data import SkylightConfigEntry, SkylightRuntime
from .entity import SkylightEntity
from .models import Chore, ListItem, Reward, parse_new_list_item

PARALLEL_UPDATES = 1

CRUD = (
    TodoListEntityFeature.CREATE_TODO_ITEM
    | TodoListEntityFeature.UPDATE_TODO_ITEM
    | TodoListEntityFeature.DELETE_TODO_ITEM
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SkylightConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    fixed: list[TodoListEntity] = [RecipeBoxTodo(runtime)]
    if runtime.family.data and runtime.family.data.chores is not None:
        fixed += [UpForGrabsTodo(runtime), TaskBoxTodo(runtime)]
    async_add_entities(fixed)

    seen_lists: set[str] = set()
    seen_members: set[str] = set()

    @callback
    def _add_lists() -> None:
        new = [ListTodo(runtime, lid) for lid in (runtime.lists.data or {}) if lid not in seen_lists]
        seen_lists.update(e.list_id for e in new)
        if new:
            async_add_entities(new)

    @callback
    def _add_members() -> None:
        fam = runtime.family.data
        if not fam:
            return
        new: list[TodoListEntity] = []
        for m in fam.members:
            if m.id in seen_members:
                continue
            seen_members.add(m.id)
            if fam.chores is not None:
                new.append(MemberChoresTodo(runtime, m.id))
            if fam.rewards is not None:
                new.append(MemberRewardsTodo(runtime, m.id))
        if new:
            async_add_entities(new)

    _add_lists()
    _add_members()
    entry.async_on_unload(runtime.lists.async_add_listener(_add_lists))
    entry.async_on_unload(runtime.family.async_add_listener(_add_members))


def _member_name(runtime: SkylightRuntime, member_id: str) -> str:
    fam = runtime.family.data
    m = fam.member(member_id) if fam else None
    return m.name if m else member_id


# ── Skylight lists ──────────────────────────────────────────────────────


class ListTodo(SkylightEntity, TodoListEntity):
    _attr_supported_features = CRUD

    def __init__(self, runtime: SkylightRuntime, list_id: str) -> None:
        super().__init__(runtime, runtime.lists, f"list_{list_id}")
        self.list_id = list_id
        lst = (runtime.lists.data or {}).get(list_id)
        self._attr_name = lst.name if lst else f"List {list_id}"
        self._attr_icon = "mdi:cart-outline" if lst and lst.kind == "shopping" else "mdi:format-list-checks"

    @property
    def _list(self):
        return (self.runtime.lists.data or {}).get(self.list_id)

    @property
    def available(self) -> bool:
        return super().available and self._list is not None

    @property
    def todo_items(self) -> list[TodoItem] | None:
        lst = self._list
        if lst is None:
            return None
        return [
            TodoItem(
                uid=i.id,
                summary=i.label,
                status=TodoItemStatus.COMPLETED if i.completed else TodoItemStatus.NEEDS_ACTION,
                description=i.section or None,
            )
            for i in lst.items
        ]

    # Each change shows straight away and only this list is reloaded, a few seconds
    # later, so ticking several items quickly doesn't wait on every list each time.

    async def async_create_todo_item(self, item: TodoItem) -> None:
        label = item.summary or ""
        reply = await self._call_only(
            "add the item", self.api.add_list_item(self.frame_id, self.list_id, label)
        )
        lst = self._list
        added = parse_new_list_item(reply)
        if lst is not None and added is not None and all(i.id != added.id for i in lst.items):
            if not added.label:
                added.label = label
            if not added.position:
                added.position = max((i.position for i in lst.items), default=0) + 1
            lst.items.append(added)
            lst.items.sort(key=lambda i: i.position)
        # Without a usable reply, the item appears when the list reloads.
        self.coordinator.changed_locally(self.list_id)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        attrs: dict = {}
        if item.summary is not None:
            attrs["label"] = item.summary
        if item.status is not None:
            attrs["status"] = "completed" if item.status == TodoItemStatus.COMPLETED else "pending"
        await self._call_only(
            "update the item",
            self.api.update_list_item(self.frame_id, self.list_id, item.uid, attrs),
        )
        if found := self._item(item.uid):
            if "label" in attrs:
                found.label = attrs["label"]
            if "status" in attrs:
                found.completed = attrs["status"] == "completed"
        self.coordinator.changed_locally(self.list_id)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        try:
            for uid in uids:
                await self._call_only(
                    "delete the item",
                    self.api.delete_list_item(self.frame_id, self.list_id, uid),
                )
                if (lst := self._list) is not None:
                    lst.items = [i for i in lst.items if i.id != uid]
        finally:
            # Show the ones that were deleted, even if a later one failed.
            self.coordinator.changed_locally(self.list_id)

    def _item(self, uid: str | None) -> ListItem | None:
        lst = self._list
        return next((i for i in lst.items if i.id == uid), None) if lst else None


# ── Chores ──────────────────────────────────────────────────────────────


def chore_due(chore: Chore) -> date | datetime | None:
    if not chore.start:
        return None
    try:
        day = date.fromisoformat(chore.start)
    except ValueError:
        return None
    if chore.start_time:
        try:
            return datetime.combine(
                day, time.fromisoformat(chore.start_time[:5]), dt_util.get_default_time_zone()
            )
        except ValueError:
            return day
    return day


def due_to_start(due: date | datetime | None) -> tuple[str, str | None]:
    if isinstance(due, datetime):
        local = dt_util.as_local(due) if due.tzinfo else due
        return local.date().isoformat(), local.strftime("%H:%M")
    if isinstance(due, date):
        return due.isoformat(), None
    return dt_util.now().date().isoformat(), None


class _ChoreTodo(SkylightEntity, TodoListEntity):
    _attr_supported_features = (
        CRUD
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DUE_DATETIME_ON_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )
    member_id: str | None = None

    def _chores(self) -> list[Chore]:
        fam = self.runtime.family.data
        if not fam or fam.chores is None:
            return []
        return [c for c in fam.chores if self._mine(c)]

    def _mine(self, chore: Chore) -> bool:
        raise NotImplementedError

    @property
    def todo_items(self) -> list[TodoItem]:
        items = []
        for c in self._chores():
            summary = f"{c.emoji} {c.summary}" if c.emoji else c.summary
            if c.reward_points:
                summary += f" (⭐{c.reward_points})"
            items.append(
                TodoItem(
                    uid=c.id,
                    summary=summary,
                    status=TodoItemStatus.COMPLETED if c.complete else TodoItemStatus.NEEDS_ACTION,
                    due=chore_due(c),
                    description=c.description or None,
                )
            )
        return items

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "chores": [
                {
                    "id": c.id,
                    "summary": c.summary,
                    "emoji": c.emoji,
                    "reward_points": c.reward_points,
                    "complete": c.complete,
                    "start": c.start,
                    "start_time": c.start_time,
                    "routine": c.routine,
                }
                for c in self._chores()
            ]
        }

    def _chore(self, uid: str) -> Chore | None:
        return next((c for c in self._chores() if c.id == uid), None)

    @staticmethod
    def _clean_summary(summary: str, chore: Chore | None) -> str:
        if chore and chore.emoji and summary.startswith(chore.emoji):
            summary = summary[len(chore.emoji) :]
        return re.sub(r"\s*\(⭐\d+\)\s*$", "", summary).strip()

    async def async_create_todo_item(self, item: TodoItem) -> None:
        start, start_time = due_to_start(item.due)
        await self._call(
            "create the chore",
            self.api.create_chores(
                self.frame_id,
                summary=item.summary or "Chore",
                start=start,
                start_time=start_time,
                category_ids=[self.member_id] if self.member_id else [],
                up_for_grabs=self.member_id is None,
                description=item.description,
            ),
        )

    async def async_update_todo_item(self, item: TodoItem) -> None:
        chore = self._chore(item.uid)
        series, inst_date, inst_time = split_chore_uid(item.uid)
        attrs: dict = {}
        if item.summary is not None:
            new = self._clean_summary(item.summary, chore)
            if not chore or new != chore.summary:
                attrs["summary"] = new
        if item.description is not None and (not chore or item.description != chore.description):
            attrs["description"] = item.description
        if item.due is not None and (not chore or item.due != chore_due(chore)):
            attrs["start"], start_time = due_to_start(item.due)
            if start_time:
                attrs["start_time"] = start_time
        if attrs:
            await self._call("update the chore", self.api.update_chore(self.frame_id, series, attrs))
        if item.status is not None:
            want = item.status == TodoItemStatus.COMPLETED
            if chore is None or want != chore.complete:
                await self._call(
                    "update the chore",
                    self.api.set_chore_completion(
                        self.frame_id,
                        series,
                        complete=want,
                        completed_on=dt_util.now().date().isoformat(),
                        instance_date=inst_date,
                        instance_time=inst_time,
                        # Skylight rejects this for a chore that's assigned to someone.
                        category_id=self.member_id if chore and chore.up_for_grabs else None,
                    ),
                )

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Delete chores, but only the chosen days of repeating ones.

        Never the whole series: Home Assistant can remove every completed item
        at once. Deleting one day this way is UNVERIFIED on a real frame.
        """
        # Look them up first, because the list refreshes after each one.
        scopes = {}
        for uid in uids:
            chore = self._chore(uid)
            repeats = chore.recurring if chore else split_chore_uid(uid).instance_date is not None
            scopes[uid] = APPLY_TO_ONE if repeats else None
        for uid, apply_to in scopes.items():
            await self._call("delete the chore", self.api.delete_chore(self.frame_id, uid, apply_to))


class MemberChoresTodo(_ChoreTodo):
    _attr_translation_key = "member_chores"
    _attr_icon = "mdi:broom"

    def __init__(self, runtime: SkylightRuntime, member_id: str) -> None:
        super().__init__(runtime, runtime.family, f"chores_{member_id}")
        self.member_id = member_id
        self._attr_translation_placeholders = {"name": _member_name(runtime, member_id)}

    def _mine(self, chore: Chore) -> bool:
        return chore.assignee_id == self.member_id


class UpForGrabsTodo(_ChoreTodo):
    _attr_translation_key = "up_for_grabs"
    _attr_icon = "mdi:hand-back-right-outline"

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.family, "chores_up_for_grabs")

    def _mine(self, chore: Chore) -> bool:
        return chore.assignee_id is None or (
            chore.up_for_grabs
            and not (self.runtime.family.data and self.runtime.family.data.member(chore.assignee_id))
        )


# ── Task Box ────────────────────────────────────────────────────────────


class TaskBoxTodo(SkylightEntity, TodoListEntity):
    """Reusable chore templates. Ticking does nothing (they're templates)."""

    _attr_translation_key = "task_box"
    _attr_icon = "mdi:package-variant"
    _attr_supported_features = CRUD

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.family, "task_box")

    @property
    def todo_items(self) -> list[TodoItem]:
        fam = self.runtime.family.data
        return [
            TodoItem(
                uid=t.id,
                summary=f"{t.emoji} {t.summary}" if t.emoji else t.summary,
                status=TodoItemStatus.NEEDS_ACTION,
                description=f"⭐ {t.reward_points}" if t.reward_points else None,
            )
            for t in ((fam.task_box if fam else None) or [])
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        await self._call(
            "add the Task Box item",
            self.api.create_task_box_item(
                self.frame_id, {"summary": item.summary or "Task", "routine": False}
            ),
        )

    async def async_update_todo_item(self, item: TodoItem) -> None:
        fam = self.runtime.family.data
        current = next((t for t in (fam.task_box or []) if t.id == item.uid), None) if fam else None
        summary = item.summary or ""
        if current and current.emoji and summary.startswith(current.emoji):
            summary = summary[len(current.emoji) :].strip()
        if current and summary and summary != current.summary:
            await self._call(
                "rename the Task Box item",
                self.api.update_task_box_item(self.frame_id, item.uid, {"summary": summary}),
            )
        else:
            self.async_write_ha_state()

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        for uid in uids:
            await self._call("delete the Task Box item", self.api.delete_task_box_item(self.frame_id, uid))


# ── Recipe Box ──────────────────────────────────────────────────────────


class RecipeBoxTodo(SkylightEntity, TodoListEntity):
    """Recipes. Title = name, description = ingredients and instructions.

    Ticking a recipe adds its ingredients to Skylight's default grocery list,
    and the recipe un-ticks itself.
    """

    _attr_translation_key = "recipe_box"
    _attr_icon = "mdi:chef-hat"
    _attr_supported_features = CRUD | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM

    def __init__(self, runtime: SkylightRuntime) -> None:
        super().__init__(runtime, runtime.meals, "recipe_box")

    @property
    def todo_items(self) -> list[TodoItem]:
        data = self.runtime.meals.data
        return [
            TodoItem(
                uid=r.id,
                summary=r.summary,
                status=TodoItemStatus.NEEDS_ACTION,
                description=r.description or None,
            )
            for r in sorted((data.recipes.values() if data else []), key=lambda r: r.summary.casefold())
        ]

    def _recipe(self, uid: str):
        data = self.runtime.meals.data
        return data.recipes.get(uid) if data else None

    async def async_create_todo_item(self, item: TodoItem) -> None:
        await self._call(
            "create the recipe",
            self.api.create_recipe(self.frame_id, item.summary or "Recipe", item.description),
        )

    async def async_update_todo_item(self, item: TodoItem) -> None:
        recipe = self._recipe(item.uid)
        if recipe is None:
            raise ServiceValidationError("That recipe isn't loaded; refresh and try again")
        if item.status == TodoItemStatus.COMPLETED:
            await self._call(
                "add the ingredients to the grocery list",
                self.api.add_recipe_to_grocery_list(self.frame_id, recipe.id),
                self.runtime.lists,
            )
            self.async_write_ha_state()  # show it unticked again
            return
        body: dict = {}
        if item.summary is not None and item.summary != recipe.summary:
            body["summary"] = item.summary
        if item.description is not None and item.description != recipe.description:
            body["description"] = item.description
        if body:
            body.setdefault("summary", recipe.summary)
            body.setdefault("description", recipe.description)
            body["meal_category_id"] = recipe.category_id
            await self._call("update the recipe", self.api.update_recipe(self.frame_id, recipe.id, body))

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        for uid in uids:
            await self._call("delete the recipe", self.api.delete_recipe(self.frame_id, uid))


# ── Rewards ─────────────────────────────────────────────────────────────

_REWARD_COST = re.compile(r"^(?P<name>.*?)\s*(?:[·\-–(]\s*)?(?P<points>\d+)\s*(?:⭐|stars?)?\)?\s*$", re.I)


def parse_reward_summary(summary: str) -> tuple[str, int | None]:
    """'Ice cream · 10⭐' -> ('Ice cream', 10)."""
    m = _REWARD_COST.match(summary or "")
    if m and m.group("name").strip():
        return m.group("name").strip(), int(m.group("points"))
    return (summary or "").strip(), None


def reward_summary(reward: Reward) -> str:
    name = f"{reward.emoji} {reward.name}" if reward.emoji else reward.name
    return f"{name} · {reward.points}⭐"


class MemberRewardsTodo(SkylightEntity, TodoListEntity):
    """One member's rewards. Tick = redeem with stars; untick = undo."""

    _attr_translation_key = "member_rewards"
    _attr_icon = "mdi:gift-outline"
    _attr_supported_features = CRUD

    def __init__(self, runtime: SkylightRuntime, member_id: str) -> None:
        super().__init__(runtime, runtime.family, f"rewards_{member_id}")
        self.member_id = member_id
        self._attr_translation_placeholders = {"name": _member_name(runtime, member_id)}

    def _rewards(self) -> list[Reward]:
        fam = self.runtime.family.data
        return [r for r in ((fam.rewards if fam else None) or []) if r.member_id == self.member_id]

    @property
    def todo_items(self) -> list[TodoItem]:
        return [
            TodoItem(
                uid=r.id,
                summary=reward_summary(r),
                status=TodoItemStatus.COMPLETED if r.redeemed_at else TodoItemStatus.NEEDS_ACTION,
                description=r.description or None,
            )
            for r in self._rewards()
        ]

    async def async_create_todo_item(self, item: TodoItem) -> None:
        name, points = parse_reward_summary(item.summary or "")
        if points is None:
            raise ServiceValidationError("Add the star cost at the end, e.g. 'Ice cream · 10'")
        await self._call(
            "create the reward",
            self.api.create_reward(
                self.frame_id,
                {
                    "name": name,
                    "point_value": points,
                    "description": item.description,
                    "category_ids": [self.member_id],
                    "respawn_on_redemption": False,
                },
            ),
        )

    async def async_update_todo_item(self, item: TodoItem) -> None:
        reward = next((r for r in self._rewards() if r.id == item.uid), None)
        if reward is None:
            raise ServiceValidationError("That reward isn't loaded; refresh and try again")
        if item.status is not None:
            redeemed = item.status == TodoItemStatus.COMPLETED
            if redeemed != bool(reward.redeemed_at):
                fn = self.api.redeem_reward if redeemed else self.api.unredeem_reward
                await self._call("redeem the reward", fn(self.frame_id, reward.id))
                return
        if item.summary is not None and item.summary != reward_summary(reward):
            text = item.summary
            if reward.emoji and text.startswith(reward.emoji):
                text = text[len(reward.emoji) :]
            name, points = parse_reward_summary(text)
            body = {"name": name}
            if points is not None:
                body["point_value"] = points
            await self._call("update the reward", self.api.update_reward(self.frame_id, reward.id, body))

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        for uid in uids:
            await self._call("delete the reward", self.api.delete_reward(self.frame_id, uid))
