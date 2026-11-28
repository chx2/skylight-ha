# Skylight for Home Assistant

Bring your [Skylight](https://myskylight.com/) Calendar into Home Assistant: the family calendar (with who each event is for), the meal plan, your Recipe Box (with Sidekick imports), chores, stars and rewards, lists, frame settings and photos. Everything is two-way: changes you make in Home Assistant show up on the frame and in the Skylight app.

> [!NOTE]
> **Built with AI.** This integration was designed, written, tested and is maintained with the help of an AI coding assistant (Claude, by Anthropic), working under human direction and review. Every change goes through the automated test suite before it's released. Please [open an issue](https://github.com/chx2/skylight-ha/issues) if something doesn't behave the way this guide says.

> [!IMPORTANT]
> Skylight has no public API. This integration uses the same cloud service as the Skylight app, which Skylight can change at any time. It isn't affiliated with or endorsed by Skylight.

## Contents

- [Requirements](#requirements)
- [Install](#install)
- [Set up](#set-up)
- [Quick start](#quick-start)
- [Using it](#using-it): [calendar](#calendar-and-who-events-are-for) · [meals](#meal-planning) · [recipes](#recipes) · [Sidekick](#sidekick-ai-skylight-plus) · [chores](#chores) · [stars and rewards](#stars-and-rewards) · [lists](#lists) · [frame and photos](#frame-and-photos)
- [Example dashboard](#example-dashboard)
- [Automation ideas](#automation-ideas)
- [Reference](#reference): [entities](#entities) · [actions](#actions) · [options](#options)
- [Troubleshooting and FAQ](#troubleshooting-and-faq)
- [Known limits](#known-limits)
- [Development](#development)

## Requirements

- Home Assistant **2026.11** or newer.
- A Skylight account that can sign in to the Skylight app.
- **Skylight Plus** for the Sidekick (AI) features: importing recipes from a web page or photo, and AI-generated recipes and meal plans. Everything else works on the free plan.

## Install

### Marketplace (recommended)

1. **Settings → Marketplace → Add from link**, paste `https://github.com/chx2/skylight-ha` and choose **Integration**. On Home Assistant releases before 2026.11, use HACS → ⋮ → **Custom repositories** instead.
2. Open **Skylight** and select **Download**.
3. Restart Home Assistant.

### Manual

Copy `custom_components/skylight` from this repository into your Home Assistant `config/custom_components/` folder so that `config/custom_components/skylight/manifest.json` exists, then restart.

### Switching from another Skylight integration

This integration uses the `skylight` domain, so only one Skylight integration can be installed at a time:

1. Delete the other integration: **Settings → Devices & services → Skylight → ⋮ → Delete**.
2. Remove its folder from `config/custom_components/`.
3. Install this one and restart.

Entity IDs differ from other Skylight integrations, so update any automations and dashboards that used the old entities.

## Set up

1. **Settings → Devices & services → Add integration → Skylight.**
2. Sign in with the email and password you use in the Skylight app. The password goes only to Skylight's own sign-in page and is never stored; Home Assistant keeps a token that renews itself.
3. If your account has several frames, pick one. Add the integration again for each extra frame.

If Skylight changes its sign-in page and direct sign-in fails, setup shows a link instead. Open it, sign in, and paste back the address of the page you land on.

## Quick start

Entity IDs below assume a frame named **Family** and a family member named **Alex**. Look up yours under **Settings → Devices & services → Skylight → your frame**.

1. **Add the two Skylight cards** to a dashboard (edit dashboard → **Add card** → search "Skylight"):
   - **Skylight recipes**: browse, search, edit and plan recipes, and add their ingredients to your grocery list.
   - **Skylight meal plan**: a week grid of meals you can add to and clear.
2. **Add a calendar card** with `calendar.family_calendar` (turn on **Show add event** so you can add events from it) and a **to-do list card** for `todo.family_grocery` (or whatever your grocery list is called).
3. Try it out: tick a recipe in the **Recipe Box** list. Its ingredients appear on your Skylight grocery list a moment later.

The [example dashboard](#example-dashboard) puts all of this on one page.

## Using it

### Calendar and who events are for

| Entity | What it is |
|---|---|
| `calendar.family_calendar` | Every event on the frame. New events go to your Skylight default calendar. |
| `calendar.family_<calendar name>` | One per connected calendar (Google, iCloud, Skylight). New events here also land in Google or iCloud. Read-only feeds, such as holidays, can't be edited. |
| `calendar.family_alex_calendar` | Only the events Alex is on. |

**Adding events.** Use either of these:

- **The Calendar page** in the sidebar always has an add-event button.
- **A Calendar card on a dashboard** only shows the button when **Show add event** is on. Edit the card to turn it on, or add `show_add_event: true` to its YAML:

  ```yaml
  type: calendar
  entities:
    - calendar.family_calendar
  show_add_event: true
  add_event_style: below   # or header
  ```

Pick the calendar in the event dialog. Where the event goes depends on the calendar you pick:

| Calendar picked | The new event |
|---|---|
| Frame calendar (`calendar.family_calendar`) | Goes to your Skylight default calendar |
| A connected calendar, such as Google | Goes to that calendar, and shows up in Google or iCloud too |
| A person's calendar | Is assigned to that person |
| Meal plan | Plans a meal: name it `Dinner: Tacos` (see [meal planning](#meal-planning)) |

**Assigning people.** Home Assistant's event editor has no "who is this for" field, so there are two ways to do it:

- **Create the event on that person's calendar.** An event created on `calendar.family_alex_calendar` is assigned to Alex.
- **Use the `skylight.set_event_assignees` action** for an existing event, or to assign several people:

  ```yaml
  action: skylight.set_event_assignees
  data:
    event_id: "5355662012"   # the event's uid (from calendar.get_events)
    assignees: [Alex, Sam]   # names or ids; [] removes everyone
  ```

Each event's description ends with a read-only line such as **— Assigned to: Alex, Sam**. Editing the event in Home Assistant keeps its assignees, and that line is never saved back to Skylight.

**Repeating events** support **this event**, **this and future events** and **all events** when you edit or delete them.

### Meal planning

- `calendar.family_meal_plan` shows each planned meal as `Dinner: Tacos`, at that slot's usual time (breakfast 7:00, lunch 12:00, dinner 17:30, and so on). Slots with other names show as all-day.
- **To plan a meal from the calendar**, create an event named `<slot>: <meal>`, for example `Lunch: Leftovers`. Without a slot prefix, a timed event uses the slot whose usual time it falls in, and an all-day event goes to Dinner. If the meal name matches a recipe in your Recipe Box, the meal is linked to it.
- `sensor.family_dinner_today` (one per slot on **your** frame, custom slots included) shows today's meal name, or `Nothing planned`. Its attributes hold the ingredients, instructions and note, which is handy for notifications and voice assistants.
- **The meal plan card** is the quickest way to fill a week: click **+** in a slot, type a recipe or any meal name, and click **Add**.

### Recipes

The **Recipe Box** (`todo.family_recipe_box`) is a to-do list where each item is a recipe:

| In the to-do card | In Skylight |
|---|---|
| Item name | Recipe name |
| Item description | Recipe text (ingredients, instructions, notes) |
| **Ticking an item** | **Adds its ingredients to the grocery list.** The recipe then unticks itself; nothing is deleted. |
| Add, rename, delete | Same in the Skylight app |

**Recipe text format.** Skylight keeps ingredients as plain text, so write recipes with these headings. Skylight's own recipes and Sidekick imports already use them:

```text
Family favourite, ready in 20 minutes.

Ingredients:
- 1 lb ground beef
- 8 tortillas
- Salsa

Instructions:
1. Brown the beef.
2. Fill the tortillas.
```

Text above the first heading is treated as notes. The `skylight.create_recipe` and `update_recipe` actions, and the recipe card's editor, take ingredients and steps as lists and write this format for you.

**Adding ingredients to a list:**

- Tick the recipe, press **Add to grocery list** in the recipe card, or call `skylight.add_recipe_to_grocery_list`. Skylight adds the ingredients to its **default** grocery list.
- To use a **different list**, or **only some ingredients**, give the action a list and filter words:

  ```yaml
  action: skylight.add_recipe_to_grocery_list
  data:
    recipe: Tacos
    list_entity_id: todo.family_costco
    only: [beef, tortilla]
  ```

**Picking a recipe without the card:** choose one in `select.family_recipe` (and a slot in `select.family_meal_slot`), then press **Add ingredients to grocery list** or **Plan recipe for today**. The select's attributes show that recipe's ingredients and instructions.

### Sidekick (AI, Skylight Plus)

| Action | What it does |
|---|---|
| `skylight.import_recipe_from_url` | Reads a recipe web page into your Recipe Box. The recipe card's **Import URL** button does the same. |
| `skylight.import_recipe_from_photo` | Reads a photo of a recipe card or cookbook page. Put the image somewhere Home Assistant may read, such as `/config/www/`. |
| `skylight.generate_recipe` | Writes a recipe from a prompt, such as "quick vegetarian pasta for 4". |
| `skylight.generate_meal_plan` | Plans a slot for several days, using new recipes or your Recipe Box. |

These actions wait for Sidekick to finish (up to 2 minutes; change this in [options](#options)) and return the result, including what was created. They also fire a `skylight_sidekick_done` event, so an automation can react, for example by sending you a notification.

### Chores

- `todo.family_alex_chores` holds each person's chores; `todo.family_up_for_grabs_chores` holds the ones anyone can claim.
- **Tick** to complete a chore; the stars go to that person. Untick to undo.
- **Add an item** to create a chore. Its due date, and time if you set one, become the chore's day and time.
- Use `skylight.create_chore` for repeating chores, chores that renew after completion ("every 30 days after it's done"), stars, emoji, or several people at once.
- `skylight.update_chore` can **move a chore to someone else**. `skylight.complete_chore` can credit any family member.

### Stars and rewards

- `sensor.family_alex_stars` shows Alex's current stars; the lifetime total is in its attributes.
- `todo.family_alex_rewards` lists Alex's rewards, shown as `🍦 Ice cream · 10⭐`.
  - **Tick** a reward to redeem it, which spends the stars. Untick to undo.
  - **Add** a reward by typing its name and star cost: `Movie night · 20` (also `Movie night (20)` or `Movie night 20 stars`).
- `skylight.create_reward` adds the same reward to several people at once, and can make it repeatable.

### Lists

Every Skylight list (grocery, to-do and custom lists) is a to-do list in Home Assistant. Add, tick, rename and delete items as usual. `skylight.create_list` and `skylight.delete_list` manage whole lists. The **Task Box** (`todo.family_task_box`) holds Skylight's reusable chore ideas; you can add, rename and remove them, and ticking does nothing.

### Frame and photos

- **Controls:** brightness, slideshow speed, sleep mode, sleep and wake times, the night light, and display options. Only settings your frame reports are created.
- **Screen asleep** (binary sensor) says whether the screen is off right now. The **Sleep mode** switch is the schedule.
- **Send a photo or short video** with `skylight.upload_media`, using a file Home Assistant may read, such as `/config/www/photo.jpg`. Captions appear on Skylight Plus.
- **Latest photo** (`image.family_latest_photo`) shows the newest photo sent from **your** account.

## Example dashboard

A full view, ready to paste: edit dashboard → ⋮ → **Raw configuration editor**, and add it under `views:`. Replace `family`, `alex` and `grocery` with your own names.

```yaml
- title: Family
  path: family
  type: sections
  sections:
    - title: Today
      cards:
        - type: tile
          entity: sensor.family_breakfast_today
          name: Breakfast
        - type: tile
          entity: sensor.family_lunch_today
          name: Lunch
        - type: tile
          entity: sensor.family_dinner_today
          name: Dinner
        - type: calendar
          initial_view: listWeek
          show_add_event: true
          entities:
            - calendar.family_calendar
    - title: Meals
      cards:
        - type: custom:skylight-meal-plan-card
          entity: calendar.family_meal_plan
          recipe_entity: todo.family_recipe_box
          meal_slot_entity: select.family_meal_slot
          days: 7
        - type: custom:skylight-recipe-card
          entity: todo.family_recipe_box
          meal_slot_entity: select.family_meal_slot
    - title: Lists and chores
      cards:
        - type: todo-list
          entity: todo.family_grocery
        - type: todo-list
          entity: todo.family_alex_chores
        - type: todo-list
          entity: todo.family_alex_rewards
        - type: tile
          entity: sensor.family_alex_stars
```

## Automation ideas

**Tell everyone what's for dinner:**

```yaml
alias: Dinner reminder
triggers:
  - trigger: time
    at: "16:30:00"
conditions:
  - condition: template
    value_template: "{{ states('sensor.family_dinner_today') != 'Nothing planned' }}"
actions:
  - action: notify.notify
    data:
      title: "Dinner tonight: {{ states('sensor.family_dinner_today') }}"
      message: >
        {% set meal = state_attr('sensor.family_dinner_today', 'meals')[0] %}
        You'll need: {{ meal.ingredients | join(', ') or 'see the recipe' }}
```

**Plan next week's dinners every Sunday** (Skylight Plus):

```yaml
alias: Weekly dinner plan
triggers:
  - trigger: time
    at: "18:00:00"
conditions:
  - condition: time
    weekday: sun
actions:
  - action: skylight.generate_meal_plan
    data:
      meal_slot: Dinner
      start_date: "{{ (now() + timedelta(days=1)).date() }}"
      days: 7
      servings: 4
      recipe_source: recipe_box
      add_to_grocery_list: true
```

**A dashboard button that asks for a recipe link** (shows a text box when run):

```yaml
script:
  import_recipe:
    alias: Import recipe
    icon: mdi:link-plus
    fields:
      url:
        name: Recipe page
        required: true
        selector:
          text:
            type: url
    sequence:
      - action: skylight.import_recipe_from_url
        data:
          url: "{{ url }}"
        response_variable: result
      - action: persistent_notification.create
        data:
          title: Recipe imported
          message: "{{ result.created_items | map(attribute='summary') | join(', ') or result.status }}"
```

**Read out each person's chores in the morning:**

```yaml
alias: Morning chores
triggers:
  - trigger: time
    at: "07:15:00"
actions:
  - action: tts.speak
    target:
      entity_id: tts.home_assistant_cloud
    data:
      media_player_entity_id: media_player.kitchen
      message: >
        {% for c in state_attr('sensor.family_chores_today', 'chores') if not c.complete %}
        {{ c.assignee or 'Anyone' }}: {{ c.summary }}.
        {% endfor %}
```

**Celebrate a star milestone:**

```yaml
alias: Star milestone
triggers:
  - trigger: numeric_state
    entity_id: sensor.family_alex_stars
    above: 99
actions:
  - action: notify.notify
    data:
      message: "🎉 Alex has 100 stars!"
```

## Reference

### Entities

| Entity | State | Notes |
|---|---|---|
| `calendar.family_calendar` | Current or next event | Create, edit, delete. Attributes: next event's `event_id`, `assignees`. |
| `calendar.family_<source>` | | One per connected calendar. |
| `calendar.family_<person>_calendar` | | Optional; turn off in options. |
| `calendar.family_meal_plan` | | Plan, edit, remove meals. |
| `todo.family_recipe_box` | Number of recipes | Tick = add ingredients to grocery list. |
| `todo.family_<list>` | Unticked items | One per Skylight list. |
| `todo.family_<person>_chores`, `todo.family_up_for_grabs_chores` | Unticked chores | Attributes: chore ids and details. |
| `todo.family_task_box` | Items | |
| `todo.family_<person>_rewards` | Unredeemed rewards | Tick = redeem. |
| `sensor.family_<slot>_today` | Meal name(s) or `Nothing planned` | Attributes: `meals` with ingredients, instructions, note. |
| `sensor.family_<person>_stars` | Current stars | Attribute: `lifetime_stars`. |
| `sensor.family_meals_today`, `sensor.family_chores_today`, `sensor.family_<person>_chores_today`, `sensor.family_task_box_items` | Counts | Diagnostic; full records in attributes. |
| `select.family_recipe`, `select.family_meal_slot` | Chosen recipe and slot | Used by the buttons and cards. |
| `button.family_add_ingredients_to_grocery_list`, `button.family_plan_recipe_for_today` | | Act on the chosen recipe. |
| Frame controls (`number`, `switch`, `time`, `binary_sensor`) | | Only settings your frame supports. |
| `image.family_latest_photo` | | Newest photo from your account. |

### Actions

All are under `skylight.` in **Developer tools → Actions**, where each field is explained. People can be given by name or id, recipes by name or id, and meal slots by name. `config_entry_id` is only needed when several frames are set up.

| Area | Actions |
|---|---|
| Calendar | `set_event_assignees` |
| Recipes | `list_recipes`, `create_recipe`, `update_recipe`, `delete_recipe`, `add_recipe_to_grocery_list` |
| Meals | `plan_meal` |
| Sidekick (Plus) | `import_recipe_from_url`, `import_recipe_from_photo`, `generate_recipe`, `generate_meal_plan` |
| Chores | `create_chore`, `update_chore`, `complete_chore`, `delete_chore` |
| Rewards | `create_reward` |
| Lists | `create_list`, `delete_list` |
| Photos | `upload_media` |

Actions marked "returns a response" in Developer tools (`list_recipes`, the Sidekick actions, `create_recipe`, `add_recipe_to_grocery_list`) can store their result with `response_variable:` in scripts.

### Options

**Settings → Devices & services → Skylight → Configure:**

| Option | Default |
|---|---|
| Refresh intervals for calendar, lists, chores and rewards, meals and recipes, frame settings, photos | 5 min, 2 min, 5 min, 10 min, 10 min, 15 min |
| One calendar per family member | On |
| Max wait for Sidekick | 120 s |

Changes made in Home Assistant refresh straight away. Changes made on the frame or in the app appear at the next refresh.

## Troubleshooting and FAQ

**Something I changed in the app isn't showing yet.** Wait for the next refresh, or reload the integration (⋮ → **Reload**). You can shorten the intervals in options.

**A slot sensor says "Nothing planned" but the app shows a meal.** Check the meal is for **today**, and that you're looking at the right slot's sensor. Reload, and if it persists, report it with diagnostics.

**Ticking a recipe didn't add anything.** The recipe needs an `Ingredients:` section; open it in the Recipe Box to check. Skylight adds to its **default** grocery list. To pick the list, use `add_recipe_to_grocery_list` with `list_entity_id`.

**A Sidekick action timed out.** Sidekick can be slow on long pages. The job keeps running in Skylight, and the recipe appears at the next refresh. You can raise the wait in options.

**"… is not under an allowlist_external_dirs entry".** The file must be in a folder Home Assistant may read. `/config/www` works by default; for other folders, list them under `homeassistant: allowlist_external_dirs:` in `configuration.yaml` (include `/config/www` too).

**There's no button to add an event on my calendar card.** Edit the card and turn on **Show add event** (`show_add_event: true`). It's off by default. The Calendar page in the sidebar always has the button.

**The cards don't appear in the card picker.** Refresh the browser (Ctrl+F5), or clear the Companion app's frontend cache.

**"Reauthentication required".** Skylight ended the session, for example after a password change or signing out everywhere. Open the notification and sign in again; nothing else changes.

**Reporting a problem.** Turn on debug logging (integration page → **Enable debug logging**), reproduce the problem, then turn it off; the log downloads automatically. Also download diagnostics (integration page → ⋮ → **Download diagnostics**; tokens and personal details are removed). Attach both to an [issue](https://github.com/chx2/skylight-ha/issues). Rejected requests are logged with what was sent and what Skylight replied, which usually pinpoints the fix.

## Known limits

- Home Assistant's event editor can't show who an event is for. Use per-person calendars or `set_event_assignees`.
- Skylight stores ingredients as text, so the quality of ingredient lists depends on the recipe text.
- Skylight only shares photos sent from the signed-in account.
- A few requests are modelled on Skylight's web app and still being confirmed on real frames: Sidekick job status values, renaming Task Box items, and creating rewards and lists. If one fails, the debug log shows exactly why. See [docs/TESTING.md](docs/TESTING.md).

## Development

[docs/TESTING.md](docs/TESTING.md) covers the automated tests (run them in Docker on Windows), the dashboard card harness, and a step-by-step checklist for testing on a real frame. CI runs the tests, lint, Home Assistant's `hassfest` and HACS validation on every push.

`scripts/gen_strings.py` generates `services.yaml`, `strings.json` and `translations/en.json`, so edit the script rather than those files.

## Credits and license

MIT licensed; see [LICENSE](LICENSE). Some sign-in, upload and chore-id code is adapted from earlier MIT-licensed work; see [NOTICE](NOTICE). API research drew on the community projects [chrischall/skylight-mcp](https://github.com/chrischall/skylight-mcp), [joshuaswarren/pyskylight](https://github.com/joshuaswarren/pyskylight) and [TheEagleByte/skylight-api](https://github.com/TheEagleByte/skylight-api).

Developed with the help of an AI coding assistant (Claude, by Anthropic). See the note at the top.
