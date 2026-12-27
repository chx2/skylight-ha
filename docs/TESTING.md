# Testing the Skylight integration

Two parts:

1. [Automated tests](#automated-tests): run on every push by GitHub Actions, and locally with Docker.
2. [Testing on your real Home Assistant](#testing-on-your-real-home-assistant): a checklist against your actual Skylight account and frame. Only this part can confirm the requests that were taken from Skylight's web app and never seen working live.

---

## Automated tests

| Check | What it covers |
|---|---|
| `pytest` | Parsing; API request bodies, token refresh, ETag caching and S3 signing; password sign-in; config, reauth and options flows; setup and every entity; calendar create, update and delete (including recurrence scopes); meal plan; Recipe Box; chores; rewards; lists; every action; Sidekick polling; uploads; diagnostics redaction; migration from the old integration |
| `ruff` | Lint and formatting |
| `hassfest` | Home Assistant's validator for manifest, `services.yaml`, translations and config flow |
| HACS action | HACS repository rules, including that `brand/icon.png` exists (needs the repository on GitHub) |
| Generated-files check | `services.yaml` and `strings.json` match `scripts/gen_strings.py` |
| `scripts/check_version.py` | `manifest.json`, `pyproject.toml` and the newest changelog entry have the same version |
| `node --check` | The dashboard cards parse |

The workflow is `.github/workflows/ci.yml`. It runs on pushes to `main`, on pull requests, and on demand from the Actions tab.

### Running locally (Windows, with Docker Desktop)

Home Assistant's test tools need Python 3.14 on Linux, so run them in a container. From the repository folder in PowerShell:

```powershell
docker run --rm -v "${PWD}:/work" -w /work python:3.14-slim sh -c "pip install -q -r requirements_test.txt && ruff check . && ruff format --check . && pytest --cov"
```

Validate the manifest and actions the way CI does:

```powershell
docker run --rm -v "${PWD}:/github/workspace" ghcr.io/home-assistant/hassfest
```

After changing action definitions or UI text in `scripts/gen_strings.py`:

```powershell
py -3 scripts/gen_strings.py
```

### Card harness

`tests/frontend/cards.html` renders all the dashboard cards against a fake Home Assistant and prints every call they make. Serve the repository folder and open the page:

```powershell
py -3 -m http.server 8765
```

Then go to `http://localhost:8765/tests/frontend/cards.html`.

- Add `?sidekick=no` or `?sidekick=unknown` to see the add recipe card without Plus, or when Skylight doesn't say.
- Add `?skylight_recipe=501` to open a recipe's page directly.
- To make the next action fail, run `failNext = "Some error"` in the browser console. Check that forms keep what you typed.
- Add `?chores=off` or `?rewards=off` to see the chores card when a frame doesn't have them. The fake Skylight rejects a chore if it's completed with the wrong `assignee`.
- There are 29 recipes, so the recipe card has several pages.
- Changes on the lists card take 0.8 seconds in the fake Skylight, so you can see ticks show before it answers. Add `?list_delay=3000` to make it slower. The To do list's color isn't valid, so its dot should be gray.
- The calendar has events for nobody, one person, two people and three people. Kim's color isn't valid, so it should be gray.
- The calendar and meal plan cards share their meals, so a change on one should show on the other.
- Check phone width and dark mode too. The page follows your browser's dark mode setting.

---

## Testing on your real Home Assistant

Allow about an hour. Use throwaway names starting with **`HA Test`** for anything you create, so it's easy to find and delete in the Skylight app afterwards.

Each step says what to do, what should happen, and how certain the request format is:

- ✅ **Seen working live** in the old integration or another project.
- 🟡 **From Skylight's web app code.** The request matches what the app sends, but nobody has run it from Home Assistant yet. Watch these closely.

### 0. Before you start

1. **Make a backup.** Settings → System → Backups → **Backup now**.
2. Note any automations, scripts or dashboards that use the old Skylight entities. Entity IDs change, so they'll need updating.
3. **Turn on debug logging.** Add this to `configuration.yaml` now; it takes effect after the restart in step 1.

   ```yaml
   logger:
     default: warning
     logs:
       custom_components.skylight: debug
   ```

   Any request Skylight rejects is then logged with what was sent and what came back. Look for lines like `Skylight PUT /frames/…/… -> 422; sent=…; got=…`.

### 1. Replace the old integration

1. Settings → Devices & services → **Skylight** → ⋮ → **Delete**.
2. Copy this repository's `custom_components/skylight` folder over `/config/custom_components/skylight` (with the Samba share, Studio Code Server or File editor add-on). Delete the old folder's contents first, so no old files are left behind.
3. Restart Home Assistant.
4. Settings → Devices & services → **Add integration** → **Skylight**. Sign in with your Skylight email and password.

**Expected:** the frame is added with no errors. If it shows a link and asks for a code, direct sign-in failed: follow the steps on screen and note the warning in the log.

### 2. Entities exist

Open the Skylight device (Settings → Devices & services → Skylight → your frame).

- [ ] **Calendars:** the frame calendar, one per connected calendar, one per family member, and **Meal plan**.
- [ ] **To-do lists:** Recipe Box, each Skylight list, each person's chores, Up-for-grabs chores, Task Box, each person's rewards.
- [ ] **Sensors:** one "<slot> today" per meal slot **on your frame** (custom slot names included), each person's stars, and the diagnostic counts.
- [ ] **Controls:** Recipe and Meal slot selects, the two recipe buttons, and the frame settings your frame supports.

**Icon and logo:**

- [ ] Settings → Devices & services shows the Skylight icon, in light and dark mode.
- [ ] Settings → Marketplace shows the icon once Skylight is installed. If you added it from a link, a placeholder before that is expected.

### 3. Meals: the original bug ✅

1. In the Skylight app, plan a dinner for today using a recipe.
2. Wait up to 10 minutes, or reload the integration (⋮ → Reload).

- [ ] `sensor.<frame>_dinner_today` shows the recipe name (not `Nothing planned`).
- [ ] Its attributes list `ingredients` and `instructions`.
- [ ] **Meal plan** calendar shows `Dinner: <name>` at about 17:30.

### 4. Calendar and assignees

Use the calendar panel (sidebar → Calendar) or a Calendar card.

| # | Do this | Expect | Certainty |
|---|---|---|---|
| 4.1 | Open an existing event | Description ends with `— Assigned to: <names>` | ✅ |
| 4.2 | Create `HA Test 1` on the **frame calendar** | Appears on the frame | ✅ |
| 4.3 | Create `HA Test 2` on **Alex's calendar** (any person) | On the frame, assigned to that person | 🟡 |
| 4.4 | Edit `HA Test 2`'s time in Home Assistant | Time changes; **still assigned** to the same person | 🟡 |
| 4.5 | Developer tools → Actions → `skylight.set_event_assignees`, with `event_id` from step 4.6 and two names | The frame shows both people | 🟡 |
| 4.6 | Developer tools → Actions → `calendar.get_events` on the frame calendar, to find an event's `uid` | Each event has a `uid` | ✅ |
| 4.7 | Create a **weekly** `HA Test 3`. Then edit one occurrence and choose **this event only** | Only that week changes | 🟡 |
| 4.8 | On `HA Test 3`, delete **this and future events** from a later occurrence | Earlier weeks remain | 🟡 |
| 4.9 | Create `HA Test 4` on a **Google/iCloud** calendar entity | Appears in Google/iCloud too | 🟡 |
| 4.10 | `skylight.create_event` for `HA Test 5`, with two names in `assignees` | On the frame, for **both** people; the response has its `event_id` | 🟡 |
| 4.11 | `skylight.update_event` with the `event_id` of `HA Test 5` and only a new `summary` | The title changes. Its time, people, location and notes **stay the same** | 🟡 |
| 4.12 | `skylight.update_event` on one `HA Test 3` occurrence: change only its `summary` with `apply_to: all`. Then change its times with `apply_to: future`, and again with `apply_to: all` | Changing the title doesn't move any dates. Each time change moves only the weeks it should, and **no weeks go missing**. Note exactly which ones moved | 🟡 |
| 4.13 | `skylight.update_event` on `HA Test 2` with `rrule: FREQ=WEEKLY`. Then, using the `uid` of its first occurrence, `rrule: ""` and `apply_to: all` | It repeats, then stops repeating | 🟡 |
| 4.14 | `skylight.delete_event` with the `event_id` of `HA Test 1` (it doesn't repeat) | Removed from the frame | ✅ |
| 4.15 | Create a weekly `HA Test 10`. Run `skylight.delete_event` with the `uid` of its second occurrence and no `apply_to`, then with the fourth's and `apply_to: future` | First only the second goes, then the fourth and everything after it. **The first and third remain** | 🟡 |
| 4.16 | `skylight.delete_event` with a remaining `HA Test 10` occurrence and `apply_to: all` | The whole series is gone | ✅ |
| 4.17 | `skylight.delete_event` with `HA Test 4` (Google/iCloud) | Also gone from Google/iCloud | 🟡 |
| 4.18 | Delete the other `HA Test` events from the calendar panel | Removed from the frame | ✅ |

Event deletion was checked against Skylight's web app in November 2026: `DELETE /frames/{frame}/calendar_events/{event}?apply_to=one|future|all`, with the whole event id. Captured app traffic has `apply_to=all` with an occurrence's id, and the reply `{"meta": {"destroyed_id": …}}`. Other clients have deleted one-off events without `apply_to`.

### 5. Recipes

| # | Do this | Expect | Certainty |
|---|---|---|---|
| 5.1 | Open the **Recipe Box** to-do list | All your recipes; each description shows the ingredients and instructions | ✅ |
| 5.2 | Add item `HA Test Soup`, description `Ingredients:` then `- Water` and `- Salt` on separate lines | Appears in the Skylight app's Recipe Box | ✅ |
| 5.3 | Rename it and change the description | Changes show in the app | ✅ |
| 5.4 | **Tick** `HA Test Soup` | It unticks itself; **Water** and **Salt** appear on Skylight's grocery list | ✅ |
| 5.5 | `skylight.add_recipe_to_grocery_list` with `list_entity_id` set to a **non-default** list and `only: [salt]` | Only Salt is added to that list | ✅ |
| 5.6 | `skylight.create_recipe` with lists of `ingredients` and `instructions` | Recipe is laid out with `Ingredients:` / `Instructions:` sections | ✅ |
| 5.7 | `skylight.plan_meal` with tomorrow's date, `meal_slot: Lunch`, `recipe: HA Test Soup` | Lunch tomorrow on the frame and the Meal plan calendar | ✅ |
| 5.8 | On the **Meal plan** calendar, create an event `Dinner: HA Test Soup` for tomorrow | Planned in Dinner and linked to the recipe | ✅ |
| 5.9 | Delete the planned meals from the Meal plan calendar | Gone from the frame | 🟡 |
| 5.10 | Plan `HA Test Meal` for tomorrow's Lunch, with a note and a person. Find its `id` with `skylight.get_calendar`, then run `skylight.update_meal` with that `meal_id` and only a new `name` | The name changes. Its date, category, note and person **stay the same** | 🟡 |
| 5.11 | On the same meal: set `recipe: HA Test Soup`, then change it back with `name: HA Test Meal` | It links to the recipe, then unlinks and shows the name | 🟡 |
| 5.12 | On the same meal: change `meal_slot`, then `date`, then `note: ""`. Get its `id` again after changing the date | Each change shows on the frame and the Meal plan calendar | 🟡 |
| 5.13 | `skylight.plan_meal` for `HA Test Weekly` with `rrule: FREQ=WEEKLY`. Use `skylight.update_meal` to rename one, then a later one with `apply_to: future`, then one with `apply_to: all` | Only the right weeks are renamed, and **no weeks go missing** | 🟡 |
| 5.14 | Move one `HA Test Weekly` meal to another day with `date`. Then try it on another with `apply_to: all` | Only the first one moves. The second gives an error, and nothing changes | 🟡 for the move |
| 5.15 | Delete the `HA Test` meals, and remove `HA Test Soup` from the Recipe Box | Gone from the app | 🟡 for meals, ✅ for the recipe |

### 6. Sidekick (Skylight Plus)

Run these from Developer tools → Actions with **Return response** ticked. Each waits up to 2 minutes (change this in Options).

| # | Do this | Expect | Certainty |
|---|---|---|---|
| 6.1 | `skylight.import_recipe_from_url` with a public recipe page | Response `status` is a finished value and `created_items` lists the recipe; it appears in the Recipe Box | 🟡 |
| 6.2 | Copy a recipe photo to `/config/www/recipe.jpg`, then `skylight.import_recipe_from_photo` with `file_path: /config/www/recipe.jpg` | Same as 6.1 | 🟡 |
| 6.3 | `skylight.generate_recipe` with `prompt: quick vegetarian pasta` | A new recipe | 🟡 |
| 6.4 | `skylight.generate_meal_plan` with `meal_slot: Dinner`, `days: 2` | Two dinners planned | 🟡 |

| 6.5 | `skylight.list_recipes`, and look at `sidekick_available` | `true` with Plus, `false` without. If it's empty, Skylight's Plus reply has a different format; report that | 🟡 |
| 6.6 | Add recipe card → **From a photo**, on your phone | The recipe appears in the Recipe Box | 🟡 |

For 6.1 to 6.4, **write down the `status` value in the response**. If a job never finishes, or the recipe only appears as a draft waiting for approval in the app, tell me the status text. The integration has to recognise Skylight's finished and failed values, and those need confirming.

### 7. Chores, Task Box, rewards, lists

| # | Do this | Expect | Certainty |
|---|---|---|---|
| 7.1 | Tick a chore on a person's chores list, then untick it | Star balance goes up, then back down. The stars go to that person | ✅ without `category_id` (other projects) |
| 7.2 | Tick a **timed, repeating** chore | Completes today's occurrence only | ✅ |
| 7.3 | Add `HA Test chore` with a due date and time to a person's list | On the frame at that time | ✅ |
| 7.4 | `skylight.create_chore` with `assignees: [<two people>]`, `reward_points: 2`, `emoji: 🧪`, `rrule: FREQ=DAILY` | One daily chore each, with 2 stars and 🧪 | ✅ seen in other projects |
| 7.5 | `skylight.update_chore` with a chore id from a chores list's attributes, and `assignees: [<other person>]` | Chore moves to that person | 🟡 |
| 7.6 | Task Box: add `HA Test task`, rename it, delete it | Each change shows in the app | 🟡 |
| 7.7 | Rewards: add `HA Test reward · 1` to a person | Reward with cost 1 in the app | 🟡 |
| 7.8 | Tick that reward (person needs at least 1 star), then untick | Stars spent, then refunded | 🟡 |
| 7.9 | Using its `id` from `skylight.get_chores`: `skylight.update_reward` with only `points: 2`, then `skylight.delete_reward` | Only the cost changes. Then it's gone | 🟡 |
| 7.10 | Grocery list: add, tick, rename and delete an item | Mirrors in the app | ✅ |
| 7.11 | `skylight.create_list` with `name: HA Test list`, then `skylight.delete_list` | List appears, then is deleted | 🟡 |
| 7.12 | Using the ids of 7.4's chores from `skylight.get_chores`: `skylight.update_chore` on tomorrow's with `summary: HA Test renamed` and `apply_to: one` | Only tomorrow's is renamed | 🟡 |
| 7.13 | `skylight.delete_chore` on a later one with `apply_to: one`, on one after that with `apply_to: future`, then on today's without `apply_to` | Each removes only what it should. The last removes the rest of that person's chores | 🟡 for `one` and `future`, ✅ for the whole series |
| 7.14 | `skylight.update_chore` on a one-off chore with `up_for_grabs: true`, then `up_for_grabs: false` and `assignees` | It moves to up for grabs, then to that person | ✅ for the first, 🟡 for the second |
| 7.15 | `skylight.complete_chore` on an assigned chore without `assignee`, then on an up-for-grabs chore with `assignee` | Both are done, and the stars go to the right people | ✅ seen in other projects |
| 7.16 | On a person's chores to-do list, delete one day of a repeating `HA Test` chore. Then tick another day and remove completed items. **Other completed chores on that list are removed too**, so use a list where that's OK | Only those two days go. **The other days remain**, and the stars don't change | 🟡 |
| 7.17 | On the lists card, tick five grocery items as fast as you can, then untick two | Every tap shows at once. Within about 5 seconds the frame matches, and the card doesn't flip any back | ✅ ticking; the quick display is new |
| 7.18 | On the lists card, add `HA Test item`, rename it, then delete it | It shows faded at once, then normally. Each change shows on the frame | ✅ add, rename, delete; 🟡 whether Skylight's reply to adding includes the new item (if not, it shows after the reload) |

Other projects report three rules for chores, and Skylight's web app follows the first two:

- Changing or deleting a chore uses its whole id (`801-2026-11-27-1400`), but completing one uses only the series id (`801`).
- `apply_to` is required to delete a repeating chore, and rejected for a chore that doesn't repeat.
- `category_id` is required to complete an up-for-grabs chore, and rejected (422) for an assigned one. The to-do lists, actions and card all follow this, except that ticking a chore on the **Up-for-grabs chores** list can't say who did it. Use the card or `skylight.complete_chore` for those.

### 8. Frame and photos ✅

- [ ] Change **Brightness**, toggle **Sleep mode**, set **Sleeps at**. The frame follows.
- [ ] Copy a photo to `/config/www/test.jpg` and run `skylight.upload_media` with `file_path: /config/www/test.jpg`. It shows on the frame, and the **Latest photo** image updates.

### 9. Dashboard cards

Edit a dashboard → **Add card** → search for **Skylight**. All five cards appear in the picker. If they don't, refresh the browser with Ctrl+F5.

```yaml
type: custom:skylight-recipe-card
entity: todo.<frame>_recipe_box
meal_slot_entity: select.<frame>_meal_slot
```

```yaml
type: custom:skylight-meal-plan-card
entity: calendar.<frame>_meal_plan
recipe_entity: todo.<frame>_recipe_box
meal_slot_entity: select.<frame>_meal_slot
```

```yaml
type: custom:skylight-calendar-card
```

```yaml
type: custom:skylight-add-recipe-card
```

```yaml
type: custom:skylight-chores-card
```

- [ ] **Recipe card, search:** on your phone, type a recipe's name in the search box. The keyboard stays open for the whole name, including with predictive text. Leave the cursor there for over 10 minutes while recipes refresh, then keep typing.
- [ ] **Recipe card, pages:** 10 recipes are shown. Change pages, open a recipe, then go back: you return to the same page. Try each **Per page** choice, and set `page_size`.
- [ ] **Recipe card, meal types:** try one, several and **No meal type**, and combine them with a search. Change a recipe's meal type: it moves to the right filter straight away. Set `meal_slots`.
- [ ] **Calendar card, deleting events:** add a throwaway `HA Test 11`, edit it and choose **Delete**. Cancel first: nothing changes. Then delete it: it's gone here and on the frame. Do the same for a weekly `HA Test 12` with each of the three choices 🟡. Read-only events have no **Delete**.
- [ ] **Chores card, ticking:** tick a chore and untick it, then do the same with a repeating one and an up-for-grabs one. Stars change for the right person here and on the frame. Tick one on the frame: the card catches up at the next refresh.
- [ ] **Chores card, adding and editing:** add `HA Test chore` for two people, then a repeating one and an up-for-grabs one. Change each field. Move one between people and up for grabs 🟡. Edit and delete a repeating chore with each of the three choices 🟡.
- [ ] **Chores card, rewards** 🟡**:** add a 1-star reward, edit its cost, redeem it, undo it, then delete it. A reward that costs too much can't be redeemed.
- [ ] **Chores card, settings:** try each one. With editing turned off, there are no add, edit or delete buttons. With finished items hidden, something you've just ticked can still be undone.
- [ ] **Calendar card, colors:** find events for one person, two people, three or more, and nobody. In month view on a wide screen, each line has an equal part for each person, and is gray for nobody. The dots in the list below, in agenda view and in month view on your phone match. Compare the lines with your frame: the order of the colors may differ.
- [ ] **Calendar card, adding events:** **Who's it for?** lists everyone on the frame. Add `HA Test 6` for two people, and an all-day `HA Test 7` lasting two days. Both show the right days and people here and on the frame. Delete them afterwards from Home Assistant's Calendar page.
- [ ] **Calendar card, editing events** 🟡**:** add a throwaway `HA Test 8` with people, a location and notes.
  - In month view on a wide screen, click its name and change only the title. Everything else stays the same here and on the frame.
  - Move it to another day: the end date moves too, and the card goes to the new day. Then change the people, remove the location, and make it all-day.
  - On your phone, tap the day, open the event, then choose **Edit**. Do the same in agenda view and with a keyboard.
  - Edit one occurrence of a weekly `HA Test 9` with **This event only**, then a later one with **This and future events**, and one with **All events**.
  - Click a holiday: its details open, and there's no **Edit**. Your own Google or iCloud events have **Edit**, and changes to them show up in Google or iCloud too.
  - Edit an event six months ahead. Delete the test events afterwards.
- [ ] **Calendar card, editing meals** 🟡**:** put the calendar and meal plan cards on the same view, and plan a throwaway `HA Test Meal` for later this week.
  - In month view on a wide screen, click its name. Change the name, category, date and note, one at a time. Each change shows on the frame, and the meal plan card updates **without reloading the page**.
  - Change the name to one of your recipes, choosing it from the suggestions. **Open recipe** appears on the meal.
  - On your phone, tap the day, open the meal, then choose **Edit**. Do the same in agenda view and with a keyboard.
  - Edit a repeating meal with each of the three choices. The date can only be changed with **This meal only**.
  - Edit a meal two months ahead. Delete the test meals afterwards.
- [ ] **Calendar and meal plan cards:** add and remove a meal on the meal plan card, and plan one from a recipe's page. The calendar card updates each time. Put the cards on different views and try again.
- [ ] **Calendar card, filters on a phone:** tap **Filters** and choose a person, a meal category and a calendar. The filters stay open while you choose. Tap **Filters** again: they close, and the button shows your choices. **Clear** clears them.
- [ ] **Calendar card, filters:** try each person, **Unassigned**, **Meal plan** and a connected calendar. Reload the page: your filters are still set.
- [ ] **Calendar card, meals:** try one meal category, then several. The list matches the categories on your frame, including any you've added. Turn off **Meal plan**: the categories are hidden. Reload the page: your choices are still set.
- [ ] **Lists card:** with several lists, switch between them. Tick and untick items, open **Done**, use **Delete done items**, and turn off **Show done items** (ticked items stay until the page reloads). With **Allow adding, renaming and deleting** off, only ticking is possible.
- [ ] **Card picker:** under **By card**, all six cards have previews. Under **By entity**, each Skylight list suggests the lists card, chores, rewards and stars suggest the chores and rewards card, the Recipe Box suggests the recipe and add recipe cards, the meal plan calendar suggests the meal plan card, and your other Skylight calendars suggest the calendar card.
- [ ] **Visual editors:** open each card's editor. Opening it doesn't change its YAML. The calendar's lists show your family members and meal categories. Change each setting, save the card and reload the page.
- [ ] **Visual editors, existing YAML:** edit an add recipe card that has `sidekick: false`. It shows **Never show**, and changing only the title keeps `sidekick: false`.
- [ ] **Calendar card, dates:** go forward six months. Events there still load.
- [ ] **Recipe pages:** open a recipe, use **‹** and **›**, then your phone's back button, which returns to the list. Reload on a recipe's page: the same recipe opens.
- [ ] **Open recipe:** put the calendar card on a different view from the recipe card and set `recipes_path`. **Open recipe** on a meal goes to that recipe's page.
- [ ] **Add recipe card:** try all four ways to add a recipe. Leave the link empty once to see the error.
- [ ] **Recipe card:** search, open a recipe, **Add to grocery list**, **Plan**, **Edit** then **Save**, and **Import URL**.
- [ ] **Meal plan card:** move between weeks, **Add** a recipe or a free-text meal, **×** to remove. A slot with a meal has no **Add**. On a phone, each day's slots are listed under it.
- [ ] **Meal plan card, changing meals** 🟡**:** click a planned `HA Test Meal` and change its name, then pick one of your recipes. Each change shows on the frame in the same slot. Change one day of a repeating meal: only that day changes.
- [ ] They all look right on your phone (Companion app) and in dark mode.

### 10. Sign-in and options

- [ ] Configure → change an interval, turn off per-person calendars → the integration reloads and those calendars become unavailable. Turn them back on.
- [ ] ⋮ → **Reconfigure** → sign in again → still works.

### 11. Reporting results

For anything that fails:

1. Settings → Devices & services → Skylight → ⋮ → **Download diagnostics**. Tokens, emails and locations are redacted.
2. Settings → System → Logs → **Show raw logs**, and copy the `custom_components.skylight` lines around the failure (especially the `sent=… got=…` lines).
3. Tell me the step number. Paste the log lines plus the diagnostics file, or just the relevant part.

A list of step numbers with ✅ or ❌ is enough for everything else.

### Rolling back

Delete the Skylight integration, put the old `custom_components/skylight` folder back (or restore the backup from step 0), restart, and add it again.
