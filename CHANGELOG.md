# Changelog

All notable changes to this integration are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.6.0] - 2026-12-26

### Added

- **Change a planned meal on the meal plan card.** Click a meal to rename it or swap in
  one of your recipes. For a repeating meal, only that day changes.

### Changed

- **The meal plan card holds one meal per slot.** Empty slots show an **Add** tile, and
  slots with a meal no longer offer to add another. The columns are the same width, today
  is highlighted, and on a phone or a narrow card each day's slots are listed under it
  instead of scrolling sideways. Press Enter to save and Escape to cancel.

## [0.5.0] - 2026-12-07

### Added

- **Skylight lists card** (`custom:skylight-lists-card`), listed with the other cards when
  you add a card:
  - Tick items and they're ticked straight away, even several in a row. Items you add show
    at once too, a little faded until Skylight has them.
  - Items are grouped by their section, and done items are folded away under **Done**.
  - Add, rename and delete items, and delete all done items at once. To only allow ticking,
    turn off **Allow adding, renaming and deleting**.
  - Choose which lists to show in the visual editor. With several, switch between them on
    the card.
- **`skylight.get_lists`** returns your lists and their items, with each list's to-do entity.

### Fixed

- **Ticking items on Skylight lists was slow and could seem to stall.** Each change waited
  for every list to reload, and a second tick could take several more seconds to show.
  Now a change shows as soon as Skylight accepts it, and only that list is reloaded a few
  seconds later, once for several quick changes.

## [0.4.0] - 2026-12-01

### Added

- **Skylight chores and rewards card** (`custom:skylight-chores-card`), listed with the
  other cards when you add a card:
  - Tick chores, see everyone's stars, and redeem rewards or undo it. For up-for-grabs
    chores, the card asks who did it.
  - Add, edit and delete chores and rewards. For repeating chores, choose **This chore
    only**, **This and future chores** or **All of these chores**.
  - In the visual editor, choose whether to show chores, rewards or both, whose to show and
    how many days. You can hide up-for-grabs and finished items. To only allow ticking and
    redeeming, turn off **Allow adding, editing and deleting**.
- **Delete events on the calendar card.** Edit an event and choose **Delete**. For repeating
  events, choose which ones first. Skylight's app uses the same request. Other projects have
  seen it work for single events and whole series, but not yet for **This event only** or
  **This and future events**.
- **Everyone's colors on the calendar card.** When an event is for several people, its
  color line is split evenly between their colors. So are the dots in the lists and on
  phones. Before, only one person's color was shown.
- **Pages on the recipe card.** It shows 10 recipes at a time. Choose how many on the card,
  or set the default with `page_size`.
- **Meal type filters on the recipe card.** Choose one or more types, or **No meal type**.
  `meal_slots` sets which are chosen at first. You can also set a recipe's meal type when you
  add or edit it.
- `skylight.delete_event`: delete an event. For a repeating event, it deletes only that one
  unless you set `apply_to`.
- `skylight.get_chores`: returns family members with their stars, chores and rewards.
- `skylight.update_reward`, `skylight.redeem_reward` and `skylight.delete_reward`.
- `skylight.update_chore` accepts `up_for_grabs`.

### Fixed

- **Typing in the recipe card's search box no longer loses focus** or closes the keyboard
  on phones. All the cards now only redraw when something has changed, so refreshes are
  less likely to interrupt your typing.
- `skylight.create_chore` sends `rrule` in the format Skylight expects. Stars and emoji are
  now sent with the new chore, instead of in a second request.
- `skylight.delete_chore` works for repeating chores. `delete_chore` and `update_chore` now
  tell Skylight which occurrence you mean when you set `apply_to`. It's left out for chores
  that don't repeat, because Skylight rejects it.
- **Chores to-do lists:**
  - Ticking a chore that's assigned to someone no longer sends who did it. Other projects
    report that Skylight rejects that. It's still sent for up-for-grabs chores on a
    person's list.
  - Deleting a repeating chore now removes only that day. Before, the request left out
    something Skylight requires. Removing completed items never deletes a whole series.
- Changes to recipes, chores and rewards made with the cards or actions show up straight
  away, even in quick succession.

### Not yet confirmed on a real frame

- Deleting **This event only** or **This and future events**.
- Changing or deleting only some of a repeating chore, including from the to-do lists,
  and assigning an up-for-grabs chore
  to someone.
- Changing, redeeming and deleting rewards.

Steps for checking these are in `docs/TESTING.md`, sections 4, 7 and 9.

## [0.3.0] - 2026-11-30

### Added

- **Edit meals on the calendar card.** In month view on a wide card, click a meal to edit
  it. In agenda view, on a phone or with a keyboard, open the meal from the list and choose
  **Edit**:
  - Change the recipe or meal name, category, date or note. If the name matches a recipe in
    your Recipe Box, the meal is linked to it.
  - For repeating meals, choose **This meal only**, **This and future meals** or **All of
    these meals**. You can only move one meal at a time to another day.
  - Only what you change is sent to Skylight. This request hasn't been confirmed on a
    real frame yet; steps for checking it are in `docs/TESTING.md`, sections 5 and 9.
- `skylight.update_meal`: change a planned meal. Fields left out stay the same.
- `skylight.get_calendar` also returns whether each meal is `recurring`.

### Changed

- **Calendar filters take up less space on phones.** On narrow cards, they fold into one
  **Filters** button that shows what's chosen. Tap it for larger buttons grouped into
  people, meals and calendar. **Clear** stays beside it. Wide cards still show every filter,
  and meal categories are now next to **Meal plan**.
- In month view on wide cards, clicking a meal's name now edits it instead of showing its
  details. **Open recipe** is in the form and in the list below the calendar.

### Fixed

- **The calendar and meal plan cards stay in step.** Changing a meal on the calendar, meal
  plan or recipe card updates the others in the same browser straight away. The meal plan
  card also checks for changes every 5 minutes, and when you return to its view.
- Meals planned in quick succession show up straight away.
- The meal plan card keeps what you've typed when it refreshes or adding a meal fails. Its
  loading errors clear once it loads again.

## [0.2.0] - 2026-11-28

### Added

- **Visual editors for all four cards**, so you no longer need YAML to set them up:
  - Lists show your own family members, meal categories, dashboard views, and the right
    Skylight entities. If you have more than one frame, you can choose which one to use.
  - Defaults are shown but not saved, and other settings in your YAML are kept.
- **The cards are easier to find when you add a card:**
  - **By entity** suggests them when you pick the Recipe Box or a Skylight calendar,
    including the meal plan.
  - **By card** shows live previews and has help links.
- **Meal category filters on the calendar card.** When meals are shown, you can choose one
  or more categories, such as Breakfast, Lunch or Dinner. The list comes from your frame,
  so it includes custom categories. `meal_slots` sets which are chosen at first. Filters
  you've already saved are kept.
- **Edit events on the calendar card.** In month view, click an event to edit it. In agenda
  view, on a phone or with a keyboard, open the event from the list and choose **Edit**:
  - Change the title, people, dates and times, location and notes, or make an event repeat.
    For repeating events, choose **This event only**, **This and future events** or **All
    events**.
  - Only what you change is sent to Skylight. Read-only events, such as holiday feeds, show
    their details instead.
- **Skylight's icon and logo**, so the integration is easier to recognise in Home Assistant.
  The icon also shows in the Marketplace once the integration is installed. Before that, it
  only shows if the integration is in the Marketplace's own list, not added from a link.
- `skylight.update_event`: change an event. Fields left out stay the same.
- `skylight.get_calendar` also returns `meal_slots`, and whether each event is `editable`.

### Changed

- New recipe and meal plan cards find your Skylight entities even if you've renamed them,
  and choose ones from the same frame.
- On the calendar card, **Show everyone** is now **Clear filters**. It clears the people,
  meal category and calendar filters.
- In month view on wide cards, clicking an event's name opens it. Click anywhere else on the
  day to choose the day.

### Fixed

- If the Recipe Box chosen in a recipe card doesn't exist, the card now says which entity
  is missing and how to fix it, instead of "Entity not found".
- Cards load the right data straight away when their settings change.

## [0.1.0] - 2026-11-28

### Added

- **Skylight calendar card** (`custom:skylight-calendar-card`):
  - Month and agenda views in Home Assistant's time zone, following your language, time
    format and first day of the week. On narrow cards, month view shows dots.
  - **Add event** has a people dropdown filled with your Skylight family members, so you
    can choose one or several. It also covers all-day and repeating events, the connected
    calendar, location and notes. If you're filtering by person, they're already ticked.
  - Filters for each person, unassigned events, the meal plan and, with more than one
    connected calendar, the calendar. Each browser remembers its filters, and `people` and
    `show_meals` set the starting ones. Meals have their own switch, so filtering by
    person doesn't hide them.
  - Open an event to see its time, people, location, calendar and notes. Meals can open
    their recipe's page.
- **Skylight add recipe card** (`custom:skylight-add-recipe-card`):
  - With Sidekick, add a recipe from a link, from a photo on your phone or computer, or
    from a description with servings and must-haves. You can also write one yourself.
  - Shows when Sidekick is still working, and can open the recipe it added.
  - Asks Skylight whether the account has Plus. The Sidekick choices are hidden only if
    Skylight clearly says no; `sidekick: true` or `false` overrides this.
- `skylight.create_event`: create a timed or all-day event for one or more people, and
  optionally pick the connected calendar.
- `skylight.get_calendar`: returns events with their people, planned meals, family members
  and connected calendars. Dates outside the regularly refreshed range are fetched from
  Skylight when asked for.
- `skylight.import_recipe_from_photo` accepts `upload_id`, a photo uploaded to Home
  Assistant, so the file no longer has to be in an allowed folder.
- `skylight.list_recipes` also returns `meal_slots` and `sidekick_available` (`true`,
  `false`, or empty if Skylight doesn't say).
- Semantic versioning: this changelog, release rules in `AGENTS.md` (`CLAUDE.md` points to
  it), a CI check that the version numbers match, and a workflow that publishes a GitHub
  release when a version tag is pushed.

### Changed

- **Skylight recipes card:** each recipe now opens on its own page, with no checkboxes.
  - Recipes are shown as tiles with their ingredient and step counts.
  - Pages have previous and next buttons, which follow your current search.
  - Each page has its own address (`?skylight_recipe=<id>`), so your browser's or phone's
    back button works and recipes can be bookmarked. Existing dashboards need no changes.
- `skylight.import_recipe_from_photo`: `file_path` is no longer required, but you must give
  either `file_path` or `upload_id`.
- The integration now depends on Home Assistant's built-in `file_upload` integration.
- The version number goes from the unreleased 4.0.0 to 0.x. If you installed 4.0.0 from
  `main`, this is newer even though the number is lower. If no update is offered, download
  it again. Your setup and entities are kept.

### Fixed

- The recipe card no longer clears what you've typed when data refreshes or saving fails.
- Sidekick actions give a clear error when Skylight's reply has no job or upload address.

### Not yet confirmed on a real frame

- **Plus status** (`GET /plus_access`): the format of the reply is unconfirmed, so anything
  except a clear yes or no counts as unknown, which leaves Sidekick available.
- **Creating an event for several people:** this uses the same `category_ids` field as
  per-person calendars, but with more than one person.
- **Sidekick jobs**, including photo import, were already unconfirmed.

Steps for checking these are in `docs/TESTING.md`, sections 4, 6 and 9.

## [0.0.1] - 2026-11-28

The baseline: the integration as it was before semantic versioning. Earlier
commits carried the placeholder version 4.0.0, which was never tagged or released.

### Added

- Calendars for the frame, each connected calendar, each family member and the meal plan.
- Recipe Box, Skylight lists, chores, Task Box, and stars and rewards.
- Sidekick actions: import a recipe from a link or photo, generate a recipe, generate a meal plan.
- Frame controls, photo uploads and the latest photo.
- The Skylight recipes and Skylight meal plan dashboard cards.

[0.6.0]: https://github.com/chx2/skylight-ha/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/chx2/skylight-ha/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/chx2/skylight-ha/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/chx2/skylight-ha/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/chx2/skylight-ha/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/chx2/skylight-ha/compare/v0.0.1...v0.1.0
[0.0.1]: https://github.com/chx2/skylight-ha/tree/v0.0.1
