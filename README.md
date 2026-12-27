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

1. **Add the Skylight cards** to a dashboard. Edit the dashboard, select **Add card**, open the **By card** tab and search for "Skylight". You can also start from **By entity**: pick your Recipe Box or a Skylight calendar to see the cards that use it. Every card has a visual editor, so you don't need to write YAML:
   - **Skylight calendar**: your family calendar, with filters for people and meals. Click an event or meal to edit it, choose who events are for from a dropdown, and delete events.
   - **Skylight recipes**: each recipe on its own page. Search, filter by meal type, edit and plan recipes, and add their ingredients to your grocery list.
   - **Skylight add recipe**: add a recipe from a link, a photo or a description with Sidekick, or write it yourself.
   - **Skylight meal plan**: a week of meals, one per meal slot, that you can add, change and clear.
   - **Skylight chores and rewards**: tick chores, see everyone's stars and redeem rewards. You can add, edit and delete them too.
2. **Add a to-do list card** for `todo.family_grocery` (or whatever your grocery list is called).
3. Try it out: tick a recipe in the **Recipe Box** list. Its ingredients appear on your Skylight grocery list a moment later.

The [example dashboard](#example-dashboard) puts all of this on one page.

## Using it

### Calendar and who events are for

| Entity | What it is |
|---|---|
| `calendar.family_calendar` | Every event on the frame. New events go to your Skylight default calendar. |
| `calendar.family_<calendar name>` | One per connected calendar (Google, iCloud, Skylight). New events here also land in Google or iCloud. Read-only feeds, such as holidays, can't be edited. |
| `calendar.family_alex_calendar` | Only the events Alex is on. |

#### The Skylight calendar card

Use this card to add, edit and delete events, including who they're for, and to edit planned meals. It needs no settings. You can change these in the visual editor or in YAML:

```yaml
type: custom:skylight-calendar-card
# Everything below is optional
title: Family calendar
default_view: month             # or agenda
days: 14                        # how many days the agenda shows (up to 60)
people: [Alex]                  # who to show at first; default: everyone
show_meals: true                # whether meals are shown at first
meal_slots: [Dinner]            # which meal categories to show at first; default: all
recipes_path: /family/recipes   # the dashboard view with your recipe card
```

- **Add event** opens a form where **Who's it for?** lists your Skylight family members. Tick as many as you like, or none.
- **Colors:** each event has the color of the person it's for. If it's for several people, its line or dot is split evenly between their colors. Events that aren't for anyone in particular are gray.
- **To edit an event**, click it in month view. In agenda view, on a phone or with a keyboard, open the event from the list and choose **Edit**.
  - You can change its title, people, dates and times, location and notes, or make it repeat. Changing the start date moves the end date too.
  - For a repeating event, choose **This event only**, **This and future events** or **All events**. To change how often it repeats, use the Skylight app or `skylight.update_event`.
  - Only what you change is sent to Skylight. Events from read-only calendars, such as holiday feeds, show their details instead.
- **To edit a meal**, open it the same way. You can change its recipe or name, category, date and note.
  - If the name matches a recipe in your Recipe Box, the meal is linked to it. Any other name replaces the recipe.
  - For a repeating meal, choose **This meal only**, **This and future meals** or **All of these meals**. Only **This meal only** can move it to another day. To change how often a meal repeats or who it's for, use the Skylight app.
  - Your meal plan and calendar cards in the same browser update straight away. On other devices they update within about 5 minutes.
- **Filters:** on a phone or a narrow card, tap **Filters** to see them. The button shows what's chosen. Then tap people to show only their events, and tap again to remove them. With nobody chosen, everyone's events are shown. **Unassigned** shows events that aren't for anyone in particular. **Meal plan** shows or hides meals, whoever you've chosen. While meals are shown, you can also choose from your frame's categories, such as Breakfast, Lunch and Dinner, including any you've added. Choose one or more, or none to see them all. If you have more than one connected calendar, you can also show just one.
- Each browser remembers its filters. **Clear filters** (**Clear** on narrow cards) clears the people, meal category and calendar filters. Changing `people`, `show_meals` or `meal_slots` resets the saved filters.
- **Open recipe** appears on meals with a recipe when the recipe card is on the same view, or `recipes_path` is set.
- **To delete an event**, edit it and choose **Delete**. For a repeating event, first choose **This event only**, **This and future events** or **All events**. Events on a connected Google or iCloud calendar are deleted there too, and you can't undo it.
- The card refreshes every 5 minutes, and straight after you add or edit something. Add `config_entry_id` if you have several frames.

#### Home Assistant's own calendar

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

**Assigning people.** Home Assistant's event editor has no "who is this for" field, and typing names in the description doesn't assign anyone. Use one of these instead:

- **Add or edit the event with the Skylight calendar card**, or add it with the `skylight.create_event` action:

  ```yaml
  action: skylight.create_event
  data:
    summary: Picnic
    start_date_time: "2026-12-05 12:00:00"
    end_date_time: "2026-12-05 14:00:00"
    assignees: [Alex, Sam]
  ```

  For an all-day event, use `start_date` and `end_date`. `end_date` is the day **after** the last day.
- **Create the event on that person's calendar.** An event created on `calendar.family_alex_calendar` is assigned to Alex.
- **Use the `skylight.set_event_assignees` action** for an existing event, or to assign several people:

  ```yaml
  action: skylight.set_event_assignees
  data:
    event_id: "5355662012"   # the event's uid (from calendar.get_events)
    assignees: [Alex, Sam]   # names or ids; [] removes everyone
  ```
- **Use the `skylight.update_event` action** to change other things too, such as the title or times. Fields you leave out stay the same. For repeating events it changes only that one unless you set `apply_to`, while `set_event_assignees` changes them all.
- **Use the `skylight.delete_event` action** to delete an event. For repeating events it deletes only that one unless you set `apply_to`.

Each event's description ends with a read-only line such as **— Assigned to: Alex, Sam**. Editing the event in Home Assistant keeps its assignees, and that line is never saved back to Skylight.

**Repeating events** support **this event**, **this and future events** and **all events** when you edit or delete them.

### Meal planning

- `calendar.family_meal_plan` shows each planned meal as `Dinner: Tacos`, at that slot's usual time (breakfast 7:00, lunch 12:00, dinner 17:30, and so on). Slots with other names show as all-day.
- **To plan a meal from the calendar**, create an event named `<slot>: <meal>`, for example `Lunch: Leftovers`. Without a slot prefix, a timed event uses the slot whose usual time it falls in, and an all-day event goes to Dinner. If the meal name matches a recipe in your Recipe Box, the meal is linked to it.
- `sensor.family_dinner_today` (one per slot on **your** frame, custom slots included) shows today's meal name, or `Nothing planned`. Its attributes hold the ingredients, instructions and note, which is handy for notifications and voice assistants.
- **The meal plan card** is the quickest way to fill a week: click **Add** in an empty slot, type a recipe or any meal name, and press Enter. Click a planned meal to change it, or **×** to remove it. On a phone, each day's slots are listed under it.
- **To change a planned meal**, edit it on the [calendar card](#the-skylight-calendar-card), or use `skylight.update_meal`. Its `meal_id` is the meal's `id` in `get_calendar`.

### Recipes

#### Recipe pages

The **Skylight recipes** card gives each recipe its own page, with no checkboxes to tap by accident:

```yaml
type: custom:skylight-recipe-card
entity: todo.family_recipe_box
# Everything below is optional
meal_slot_entity: select.family_meal_slot   # adds "Plan this recipe"
page_size: 10                               # recipes on each page (up to 100)
meal_slots: [Dinner]                        # which meal types to show at first; default: all
```

- **Pages:** the list shows 10 recipes at a time. Use **‹** and **›** below it to change pages. **Per page** shows 25, 50 or all of them, until you reload the page.
- **Meal types:** tap one or more to filter the list, or none to see every recipe. The list only includes types your recipes use. **No meal type** finds recipes without one. To set a recipe's meal type, edit the recipe.

Tap a recipe to open its page. **‹** and **›** move through your recipes, or only the ones that match if you've searched or filtered. **← All recipes** or your device's back button takes you back to the list. Each page has its own address, so you can bookmark it. For the most room, put the card on its own view of type **Panel**.

#### Adding recipes

```yaml
type: custom:skylight-add-recipe-card
# Everything below is optional
sidekick: true                  # true or false; default: ask Skylight
recipes_path: /family/recipes   # the dashboard view with your recipe card
```

Choose **From a link**, **From a photo**, **Describe it** or **Write it**. The first three use [Sidekick](#sidekick-ai-skylight-plus). They're hidden if Skylight says the account doesn't have Plus. If Skylight doesn't say, they stay visible, and the card shows an error if Sidekick can't be used. To choose for yourself, set `sidekick`. Photos come straight from your phone or computer and are passed on to Skylight. Home Assistant deletes its copy once it has been read.

#### The Recipe Box list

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
| `skylight.import_recipe_from_url` | Reads a recipe web page into your Recipe Box. The add recipe card, and the recipe card's **Import URL** button, do the same. |
| `skylight.import_recipe_from_photo` | Reads a photo of a recipe card or cookbook page. Use the add recipe card, upload the photo in Developer tools, or give the path of a file Home Assistant may read, such as one in `/config/www/`. |
| `skylight.generate_recipe` | Writes a recipe from a prompt, such as "quick vegetarian pasta for 4". |
| `skylight.generate_meal_plan` | Plans a slot for several days, using new recipes or your Recipe Box. |

These actions wait for Sidekick to finish (up to 2 minutes; change this in [options](#options)) and return the result, including what was created. They also fire a `skylight_sidekick_done` event, so an automation can react, for example by sending you a notification.

### Chores

#### The Skylight chores and rewards card

Use this card to tick chores, see everyone's stars and redeem rewards. It needs no settings. You can change these in the visual editor or in YAML:

```yaml
type: custom:skylight-chores-card
# Everything below is optional
title: Chores
show: both                # or chores, or rewards
default_view: chores      # or rewards
people: [Alex]            # whose to show; default: everyone
days: 1                   # how many days of chores, starting today (up to 8)
show_up_for_grabs: true
show_completed: true      # finished chores and redeemed rewards
allow_editing: true       # false only allows ticking and redeeming
```

- **Tap the circle** to finish a chore, and tap it again to undo. For an up-for-grabs chore, choose who did it. That person gets the stars.
- Overdue chores stay on the card until they're done. Chores without a date are always shown.
- **Add chore** can make a chore for several people, or one that's up for grabs, with a time, stars and an emoji. It can also repeat.
- **Edit** changes a chore or deletes it. For a repeating chore, first choose **This chore only**, **This and future chores** or **All of these chores**. Only **This chore only** can move it to another day. To change how often a chore repeats, use the Skylight app.
- **Rewards** shows each person's stars and how many more they need. **Redeem** asks first, then spends the stars. **Undo** gives them back.
- **For a tablet children use**, set `allow_editing: false`, and add one card per person with `people`. This hides the add, edit and delete buttons on that card. It isn't a security setting: anyone who can open Home Assistant can still use the to-do lists and actions.
- If `show_completed` is off, anything you've just finished stays until you reload the page, so you can still undo it.

#### To-do lists and actions

- `todo.family_alex_chores` holds each person's chores; `todo.family_up_for_grabs_chores` holds the ones anyone can claim.
- **Tick** to complete a chore; the stars go to that person. Untick to undo.
- **Delete** removes a chore. For a repeating chore, it removes only that day, and so does removing completed items. To delete more of a repeating chore, use the card or `skylight.delete_chore`.
- **Add an item** to create a chore. Its due date, and time if you set one, become the chore's day and time.
- Use `skylight.create_chore` for repeating chores, chores that renew after completion ("every 30 days after it's done"), stars, emoji, or several people at once.
- `skylight.update_chore` can **move a chore to someone else**, or make it up for grabs. With `skylight.complete_chore`, set `assignee` for an up-for-grabs chore to say who did it.

### Stars and rewards

- The [chores and rewards card](#the-skylight-chores-and-rewards-card) shows everyone's stars and rewards. You can use it to redeem, add, edit and delete rewards.
- `sensor.family_alex_stars` shows Alex's current stars; the lifetime total is in its attributes.
- `todo.family_alex_rewards` lists Alex's rewards, shown as `🍦 Ice cream · 10⭐`.
  - **Tick** a reward to redeem it, which spends the stars. Untick to undo.
  - **Add** a reward by typing its name and star cost: `Movie night · 20` (also `Movie night (20)` or `Movie night 20 stars`).
- `skylight.create_reward` adds the same reward to several people at once, and can make it repeatable. `skylight.update_reward`, `redeem_reward` and `delete_reward` use the reward's `id` from `skylight.get_chores`.

### Lists

#### The Skylight lists card

Use this card for your grocery, to-do and other Skylight lists. It needs no settings. You can change these in the visual editor or in YAML:

```yaml
type: custom:skylight-lists-card
# Everything below is optional
title: Shopping
lists: [todo.family_grocery]   # which lists, by entity or by name; default: all
show_completed: true           # false hides done items
allow_editing: true            # false only allows ticking
```

- **Tap an item** (or its box) to tick it, and tap again to untick. Ticks show straight away, so you can go down the list quickly while Skylight catches up.
- **Add** items from the box at the top. They show at once, a little faded until Skylight has them.
- Items are grouped by their Skylight section. Done items are folded away under **Done**, where **Delete done items** clears them.
- **Edit** renames or deletes an item.
- With several lists, tap a list's name to switch to it. The number is how many items are left.
- If something fails, the card says so and puts the item back as it was.

#### To-do lists and actions

Every Skylight list (grocery, to-do and custom lists) is a to-do list in Home Assistant. Add, tick, rename and delete items as usual. Changes show as soon as Skylight accepts them, and the list is reloaded a few seconds later. `skylight.create_list` and `skylight.delete_list` manage whole lists. `skylight.get_lists` returns every list and its items. The **Task Box** (`todo.family_task_box`) holds Skylight's reusable chore ideas; you can add, rename and remove them, and ticking does nothing.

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
        - type: custom:skylight-calendar-card
          default_view: agenda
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
        - type: custom:skylight-add-recipe-card
    - title: Lists and chores
      cards:
        - type: todo-list
          entity: todo.family_grocery
        - type: custom:skylight-chores-card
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
| Calendar | `get_calendar`, `create_event`, `update_event`, `delete_event`, `set_event_assignees` |
| Recipes | `list_recipes`, `create_recipe`, `update_recipe`, `delete_recipe`, `add_recipe_to_grocery_list` |
| Meals | `plan_meal`, `update_meal` |
| Sidekick (Plus) | `import_recipe_from_url`, `import_recipe_from_photo`, `generate_recipe`, `generate_meal_plan` |
| Chores | `get_chores`, `create_chore`, `update_chore`, `complete_chore`, `delete_chore` |
| Rewards | `create_reward`, `update_reward`, `redeem_reward`, `delete_reward` |
| Lists | `get_lists`, `create_list`, `delete_list` |
| Photos | `upload_media` |

Actions marked "returns a response" in Developer tools (`get_calendar`, `get_chores`, `get_lists`, `create_event`, `list_recipes`, the Sidekick actions, `create_recipe`, `add_recipe_to_grocery_list`) can store their result with `response_variable:` in scripts.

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

**The cards don't appear in the card picker.** Look in the **By card** tab, or pick a Skylight calendar or your Recipe Box under **By entity**. If they're not there, see the next answer.

**"Custom element doesn't exist", or a card is out of date after an update.** Your browser may still have the old page, because an open tab can reconnect after a restart without reloading. Restart Home Assistant fully, close every Home Assistant tab, open a new one and press Ctrl+F5. If that doesn't help, clear the site data for your Home Assistant address. In the Companion app, clear the frontend cache, then close and reopen the app.

**The recipe card says an entity doesn't exist.** Edit the card and choose your Recipe Box. The entity IDs in this guide are examples, so yours may be different.

**"Reauthentication required".** Skylight ended the session, for example after a password change or signing out everywhere. Open the notification and sign in again; nothing else changes.

**Reporting a problem.** Turn on debug logging (integration page → **Enable debug logging**), reproduce the problem, then turn it off; the log downloads automatically. Also download diagnostics (integration page → ⋮ → **Download diagnostics**; tokens and personal details are removed). Attach both to an [issue](https://github.com/chx2/skylight-ha/issues). Rejected requests are logged with what was sent and what Skylight replied, which usually pinpoints the fix.

## Known limits

- Home Assistant's event editor can't show who an event is for. Use the Skylight calendar card, per-person calendars, `create_event`, `update_event` or `set_event_assignees`.
- The Skylight calendar card can't move events to another calendar, or change how often a repeating event repeats. The chores and rewards card can't change how often a chore repeats either, or who a reward is for.
- Read-only events, such as holiday feeds, can't be edited or deleted.
- Skylight stores ingredients as text, so the quality of ingredient lists depends on the recipe text.
- Skylight only shares photos sent from the signed-in account.
- A few requests are modelled on Skylight's web app and still being confirmed on real frames: whether the account has Plus, creating an event for several people, editing only part of an event, changing the times of a whole repeating event, deleting only some of a repeating event, changing or deleting only some of a repeating chore, assigning an up-for-grabs chore to someone, Sidekick job status values, renaming Task Box items, managing and redeeming rewards, and creating lists. If one fails, the debug log shows exactly why. See [docs/TESTING.md](docs/TESTING.md).

## Development

[docs/TESTING.md](docs/TESTING.md) covers the automated tests (run them in Docker on Windows), the dashboard card harness, and a step-by-step checklist for testing on a real frame. CI runs the tests, lint, Home Assistant's `hassfest` and HACS validation on every push.

Versions follow [Semantic Versioning](https://semver.org/). [CHANGELOG.md](CHANGELOG.md) lists what changed in each one, and [AGENTS.md](AGENTS.md) explains when to change the version and when to tag a release.

`scripts/gen_strings.py` generates `services.yaml`, `strings.json` and `translations/en.json`, so edit the script rather than those files.

## Credits and license

MIT licensed; see [LICENSE](LICENSE). Some sign-in, upload and chore-id code is adapted from earlier MIT-licensed work; see [NOTICE](NOTICE). The Skylight name and logo belong to their owner, aren't covered by the MIT license, and are only used to identify the service. API research drew on the community projects [chrischall/skylight-mcp](https://github.com/chrischall/skylight-mcp), [joshuaswarren/pyskylight](https://github.com/joshuaswarren/pyskylight), [TheEagleByte/skylight-api](https://github.com/TheEagleByte/skylight-api), [dknowles2/pyskylight](https://github.com/dknowles2/pyskylight) and [jwmoss/skycli](https://github.com/jwmoss/skycli).

Developed with the help of an AI coding assistant (Claude, by Anthropic). See the note at the top.
