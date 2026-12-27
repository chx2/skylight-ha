/*
 * Skylight dashboard cards (served by the Skylight integration).
 *
 *   type: custom:skylight-recipe-card
 *   entity: todo.<frame>_recipe_box        # required
 *   meal_slot_entity: select.<frame>_meal_slot  # optional, for "Plan"
 *   page_size: 10                          # recipes on each page
 *   meal_slots: [Dinner]                   # which meal types to show at first (default: all)
 *
 *   type: custom:skylight-meal-plan-card
 *   entity: calendar.<frame>_meal_plan     # required
 *   recipe_entity: todo.<frame>_recipe_box # optional, for the recipe picker
 *   meal_slot_entity: select.<frame>_meal_slot
 *   days: 7
 *
 *   type: custom:skylight-calendar-card    # everything below is optional
 *   default_view: month                    # or agenda
 *   days: 14                               # length of the agenda
 *   people: [Alex]                         # who to show at first (default: everyone)
 *   show_meals: true
 *   meal_slots: [Dinner]                   # which meals to show at first (default: all)
 *   recipes_path: /lovelace/recipes        # dashboard view with the recipe card
 *
 *   type: custom:skylight-add-recipe-card  # everything below is optional
 *   sidekick: true                         # or false; default: ask Skylight
 *   recipes_path: /lovelace/recipes
 *
 *   type: custom:skylight-chores-card      # everything below is optional
 *   show: both                             # or chores, or rewards
 *   default_view: chores                   # or rewards
 *   people: [Alex]                         # whose to show (default: everyone)
 *   days: 1                                # how many days of chores, up to 8
 *   show_up_for_grabs: true
 *   show_completed: true
 *   allow_editing: true                    # false only allows ticking and redeeming
 *
 *   type: custom:skylight-lists-card       # everything below is optional
 *   lists: [todo.family_grocery]           # which lists, by entity or name (default: all)
 *   show_completed: true                   # false hides done items
 *   allow_editing: true                    # false only allows ticking
 *
 * All of them accept title, and config_entry_id when several frames are set up.
 */

/*
 * Recipe pages live in the address bar (?skylight_recipe=<id>), so the browser's
 * back button works and a page can be linked to or bookmarked.
 */
const PAGE_PARAM = "skylight_recipe";
const PAGE_EVENT = "skylight-recipe-page";
let recipeCardsOnPage = 0;

const currentRecipePage = () => new URLSearchParams(window.location.search).get(PAGE_PARAM);

function recipeUrl(id, path) {
  const url = new URL(path || window.location.href, window.location.origin);
  if (id) url.searchParams.set(PAGE_PARAM, id);
  else url.searchParams.delete(PAGE_PARAM);
  return url.pathname + url.search + url.hash;
}

// A recipe can be opened when its card is here, or we know which view it's on.
const canOpenRecipe = (path) => Boolean(path) || recipeCardsOnPage > 0;

function openRecipe(id, path) {
  const here = recipeCardsOnPage > 0;
  // From one recipe straight to another, "All recipes" should still mean the list.
  const fromList = here && !currentRecipePage();
  window.history.pushState({ skylightFromList: fromList }, "", recipeUrl(id, here ? null : path));
  // Home Assistant needs telling when the dashboard view itself changes.
  if (here) window.dispatchEvent(new Event(PAGE_EVENT));
  else window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}

function replaceRecipePage(id) {
  window.history.replaceState(window.history.state, "", recipeUrl(id));
  window.dispatchEvent(new Event(PAGE_EVENT));
}

function closeRecipe() {
  if (window.history.state?.skylightFromList) window.history.back();
  else replaceRecipePage(null);
}

// Meals are on more than one card, and changing one doesn't always change an
// entity's state. So a card that changes a meal tells the others to reload.
const MEALS_EVENT = "skylight-meals-changed";

function mealsChanged(card) {
  recentCalendars.clear();
  window.dispatchEvent(new CustomEvent(MEALS_EVENT, { detail: card }));
}

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const SECTION = /^\s*(ingredients?|instructions?|directions?|method|steps?)\s*:?\s*$/i;
const BULLET = /^\s*(?:[-*•·]|\d+[.)])\s*/;

function parseRecipe(description) {
  const out = { ingredients: [], instructions: [], notes: [] };
  let bucket = "notes";
  for (const line of String(description || "").split(/\r?\n/)) {
    const m = line.match(SECTION);
    if (m) {
      bucket = m[1].toLowerCase().startsWith("ingredient") ? "ingredients" : "instructions";
      continue;
    }
    const text = bucket === "notes" ? line.trim() : line.replace(BULLET, "").trim();
    if (text) out[bucket].push(text);
  }
  return out;
}

const localDate = (d) => {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
};

// Calendar-day maths on YYYY-MM-DD strings, in UTC so daylight saving can't shift a day.
const addDays = (day, n) => {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
const addMonths = (day, n) => {
  const d = new Date(`${day.slice(0, 7)}-01T00:00:00Z`);
  d.setUTCMonth(d.getUTCMonth() + n);
  return d.toISOString().slice(0, 10);
};
// Colours come from Skylight and go into a style attribute, so only allow hex.
const safeColor = (c) => (/^#[0-9a-f]{3,8}$/i.test(c || "") ? c : "var(--secondary-text-color)");

// Skylight's entities of one kind, found by what they are, so renaming them is fine.
const skylightEntities = (hass, domain, key) =>
  Object.keys(hass.entities || {}).filter((id) => {
    const entity = hass.entities[id];
    return entity.platform === "skylight" && entity.translation_key === key && id.startsWith(`${domain}.`);
  });

// The first one, or the one on the same frame as `like`. "" when there's none.
function findEntity(hass, domain, key, like) {
  const ids = skylightEntities(hass, domain, key);
  const frame = like && hass.entities?.[like]?.device_id;
  return (frame ? ids.find((id) => hass.entities[id].device_id === frame) : ids[0]) || "";
}

// Leave out settings that have no value.
const filled = (config) => Object.fromEntries(Object.entries(config).filter(([, value]) => value));

function recipeStub(hass, entity = findEntity(hass, "todo", "recipe_box")) {
  return { entity, ...filled({ meal_slot_entity: findEntity(hass, "select", "meal_slot", entity) }) };
}

function mealPlanStub(hass, entity = findEntity(hass, "calendar", "meal_plan")) {
  return {
    entity,
    ...filled({
      recipe_entity: findEntity(hass, "todo", "recipe_box", entity),
      meal_slot_entity: findEntity(hass, "select", "meal_slot", entity),
    }),
  };
}

// Changing any of these means a card needs different data.
const DATA_SETTINGS = ["entity", "recipe_entity", "meal_slot_entity", "config_entry_id", "days", "default_view"];

const BASE_CSS = `
  :host { display:block; }
  ha-card { display:block; padding: 12px 16px 16px; }
  h2 { margin: 4px 0 12px; font-size: 1.2em; font-weight: 500; }
  .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  input, textarea, select {
    font: inherit; color: var(--primary-text-color); background: var(--card-background-color);
    border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px; box-sizing: border-box;
  }
  input, select { min-height: 36px; }
  textarea { width:100%; min-height: 96px; resize: vertical; }
  button {
    font: inherit; cursor: pointer; border: none; border-radius: 18px; padding: 6px 14px; min-height: 36px;
    background: var(--primary-color); color: var(--text-primary-color, #fff);
  }
  button.flat { background: transparent; color: var(--primary-color); border: 1px solid var(--divider-color); }
  button.danger { background: var(--error-color, #db4437); }
  button:disabled { opacity: .5; cursor: default; }
  .chip { display:inline-flex; align-items:center; gap:6px; background:transparent; color:var(--primary-text-color); border:1px solid var(--divider-color); }
  .chip[aria-pressed="true"] { background:var(--secondary-background-color); border-color:var(--primary-color); font-weight:500; }
  .muted { color: var(--secondary-text-color); font-size: .9em; }
  .error { color: var(--error-color, #db4437); margin: 8px 0; }
  .ok { color: var(--success-color, #43a047); margin: 8px 0; }
`;

class SkylightBase extends HTMLElement {
  static needsEntity = true;
  static getConfigElement() {
    return createEditor();
  }
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._msg = null;
    this._busy = false;
  }
  setConfig(config) {
    if (!config || (this.constructor.needsEntity && !config.entity)) {
      throw new Error("Choose an entity in this card's settings");
    }
    const old = this._config;
    this._config = config;
    this._render();
    if (this._hass && this._load && (!old || DATA_SETTINGS.some((key) => old[key] !== config[key]))) this._load();
  }
  get _entryData() {
    return this._config.config_entry_id ? { config_entry_id: this._config.config_entry_id } : {};
  }
  async _service(service, data, response = false) {
    return this._hass.callService("skylight", service, { ...this._entryData, ...data }, undefined, false, response);
  }
  async _run(label, fn) {
    this._busy = true;
    this._msg = null;
    this._render();
    try {
      const result = await fn();
      const text = label ?? (typeof result === "string" ? result : null);
      this._msg = text ? { ok: true, text } : null;
      // Edits don't always change the entity's state, so reload explicitly.
      if (this._load) await this._load();
    } catch (err) {
      this._msg = { ok: false, text: err?.message || String(err) };
    }
    this._busy = false;
    this._render();
  }
  // Replace the card's HTML. While _formKey() stays the same, whatever was typed,
  // ticked or opened is put back, so a refresh or an error doesn't lose it.
  // Controls marked data-live are drawn from the card's own state instead.
  // Returns false if there's nothing new to draw. Listeners are still there then,
  // so don't add them again. Redrawing a field someone is typing in closes the
  // keyboard on phones, even when the field is focused again.
  _paint(html) {
    const root = this.shadowRoot;
    const key = this._formKey();
    if (key === this._paintedKey && html === this._paintedHtml) return false;
    this._paintedHtml = html;
    const kept = [];
    let focused = null;
    if (key === this._paintedKey) {
      root.querySelectorAll("input[id], select[id], textarea[id], details[id]").forEach((el) => {
        if (el.type !== "file" && !("live" in el.dataset)) kept.push({ id: el.id, value: el.value, checked: el.checked, open: el.open });
      });
      const active = root.activeElement;
      if (active?.id) focused = { id: active.id, start: active.selectionStart, end: active.selectionEnd };
    }
    this._paintedKey = key;
    root.innerHTML = html;
    for (const old of kept) {
      const el = root.getElementById(old.id);
      if (!el) continue;
      if (el.localName === "details") el.open = old.open;
      else if (el.type === "checkbox") el.checked = old.checked;
      else el.value = old.value;
    }
    const target = focused && root.getElementById(focused.id);
    if (target) {
      target.focus();
      // Date, number and URL-like inputs report null and reject a selection.
      if (typeof focused.start === "number") target.setSelectionRange(focused.start, focused.end);
    }
    return true;
  }
  _message() {
    if (!this._msg) return "";
    return `<div class="${this._msg.ok ? "ok" : "error"}" role="${this._msg.ok ? "status" : "alert"}">${esc(this._msg.text)}</div>`;
  }
  _slots() {
    const ent = this._config.meal_slot_entity && this._hass?.states[this._config.meal_slot_entity];
    return ent?.attributes?.options || [];
  }
  get _lang() {
    return this._hass?.locale?.language || undefined;
  }
  _today() {
    // Skylight times are shown in Home Assistant's time zone, so "today" is too.
    try {
      return new Intl.DateTimeFormat("en-CA", { timeZone: this._hass?.config?.time_zone }).format(new Date());
    } catch (err) {
      return localDate(new Date());
    }
  }
  _label(day, options) {
    return new Date(`${day}T00:00:00Z`).toLocaleDateString(this._lang, { timeZone: "UTC", ...options });
  }
  _time(iso) {
    const format = this._hass?.locale?.time_format;
    const hour12 = format === "12" ? true : format === "24" ? false : undefined;
    // The wall-clock part is already in Home Assistant's time zone.
    return new Date(`${iso.slice(0, 16)}:00Z`).toLocaleTimeString(this._lang, {
      timeZone: "UTC",
      hour: "numeric",
      minute: "2-digit",
      hour12,
    });
  }
  getCardSize() {
    return 6;
  }
}

// ── Recipe card ──────────────────────────────────────────────────────────

class SkylightRecipeCard extends SkylightBase {
  constructor() {
    super();
    this._items = [];
    this._types = null; // each recipe's meal type by id, or null when they can't be loaded
    this._slotNames = [];
    this._query = "";
    this._chosen = null; // the chosen meal types; none means all, null means not set up yet
    this._page = 0;
    this._pageSize = null; // chosen on the card, instead of page_size
    this._request = 0;
    this._selected = null;
    this._mode = "list"; // list | view | edit | new | import
    this._stamp = null;
  }
  connectedCallback() {
    recipeCardsOnPage += 1;
    this._onPage = () => this._syncPage();
    window.addEventListener("popstate", this._onPage);
    window.addEventListener(PAGE_EVENT, this._onPage);
    this._syncPage();
  }
  disconnectedCallback() {
    recipeCardsOnPage -= 1;
    window.removeEventListener("popstate", this._onPage);
    window.removeEventListener(PAGE_EVENT, this._onPage);
  }
  // Show whatever recipe the address bar says.
  _syncPage() {
    const id = currentRecipePage();
    const onRecipe = this._mode === "view" || this._mode === "edit";
    if (id && !(onRecipe && id === this._selected)) {
      this._selected = id;
      this._mode = "view";
      this._msg = null;
      this._render();
      // An id this card doesn't have may belong to another frame's card.
      if (this._recipe()) this.scrollIntoView({ block: "start" });
    } else if (!id && onRecipe) {
      this._showPageOf(this._selected);
      this._selected = null;
      this._mode = "list";
      this._render();
    }
  }
  _formKey() {
    return `${this._mode}:${this._selected}`;
  }
  setConfig(config) {
    const old = this._config;
    const changed = (key) => JSON.stringify(old?.[key]) !== JSON.stringify(config?.[key]);
    if (changed("meal_slots")) this._chosen = null;
    if (changed("page_size")) this._pageSize = null;
    super.setConfig(config);
  }
  // The meal types to filter by, in Skylight's order. "" is for recipes without one.
  _typeChoices() {
    if (!this._types) return [];
    const used = new Set(this._items.map((i) => this._typeOf(i)));
    const known = this._slotNames.filter((slot) => used.has(slot));
    // Some recipes may use a category that's turned off on the frame.
    const others = [...used].filter((type) => type && !known.includes(type)).sort((a, b) => a.localeCompare(b));
    return [...known, ...others, ...(used.has("") ? [""] : [])];
  }
  _typeOf(item) {
    return this._types?.[item.id] || "";
  }
  // Ignore chosen types that no recipe has any more, or the list would be empty for no visible reason.
  _typeFilter() {
    if (!this._types) return [];
    const choices = this._typeChoices();
    if (this._chosen === null) {
      const wanted = [].concat(this._config.meal_slots || []).map((name) => String(name).toLowerCase());
      return choices.filter((type) => type && wanted.includes(type.toLowerCase()));
    }
    return this._chosen.filter((type) => choices.includes(type));
  }
  _visible() {
    const q = this._query.toLowerCase();
    const types = this._typeFilter();
    return this._items.filter(
      (i) =>
        (!types.length || types.includes(this._typeOf(i))) &&
        (!q || i.name.toLowerCase().includes(q) || i.description.toLowerCase().includes(q))
    );
  }
  _defaultPageSize() {
    return Math.min(100, Math.max(1, Math.round(Number(this._config.page_size)) || 10));
  }
  // How many recipes to show on a page. 0 is all of them.
  _perPage() {
    return this._pageSize ?? this._defaultPageSize();
  }
  _showPageOf(id) {
    const size = this._perPage();
    const at = this._visible().findIndex((i) => i.id === id);
    if (size && at >= 0) this._page = Math.floor(at / size);
  }
  static getStubConfig(hass) {
    return recipeStub(hass);
  }
  set hass(hass) {
    this._hass = hass;
    const st = hass.states[this._config?.entity];
    const stamp = st?.last_updated;
    if (stamp !== this._stamp) {
      this._stamp = stamp;
      this._load();
    }
  }
  async _load() {
    if (!this._hass || !this._config) return;
    const request = ++this._request;
    // The to-do list doesn't have meal types. They're extra: without them, only
    // the filter is missing. Home Assistant already has them, so this doesn't
    // send a request to Skylight.
    const details = this._service("list_recipes", {}, true).then((res) => res.response, () => null);
    try {
      const res = await this._hass.callWS({ type: "todo/item/list", entity_id: this._config.entity });
      const info = await details;
      if (request !== this._request) return; // a newer load is on its way
      this._types = info?.recipes ? Object.fromEntries(info.recipes.map((r) => [r.id, r.meal_slot])) : null;
      this._slotNames = info?.meal_slots || [];
      if (this._loadFailed) this._msg = null;
      this._loadFailed = false;
      this._items = (res.items || []).map((i) => ({ id: i.uid, name: i.summary, description: i.description || "" }));
      this._items.sort((a, b) => a.name.localeCompare(b.name));
    } catch (err) {
      if (request !== this._request) return;
      const missing = !this._hass.states[this._config.entity];
      this._loadFailed = true;
      this._items = [];
      this._msg = {
        ok: false,
        text: missing
          ? `${this._config.entity} doesn't exist. Edit this card and choose your Recipe Box.`
          : `Couldn't load recipes: ${err.message || err}`,
      };
    }
    this._render();
  }
  _recipe() {
    return this._items.find((i) => i.id === this._selected);
  }
  _render() {
    if (!this._config) return;
    const title = esc(this._config.title || "Recipes");
    let body = "";
    if (this._mode === "view" && this._recipe()) body = this._viewHtml(this._recipe());
    else if (this._mode === "edit" && this._recipe()) body = this._formHtml(this._recipe());
    else if (this._mode === "new") body = this._formHtml(null);
    else if (this._mode === "import") body = this._importHtml();
    else body = this._listHtml();
    const painted = this._paint(`<style>${BASE_CSS}
      :host { scroll-margin-top: calc(var(--header-height, 56px) + 8px); }
      .list { display:grid; grid-template-columns:repeat(auto-fill, minmax(150px, 1fr)); gap:8px; margin-top:12px; }
      .tile { display:flex; flex-direction:column; justify-content:space-between; gap:8px; min-height:88px; padding:12px; text-align:left;
        border-radius:12px; border:1px solid var(--divider-color); background:transparent; color:var(--primary-text-color); overflow-wrap:anywhere; }
      .tile:hover, .tile:focus-visible { background: var(--secondary-background-color); border-color: var(--primary-color); }
      .page-title { margin:16px 0 4px; font-size:1.6em; font-weight:500; overflow-wrap:anywhere; }
      li { margin: 6px 0; line-height: 1.5; }
      ul.ing, ol.steps { padding-left: 20px; }
      .grow { flex:1; min-width: 140px; }
      .types { margin-top:12px; }
      .pager { margin-top:12px; justify-content:space-between; }
      .pager label { display:flex; align-items:center; gap:8px; margin:0; }
      label { display:block; margin: 10px 0 4px; font-size:.9em; color: var(--secondary-text-color); }
    </style><ha-card>${body.startsWith("<!--page-->") ? "" : `<h2>${title}</h2>`}${this._message()}${body}</ha-card>`);
    if (painted) this._bind();
    this._renderResults();
  }
  // The list is drawn on its own, so searching doesn't touch the search box.
  _renderResults() {
    const results = this.shadowRoot.getElementById("results");
    if (!results) return;
    const html = this._resultsHtml();
    if (results.skylightHtml === html) return;
    results.skylightHtml = html;
    const focused = results.contains(this.shadowRoot.activeElement) ? this.shadowRoot.activeElement : null;
    const back = focused && { id: focused.id, recipe: focused.dataset.id };
    results.innerHTML = html;
    results.querySelectorAll(".tile[data-id]").forEach((tile) => tile.addEventListener("click", () => openRecipe(tile.dataset.id)));
    const $ = (id) => this.shadowRoot.getElementById(id);
    const turn = (n) => {
      this._page += n;
      this._renderResults();
    };
    $("page-previous")?.addEventListener("click", () => turn(-1));
    $("page-next")?.addEventListener("click", () => turn(1));
    $("page-size")?.addEventListener("change", (e) => {
      // Keep the first recipe that was showing on the page.
      const first = this._visible()[this._page * this._perPage()];
      this._pageSize = Number(e.target.value);
      this._page = 0;
      if (first) this._showPageOf(first.id);
      this._renderResults();
    });
    if (!back) return;
    let target = back.id ? $(back.id) : [...results.querySelectorAll(".tile")].find((tile) => tile.dataset.id === back.recipe);
    // On the first or last page, the button that was just used is turned off.
    if (target?.disabled) target = $(back.id === "page-next" ? "page-previous" : "page-next");
    target?.focus();
  }
  _resultsHtml() {
    const items = this._visible();
    const size = this._perPage();
    const pages = size ? Math.max(1, Math.ceil(items.length / size)) : 1;
    this._page = Math.min(Math.max(0, this._page), pages - 1);
    const from = this._page * size;
    const shown = size ? items.slice(from, from + size) : items;
    const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
    const tile = (i) => {
      const p = parseRecipe(i.description);
      return `<button class="tile" data-id="${esc(i.id)}"><strong>${esc(i.name)}</strong>
        <span class="muted">${count(p.ingredients.length, "ingredient")} · ${count(p.instructions.length, "step")}</span></button>`;
    };
    if (!items.length) return `<p class="muted">${this._items.length ? "No recipes match." : "No recipes"}</p>`;
    const sizes = [...new Set([10, 25, 50, this._defaultPageSize()])].sort((a, b) => a - b);
    const options = [...sizes.map((n) => [n, n]), [0, "All"]]
      .map(([value, text]) => `<option value="${value}" ${value === size ? "selected" : ""}>${text}</option>`)
      .join("");
    // With this few recipes, every choice shows the same thing.
    const pager =
      items.length > sizes[0]
        ? `<div class="row pager">
            <span class="muted" role="status">${from + 1}–${from + shown.length} of ${items.length}</span>
            <label>Per page <select id="page-size">${options}</select></label>
            <span class="row">
              <button class="flat" id="page-previous" aria-label="Previous page" ${this._page ? "" : "disabled"}>‹</button>
              <span class="muted">Page ${this._page + 1} of ${pages}</span>
              <button class="flat" id="page-next" aria-label="Next page" ${this._page < pages - 1 ? "" : "disabled"}>›</button>
            </span></div>`
        : "";
    return `<div class="list">${shown.map(tile).join("")}</div>${pager}`;
  }
  _listHtml() {
    const choices = this._typeChoices();
    const chosen = this._typeFilter();
    const types =
      choices.length > 1
        ? `<div class="row types" role="group" aria-label="Meal types">${choices
            .map(
              (type, i) =>
                `<button class="chip" id="type-${i}" data-type="${esc(type)}" aria-pressed="${chosen.includes(type)}">${esc(type || "No meal type")}</button>`
            )
            .join("")}${chosen.length ? `<button class="flat" id="clear-types" aria-label="Clear meal types">Clear</button>` : ""}</div>`
        : "";
    // The search text is filled in by _bind, so typing doesn't change this HTML.
    return `
      <div class="row">
        <input class="grow" id="search" type="search" placeholder="Search recipes or ingredients" aria-label="Search recipes or ingredients">
        <button id="new">New</button>
        <button class="flat" id="import">Import URL</button>
      </div>${types}
      <div id="results"></div>`;
  }
  _viewHtml(r) {
    const p = parseRecipe(r.description);
    const slots = this._slots();
    const today = localDate(new Date());
    const around = this._visible();
    const at = around.findIndex((i) => i.id === r.id);
    const step = (id, offset, label, text) => {
      const other = at < 0 ? null : around[at + offset];
      return `<button class="flat" id="${id}" aria-label="${label}" ${other ? `data-to="${esc(other.id)}" title="${esc(other.name)}"` : "disabled"}>${text}</button>`;
    };
    return `<!--page-->
      <div class="row"><button class="flat" id="back">← All recipes</button><span class="grow"></span>
        ${at < 0 ? "" : `<span class="muted">${at + 1} of ${around.length}</span>`}
        ${step("previous", -1, "Previous recipe", "‹")}${step("following", 1, "Next recipe", "›")}</div>
      <h2 class="page-title">${esc(r.name)}</h2>
      ${p.notes.length ? `<p>${p.notes.map(esc).join("<br>")}</p>` : ""}
      <h3>Ingredients</h3>
      ${p.ingredients.length ? `<ul class="ing">${p.ingredients.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : `<p class="muted">None listed (add an "Ingredients:" section).</p>`}
      <h3>Instructions</h3>
      ${p.instructions.length ? `<ol class="steps">${p.instructions.map((i) => `<li>${esc(i)}</li>`).join("")}</ol>` : `<p class="muted">None listed.</p>`}
      <div class="row">
        <button id="grocery" ${this._busy ? "disabled" : ""}>Add to grocery list</button>
        <button class="flat" id="edit">Edit</button>
        <button class="danger" id="delete" ${this._busy ? "disabled" : ""}>Delete</button>
      </div>
      ${slots.length ? `
      <label>Plan this recipe</label>
      <div class="row">
        <input type="date" id="plan-date" value="${today}">
        <select id="plan-slot">${slots.map((s) => `<option ${s.toLowerCase() === "dinner" ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>
        <button id="plan" ${this._busy ? "disabled" : ""}>Plan</button>
      </div>` : ""}`;
  }
  _formHtml(r) {
    const p = parseRecipe(r?.description || "");
    const type = r ? this._typeOf(r) : "";
    // A recipe's meal type can be changed but not removed. Its own might be turned off.
    const types = this._slotNames.includes(type) ? this._slotNames : [type, ...this._slotNames];
    const typeField =
      this._types && types.some(Boolean)
        ? `<label for="f-type">Meal type</label><select id="f-type" style="width:100%">${types
            .map((t) => `<option value="${esc(t)}" ${t === type ? "selected" : ""}>${esc(t || "None")}</option>`)
            .join("")}</select>`
        : "";
    return `
      <div class="row"><button class="flat" id="back">← Back</button><strong>${r ? "Edit recipe" : "New recipe"}</strong></div>
      <label for="f-name">Name</label><input id="f-name" style="width:100%" value="${esc(r?.name || "")}">
      ${typeField}
      <label>Ingredients (one per line)</label><textarea id="f-ing">${esc(p.ingredients.join("\n"))}</textarea>
      <label>Instructions (one step per line)</label><textarea id="f-steps">${esc(p.instructions.join("\n"))}</textarea>
      <label>Notes</label><textarea id="f-notes" style="min-height:48px">${esc(p.notes.join("\n"))}</textarea>
      <div class="row" style="margin-top:12px"><button id="save" ${this._busy ? "disabled" : ""}>Save</button></div>`;
  }
  _importHtml() {
    const slots = this._slots();
    return `
      <div class="row"><button class="flat" id="back">← Back</button><strong>Import with Sidekick</strong></div>
      <p class="muted">Sidekick (Skylight Plus) reads the page and adds the recipe. This can take a minute.</p>
      <label>Recipe page URL</label><input id="i-url" type="url" style="width:100%" placeholder="https://">
      ${slots.length ? `<label>Meal slot</label><select id="i-slot"><option value="">(any)</option>${slots.map((s) => `<option>${esc(s)}</option>`).join("")}</select>` : ""}
      <div class="row" style="margin-top:12px"><button id="do-import" ${this._busy ? "disabled" : ""}>${this._busy ? "Importing…" : "Import"}</button></div>`;
  }
  _bind() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const on = (id, fn) => $(id)?.addEventListener("click", fn);
    const search = $("search");
    if (search) {
      search.value = this._query;
      search.addEventListener("input", (e) => {
        this._query = e.target.value;
        this._page = 0;
        this._renderResults();
      });
    }
    const chooseTypes = (types) => {
      this._chosen = types;
      this._page = 0;
      this._render();
    };
    this.shadowRoot.querySelectorAll("[data-type]").forEach((el) =>
      el.addEventListener("click", () => {
        const [types, type] = [this._typeFilter(), el.dataset.type];
        chooseTypes(types.includes(type) ? types.filter((t) => t !== type) : [...types, type]);
      })
    );
    on("clear-types", () => chooseTypes([]));
    for (const id of ["previous", "following"]) on(id, (e) => replaceRecipePage(e.currentTarget.dataset.to));
    on("back", () => {
      this._msg = null;
      if (this._mode === "view") return closeRecipe();
      this._mode = this._mode === "edit" ? "view" : "list";
      this._render();
    });
    on("new", () => ((this._mode = "new"), (this._msg = null), this._render()));
    on("import", () => ((this._mode = "import"), (this._msg = null), this._render()));
    on("edit", () => ((this._mode = "edit"), (this._msg = null), this._render()));
    on("grocery", () =>
      this._run("Ingredients added to the grocery list", () => this._service("add_recipe_to_grocery_list", { recipe: this._selected }))
    );
    on("delete", () => {
      const r = this._recipe();
      if (!r || !confirm(`Delete "${r.name}"? This can't be undone.`)) return;
      this._run("Recipe deleted", async () => {
        await this._service("delete_recipe", { recipe: r.id });
        closeRecipe();
      });
    });
    on("plan", () => {
      const date = $("plan-date").value;
      const slot = $("plan-slot").value;
      this._run(`Planned for ${slot} on ${date}`, async () => {
        await this._service("plan_meal", { recipe: this._selected, date, meal_slot: slot });
        mealsChanged(this);
      });
    });
    on("save", () => {
      const lines = (id) => $(id).value.split("\n").map((s) => s.trim()).filter(Boolean);
      const name = $("f-name").value.trim();
      if (!name) {
        this._msg = { ok: false, text: "Give the recipe a name" };
        return this._render();
      }
      const data = { name, ingredients: lines("f-ing"), instructions: lines("f-steps") };
      const notes = $("f-notes").value.trim();
      if (notes) data.description = notes;
      const editing = this._mode === "edit";
      const type = $("f-type")?.value;
      if (type && !(editing && type === this._typeOf(this._recipe()))) data.meal_slot = type;
      this._run(editing ? "Saved" : "Recipe created", async () => {
        if (editing) await this._service("update_recipe", { recipe: this._selected, ...data });
        else await this._service("create_recipe", data);
        this._mode = editing ? "view" : "list";
      });
    });
    on("do-import", () => {
      const url = $("i-url").value.trim();
      if (!url) {
        this._msg = { ok: false, text: "Paste a recipe URL" };
        return this._render();
      }
      const data = { url };
      const slot = $("i-slot")?.value;
      if (slot) data.meal_slot = slot;
      this._run("Imported. It'll appear in the list shortly.", async () => {
        await this._service("import_recipe_from_url", data, true);
        this._mode = "list";
      });
    });
  }
}

// ── Meal plan card ───────────────────────────────────────────────────────

class SkylightMealPlanCard extends SkylightBase {
  constructor() {
    super();
    this._offset = 0;
    this._events = [];
    this._recipes = [];
    this._stamp = null;
    this._adding = null; // {date, slot}
    this._loaded = false;
    this._loadError = null;
    this._request = 0;
    this._onMeals = (e) => {
      if (e.detail !== this) this._load();
    };
  }
  connectedCallback() {
    window.addEventListener(MEALS_EVENT, this._onMeals);
    // Changes made on other devices don't always change the entity's state.
    this._timer = setInterval(() => {
      if (!document.hidden) this._load();
    }, REFRESH_MS);
    // Meals may have changed while this card was on a hidden dashboard view.
    if (this._loaded) this._load();
  }
  disconnectedCallback() {
    window.removeEventListener(MEALS_EVENT, this._onMeals);
    clearInterval(this._timer);
  }
  static getStubConfig(hass) {
    return mealPlanStub(hass);
  }
  set hass(hass) {
    this._hass = hass;
    const stamp = hass.states[this._config?.entity]?.last_updated;
    if (stamp !== this._stamp) {
      this._stamp = stamp;
      this._load();
    }
  }
  _start() {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() + this._offset * (this._config.days || 7));
    return d;
  }
  async _load() {
    if (!this._hass || !this._config) return;
    const request = ++this._request;
    const start = this._start();
    const end = new Date(start);
    end.setDate(end.getDate() + (this._config.days || 7));
    try {
      const events = await this._hass.callApi(
        "GET",
        `calendars/${this._config.entity}?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`
      );
      if (request !== this._request) return; // a newer load is on its way
      this._events = events;
      this._loaded = true;
      if (this._config.recipe_entity) {
        const res = await this._hass.callWS({ type: "todo/item/list", entity_id: this._config.recipe_entity });
        if (request !== this._request) return;
        this._recipes = (res.items || []).map((i) => i.summary).sort((a, b) => a.localeCompare(b));
      }
      this._loadError = null;
    } catch (err) {
      if (request !== this._request) return;
      this._loadError = `Couldn't load meals: ${err.message || err}`;
    }
    this._render();
  }
  _formKey() {
    const a = this._adding;
    return a ? `add:${a.date}:${a.slot}:${a.uid || ""}` : "browse";
  }
  _eventDate(ev) {
    const s = ev.start?.date || ev.start?.dateTime || ev.start;
    return String(s).length > 10 ? localDate(new Date(s)) : String(s).slice(0, 10);
  }
  _render() {
    if (!this._config) return;
    const days = [];
    const start = this._start();
    for (let i = 0; i < (this._config.days || 7); i++) {
      const d = new Date(start);
      d.setDate(d.getDate() + i);
      days.push(d);
    }
    const slots = this._slots();
    const bySlot = (dateStr, slot) =>
      this._events.filter((ev) => this._eventDate(ev) === dateStr && (!slot || String(ev.summary).toLowerCase().startsWith(slot.toLowerCase() + ":")));
    const label = (ev, slot) => (slot ? String(ev.summary).slice(slot.length + 1).trim() : ev.summary);
    const cols = slots.length ? slots : [null];
    const today = localDate(new Date());
    const editing = (ds, slot, uid = "") => {
      const a = this._adding;
      return a && a.date === ds && a.slot === slot && (a.uid || "") === uid;
    };
    // Each slot holds one meal: an empty slot offers to add one, a full one to change it.
    const rows = days
      .map((d) => {
        const ds = localDate(d);
        const day = d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" });
        const cells = cols
          .map((slot) => {
            const evs = bySlot(ds, slot);
            const tiles = evs
              .map((ev) => {
                const name = label(ev, slot);
                if (slot && editing(ds, slot, ev.uid)) return this._addForm(name);
                const what = `${slot ? `${slot} on ` : ""}${day}`;
                const body = slot
                  ? `<button class="name" data-date="${ds}" data-slot="${esc(slot)}" data-uid="${esc(ev.uid)}" data-name="${esc(name)}" title="Change" aria-label="${esc(`Change ${name}, ${what}`)}">${esc(name)}</button>`
                  : `<span class="name">${esc(name)}</span>`;
                return `<div class="meal">${body}<button class="x" title="Remove" aria-label="${esc(`Remove ${name}, ${what}`)}" data-uid="${esc(ev.uid)}" data-rid="${esc(ev.recurrence_id || "")}">×</button></div>`;
              })
              .join("");
            let empty = "";
            if (!evs.length && slot)
              empty = editing(ds, slot)
                ? this._addForm()
                : `<button class="add" data-date="${ds}" data-slot="${esc(slot)}" aria-label="${esc(`Add ${slot}, ${day}`)}"><span aria-hidden="true">+</span> Add</button>`;
            return `<td data-label="${esc(slot || "Meals")}">${tiles}${empty}</td>`;
          })
          .join("");
        return `<tr class="${ds === today ? "today" : ""}"><th scope="row">${esc(day)}${ds === today ? ` <span class="badge">Today</span>` : ""}</th>${cells}</tr>`;
      })
      .join("");
    const painted = this._paint(`<style>${BASE_CSS}
      ha-card { container-type: inline-size; }
      table { border-collapse: collapse; width:100%; table-layout: fixed; }
      th, td { padding:6px; text-align:left; vertical-align: middle; }
      thead th { color: var(--secondary-text-color); font-weight:500; font-size:.85em; text-transform: uppercase; letter-spacing: .04em; padding-bottom: 8px; }
      thead th:first-child { width: 110px; }
      tbody tr { border-top:1px solid var(--divider-color); }
      tbody th { white-space:nowrap; font-weight:500; }
      tr.today { background: color-mix(in srgb, var(--primary-color) 8%, transparent); }
      tr.today th { color: var(--primary-color); }
      .badge { display:none; }
      .meal, .add { display:flex; align-items:center; width:100%; box-sizing:border-box; min-height:36px; border-radius:8px; }
      .meal { background: var(--secondary-background-color); margin: 2px 0; }
      .meal .name { flex:1; min-width:0; text-align:left; background:none; color: var(--primary-text-color); border-radius:8px;
        padding: 6px 10px; min-height:36px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font: inherit; }
      span.name { line-height: 24px; }
      .meal .x { background:none; color: var(--secondary-text-color); padding: 0 10px; min-height:36px; border-radius:8px; font-size:1.1em; }
      .meal .x:hover { color: var(--error-color, #db4437); }
      .add { justify-content:center; gap:4px; background:none; color: var(--secondary-text-color); border: 1px dashed var(--divider-color);
        opacity:.7; font-size:.9em; }
      .add:hover, .add:focus-visible { opacity:1; color: var(--primary-color); border-color: var(--primary-color); }
      .addform { display:flex; flex-direction:column; gap:6px; }
      .addform input { width:100%; }
      @container (max-width: 520px) {
        thead { display:none; }
        table, tbody, tr, th, td { display:block; width:auto; }
        tbody tr { padding: 8px; border-radius: 8px; }
        tbody th { padding: 2px 0 6px; }
        .badge { display:inline; font-size:.8em; font-weight:400; }
        td { display:grid; grid-template-columns: 80px 1fr; align-items:center; gap: 0 8px; padding: 2px 0; }
        td::before { content: attr(data-label); grid-column:1; grid-row: 1 / span 9; color: var(--secondary-text-color); font-size:.85em; }
        td > * { grid-column: 2; }
      }
    </style>
    <ha-card>
      <div class="row"><h2 style="flex:1">${esc(this._config.title || "Meal plan")}</h2>
        <button class="flat" id="prev" aria-label="Earlier">‹</button><button class="flat" id="now">Today</button><button class="flat" id="next" aria-label="Later">›</button></div>
      ${this._message()}${this._loadError ? `<div class="error" role="alert">${esc(this._loadError)}</div>` : ""}
      <table>
        <thead><tr><th></th>${cols.map((s) => `<th scope="col">${esc(s || "Meals")}</th>`).join("")}</tr></thead>
        <tbody>${rows}</tbody>
      </table>
      ${slots.length ? "" : `<p class="muted">Set meal_slot_entity to add meals from this card.</p>`}
    </ha-card>`);
    if (painted) this._bind();
  }
  _addForm(name = "") {
    const options = this._recipes.map((r) => `<option>${esc(r)}</option>`).join("");
    return `<div class="addform">
      <input id="a-name" list="recipes" placeholder="Recipe or meal name" value="${esc(name)}">
      <datalist id="recipes">${options}</datalist>
      <div class="row"><button id="a-save" ${this._busy ? "disabled" : ""}>${name ? "Save" : "Add"}</button><button class="flat" id="a-cancel">Cancel</button></div>
    </div>`;
  }
  _bind() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const move = (n) => {
      this._offset = n === 0 ? 0 : this._offset + n;
      this._load();
    };
    $("prev")?.addEventListener("click", () => move(-1));
    $("next")?.addEventListener("click", () => move(1));
    $("now")?.addEventListener("click", () => move(0));
    this.shadowRoot.querySelectorAll("button.add, button.name").forEach((b) =>
      b.addEventListener("click", () => {
        const { date, slot, uid, name } = b.dataset;
        this._adding = { date, slot, uid, name };
        this._render();
        const input = $("a-name");
        input?.focus();
        input?.select();
      })
    );
    const cancel = () => ((this._adding = null), this._render());
    const save = () => {
      const name = $("a-name").value.trim();
      if (!name || this._busy) return;
      const { date, slot, uid, name: was } = this._adding;
      if (uid && name === was) return cancel();
      const isRecipe = this._recipes.some((r) => r.toLowerCase() === name.toLowerCase());
      const what = isRecipe ? { recipe: name } : { name };
      this._run(null, async () => {
        // A planned meal's calendar uid is its meal id. Changing it keeps any repeats.
        if (uid) await this._service("update_meal", { meal_id: uid, ...what });
        else await this._service("plan_meal", { date, meal_slot: slot, ...what });
        this._adding = null;
        mealsChanged(this);
      });
    };
    $("a-cancel")?.addEventListener("click", cancel);
    $("a-save")?.addEventListener("click", save);
    $("a-name")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") save();
      else if (e.key === "Escape") cancel();
    });
    this.shadowRoot.querySelectorAll("button.x").forEach((a) =>
      a.addEventListener("click", () => {
        const msg = { type: "calendar/event/delete", entity_id: this._config.entity, uid: a.dataset.uid };
        if (a.dataset.rid) msg.recurrence_id = a.dataset.rid;
        this._run(null, async () => {
          await this._hass.callWS(msg);
          mealsChanged(this);
        });
      })
    );
  }
}

// ── Calendar card ────────────────────────────────────────────────────────

const REFRESH_MS = 5 * 60 * 1000;

// Home Assistant makes a new preview card for every edit, down to each letter
// typed. A new card can use what the last one just loaded instead of asking again.
const REUSE_MS = 15 * 1000;
const recentCalendars = new Map();
const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];
const REPEATS = [
  ["", "Doesn't repeat"],
  ["FREQ=DAILY", "Every day"],
  ["FREQ=WEEKLY", "Every week"],
  ["FREQ=MONTHLY", "Every month"],
  ["FREQ=YEARLY", "Every year"],
];
const APPLY_TO = [
  ["one", "This event only"],
  ["future", "This and future events"],
  ["all", "All events"],
];
// Skylight can't bring back what's deleted, so say exactly what will be.
const confirmDelete = (name, scope) => {
  const what = { one: `only this "${name}"`, future: `this "${name}" and all later ones`, all: `every "${name}"` }[scope];
  return confirm(`Delete ${what || `"${name}"`}? This can't be undone.`);
};
const MEAL_APPLY_TO = [
  ["one", "This meal only"],
  ["future", "This and future meals"],
  ["all", "All of these meals"],
];

// Text boxes change line breaks, so forms start with them changed the same way.
// Otherwise they'd look like edits.
const oneLine = (text) => String(text || "").replace(/\s*[\r\n]+\s*/g, ", ").trim();

class SkylightCalendarCard extends SkylightBase {
  static needsEntity = false;
  constructor() {
    super();
    this._mode = "browse"; // browse | form | meal
    this._editing = null; // the event or meal being edited, as it was when the form opened; null when adding
    this._recipes = null; // the request for the recipes, sent when a meal is opened
    this._recipeNames = [];
    this._filtersOpen = false; // only for narrow cards; wide ones always show the filters
    this._view = "month"; // month | agenda
    this._data = null;
    this._loadError = null;
    this._request = 0;
    this._cursor = null; // first day of the month or agenda being shown
    this._day = null; // selected day
    this._filters = { people: [], meals: true, slots: [], calendar: "" };
    // mealsChanged() cleared the saved data, so several calendar cards can share one request.
    this._onMeals = (e) => {
      if (e.detail !== this) this._load(true);
    };
  }
  static getStubConfig() {
    return {};
  }
  setConfig(config) {
    if (!this._config || this._config.default_view !== config?.default_view) {
      this._view = config?.default_view === "agenda" ? "agenda" : "month";
    }
    const defaults = [config?.config_entry_id || "", config?.people || [], config?.show_meals !== false];
    // Only added when used, so updating doesn't reset filters people already have.
    if (config?.meal_slots?.length) defaults.push(config.meal_slots);
    // The defaults are part of the key, so changing them in YAML takes effect.
    this._storageKey = `skylight-calendar:${JSON.stringify(defaults)}`;
    this._filters = { people: null, meals: config?.show_meals !== false, slots: null, calendar: "" };
    try {
      const saved = JSON.parse(localStorage.getItem(this._storageKey));
      if (saved && Array.isArray(saved.people)) {
        this._filters = {
          people: saved.people,
          meals: !!saved.meals,
          slots: Array.isArray(saved.slots) ? saved.slots : null, // saved before 0.2.0
          calendar: String(saved.calendar || ""),
        };
      }
    } catch (err) {
      // Storage is unavailable or corrupt: use the defaults.
    }
    super.setConfig(config);
    if (this._data) {
      this._chooseFilters();
      this._render();
    }
  }
  // Turn `people` and `meal_slots` into the starting filters, unless some were saved.
  _chooseFilters() {
    const wanted = (names) => [].concat(names || []).map((n) => String(n).toLowerCase());
    if (this._filters.people === null) {
      const people = wanted(this._config.people);
      this._filters.people = this._data.members
        .filter((m) => people.includes(m.name.toLowerCase()) || people.includes(m.id))
        .map((m) => m.id);
    }
    if (this._filters.slots === null) {
      const slots = wanted(this._config.meal_slots);
      this._filters.slots = this._slots().filter((s) => slots.includes(s.toLowerCase()));
    }
  }
  _slots() {
    return this._data?.meal_slots || [];
  }
  // The chosen meal categories. None means all of them.
  _slotFilter() {
    return (this._filters.slots || []).filter((slot) => this._slots().includes(slot));
  }
  connectedCallback() {
    this._timer = setInterval(() => {
      if (!document.hidden) this._load();
    }, REFRESH_MS);
    window.addEventListener(MEALS_EVENT, this._onMeals);
    if (this._hass && this._data) this._load();
  }
  disconnectedCallback() {
    window.removeEventListener(MEALS_EVENT, this._onMeals);
    clearInterval(this._timer);
  }
  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load(true);
  }
  _firstWeekday() {
    const named = WEEKDAYS.indexOf(this._hass?.locale?.first_weekday);
    if (named >= 0) return named;
    try {
      const locale = new Intl.Locale(this._lang || navigator.language);
      return (locale.getWeekInfo?.() || locale.weekInfo).firstDay % 7;
    } catch (err) {
      return 0;
    }
  }
  _range() {
    if (this._view === "agenda") return { start: this._cursor, days: this._agendaDays() };
    const first = `${this._cursor.slice(0, 7)}-01`;
    const back = (new Date(`${first}T00:00:00Z`).getUTCDay() - this._firstWeekday() + 7) % 7;
    return { start: addDays(first, -back), days: 42 };
  }
  _agendaDays() {
    return Math.min(60, Math.max(1, Math.round(Number(this._config.days)) || 14));
  }
  async _fetch(start, end, reuse) {
    const data = { start_date: start, end_date: end };
    const key = JSON.stringify([this._config.config_entry_id || "", start, end]);
    const recent = recentCalendars.get(key);
    if (reuse && recent && Date.now() - recent.at < REUSE_MS) return recent.result;
    const result = this._service("get_calendar", data, true);
    recentCalendars.clear(); // only the newest is worth keeping
    recentCalendars.set(key, { at: Date.now(), result });
    result.catch(() => recentCalendars.delete(key));
    return result;
  }
  async _load(reuse = false) {
    if (!this._hass || !this._config) return;
    if (!this._cursor) this._cursor = this._day = this._today();
    const request = ++this._request;
    const { start, days } = this._range();
    try {
      const res = await this._fetch(start, addDays(start, days), reuse);
      if (request !== this._request) return; // a newer load is on its way
      this._data = res.response;
      this._loadError = null;
      this._chooseFilters();
    } catch (err) {
      if (request !== this._request) return;
      this._loadError = `Couldn't load the calendar: ${err?.message || err}`;
    }
    this._render();
  }
  _saveFilters() {
    try {
      localStorage.setItem(this._storageKey, JSON.stringify(this._filters));
    } catch (err) {
      // Filters still work, they just won't be remembered.
    }
    this._render();
  }
  _people() {
    // Ignore remembered people who have since left the family.
    const ids = this._data.members.map((m) => m.id);
    return (this._filters.people || []).filter((id) => id === "none" || ids.includes(id));
  }
  _calendarFilter() {
    return this._data.calendars.some((c) => c.id === this._filters.calendar) ? this._filters.calendar : "";
  }
  _membersOf(event) {
    return this._data.members.filter((m) => event.assignee_ids.includes(m.id));
  }
  _itemsByDay() {
    const people = this._people();
    const calendar = this._calendarFilter();
    const days = {};
    const { start, days: count } = this._range();
    const end = addDays(start, count);
    const put = (day, item) => {
      if (day >= start && day < end) (days[day] ||= []).push(item);
    };
    for (const [index, event] of this._data.events.entries()) {
      const members = this._membersOf(event);
      const wanted = members.length ? members.some((m) => people.includes(m.id)) : people.includes("none");
      if (people.length && !wanted) continue;
      if (calendar && event.calendar_id !== calendar) continue;
      const first = event.start.slice(0, 10);
      let last = event.end.slice(0, 10);
      if (last > first && (event.all_day || event.end.slice(11, 16) === "00:00")) last = addDays(last, -1);
      const from = first < start ? start : first;
      for (let day = from; day <= last && day < end; day = addDays(day, 1)) {
        put(day, { event, index, members, day, sort: event.all_day || day > first ? "" : event.start.slice(11, 16) });
      }
    }
    if (this._filters.meals) {
      const slots = this._slotFilter();
      for (const [index, meal] of this._data.meals.entries()) {
        if (!slots.length || slots.includes(meal.slot)) put(meal.date, { meal, index, day: meal.date, sort: "~" });
      }
    }
    Object.values(days).forEach((list) => list.sort((a, b) => (a.sort < b.sort ? -1 : a.sort > b.sort ? 1 : 0)));
    return days;
  }
  _formKey() {
    return this._mode === "browse" ? `browse:${this._view}` : `form:${this._formId || 0}`;
  }
  _render() {
    if (!this._config) return;
    let body;
    if (!this._data) body = this._loadError ? "" : `<p class="muted">Loading…</p>`;
    else if (this._mode === "form") body = this._formHtml();
    else if (this._mode === "meal") body = this._mealFormHtml();
    else body = this._browseHtml();
    const error = this._loadError
      ? `<div class="error" role="alert">${esc(this._loadError)}</div><button class="flat" id="retry">Try again</button>`
      : "";
    const painted = this._paint(`<style>${BASE_CSS}
      ha-card { container-type: inline-size; }
      .grow { flex:1; min-width: 120px; }
      .filters, .filter-panel, .filter-group { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
      .filters { margin:12px 0; }
      .filter-panel { gap:8px 16px; }
      #filters-toggle, .filter-name { display:none; }
      .dot { width:10px; height:10px; border-radius:50%; background:var(--c, var(--primary-color)); flex:none; }
      .item .dot { background:conic-gradient(var(--stops)); }
      .grid { display:grid; grid-template-columns:repeat(7, minmax(0,1fr)); gap:2px; }
      .wd { text-align:center; padding:4px 0; }
      .day { display:flex; flex-direction:column; align-items:stretch; gap:2px; min-height:84px; padding:4px; border-radius:8px; text-align:left;
        background:transparent; color:var(--primary-text-color); border:1px solid var(--divider-color); overflow:hidden; }
      .day.out { opacity:.5; }
      .day.today .num { color:var(--primary-color); font-weight:700; }
      .day[aria-pressed="true"] { border-color:var(--primary-color); box-shadow:inset 0 0 0 1px var(--primary-color); }
      .pills { display:flex; flex-direction:column; gap:2px; min-width:0; }
      .extra { font-size:.75em; }
      .pill { font-size:.75em; line-height:1.4; padding:0 4px 0 7px; border-radius:3px;
        background:linear-gradient(var(--stops)) left / 3px 100% no-repeat var(--secondary-background-color); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
      .pill:hover { filter:brightness(.92); }
      h3 { margin:16px 0 4px; font-size:1em; font-weight:500; }
      .item { border-bottom:1px solid var(--divider-color); }
      .item summary { display:flex; gap:8px; align-items:center; flex-wrap:wrap; padding:10px 4px; cursor:pointer; }
      .item .when { min-width:84px; }
      .item .more { padding:0 4px 12px; white-space:pre-line; overflow-wrap:anywhere; }
      .field { display:block; margin:10px 0 4px; font-size:.9em; color:var(--secondary-text-color); }
      .wide { width:100%; }
      .drop { position:relative; }
      .drop > summary { border:1px solid var(--divider-color); border-radius:8px; padding:8px 12px; cursor:pointer; }
      .drop .menu { border:1px solid var(--divider-color); border-radius:8px; margin-top:4px; padding:4px; max-height:240px; overflow:auto; }
      .check { display:flex; align-items:center; gap:8px; padding:8px; cursor:pointer; min-height:36px; box-sizing:border-box; }
      .check input { min-height:0; width:18px; height:18px; margin:0; }
      [hidden] { display:none !important; }
      @container (max-width: 520px) {
        #filters-toggle { display:flex; flex:1 1 0; min-width:0; align-items:center; gap:8px; min-height:44px; border-radius:8px;
          text-align:left; color:var(--primary-text-color); }
        #filters-toggle .showing { flex:1; min-width:0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
        #clear { min-height:44px; border-radius:8px; }
        #clear .long { display:none; }
        /* Clear filters stays beside the button, above the open filters. */
        .filter-panel { display:none; order:1; flex:0 0 100%; box-sizing:border-box; padding:4px 12px 12px;
          border:1px solid var(--divider-color); border-radius:8px; }
        .filter-panel.open { display:block; }
        .filter-group { display:grid; grid-template-columns:repeat(auto-fill, minmax(120px, 1fr)); margin-top:12px; }
        .filter-group .filter-name, .filter-group select { display:block; grid-column:1 / -1; }
        .filter-group .chip, .filter-group select { min-height:44px; min-width:0; border-radius:8px; text-align:left; overflow-wrap:anywhere; }
        .day { min-height:52px; }
        .pills { flex-direction:row; flex-wrap:wrap; }
        .pill { width:8px; height:8px; padding:0; border-radius:50%; background:conic-gradient(var(--stops)); font-size:0;
          pointer-events:none; /* too small to tap, so a tap chooses the day */ }
        .pills .extra { display:none; }
      }
    </style><ha-card>${this._headerHtml()}${this._message()}${error}${body}</ha-card>`);
    if (painted) this._bind();
  }
  _headerHtml() {
    const title = esc(this._config.title || "Calendar");
    if (this._mode !== "browse") return `<h2>${title}</h2>`;
    const month = this._cursor ? this._label(this._cursor, { month: "long", year: "numeric" }) : "";
    return `<div class="row"><h2 class="grow">${title} <span class="muted">${esc(month)}</span></h2>
      <button class="flat" id="prev" aria-label="Earlier">‹</button><button class="flat" id="today">Today</button>
      <button class="flat" id="next" aria-label="Later">›</button>
      <button class="flat" id="view">${this._view === "month" ? "Agenda" : "Month"}</button>
      <button id="add" ${this._data ? "" : "disabled"}>Add event</button></div>`;
  }
  // What the filters are set to, for when they're folded away.
  _filterSummary() {
    const people = this._people();
    const names = this._data.members.filter((m) => people.includes(m.id)).map((m) => m.name);
    if (people.includes("none")) names.push("Unassigned");
    const calendar = this._calendarFilter();
    return (
      [
        names.join(", "),
        this._filters.meals ? this._slotFilter().join(", ") : "No meals",
        this._data.calendars.find((c) => c.id === calendar)?.name,
      ]
        .filter(Boolean)
        .join(" · ") || "Showing everything"
    );
  }
  _browseHtml() {
    const people = this._people();
    const calendar = this._calendarFilter();
    const slots = this._slotFilter();
    const chip = (id, label, color) =>
      `<button class="chip" id="person-${esc(id)}" data-person="${esc(id)}" aria-pressed="${people.includes(id)}">
        <span class="dot" style="--c:${safeColor(color)}"></span>${esc(label)}</button>`;
    const group = (name, html) =>
      `<div class="filter-group" role="group" aria-label="${name}"><span class="filter-name muted">${name}</span>${html}</div>`;
    const slotChips =
      this._filters.meals && this._slots().length > 1
        ? this._slots()
            .map(
              (slot, i) =>
                `<button class="chip" id="slot-${i}" data-slot="${esc(slot)}" aria-pressed="${slots.includes(slot)}">${esc(slot)}</button>`
            )
            .join("")
        : "";
    const calendars = this._data.calendars
      .map((c) => `<option value="${esc(c.id)}" ${c.id === calendar ? "selected" : ""}>${esc(c.name)}</option>`)
      .join("");
    const open = this._filtersOpen;
    const filters = `<div class="filters">
      <button class="flat" id="filters-toggle" aria-expanded="${open}" aria-controls="filter-panel"><strong>Filters</strong>
        <span class="showing muted">${esc(this._filterSummary())}</span><span aria-hidden="true">${open ? "▴" : "▾"}</span></button>
      <div class="filter-panel ${open ? "open" : ""}" id="filter-panel" role="group" aria-label="Filters">
        ${group("People", this._data.members.map((m) => chip(m.id, m.name, m.color)).join("") + chip("none", "Unassigned", null))}
        ${group("Meals", `<button class="chip" id="meals" aria-pressed="${this._filters.meals}">🍽 Meal plan</button>${slotChips}`)}
        ${
          this._data.calendars.length > 1
            ? group("Calendar", `<select id="calendar" data-live aria-label="Calendar"><option value="">All calendars</option>${calendars}</select>`)
            : ""
        }
      </div>
      ${people.length || calendar || slots.length ? `<button class="flat" id="clear" aria-label="Clear filters">Clear<span class="long"> filters</span></button>` : ""}
    </div>`;
    const items = this._itemsByDay();
    if (this._view === "month") return filters + this._monthHtml(items) + this._dayHtml(this._day, items[this._day] || []);
    const days = Object.keys(items).sort();
    return filters + (days.map((d) => this._dayHtml(d, items[d])).join("") || `<p class="muted">Nothing on these days.</p>`);
  }
  _monthHtml(items) {
    const { start, days } = this._range();
    const today = this._today();
    const month = this._cursor.slice(0, 7);
    const cells = [];
    for (let i = 0; i < 7; i++) {
      cells.push(`<div class="wd muted">${esc(this._label(addDays(start, i), { weekday: "short" }))}</div>`);
    }
    for (let i = 0; i < days; i++) {
      const day = addDays(start, i);
      const list = items[day] || [];
      const pills = list
        .slice(0, 3)
        .map((it) => {
          const action = this._canEdit(it) ? this._editAttrs(it) : `data-open="${esc(this._itemId(it))}"`;
          return `<span class="pill" ${action} style="--stops:${this._itemStops(it)}">${esc(this._itemTitle(it))}</span>`;
        })
        .join("");
      const extra = list.length > 3 ? `<span class="muted extra">+${list.length - 3}</span>` : "";
      const name = `${this._label(day, { weekday: "long", day: "numeric", month: "long" })}, ${list.length} item${list.length === 1 ? "" : "s"}`;
      cells.push(`<button class="day ${day.startsWith(month) ? "" : "out"} ${day === today ? "today" : ""}" id="day-${day}" data-day="${day}"
        aria-pressed="${day === this._day}" aria-label="${esc(name)}"><span class="num">${Number(day.slice(8))}</span><span class="pills">${pills}${extra}</span></button>`);
    }
    return `<div class="grid">${cells.join("")}</div>`;
  }
  _itemTitle(item) {
    if (item.meal) return `🍽 ${item.meal.slot ? `${item.meal.slot}: ` : ""}${item.meal.name}`;
    return `${item.event.emoji ? `${item.event.emoji} ` : ""}${item.event.summary}`;
  }
  _itemId(item) {
    return item.meal ? `item-${item.meal.id}` : `item-${item.event.id}-${item.day}`;
  }
  _canEdit(item) {
    // Meals can be edited, and so can events unless Skylight says they can't.
    return !!item.meal || item.event.editable !== false;
  }
  _editAttrs(item) {
    return `data-edit="${item.index}" data-kind="${item.meal ? "meal" : "event"}"`;
  }
  // Gradient stops that give everyone the event is for an equal, solid part.
  _itemStops(item) {
    const colors = item.meal ? ["var(--warning-color, #ffa600)"] : item.members.map((m) => safeColor(m.color));
    if (!colors.length) colors.push(safeColor(null));
    const percent = (n) => `${Number(((n * 100) / colors.length).toFixed(2))}%`;
    return colors.map((color, i) => `${color} ${percent(i)} ${percent(i + 1)}`).join(", ");
  }
  _dayHtml(day, items) {
    const rows = items.map((item) => {
      const title = `<span class="grow">${esc(this._itemTitle(item))}</span>`;
      if (item.meal) {
        const open =
          item.meal.recipe_id && canOpenRecipe(this._config.recipes_path)
            ? `<button class="flat" data-recipe="${esc(item.meal.recipe_id)}">Open recipe</button>`
            : "";
        const details = [
          item.meal.note ? `<div>${esc(item.meal.note)}</div>` : "",
          item.meal.recurring ? `<div><span class="muted">Repeats:</span> Yes</div>` : "",
          `<div class="row" style="margin-top:8px"><button class="flat" ${this._editAttrs(item)} aria-label="${esc(`Edit ${item.meal.name}`)}">Edit</button>${open}</div>`,
        ].join("");
        return `<details class="item" id="${esc(this._itemId(item))}"><summary><span class="dot" style="--stops:${this._itemStops(item)}"></span>
          <span class="when muted">Meal</span>${title}</summary><div class="more">${details}</div></details>`;
      }
      const { event, members } = item;
      const started = event.start.slice(0, 10) < day;
      const when = event.all_day ? "All day" : started ? "Continues" : this._time(event.start);
      const calendar = this._data.calendars.find((c) => c.id === event.calendar_id);
      const line = (label, value) => (value ? `<div><span class="muted">${label}:</span> ${esc(value)}</div>` : "");
      const span = event.all_day
        ? ""
        : `${this._label(event.start.slice(0, 10), { dateStyle: "medium" })} ${this._time(event.start)} – ${
            event.end.slice(0, 10) === event.start.slice(0, 10) ? "" : `${this._label(event.end.slice(0, 10), { dateStyle: "medium" })} `
          }${this._time(event.end)}`;
      const more = [
        line("When", span),
        line("For", members.map((m) => m.name).join(", ") || "Nobody in particular"),
        line("Where", event.location),
        line("Calendar", calendar?.name),
        line("Repeats", event.recurring ? "Yes" : ""),
        line("Notes", event.description),
        this._canEdit(item)
          ? `<button class="flat" style="margin-top:8px" ${this._editAttrs(item)} aria-label="${esc(`Edit ${event.summary}`)}">Edit</button>`
          : `<div class="muted">This event can't be edited here.</div>`,
      ].join("");
      return `<details class="item" id="${esc(this._itemId(item))}"><summary><span class="dot" style="--stops:${this._itemStops(item)}"></span>
        <span class="when muted">${esc(when)}</span>${title}<span class="muted">${esc(members.map((m) => m.name).join(", "))}</span></summary>
        <div class="more">${more}</div></details>`;
    });
    return `<h3>${esc(this._label(day, { weekday: "long", day: "numeric", month: "long" }))}</h3>${
      rows.join("") || `<p class="muted">Nothing here.</p>`
    }`;
  }
  _openForm(event) {
    this._mode = "form";
    this._editing = event || null;
    this._formId = (this._formId || 0) + 1;
    this._msg = null;
    this._render();
    this.shadowRoot.getElementById("e-title")?.focus();
  }
  _openMealForm(meal) {
    this._mode = "meal";
    this._editing = meal;
    this._formId = (this._formId || 0) + 1;
    this._msg = null;
    this._render();
    this.shadowRoot.getElementById("m-name")?.focus();
    this._loadRecipes()
      .then((recipes) => {
        this._recipeNames = [...new Set(recipes.map((r) => r.name))];
        if (this._mode === "meal") this._render();
      })
      .catch(() => {}); // only the suggestions are missing, and saving tries again
  }
  // Home Assistant already has the recipes, so this doesn't send a request to Skylight.
  _loadRecipes() {
    this._recipes = this._service("list_recipes", {}, true).then((res) => res.response.recipes);
    return this._recipes;
  }
  _mealStart() {
    const meal = this._editing;
    return {
      name: oneLine(meal.name),
      slot: meal.slot || "",
      date: meal.date,
      note: String(meal.note || "").replace(/\r\n?/g, "\n").trim(),
    };
  }
  _mealFormHtml() {
    const meal = this._editing;
    const from = this._mealStart();
    const options = (list, chosen) =>
      list.map(([v, l]) => `<option value="${esc(v)}" ${v === chosen ? "selected" : ""}>${esc(l)}</option>`).join("");
    // The meal's own category might be turned off in Skylight, or unknown.
    const slots = this._slots().map((slot) => [slot, slot]);
    if (!this._slots().includes(from.slot)) slots.unshift([from.slot, from.slot || "Not set"]);
    const open =
      meal.recipe_id && canOpenRecipe(this._config.recipes_path)
        ? `<button type="button" class="flat" data-recipe="${esc(meal.recipe_id)}">Open recipe</button>`
        : "";
    return `<form id="meal-form">
      <div class="row"><button type="button" class="flat" id="cancel" ${this._busy ? "disabled" : ""}>← Back</button><strong>Edit meal</strong></div>
      ${
        meal.recurring
          ? `<label class="field" for="m-apply">This meal repeats. Change:</label><select class="wide" id="m-apply">${options(MEAL_APPLY_TO, "one")}</select>`
          : ""
      }
      <label class="field" for="m-name">Recipe or meal name</label><input class="wide" id="m-name" list="m-recipes" value="${esc(from.name)}" required>
      <datalist id="m-recipes">${this._recipeNames.map((name) => `<option value="${esc(name)}"></option>`).join("")}</datalist>
      <label class="field" for="m-slot">Meal category</label><select class="wide" id="m-slot">${options(slots, from.slot)}</select>
      <label class="field" for="m-date">Date</label><input class="wide" type="date" id="m-date" value="${esc(from.date)}" required>
      <p class="muted" id="m-date-help" hidden>To move a meal to another day, choose This meal only.</p>
      <label class="field" for="m-note">Note</label><textarea id="m-note">${esc(from.note)}</textarea>
      <div class="row" style="margin-top:12px"><button type="submit" ${this._busy ? "disabled" : ""}>${this._busy ? "Saving…" : "Save"}</button>${open}</div>
    </form>`;
  }
  // What the form starts with. When editing, anything still the same isn't sent.
  _formStart() {
    const event = this._editing;
    if (!event) {
      const day = this._day || this._today();
      const people = this._people().filter((id) => id !== "none");
      return { title: "", allDay: false, start: day, startTime: "09:00", end: day, endTime: "10:00", location: "", notes: "", people };
    }
    return {
      title: oneLine(event.summary),
      allDay: event.all_day,
      start: event.start.slice(0, 10),
      startTime: event.all_day ? "09:00" : event.start.slice(11, 16),
      // Home Assistant's all-day end is the day after the last day.
      end: event.all_day ? addDays(event.end.slice(0, 10), -1) : event.end.slice(0, 10),
      endTime: event.all_day ? "10:00" : event.end.slice(11, 16),
      location: oneLine(event.location),
      notes: String(event.description || "").replace(/\r\n?/g, "\n").trim(),
      people: this._membersOf(event).map((m) => m.id),
    };
  }
  _formHtml() {
    const editing = this._editing;
    const from = this._formStart();
    const options = (list) => list.map(([v, l]) => `<option value="${v}">${l}</option>`).join("");
    const members = this._data.members
      .map(
        (m) => `<label class="check"><input type="checkbox" id="who-${esc(m.id)}" data-member="${esc(m.id)}" ${
          from.people.includes(m.id) ? "checked" : ""
        }><span class="dot" style="--c:${safeColor(m.color)}"></span>${esc(m.name)}</label>`
      )
      .join("");
    // An event can't be moved to another calendar, so this is only for new ones.
    const calendars = editing ? [] : this._data.calendars.filter((c) => c.accepts_new_events);
    const label = editing ? "Save" : "Add event";
    const busyLabel = editing ? "Saving…" : "Adding…";
    return `<form id="form">
      <div class="row"><button type="button" class="flat" id="cancel" ${this._busy ? "disabled" : ""}>← Back</button><strong>${
        editing ? "Edit event" : "New event"
      }</strong></div>
      ${
        editing?.recurring
          ? `<label class="field" for="e-apply">This event repeats. Change:</label><select class="wide" id="e-apply">${options(APPLY_TO)}</select>`
          : ""
      }
      <label class="field" for="e-title">Title</label><input class="wide" id="e-title" value="${esc(from.title)}" required>
      <span class="field">Who's it for?</span>
      ${
        members
          ? `<details class="drop" id="e-who"><summary id="e-who-label"></summary><div class="menu">${members}</div></details>`
          : `<p class="muted">Skylight doesn't list any family members.</p>`
      }
      <label class="check"><input type="checkbox" id="e-allday" ${from.allDay ? "checked" : ""}> All day</label>
      <label class="field" for="e-start">Starts</label>
      <div class="row"><input type="date" id="e-start" value="${esc(from.start)}" required><input type="time" id="e-start-time" aria-label="Start time" value="${esc(from.startTime)}"></div>
      <label class="field" for="e-end">Ends</label>
      <div class="row"><input type="date" id="e-end" value="${esc(from.end)}" required><input type="time" id="e-end-time" aria-label="End time" value="${esc(from.endTime)}"></div>
      ${
        editing?.recurring
          ? ""
          : `<label class="field" for="e-repeat">Repeats</label><select class="wide" id="e-repeat">${options(REPEATS)}</select>`
      }
      ${
        calendars.length
          ? `<label class="field" for="e-calendar">Calendar</label><select class="wide" id="e-calendar"><option value="">Skylight default</option>${calendars
              .map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`)
              .join("")}</select>`
          : ""
      }
      <label class="field" for="e-location">Location</label><input class="wide" id="e-location" value="${esc(from.location)}">
      <label class="field" for="e-notes">Notes</label><textarea id="e-notes">${esc(from.notes)}</textarea>
      <div class="row" style="margin-top:12px"><button type="submit" ${this._busy ? "disabled" : ""}>${this._busy ? busyLabel : label}</button>${
        editing ? `<span class="grow"></span><button type="button" class="danger" id="e-delete" ${this._busy ? "disabled" : ""}>Delete</button>` : ""
      }</div>
    </form>`;
  }
  _bind() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const on = (id, fn) => $(id)?.addEventListener("click", fn);
    const all = (selector, fn) => this.shadowRoot.querySelectorAll(selector).forEach((el) => el.addEventListener("click", (e) => fn(el, e)));
    const move = (n) => {
      if (n === 0) this._cursor = this._day = this._today();
      else if (this._view === "agenda") this._cursor = this._day = addDays(this._cursor, n * this._agendaDays());
      else this._cursor = this._day = addMonths(this._cursor, n);
      this._msg = null;
      this._render();
      this._load();
    };
    on("prev", () => move(-1));
    on("next", () => move(1));
    on("today", () => move(0));
    on("retry", () => this._load());
    on("view", () => {
      this._view = this._view === "month" ? "agenda" : "month";
      this._cursor = this._day;
      this._render();
      this._load();
    });
    on("add", () => this._openForm());
    all("[data-person]", (el) => {
      const people = this._people();
      const id = el.dataset.person;
      this._filters.people = people.includes(id) ? people.filter((p) => p !== id) : [...people, id];
      this._saveFilters();
    });
    on("meals", () => {
      this._filters.meals = !this._filters.meals;
      this._saveFilters();
    });
    all("[data-slot]", (el) => {
      const slots = this._slotFilter();
      const slot = el.dataset.slot;
      this._filters.slots = slots.includes(slot) ? slots.filter((s) => s !== slot) : [...slots, slot];
      this._saveFilters();
    });
    $("calendar")?.addEventListener("change", (e) => {
      this._filters.calendar = e.target.value;
      this._saveFilters();
    });
    on("filters-toggle", () => {
      this._filtersOpen = !this._filtersOpen;
      this._render();
    });
    on("clear", () => {
      this._filters.people = [];
      this._filters.slots = [];
      this._filters.calendar = "";
      this._saveFilters();
    });
    const edit = (el) => {
      if (el.dataset.kind === "meal") this._openMealForm(this._data.meals[el.dataset.edit]);
      else this._openForm(this._data.events[el.dataset.edit]);
    };
    all("[data-day]", (el, e) => {
      this._day = el.dataset.day;
      // Clicking an event's or meal's name goes straight to it. With a keyboard, use the list below.
      const pill = e.target.closest(".pill");
      if (pill?.dataset.edit) return edit(pill);
      this._render();
      const item = pill && $(pill.dataset.open);
      if (item) {
        item.open = true;
        item.scrollIntoView({ block: "nearest" });
      }
    });
    all("button[data-edit]", edit);
    all("[data-recipe]", (el) => openRecipe(el.dataset.recipe, this._config.recipes_path));
    on("cancel", () => {
      this._mode = "browse";
      this._msg = null;
      this._render();
    });
    this._bindForm($);
    this._bindMealForm($);
  }
  // Show a day, turning the page only if it's on another one.
  _goTo(day) {
    this._day = day;
    const { start, days } = this._range();
    if (day < start || day >= addDays(start, days)) this._cursor = day;
  }
  _bindMealForm($) {
    const form = $("meal-form");
    if (!form) return;
    const meal = this._editing;
    const from = this._mealStart();
    const sync = () => {
      const several = meal.recurring && $("m-apply").value !== "one";
      if (several) $("m-date").value = from.date;
      $("m-date").disabled = several;
      $("m-date-help").hidden = !several;
    };
    sync();
    $("m-apply")?.addEventListener("change", sync);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (this._busy) return;
      const [name, slot, date, note] = ["m-name", "m-slot", "m-date", "m-note"].map((id) => $(id).value.trim());
      if (!name) {
        this._msg = { ok: false, text: "Give the meal a name" };
        return this._render();
      }
      const data = {};
      if (slot !== from.slot) data.meal_slot = slot;
      if (date !== from.date) data.date = date;
      // Empty text removes the note.
      if (note !== from.note) data.note = note;
      const renamed = name !== from.name;
      if (!renamed && !Object.keys(data).length) {
        this._mode = "browse";
        this._msg = { ok: true, text: "Nothing was changed" };
        return this._render();
      }
      data.meal_id = meal.id;
      if (meal.recurring) data.apply_to = $("m-apply").value;
      return this._run(`Saved "${name}"`, async () => {
        if (renamed) {
          // Without the list of recipes, a recipe's name would be saved as plain text.
          const recipes = await this._recipes.catch(() => this._loadRecipes());
          const matches = recipes.filter((r) => r.name.trim().toLowerCase() === name.toLowerCase());
          const recipe = matches.find((r) => r.id === meal.recipe_id) || matches[0];
          if (recipe) data.recipe = recipe.id;
          else data.name = name;
        }
        await this._service("update_meal", data);
        this._mode = "browse";
        if (date !== from.date) this._goTo(date);
        mealsChanged(this);
      });
    });
  }
  _bindForm($) {
    const form = $("form");
    if (!form) return;
    const checked = () => [...this.shadowRoot.querySelectorAll("[data-member]:checked")].map((el) => el.dataset.member);
    const names = () => this._data.members.filter((m) => checked().includes(m.id)).map((m) => m.name);
    const sync = () => {
      if ($("e-who-label")) $("e-who-label").textContent = names().join(", ") || "Choose people";
      $("e-start-time").hidden = $("e-end-time").hidden = $("e-allday").checked;
    };
    sync();
    form.addEventListener("change", sync);
    $("e-delete")?.addEventListener("click", () => {
      const event = this._editing;
      if (this._busy) return;
      const data = { event_id: event.id };
      if (event.recurring) data.apply_to = $("e-apply").value;
      if (!confirmDelete(event.summary, data.apply_to)) return;
      this._run(`Deleted "${event.summary}"`, async () => {
        await this._service("delete_event", data);
        this._mode = "browse";
      });
    });
    let lastStart = $("e-start").value;
    $("e-start").addEventListener("change", () => {
      const [start, end] = [$("e-start").value, $("e-end").value];
      // Moving an existing event to another day keeps how many days it lasts.
      if (this._editing && start && lastStart && end >= lastStart) {
        $("e-end").value = addDays(end, Math.round((Date.parse(start) - Date.parse(lastStart)) / 86400000));
      } else if (end < start) $("e-end").value = start;
      if (start) lastStart = start;
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (this._busy) return;
      const value = (id) => $(id)?.value.trim() || "";
      const [start, end] = [value("e-start"), value("e-end")];
      const [startTime, endTime] = [value("e-start-time"), value("e-end-time")];
      const allDay = $("e-allday").checked;
      const editing = this._editing;
      const from = this._formStart();
      const title = value("e-title");
      const data = {};
      const fail = (text) => {
        this._msg = { ok: false, text };
        this._render();
      };
      if (!title) return fail("Give the event a title");
      if (!editing || title !== from.title) data.summary = title;
      const sameTime = allDay || (startTime === from.startTime && endTime === from.endTime);
      const moved = allDay !== from.allDay || start !== from.start || end !== from.end || !sameTime;
      // Times that haven't changed aren't checked either: Skylight can have events with no length.
      if (!editing || moved) {
        if (allDay) {
          if (end < start) return fail("The event has to end after it starts");
          // Home Assistant's all-day end is the day after the last day.
          Object.assign(data, { start_date: start, end_date: addDays(end, 1) });
        } else {
          if (!startTime || !endTime) return fail("Set a start and end time, or choose All day");
          const [starts, ends] = [`${start} ${startTime}`, `${end} ${endTime}`];
          if (ends <= starts) return fail("The event has to end after it starts");
          Object.assign(data, { start_date_time: `${starts}:00`, end_date_time: `${ends}:00` });
        }
      }
      const people = checked();
      const peopleChanged = people.length !== from.people.length || people.some((id) => !from.people.includes(id));
      if (editing ? peopleChanged : people.length) data.assignees = people;
      // When editing, empty text removes the location or notes.
      if (value("e-location") !== from.location) data.location = value("e-location");
      if (value("e-notes") !== from.notes) data.description = value("e-notes");
      if (value("e-calendar")) data.calendar = value("e-calendar");
      if (value("e-repeat")) data.rrule = value("e-repeat");
      if (!editing) {
        const who = names();
        return this._run(`Added "${title}"${who.length ? ` for ${who.join(", ")}` : ""}`, async () => {
          await this._service("create_event", data, true);
          this._mode = "browse";
          this._cursor = this._day = start;
        });
      }
      if (!Object.keys(data).length) {
        this._mode = "browse";
        this._msg = { ok: true, text: "Nothing was changed" };
        return this._render();
      }
      data.event_id = editing.id;
      if (editing.recurring) data.apply_to = value("e-apply");
      return this._run(`Saved "${title}"`, async () => {
        await this._service("update_event", data);
        this._mode = "browse";
        if (start !== from.start) this._goTo(start);
      });
    });
  }
}

// ── Chores and rewards card ──────────────────────────────────────────────

// The entities that change when chores, stars or rewards do.
const CHORE_KEYS = ["member_chores", "up_for_grabs", "member_rewards", "stars", "chores_today"];
const CHORE_APPLY_TO = [
  ["one", "This chore only"],
  ["future", "This and future chores"],
  ["all", "All of these chores"],
];
// Groups that aren't a family member, whose ids are numbers.
const ANYONE = "anyone";
const OTHER = "other";

class SkylightChoresCard extends SkylightBase {
  static needsEntity = false;
  constructor() {
    super();
    this._mode = "browse"; // browse | chore | reward
    this._editing = null; // the chore or reward being edited, as it was when the form opened; null when adding
    this._formId = 0;
    this._view = null; // chores | rewards; null until chosen on the card
    this._chosen = []; // the chosen groups; none means all
    this._claiming = null; // id of the up-for-grabs chore waiting for who did it
    this._recent = new Set(); // done on this card, so still shown (and undoable) when done ones are hidden
    this._data = null;
    this._loadError = null;
    this._request = 0;
    this._stamp = null;
  }
  static getStubConfig() {
    return {};
  }
  setConfig(config) {
    const old = this._config;
    if (old?.default_view !== config?.default_view || old?.show !== config?.show) this._view = null;
    super.setConfig(config);
  }
  connectedCallback() {
    // Also moves on to the next day's chores.
    this._timer = setInterval(() => {
      if (!document.hidden) this._load();
    }, REFRESH_MS);
    if (this._hass && this._data) this._load();
  }
  disconnectedCallback() {
    clearInterval(this._timer);
    clearTimeout(this._soon);
  }
  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first || hass.entities !== this._entities) {
      this._entities = hass.entities;
      this._watched = Object.keys(hass.entities || {}).filter((id) => {
        const entity = hass.entities[id];
        return entity.platform === "skylight" && CHORE_KEYS.includes(entity.translation_key);
      });
    }
    const stamp = this._watched.map((id) => hass.states[id]?.last_updated).join();
    if (!first && stamp === this._stamp) return;
    this._stamp = stamp;
    clearTimeout(this._soon);
    if (first) this._load();
    // One refresh updates several entities, one after another. Load once for all of them.
    else this._soon = setTimeout(() => this._load(), 200);
  }
  // Home Assistant already has all of this, so it doesn't send a request to Skylight.
  async _load() {
    if (!this._hass || !this._config) return;
    const request = ++this._request;
    try {
      const res = await this._service("get_chores", {}, true);
      if (request !== this._request) return; // a newer load is on its way
      this._data = res.response;
      this._loadError = null;
    } catch (err) {
      if (request !== this._request) return;
      this._loadError = `Couldn't load chores and rewards: ${err?.message || err}`;
    }
    this._render();
  }
  _views() {
    return ["chores", "rewards"].includes(this._config.show) ? [this._config.show] : ["chores", "rewards"];
  }
  _activeView() {
    const views = this._views();
    return [this._view, this._config.default_view].find((view) => views.includes(view)) || views[0];
  }
  _canEdit() {
    return this._config.allow_editing !== false;
  }
  _days() {
    // Home Assistant loads chores up to a week ahead.
    return Math.min(8, Math.max(1, Math.round(Number(this._config.days)) || 1));
  }
  // Family members this card is for.
  _members() {
    const wanted = [].concat(this._config.people || []).map((person) => String(person).toLowerCase());
    const { members } = this._data;
    return wanted.length ? members.filter((m) => wanted.includes(m.name.toLowerCase()) || wanted.includes(m.id)) : members;
  }
  _isMember(id) {
    return this._data.members.some((m) => m.id === id);
  }
  _chores() {
    const today = this._today();
    const end = addDays(today, this._days());
    const shown = (chore) => {
      if (chore.complete && this._config.show_completed === false && !this._recent.has(chore.id)) return false;
      if (!chore.date) return true;
      // Chores that are overdue stay until they're done.
      return chore.date < today ? !chore.complete || this._recent.has(chore.id) : chore.date < end;
    };
    const order = (chore) => `${chore.complete ? 1 : 0}${chore.date || "9"}${chore.time || "99"}${chore.summary}`;
    return (this._data.chores || [])
      .filter(shown)
      .sort((a, b) => order(a).localeCompare(order(b)))
      .map((chore) => ({
        ...chore,
        group: this._isMember(chore.assignee_id) ? chore.assignee_id : chore.up_for_grabs ? ANYONE : OTHER,
      }));
  }
  _rewards() {
    return (this._data.rewards || [])
      .filter((r) => !r.redeemed_at || this._config.show_completed !== false || this._recent.has(r.id))
      .sort((a, b) => Boolean(a.redeemed_at) - Boolean(b.redeemed_at) || a.points - b.points || a.name.localeCompare(b.name))
      .map((reward) => ({ ...reward, group: this._isMember(reward.member_id) ? reward.member_id : OTHER }));
  }
  // Who the items are for. Each member is always there, and the rest only when they're needed.
  _groups(view, items) {
    const groups = this._members().map((m) => ({ ...m, member: true }));
    const add = (id, name) => {
      if (items.some((item) => item.group === id)) groups.push({ id, name });
    };
    if (view === "chores" && this._config.show_up_for_grabs !== false) add(ANYONE, "Up for grabs");
    if (![].concat(this._config.people || []).length) add(OTHER, "Everyone else");
    return groups;
  }
  _formKey() {
    return this._mode === "browse" ? `browse:${this._activeView()}` : `form:${this._formId}`;
  }
  _render() {
    if (!this._config) return;
    if (this._mode !== "browse" && !this._canEdit()) this._mode = "browse";
    let body;
    if (!this._data) body = this._loadError ? "" : `<p class="muted">Loading…</p>`;
    else if (this._mode === "chore") body = this._choreFormHtml();
    else if (this._mode === "reward") body = this._rewardFormHtml();
    else body = this._browseHtml();
    const error = this._loadError
      ? `<div class="error" role="alert">${esc(this._loadError)}</div><button class="flat" id="retry">Try again</button>`
      : "";
    const painted = this._paint(`<style>${BASE_CSS}
      .grow { flex:1; min-width:120px; }
      .bar { margin-bottom:12px; }
      .dot { width:10px; height:10px; border-radius:50%; background:var(--c, var(--primary-color)); flex:none; }
      .group { margin:16px 0 0; }
      .group h3 { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin:0 0 4px; font-size:1em; font-weight:500; }
      .group h3 .name { flex:1; overflow-wrap:anywhere; }
      .item { display:flex; align-items:center; gap:12px; padding:8px 0; border-bottom:1px solid var(--divider-color); }
      .item .what { flex:1; min-width:0; overflow-wrap:anywhere; }
      .item .what > * { display:block; }
      .item .notes { white-space:pre-line; }
      .item.done .title { text-decoration:line-through; color:var(--secondary-text-color); }
      .late { color:var(--error-color, #db4437); }
      .tick { flex:none; display:grid; place-items:center; width:44px; height:44px; padding:0; border-radius:50%;
        background:transparent; border:2px solid var(--primary-color); color:transparent; font-size:1.2em; }
      .tick[aria-checked="true"] { background:var(--primary-color); color:var(--text-primary-color, #fff); }
      .who { padding:8px 0 12px; border-bottom:1px solid var(--divider-color); }
      .field { display:block; margin:10px 0 4px; font-size:.9em; color:var(--secondary-text-color); }
      .wide { width:100%; }
      .people { border:1px solid var(--divider-color); border-radius:8px; padding:4px; margin:0; max-height:240px; overflow:auto; }
      .check { display:flex; align-items:center; gap:8px; padding:8px; cursor:pointer; min-height:36px; box-sizing:border-box; }
      .check input { min-height:0; width:18px; height:18px; margin:0; }
      [hidden] { display:none !important; }
    </style><ha-card>${this._headerHtml()}${this._message()}${error}${body}</ha-card>`);
    if (painted) this._bind();
  }
  _headerHtml() {
    const views = this._views();
    const view = this._activeView();
    const fallback = views.length > 1 ? "Chores and rewards" : view === "chores" ? "Chores" : "Rewards";
    const title = esc(this._config.title || fallback);
    if (this._mode !== "browse") return `<h2>${title}</h2>`;
    const tabs =
      views.length > 1
        ? views
            .map(
              (v) =>
                `<button class="chip" id="view-${v}" data-view="${v}" aria-pressed="${v === view}">${v === "chores" ? "Chores" : "Rewards"}</button>`
            )
            .join("")
        : "";
    const add = this._canEdit()
      ? `<button id="add" ${this._data ? "" : "disabled"}>${view === "chores" ? "Add chore" : "Add reward"}</button>`
      : "";
    return `<div class="row"><h2 class="grow">${title}</h2>${add}</div>${tabs ? `<div class="row bar" role="group" aria-label="Show">${tabs}</div>` : ""}`;
  }
  _browseHtml() {
    const view = this._activeView();
    if (!this._data[view]) {
      const name = view === "chores" ? "Chores" : "Rewards";
      return `<p class="muted">${name} couldn't be loaded. They might be turned off on this frame.</p>`;
    }
    const items = view === "chores" ? this._chores() : this._rewards();
    const groups = this._groups(view, items);
    if (!this._members().length && this._data.members.length) {
      return `<p class="muted">Nobody on this frame matches the people in this card's settings.</p>`;
    }
    if (!groups.length) return `<p class="muted">Nothing here.</p>`;
    const chosen = this._chosen.filter((id) => groups.some((group) => group.id === id));
    const chips =
      groups.length > 1
        ? `<div class="row" role="group" aria-label="People">${groups
            .map(
              (group) => `<button class="chip" id="group-${esc(group.id)}" data-group="${esc(group.id)}" aria-pressed="${chosen.includes(group.id)}">
                <span class="dot" style="--c:${safeColor(group.color)}"></span>${esc(group.name)}</button>`
            )
            .join("")}</div>`
        : "";
    const sections = groups
      .filter((group) => !chosen.length || chosen.includes(group.id))
      .map((group) => {
        const mine = items.filter((item) => item.group === group.id);
        const done = mine.filter((item) => item.complete).length;
        const progress = view === "chores" && mine.length && this._config.show_completed !== false ? `${done} of ${mine.length} done` : "";
        const stars = group.member && typeof group.stars === "number" ? `⭐ ${group.stars}` : "";
        const rows = mine.map((item) => (view === "chores" ? this._choreHtml(item) : this._rewardHtml(item, group))).join("");
        const empty = view === "chores" ? "Nothing to do." : "No rewards yet.";
        return `<section class="group"><h3><span class="dot" style="--c:${safeColor(group.color)}"></span><span class="name">${esc(group.name)}</span>
          <span class="muted">${esc([progress, stars].filter(Boolean).join(" · "))}</span></h3>${rows || `<p class="muted">${empty}</p>`}</section>`;
      });
    return chips + sections.join("");
  }
  _editButton(item, name) {
    return this._canEdit()
      ? `<button class="flat" id="edit-${esc(item.id)}" data-edit="${esc(item.id)}" aria-label="${esc(`Edit ${name}`)}">Edit</button>`
      : "";
  }
  _choreHtml(chore) {
    const today = this._today();
    const late = chore.date && chore.date < today && !chore.complete;
    const day = !chore.date || chore.date === today ? "" : this._label(chore.date, { weekday: "short", day: "numeric", month: "short" });
    const details = [
      late ? `<span class="late">Overdue: ${esc(day)}</span>` : esc(day),
      chore.time ? esc(this._time(`${today}T${chore.time}`)) : "",
      chore.stars ? `⭐ ${esc(chore.stars)}` : "",
      chore.recurring ? "Repeats" : "",
    ].filter(Boolean);
    const who =
      this._claiming === chore.id && !chore.complete
        ? `<div class="who" role="group" aria-label="${esc(`Who did ${chore.summary}?`)}"><span class="field">Who did it?</span><div class="row">${this._data.members
            .map(
              (m) => `<button class="chip" id="claim-${esc(m.id)}" data-claim="${esc(m.id)}" ${this._busy ? "disabled" : ""}>
                <span class="dot" style="--c:${safeColor(m.color)}"></span>${esc(m.name)}</button>`
            )
            .join("")}<button class="flat" id="claim-cancel">Cancel</button></div></div>`
        : "";
    return `<div class="item ${chore.complete ? "done" : ""}">
      <button class="tick" id="tick-${esc(chore.id)}" data-tick="${esc(chore.id)}" role="checkbox" aria-checked="${chore.complete}"
        aria-label="${esc(chore.summary)}" ${this._busy ? "disabled" : ""}>✓</button>
      <span class="what"><span class="title">${chore.emoji ? `${esc(chore.emoji)} ` : ""}${esc(chore.summary)}</span>
        ${details.length ? `<span class="muted">${details.join(" · ")}</span>` : ""}
        ${chore.description ? `<span class="muted notes">${esc(chore.description)}</span>` : ""}</span>
      ${this._editButton(chore, chore.summary)}</div>${who}`;
  }
  _rewardHtml(reward, group) {
    const redeemed = Boolean(reward.redeemed_at);
    const short = !redeemed && typeof group.stars === "number" ? reward.points - group.stars : 0;
    const details = [
      `⭐ ${esc(reward.points)}`,
      redeemed ? esc(this._redeemedOn(reward.redeemed_at)) : "",
      short > 0 ? `${short} more to go` : "",
      reward.repeatable ? "Can be used again" : "",
    ].filter(Boolean);
    const label = redeemed ? "Undo" : "Redeem";
    return `<div class="item ${redeemed ? "done" : ""}">
      <span class="what"><span class="title">${reward.emoji ? `${esc(reward.emoji)} ` : ""}${esc(reward.name)}</span>
        <span class="muted">${details.join(" · ")}</span>
        ${reward.description ? `<span class="muted notes">${esc(reward.description)}</span>` : ""}</span>
      ${redeemed ? "" : this._editButton(reward, reward.name)}
      <button class="${redeemed ? "flat" : ""}" id="redeem-${esc(reward.id)}" data-redeem="${esc(reward.id)}"
        aria-label="${esc(`${label} ${reward.name}`)}" ${this._busy || short > 0 ? "disabled" : ""}>${label}</button></div>`;
  }
  _redeemedOn(when) {
    try {
      const day = new Intl.DateTimeFormat("en-CA", { timeZone: this._hass.config?.time_zone }).format(new Date(when));
      return `Redeemed ${this._label(day, { day: "numeric", month: "short" })}`;
    } catch (err) {
      return "Redeemed";
    }
  }
  // The people to tick when a form opens to add something.
  _likelyPeople() {
    const ids = this._members().map((m) => m.id);
    const chosen = this._chosen.filter((id) => ids.includes(id));
    return chosen.length ? chosen : ids.length === 1 ? ids : [];
  }
  _openForm(mode, item = null) {
    this._mode = mode;
    this._editing = item;
    this._formId += 1;
    this._claiming = null;
    this._msg = null;
    this._render();
    this.shadowRoot.getElementById("f-name")?.focus();
  }
  _peopleHtml() {
    const likely = this._likelyPeople();
    if (!this._data.members.length) return `<p class="muted">Skylight doesn't list any family members.</p>`;
    return `<div class="people" id="f-people" role="group" aria-label="Who's it for?">${this._data.members
      .map(
        (m) => `<label class="check"><input type="checkbox" id="f-who-${esc(m.id)}" data-member="${esc(m.id)}" ${
          likely.includes(m.id) ? "checked" : ""
        }><span class="dot" style="--c:${safeColor(m.color)}"></span>${esc(m.name)}</label>`
      )
      .join("")}</div>`;
  }
  _formTop(title) {
    return `<div class="row"><button type="button" class="flat" id="cancel" ${this._busy ? "disabled" : ""}>← Back</button><strong>${title}</strong></div>`;
  }
  _formEnd(label) {
    const off = this._busy ? "disabled" : "";
    return `<div class="row" style="margin-top:12px"><button type="submit" ${off}>${this._busy ? "Saving…" : label}</button>${
      this._editing ? `<span class="grow"></span><button type="button" class="danger" id="delete" ${off}>Delete</button>` : ""
    }</div>`;
  }
  // What the forms start with. When editing, anything still the same isn't sent.
  _choreStart() {
    const chore = this._editing;
    if (!chore) return { name: "", emoji: "", date: this._today(), time: "", stars: 0, notes: "" };
    return {
      name: oneLine(chore.summary),
      emoji: oneLine(chore.emoji),
      // "" is someone Skylight doesn't list as a family member.
      who: this._isMember(chore.assignee_id) ? chore.assignee_id : chore.up_for_grabs ? ANYONE : "",
      date: chore.date || "",
      time: chore.time || "",
      stars: chore.stars || 0,
      notes: String(chore.description || "").replace(/\r\n?/g, "\n").trim(),
    };
  }
  _choreFormHtml() {
    const chore = this._editing;
    const from = this._choreStart();
    const options = (list, chosen) =>
      list.map(([v, l]) => `<option value="${esc(v)}" ${v === chosen ? "selected" : ""}>${esc(l)}</option>`).join("");
    const people = this._data.members.map((m) => [m.id, m.name]);
    // Skylight doesn't let routines be up for grabs.
    if (!chore?.routine || from.who === ANYONE) people.push([ANYONE, "Up for grabs (anyone can do it)"]);
    if (chore && !from.who) people.unshift(["", "Someone else"]);
    const who = chore
      ? `<label class="field" for="f-who">Who's it for?</label><select class="wide" id="f-who">${options(people, from.who)}</select>`
      : `<label class="check"><input type="checkbox" id="f-anyone"> Up for grabs (anyone can do it)</label>
        <div id="f-assign"><span class="field">Who's it for? Each person gets their own chore.</span>${this._peopleHtml()}</div>`;
    return `<form id="form">${this._formTop(chore ? "Edit chore" : "New chore")}
      ${
        chore?.recurring
          ? `<label class="field" for="f-apply">This chore repeats. Change or delete:</label><select class="wide" id="f-apply">${options(CHORE_APPLY_TO, "one")}</select>`
          : ""
      }
      <label class="field" for="f-name">Chore</label><input class="wide" id="f-name" value="${esc(from.name)}" required>
      <label class="field" for="f-emoji">Emoji</label><input id="f-emoji" size="6" value="${esc(from.emoji)}" placeholder="🧹">
      ${who}
      <label class="field" for="f-date">Date</label><input class="wide" type="date" id="f-date" value="${esc(from.date)}">
      <p class="muted" id="f-date-help" hidden>To move a chore to another day, choose This chore only.</p>
      ${
        chore?.routine
          ? "" /* a routine's time is part of how it repeats */
          : `<label class="field" for="f-time">Time (optional)</label><input class="wide" type="time" id="f-time" value="${esc(from.time)}">`
      }
      <label class="field" for="f-stars">Stars</label><input class="wide" type="number" id="f-stars" min="0" max="1000" step="1" value="${esc(from.stars || "")}" placeholder="0">
      ${chore ? "" : `<label class="field" for="f-repeat">Repeats</label><select class="wide" id="f-repeat">${options(REPEATS, "")}</select>`}
      <label class="field" for="f-notes">Notes</label><textarea id="f-notes">${esc(from.notes)}</textarea>
      ${this._formEnd(chore ? "Save" : "Add chore")}</form>`;
  }
  _rewardStart() {
    const reward = this._editing;
    return {
      name: oneLine(reward?.name),
      emoji: oneLine(reward?.emoji),
      points: reward?.points || 0,
      repeatable: Boolean(reward?.repeatable),
      notes: String(reward?.description || "").replace(/\r\n?/g, "\n").trim(),
    };
  }
  _rewardFormHtml() {
    const reward = this._editing;
    const from = this._rewardStart();
    return `<form id="form">${this._formTop(reward ? "Edit reward" : "New reward")}
      <label class="field" for="f-name">Reward</label><input class="wide" id="f-name" value="${esc(from.name)}" required>
      <label class="field" for="f-emoji">Emoji</label><input id="f-emoji" size="6" value="${esc(from.emoji)}" placeholder="🍦">
      <label class="field" for="f-points">Cost in stars</label><input class="wide" type="number" id="f-points" min="1" max="10000" step="1" value="${esc(from.points || "")}" required>
      ${reward ? "" : `<span class="field">Who's it for? Each person gets their own reward.</span>${this._peopleHtml()}`}
      <label class="check"><input type="checkbox" id="f-repeatable" ${from.repeatable ? "checked" : ""}> Can be used again after it's redeemed</label>
      <label class="field" for="f-notes">Notes</label><textarea id="f-notes">${esc(from.notes)}</textarea>
      ${this._formEnd(reward ? "Save" : "Add reward")}</form>`;
  }
  _bind() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const on = (id, fn) => $(id)?.addEventListener("click", fn);
    const all = (selector, fn) => this.shadowRoot.querySelectorAll(selector).forEach((el) => el.addEventListener("click", () => fn(el)));
    const chore = (id) => this._data.chores.find((c) => c.id === id);
    const reward = (id) => this._data.rewards.find((r) => r.id === id);
    on("retry", () => this._load());
    on("add", () => this._openForm(this._activeView() === "chores" ? "chore" : "reward"));
    on("cancel", () => {
      this._mode = "browse";
      this._msg = null;
      this._render();
    });
    all("[data-view]", (el) => {
      this._view = el.dataset.view;
      this._claiming = null;
      this._msg = null;
      this._render();
    });
    all("[data-group]", (el) => {
      const id = el.dataset.group;
      this._chosen = this._chosen.includes(id) ? this._chosen.filter((g) => g !== id) : [...this._chosen, id];
      this._render();
    });
    all("[data-edit]", (el) => {
      if (this._activeView() === "chores") this._openForm("chore", chore(el.dataset.edit));
      else this._openForm("reward", reward(el.dataset.edit));
    });
    all("[data-tick]", (el) => {
      const item = chore(el.dataset.tick);
      // Skylight has to know who did an up-for-grabs chore, and rejects a name for any other.
      if (item.up_for_grabs && !item.complete) {
        this._claiming = this._claiming === item.id ? null : item.id;
        return this._render();
      }
      return this._complete(item);
    });
    all("[data-claim]", (el) => this._complete(chore(this._claiming), el.dataset.claim));
    on("claim-cancel", () => {
      this._claiming = null;
      this._render();
    });
    all("[data-redeem]", (el) => this._redeem(reward(el.dataset.redeem)));
    this._bindForm($);
  }
  _complete(chore, member) {
    if (!chore || this._busy) return undefined;
    const undo = chore.complete;
    const data = { chore_id: chore.id, ...(undo ? { undo } : {}), ...(member ? { assignee: member } : {}) };
    return this._run(undo ? `"${chore.summary}" isn't done any more` : `Done: "${chore.summary}"`, async () => {
      await this._service("complete_chore", data);
      this._claiming = null;
      this._recent.add(chore.id);
    });
  }
  _redeem(reward) {
    if (!reward || this._busy) return;
    const undo = Boolean(reward.redeemed_at);
    const name = this._data.members.find((m) => m.id === reward.member_id)?.name;
    const cost = `${reward.points} star${reward.points === 1 ? "" : "s"}`;
    const question = `Redeem "${reward.name}"${name ? ` for ${name}` : ""}? It costs ${cost}.`;
    if (!undo && !confirm(question)) return;
    this._run(undo ? `Gave back ${cost} for "${reward.name}"` : `Redeemed "${reward.name}"`, async () => {
      await this._service("redeem_reward", { reward_id: reward.id, ...(undo ? { undo } : {}) });
      this._recent.add(reward.id);
    });
  }
  _bindForm($) {
    const form = $("form");
    if (!form) return;
    const scope = () => $("f-apply")?.value;
    const from = this._mode === "chore" ? this._choreStart() : this._rewardStart();
    const sync = () => {
      if ($("f-assign")) $("f-assign").hidden = $("f-anyone").checked;
      if (!scope()) return;
      const several = scope() !== "one";
      if (several) $("f-date").value = from.date;
      $("f-date").disabled = several;
      $("f-date-help").hidden = !several;
    };
    sync();
    form.addEventListener("change", sync);
    $("delete")?.addEventListener("click", () => {
      if (this._busy) return;
      const item = this._editing;
      const isChore = this._mode === "chore";
      const name = isChore ? item.summary : item.name;
      if (!confirmDelete(name, scope())) return;
      this._run(`Deleted "${name}"`, async () => {
        if (isChore) await this._service("delete_chore", { chore_id: item.id, ...(scope() ? { apply_to: scope() } : {}) });
        else await this._service("delete_reward", { reward_id: item.id });
        this._mode = "browse";
      });
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (this._busy) return;
      const editing = this._editing;
      const value = (id) => $(id)?.value.trim() || "";
      const people = [...this.shadowRoot.querySelectorAll("[data-member]:checked")].map((el) => el.dataset.member);
      // The action to run and its data, or a string saying what's missing.
      const request = this._mode === "chore" ? this._choreRequest(value, from, people, $) : this._rewardRequest(value, from, people, $);
      if (typeof request === "string") {
        this._msg = { ok: false, text: request };
        this._render();
        return;
      }
      const [service, data] = request;
      if (editing && !Object.keys(data).length) {
        this._mode = "browse";
        this._msg = { ok: true, text: "Nothing was changed" };
        this._render();
        return;
      }
      if (editing && this._mode === "chore") Object.assign(data, { chore_id: editing.id, ...(scope() ? { apply_to: scope() } : {}) });
      else if (editing) data.reward_id = editing.id;
      this._run(`${editing ? "Saved" : "Added"} "${value("f-name")}"`, async () => {
        await this._service(service, data);
        this._mode = "browse";
      });
    });
  }
  _choreRequest(value, from, people, $) {
    const chore = this._editing;
    const [name, emoji, date, time, notes] = ["f-name", "f-emoji", "f-date", "f-time", "f-notes"].map(value);
    const stars = Number(value("f-stars"));
    const data = {};
    if (!name) return "Give the chore a name";
    if (!Number.isInteger(stars) || stars < 0) return "Stars have to be a whole number";
    // Some chores have no date, but a date can't be removed.
    if (!date && (!chore || from.date)) return "Choose a date";
    if (name !== from.name) data.summary = name;
    if (emoji !== from.emoji) data.emoji = emoji;
    if (!chore || date !== from.date) data.start = date;
    if ($("f-time") && time !== from.time) data.start_time = time || null;
    if (stars !== from.stars) data.reward_points = stars;
    if (notes !== from.notes) data.description = notes;
    if (!chore) {
      if ($("f-anyone").checked) data.up_for_grabs = true;
      else if (people.length) data.assignees = people;
      else return "Choose who it's for, or make it up for grabs";
      if (value("f-repeat")) data.rrule = value("f-repeat");
      return ["create_chore", data];
    }
    const who = value("f-who");
    if (who && who !== from.who) {
      if (who === ANYONE) data.up_for_grabs = true;
      else data.assignees = [who];
      if (who !== ANYONE && chore.up_for_grabs) data.up_for_grabs = false;
    }
    return ["update_chore", data];
  }
  _rewardRequest(value, from, people, $) {
    const [name, emoji, notes] = ["f-name", "f-emoji", "f-notes"].map(value);
    const points = Number(value("f-points"));
    const repeatable = $("f-repeatable").checked;
    const data = {};
    if (!name) return "Give the reward a name";
    if (!Number.isInteger(points) || points < 1) return "A reward has to cost at least 1 star";
    if (name !== from.name) data.name = name;
    if (emoji !== from.emoji) data.emoji = emoji;
    if (points !== from.points) data.points = points;
    if (repeatable !== from.repeatable) data.repeatable = repeatable;
    if (notes !== from.notes) data.description = notes;
    if (this._editing) return ["update_reward", data];
    if (!people.length) return "Choose who it's for";
    return ["create_reward", { ...data, assignees: people }];
  }
}

// ── Add recipe card ──────────────────────────────────────────────────────

const ADD_TABS = [
  ["link", "From a link"],
  ["photo", "From a photo"],
  ["describe", "Describe it"],
  ["manual", "Write it"],
];

class SkylightAddRecipeCard extends SkylightBase {
  static needsEntity = false;
  constructor() {
    super();
    this._tab = "link";
    this._info = null;
    this._loadFailed = false;
    this._file = null;
    this._created = [];
    this._formId = 0;
  }
  static getStubConfig() {
    return {};
  }
  getCardSize() {
    return 4;
  }
  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
  }
  async _load() {
    if (!this._hass || !this._config) return;
    try {
      this._info = (await this._service("list_recipes", {}, true)).response;
    } catch (err) {
      // Not knowing isn't a reason to hide anything: the action reports problems.
      this._loadFailed = true;
      if (!this._info) this._msg = { ok: false, text: `Couldn't reach Skylight: ${err?.message || err}` };
    }
    this._render();
  }
  _slots() {
    return this._info?.meal_slots || [];
  }
  _sidekick() {
    // `sidekick: true | false` overrides what Skylight says. Unknown counts as available.
    if (typeof this._config.sidekick === "boolean") return this._config.sidekick;
    return this._info?.sidekick_available !== false;
  }
  _formKey() {
    return `${this._activeTab()}:${this._formId}`;
  }
  _activeTab() {
    return this._sidekick() ? this._tab : "manual";
  }
  _render() {
    if (!this._config) return;
    const ready = this._info || this._loadFailed;
    const tab = this._activeTab();
    const tabs = this._sidekick()
      ? `<div class="row tabs" role="group" aria-label="How to add it">${ADD_TABS.map(
          ([id, label]) =>
            `<button class="chip" data-tab="${id}" aria-pressed="${id === tab}" ${this._busy ? "disabled" : ""}>${label}</button>`
        ).join("")}</div>`
      : `<p class="muted">Sidekick needs Skylight Plus, which this account doesn't have. You can still write recipes yourself.</p>`;
    const created =
      canOpenRecipe(this._config.recipes_path) && this._created.length
        ? `<div class="row">${this._created
            .map((r) => `<button class="flat" data-recipe="${esc(r.id)}">Open ${esc(r.name)}</button>`)
            .join("")}</div>`
        : "";
    const painted = this._paint(`<style>${BASE_CSS}
      .tabs { margin-bottom: 8px; }
      label { display:block; margin: 10px 0 4px; font-size:.9em; color: var(--secondary-text-color); }
      .wide { width:100%; }
    </style><ha-card><h2>${esc(this._config.title || "Add recipe")}</h2>${this._message()}${created}
      ${ready ? `${tabs}${this._formHtml(tab)}` : `<p class="muted">Loading…</p>`}</ha-card>`);
    if (painted) this._bind();
  }
  _formHtml(tab) {
    const slots = this._slots();
    const slot = slots.length
      ? `<label for="r-slot">Meal slot</label><select class="wide" id="r-slot"><option value="">Any</option>${slots
          .map((s) => `<option>${esc(s)}</option>`)
          .join("")}</select>`
      : "";
    const fields = {
      link: `<label for="r-url">Recipe page</label><input class="wide" id="r-url" type="url" placeholder="https://">`,
      photo: `<label for="r-photo">Photo of the recipe</label><input class="wide" id="r-photo" type="file" accept="image/*">
        ${this._file ? `<p class="muted">Chosen: ${esc(this._file.name)}</p>` : ""}`,
      describe: `<label for="r-prompt">What would you like to cook?</label>
        <textarea id="r-prompt" placeholder="A quick vegetarian pasta with whatever's in season"></textarea>
        <label for="r-servings">Servings</label><input id="r-servings" type="number" min="1" max="30" placeholder="4">
        <label for="r-traits">Must be (separate with commas)</label><input class="wide" id="r-traits" placeholder="kid-friendly, 30 minutes">`,
      manual: `<label for="r-name">Name</label><input class="wide" id="r-name">
        <label for="r-ing">Ingredients (one per line)</label><textarea id="r-ing"></textarea>
        <label for="r-steps">Instructions (one step per line)</label><textarea id="r-steps"></textarea>`,
    }[tab];
    const ai = tab !== "manual";
    const action = this._busy ? (ai ? "Sidekick is working…" : "Saving…") : ai ? "Add with Sidekick" : "Save recipe";
    return `<form id="form" novalidate>${fields}${slot}
      <div class="row" style="margin-top:12px"><button type="submit" ${this._busy ? "disabled" : ""}>${action}</button></div>
      ${ai ? `<p class="muted">Sidekick is part of Skylight Plus. It can take a minute or two.</p>` : ""}</form>`;
  }
  async _upload(file) {
    const form = new FormData();
    form.append("file", file);
    const resp = await this._hass.fetchWithAuth("/api/file_upload", { method: "POST", body: form });
    if (resp.status === 413) throw new Error("That photo is too large");
    if (!resp.ok) throw new Error(`Couldn't upload the photo (${resp.status})`);
    return (await resp.json()).file_id;
  }
  // The action to run and its data, or a string saying what's missing.
  _requestFor(tab, value) {
    if (tab === "link") return value("r-url") ? ["import_recipe_from_url", { url: value("r-url") }] : "Paste a recipe link";
    if (tab === "photo") return this._file ? ["import_recipe_from_photo", {}] : "Choose a photo";
    if (tab === "describe") {
      if (!value("r-prompt")) return "Say what you'd like to cook";
      const data = { prompt: value("r-prompt") };
      if (value("r-servings")) data.servings = Number(value("r-servings"));
      const traits = value("r-traits").split(",").map((t) => t.trim()).filter(Boolean);
      if (traits.length) data.dish_traits = traits;
      return ["generate_recipe", data];
    }
    if (!value("r-name")) return "Give the recipe a name";
    const lines = (id) => value(id).split("\n").map((s) => s.trim()).filter(Boolean);
    return ["create_recipe", { name: value("r-name"), ingredients: lines("r-ing"), instructions: lines("r-steps") }];
  }
  _bind() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    this.shadowRoot.querySelectorAll("[data-tab]").forEach((el) =>
      el.addEventListener("click", () => {
        this._tab = el.dataset.tab;
        this._msg = null;
        this._created = [];
        this._render();
      })
    );
    this.shadowRoot
      .querySelectorAll("[data-recipe]")
      .forEach((el) => el.addEventListener("click", () => openRecipe(el.dataset.recipe, this._config.recipes_path)));
    $("r-photo")?.addEventListener("change", (e) => {
      this._file = e.target.files[0] || null;
      this._render();
    });
    $("form")?.addEventListener("submit", (e) => {
      e.preventDefault();
      if (this._busy) return;
      const tab = this._activeTab();
      const request = this._requestFor(tab, (id) => $(id)?.value.trim() || "");
      this._created = [];
      if (typeof request === "string") {
        this._msg = { ok: false, text: request };
        this._render();
        return;
      }
      const [service, data] = request;
      if ($("r-slot")?.value) data.meal_slot = $("r-slot").value;
      this._run(undefined, async () => {
        if (tab === "photo") data.upload_id = await this._upload(this._file);
        const result = (await this._service(service, data, true))?.response || {};
        this._formId += 1; // start the next recipe with an empty form
        this._file = null;
        if (tab === "manual") {
          if (result.recipe_id) this._created = [{ id: result.recipe_id, name: data.name }];
          return `Added "${data.name}"`;
        }
        if (result.finished === false) return "Sidekick is still working. The recipe will appear in your Recipe Box when it's done.";
        this._created = (result.created_items || [])
          .filter((i) => String(i.type).includes("recipe"))
          .map((i) => ({ id: String(i.id), name: i.summary || "recipe" }));
        return this._created.length
          ? `Added ${this._created.map((r) => `"${r.name}"`).join(", ")}`
          : "Sidekick has finished. Check your Recipe Box.";
      });
    });
  }
}

// ── Lists card ───────────────────────────────────────────────────────────

// Skylight's lists have no translation key; all its other to-do lists do.
const listEntities = (hass) =>
  Object.keys(hass.entities || {}).filter((id) => {
    const entity = hass.entities[id];
    return entity.platform === "skylight" && !entity.translation_key && id.startsWith("todo.");
  });
// How long an item added on the card is shown while Skylight catches up.
const ADDED_KEEP_MS = 20 * 1000;

class SkylightListsCard extends SkylightBase {
  static needsEntity = false;
  constructor() {
    super();
    this._data = null;
    this._loadError = null;
    this._request = 0;
    this._stamp = null;
    this._chosen = null; // id of the list shown; null until one is chosen on the card
    // Changes show on the card at once, before Skylight has them:
    this._ticks = new Map(); // item id -> { completed, sent, at }
    this._added = []; // { key, listId, label, sent, at, known }
    this._removed = new Set(); // ids being deleted
    this._recent = new Set(); // ticked here, so still shown (and undoable) when done ones are hidden
    this._editing = null; // id of the item being renamed
    this._addKey = 0;
  }
  static getStubConfig() {
    return {};
  }
  connectedCallback() {
    this._timer = setInterval(() => {
      if (!document.hidden) this._load();
    }, REFRESH_MS);
    if (this._hass && this._data) this._load();
  }
  disconnectedCallback() {
    clearInterval(this._timer);
    clearTimeout(this._soon);
  }
  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first || hass.entities !== this._entities) {
      this._entities = hass.entities;
      this._watched = listEntities(hass);
    }
    const stamp = this._watched.map((id) => hass.states[id]?.last_updated).join();
    if (!first && stamp === this._stamp) return;
    this._stamp = stamp;
    clearTimeout(this._soon);
    if (first) this._load();
    else this._soon = setTimeout(() => this._load(), 200);
  }
  // Home Assistant already has all of this, so it doesn't send a request to Skylight.
  async _load() {
    if (!this._hass || !this._config) return;
    const request = ++this._request;
    try {
      const res = await this._service("get_lists", {}, true);
      if (request !== this._request) return; // a newer load is on its way
      this._data = { lists: res.response?.lists || [] };
      this._loadError = null;
      this._settle();
    } catch (err) {
      if (request !== this._request) return;
      this._loadError = `Couldn't load lists: ${err?.message || err}`;
    }
    this._render();
  }
  // Stop showing a change once Skylight's data has it.
  _settle() {
    const now = Date.now();
    const items = new Map();
    for (const list of this._data.lists) for (const item of list.items) items.set(item.id, item);
    for (const [id, tick] of this._ticks) {
      const item = items.get(id);
      if (!item || (tick.sent && (item.completed === tick.completed || now - tick.at > ADDED_KEEP_MS))) this._ticks.delete(id);
    }
    for (const id of this._removed) if (!items.has(id)) this._removed.delete(id);
    const claimed = new Set();
    this._added = this._added.filter((added) => {
      const list = this._data.lists.find((l) => l.id === added.listId);
      const found = list?.items.find((i) => !added.known.has(i.id) && !claimed.has(i.id) && i.label === added.label);
      if (found) {
        claimed.add(found.id);
        return false;
      }
      return Boolean(list) && !(added.sent && now - added.at > ADDED_KEEP_MS);
    });
  }
  _canEdit() {
    return this._config.allow_editing !== false;
  }
  // The lists this card is for, in the order its settings give.
  _lists() {
    const all = this._data.lists;
    const wanted = [].concat(this._config.lists || []).map(String);
    if (!wanted.length) return all;
    const matches = (list, w) => w === list.entity_id || w === list.id || w.toLowerCase() === list.name.toLowerCase();
    const found = wanted.map((w) => all.find((list) => matches(list, w))).filter(Boolean);
    return found.filter((list, i) => found.indexOf(list) === i);
  }
  _active() {
    const lists = this._lists();
    return lists.find((list) => list.id === this._chosen) || lists[0];
  }
  // A list's items as they'll be once Skylight has the changes made here.
  _items(list) {
    const items = list.items
      .filter((item) => !this._removed.has(item.id))
      .map((item) => (this._ticks.has(item.id) ? { ...item, completed: this._ticks.get(item.id).completed } : item));
    const adding = this._added
      .filter((added) => added.listId === list.id)
      .map((added) => ({ id: added.key, label: added.label, completed: false, section: null, adding: true }));
    return [...items, ...adding];
  }
  _formKey() {
    return `list:${this._data ? this._active()?.id : ""}`;
  }
  _render() {
    if (!this._config) return;
    let body;
    if (!this._data) body = this._loadError ? "" : `<p class="muted">Loading…</p>`;
    else body = this._browseHtml();
    const error = this._loadError
      ? `<div class="error" role="alert">${esc(this._loadError)}</div><button class="flat" id="retry">Try again</button>`
      : "";
    const painted = this._paint(`<style>${BASE_CSS}
      .grow { flex:1; min-width:120px; }
      .bar { margin-bottom:8px; }
      .dot { width:10px; height:10px; border-radius:50%; background:var(--c, var(--primary-color)); flex:none; }
      .count { color:var(--secondary-text-color); font-size:.85em; }
      .add { margin:4px 0 8px; flex-wrap:nowrap; }
      .add input { flex:1; min-width:0; }
      .section { margin:14px 0 2px; font-size:.85em; font-weight:500; text-transform:uppercase; letter-spacing:.04em; color:var(--secondary-text-color); }
      .item { display:flex; align-items:center; gap:12px; min-height:48px; border-bottom:1px solid var(--divider-color); }
      .item .what { flex:1; min-width:0; overflow-wrap:anywhere; padding:8px 0; cursor:pointer; }
      .item.done .what { text-decoration:line-through; color:var(--secondary-text-color); }
      .item.adding { opacity:.6; }
      .item.adding .what { cursor:default; }
      .tick { flex:none; display:grid; place-items:center; width:28px; height:28px; min-height:0; padding:0; border-radius:6px;
        background:transparent; border:2px solid var(--primary-color); color:transparent; font-size:1em;
        box-sizing:content-box; background-clip:padding-box; outline-offset:8px; margin:0 2px; }
      .tick[aria-checked="true"] { background:var(--primary-color); color:var(--text-primary-color, #fff); }
      button.edit { flex:none; padding:4px 8px; min-height:36px; border:none; color:var(--secondary-text-color); font-size:.9em; }
      form.item { flex-wrap:wrap; padding:8px 0; gap:8px; }
      form.item input { flex:1 1 100%; min-width:0; }
      details.done { margin-top:12px; }
      details.done summary { cursor:pointer; padding:8px 0; color:var(--secondary-text-color); list-style-position:inside; }
      .clear { margin-top:8px; }
      [hidden] { display:none !important; }
    </style><ha-card>${this._headerHtml()}${this._message()}${error}${body}</ha-card>`);
    if (painted) this._bind();
  }
  _headerHtml() {
    const lists = this._data ? this._lists() : [];
    const active = this._data && this._active();
    const title = esc(this._config.title || (lists.length === 1 ? active.name : "Lists"));
    const chips =
      lists.length > 1
        ? `<div class="row bar" role="group" aria-label="List">${lists
            .map((list) => {
              const left = this._items(list).filter((item) => !item.completed).length;
              return `<button class="chip" id="list-${esc(list.id)}" data-list="${esc(list.id)}" aria-pressed="${list === active}">
                <span class="dot" style="--c:${safeColor(list.color)}"></span>${esc(list.name)}<span class="count">${left}</span></button>`;
            })
            .join("")}</div>`
        : "";
    return `<h2>${title}</h2>${chips}`;
  }
  _browseHtml() {
    const lists = this._lists();
    if (!this._data.lists.length) return `<p class="muted">There are no lists on this frame yet.</p>`;
    if (!lists.length) return `<p class="muted">No list on this frame matches the lists in this card's settings.</p>`;
    const list = this._active();
    const items = this._items(list);
    const canChange = Boolean(list.entity_id);
    const showDone = this._config.show_completed !== false;
    const todo = items.filter((item) => !item.completed);
    const done = items.filter((item) => item.completed);
    // Ticked here with done items hidden: keep them in place, so a mistake can be undone.
    const open = showDone ? todo : items.filter((item) => !item.completed || this._recent.has(item.id));
    const add =
      this._canEdit() && canChange
        ? `<form class="row add" id="add-form"><input id="add-text" autocomplete="off" enterkeyhint="done" required
            placeholder="${esc(`Add to ${list.name}`)}" aria-label="${esc(`Add to ${list.name}`)}"><button type="submit">Add</button></form>`
        : "";
    const note = canChange ? "" : `<p class="muted">Home Assistant hasn't added this list yet, so it can't be changed here.</p>`;
    const rows = this._sectionsHtml(list, open) || `<p class="muted">${done.length ? "All done." : "Nothing on this list."}</p>`;
    const doneHtml =
      showDone && done.length
        ? `<details class="done" id="done-${esc(list.id)}"><summary>Done (${done.length})</summary>${done
            .map((item) => this._itemHtml(list, item))
            .join("")}${
            this._canEdit() && canChange
              ? `<button class="flat clear" id="clear" ${this._busy ? "disabled" : ""}>Delete done items</button>`
              : ""
          }</details>`
        : "";
    return `${note}${add}${rows}${doneHtml}`;
  }
  // Items in Skylight's order, under their section's name.
  _sectionsHtml(list, items) {
    const order = [];
    const by = new Map();
    for (const item of items) {
      const name = item.section || "";
      if (!by.has(name)) {
        by.set(name, []);
        order.push(name);
      }
      by.get(name).push(item);
    }
    // Items without a section first.
    order.sort((a, b) => (a === "" ? -1 : b === "" ? 1 : 0));
    return order
      .map((name) => `${name ? `<h3 class="section">${esc(name)}</h3>` : ""}${by.get(name).map((item) => this._itemHtml(list, item)).join("")}`)
      .join("");
  }
  _itemHtml(list, item) {
    if (this._editing === item.id && !item.adding) {
      const off = this._busy ? "disabled" : "";
      return `<form class="item" id="edit-form"><input id="edit-text" value="${esc(item.label)}" required aria-label="Item">
        <button type="submit" ${off}>${this._busy ? "Saving…" : "Save"}</button>
        <button type="button" class="flat" id="edit-cancel" ${off}>Cancel</button>
        <button type="button" class="danger" id="edit-delete" ${off}>Delete</button></form>`;
    }
    const canChange = Boolean(list.entity_id) && !item.adding;
    return `<div class="item ${item.completed ? "done" : ""} ${item.adding ? "adding" : ""}">
      <button class="tick" id="tick-${esc(item.id)}" data-tick="${esc(item.id)}" role="checkbox" aria-checked="${Boolean(item.completed)}"
        aria-label="${esc(item.label)}" ${canChange ? "" : "disabled"}>✓</button>
      <span class="what" ${canChange ? `data-tick="${esc(item.id)}"` : ""}>${esc(item.label)}</span>
      ${
        this._canEdit() && canChange
          ? `<button class="flat edit" id="edit-${esc(item.id)}" data-edit="${esc(item.id)}" aria-label="${esc(`Edit ${item.label}`)}">Edit</button>`
          : ""
      }</div>`;
  }
  _bind() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const on = (id, fn) => $(id)?.addEventListener("click", fn);
    const all = (selector, fn) => this.shadowRoot.querySelectorAll(selector).forEach((el) => el.addEventListener("click", () => fn(el)));
    on("retry", () => this._load());
    if (!this._data) return;
    const list = this._active();
    const item = (id) => list && this._items(list).find((i) => i.id === id);
    all("[data-list]", (el) => {
      this._chosen = el.dataset.list;
      this._editing = null;
      this._msg = null;
      this._render();
    });
    all("[data-tick]", (el) => {
      const found = item(el.dataset.tick);
      if (found && !found.adding) this._tick(list, found);
    });
    all("[data-edit]", (el) => {
      this._editing = el.dataset.edit;
      this._msg = null;
      this._render();
      const input = $("edit-text");
      input?.focus();
      input?.select();
    });
    $("add-form")?.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const input = $("add-text");
      const label = input.value.trim();
      input.value = "";
      if (label) this._add(list, label);
    });
    const editForm = $("edit-form");
    if (editForm) {
      const editing = item(this._editing);
      editForm.addEventListener("submit", (ev) => {
        ev.preventDefault();
        this._rename(list, editing, $("edit-text").value.trim());
      });
      editForm.addEventListener("keydown", (ev) => {
        if (ev.key === "Escape") this._stopEditing();
      });
      on("edit-cancel", () => this._stopEditing());
      on("edit-delete", () => this._delete(list, editing));
    }
    on("clear", () => this._clearDone(list));
  }
  _stopEditing() {
    this._editing = null;
    this._render();
  }
  _todo(list, service, data) {
    return this._hass.callService("todo", service, data, { entity_id: list.entity_id }, false);
  }
  _fail(what, err) {
    this._msg = { ok: false, text: `${what}: ${err?.message || err}` };
    this._render();
  }
  // Ticks don't wait for each other or for Skylight, so several can be made quickly.
  _tick(list, item) {
    const completed = !item.completed;
    const tick = { completed, sent: false, at: Date.now() };
    this._ticks.set(item.id, tick);
    if (completed) this._recent.add(item.id);
    this._msg = null;
    this._render();
    this._todo(list, "update_item", { item: item.id, status: completed ? "completed" : "needs_action" }).then(
      () => {
        tick.sent = true;
        tick.at = Date.now();
        this._load();
      },
      (err) => {
        if (this._ticks.get(item.id) === tick) this._ticks.delete(item.id);
        this._fail(`Couldn't update "${item.label}"`, err);
      }
    );
  }
  _add(list, label) {
    const added = { key: `adding-${++this._addKey}`, listId: list.id, label, sent: false, at: Date.now(), known: new Set(list.items.map((i) => i.id)) };
    this._added.push(added);
    this._msg = null;
    this._render();
    this._todo(list, "add_item", { item: label }).then(
      () => {
        added.sent = true;
        added.at = Date.now();
        this._load();
      },
      (err) => {
        this._added = this._added.filter((a) => a !== added);
        // Give back what was typed, unless something else has been typed since.
        const input = this.shadowRoot.getElementById("add-text");
        if (input && !input.value) input.value = label;
        this._fail(`Couldn't add "${label}"`, err);
      }
    );
  }
  _rename(list, item, label) {
    if (!item || this._busy) return;
    if (!label || label === item.label) return this._stopEditing();
    return this._run(null, async () => {
      await this._todo(list, "update_item", { item: item.id, rename: label });
      this._editing = null;
    });
  }
  _delete(list, item) {
    if (!item || this._busy) return;
    this._removed.add(item.id);
    this._editing = null;
    this._msg = null;
    this._render();
    this._todo(list, "remove_item", { item: [item.id] }).then(
      () => this._load(),
      (err) => {
        this._removed.delete(item.id);
        this._fail(`Couldn't delete "${item.label}"`, err);
      }
    );
  }
  _clearDone(list) {
    const done = this._items(list).filter((item) => item.completed && !item.adding);
    if (!done.length || this._busy) return;
    const what = done.length === 1 ? `"${done[0].label}"` : `${done.length} done items`;
    if (!confirm(`Delete ${what} from ${list.name}? This can't be undone.`)) return;
    this._run(null, async () => {
      try {
        // Only the ones shown as done here, in case something was ticked elsewhere meanwhile.
        await this._todo(list, "remove_item", { item: done.map((item) => item.id) });
      } catch (err) {
        throw new Error(`Couldn't delete the done items: ${err?.message || err}`);
      }
    });
  }
  getCardSize() {
    return 3 + Math.min(10, this._data ? this._items(this._active() || { items: [] }).length : 0);
  }
}

// ── Visual editor ────────────────────────────────────────────────────────

const text = { text: {} };
const oneOf = (options) => ({ select: { mode: "dropdown", options: options.map(([value, label]) => ({ value, label })) } });
const pick = (hass, domain, key) => {
  const found = skylightEntities(hass, domain, key);
  // Without a match, at least keep to Skylight's entities of the right kind.
  return { entity: found.length ? { include_entities: found } : { filter: { domain, integration: "skylight" } } };
};
const upTo = (max) => ({ number: { min: 1, max, step: 1, mode: "box" } });

const FIELDS = {
  title: ["Title"],
  entity: ["Recipe Box"],
  meal_slot_entity: ["Meal slots", "Needed to plan meals from this card."],
  recipe_entity: ["Recipe Box", "Suggests your recipes when you add a meal."],
  default_view: ["View to start with"],
  days: ["Days to show"],
  people: ["People to show at first", "Leave empty to show everyone. Changing this resets the filters saved in each browser."],
  show_meals: ["Show the meal plan at first", "Changing this resets the filters saved in each browser."],
  meal_slots: ["Meals to show at first", "Leave empty to show them all. Changing this resets the filters saved in each browser."],
  recipes_path: ["Recipes view", "The dashboard view with your recipe card, if it isn't on this one."],
  sidekick: ["Sidekick options"],
  page_size: ["Recipes on each page", "You can also change this on the card."],
  show: ["What to show"],
  show_up_for_grabs: ["Show up-for-grabs chores"],
  show_completed: ["Show finished chores and redeemed rewards"],
  allow_editing: ["Allow adding, editing and deleting", "Turn this off to only allow ticking chores and redeeming rewards. It only changes this card, not what people can do elsewhere."],
  lists: ["Lists to show", "Leave empty to show them all. The first one is shown at first."],
  config_entry_id: ["Frame", "Needed when you have more than one Skylight frame."],
};

// What each card's form contains. `defaults` are shown, but not saved, when unset.
const EDITORS = {
  "skylight-calendar-card": {
    usesChoices: true,
    defaults: { default_view: "month", days: 14, show_meals: true },
    labels: { days: ["Days in the agenda"] },
    schema: (hass, people, slots) => [
      { name: "title", selector: text },
      { name: "default_view", selector: oneOf([["month", "Month"], ["agenda", "Agenda"]]) },
      { name: "days", selector: upTo(60) },
      { name: "people", selector: { select: { mode: "dropdown", multiple: true, custom_value: true, options: people } } },
      { name: "show_meals", selector: { boolean: {} } },
      { name: "meal_slots", selector: { select: { mode: "dropdown", multiple: true, custom_value: true, options: slots } } },
      { name: "recipes_path", selector: { navigation: {} } },
    ],
  },
  "skylight-recipe-card": {
    usesChoices: true,
    defaults: { page_size: 10 },
    labels: { meal_slots: ["Meal types to show at first", "Leave empty to show them all."] },
    schema: (hass, people, slots) => [
      { name: "entity", required: true, selector: pick(hass, "todo", "recipe_box") },
      { name: "meal_slot_entity", selector: pick(hass, "select", "meal_slot") },
      { name: "page_size", selector: upTo(100) },
      { name: "meal_slots", selector: { select: { mode: "dropdown", multiple: true, custom_value: true, options: slots } } },
      { name: "title", selector: text },
    ],
  },
  "skylight-chores-card": {
    usesChoices: true,
    defaults: {
      show: "both",
      default_view: "chores",
      days: 1,
      show_up_for_grabs: true,
      show_completed: true,
      allow_editing: true,
    },
    labels: {
      people: ["Whose chores and rewards to show", "Leave empty to show everyone's."],
      days: ["Days of chores to show", "Starting today. Overdue chores are always shown."],
    },
    schema: (hass, people) => [
      { name: "title", selector: text },
      { name: "show", selector: oneOf([["both", "Chores and rewards"], ["chores", "Only chores"], ["rewards", "Only rewards"]]) },
      { name: "default_view", selector: oneOf([["chores", "Chores"], ["rewards", "Rewards"]]) },
      { name: "people", selector: { select: { mode: "dropdown", multiple: true, custom_value: true, options: people } } },
      { name: "days", selector: upTo(8) },
      { name: "show_up_for_grabs", selector: { boolean: {} } },
      { name: "show_completed", selector: { boolean: {} } },
      { name: "allow_editing", selector: { boolean: {} } },
    ],
  },
  "skylight-lists-card": {
    defaults: { show_completed: true, allow_editing: true },
    labels: {
      show_completed: ["Show done items", "Turn this off to hide them. Items ticked on the card stay until it reloads, so they can be unticked."],
      allow_editing: ["Allow adding, renaming and deleting", "Turn this off to only allow ticking. It only changes this card, not what people can do elsewhere."],
    },
    schema: (hass) => {
      const found = listEntities(hass);
      const entity = found.length ? { include_entities: found } : { filter: { domain: "todo", integration: "skylight" } };
      return [
        { name: "title", selector: text },
        { name: "lists", selector: { entity: { multiple: true, ...entity } } },
        { name: "show_completed", selector: { boolean: {} } },
        { name: "allow_editing", selector: { boolean: {} } },
      ];
    },
  },
  "skylight-add-recipe-card": {
    defaults: { sidekick: "auto" },
    schema: () => [
      { name: "title", selector: text },
      { name: "sidekick", selector: oneOf([["auto", "Show unless Skylight says no"], ["always", "Always show"], ["never", "Never show"]]) },
      { name: "recipes_path", selector: { navigation: {} } },
    ],
  },
  "skylight-meal-plan-card": {
    defaults: { days: 7 },
    labels: { entity: ["Meal plan"] },
    schema: (hass) => [
      { name: "entity", required: true, selector: pick(hass, "calendar", "meal_plan") },
      { name: "recipe_entity", selector: pick(hass, "todo", "recipe_box") },
      { name: "meal_slot_entity", selector: pick(hass, "select", "meal_slot") },
      { name: "days", selector: upTo(14) },
      { name: "title", selector: text },
    ],
  },
};

const SIDEKICK_TO_FORM = new Map([[true, "always"], [false, "never"]]);
const SIDEKICK_FROM_FORM = { always: true, never: false };

class SkylightCardEditor extends HTMLElement {
  constructor() {
    super();
    this._members = [];
    this._slots = [];
    this._choicesFor = null;
  }
  set hass(hass) {
    this._hass = hass;
    this._update();
  }
  setConfig(config) {
    this._config = config;
    this._update();
  }
  get _editor() {
    return EDITORS[String(this._config.type).replace(/^custom:/, "")];
  }
  // Two people can share a name; only their ids tell them apart.
  _memberValue(member) {
    const same = this._members.filter((m) => m.name.toLowerCase() === member.name.toLowerCase());
    return same.length > 1 ? member.id : member.name;
  }
  // The family members and meal categories on the chosen frame.
  async _loadChoices() {
    const entry = this._config.config_entry_id || "";
    if (this._choicesFor === entry) return;
    this._choicesFor = entry;
    let found = {};
    try {
      const data = { include_meals: false, ...(entry ? { config_entry_id: entry } : {}) };
      found = (await this._hass.callService("skylight", "get_calendar", data, undefined, false, true)).response;
    } catch (err) {
      // Names can still be typed in.
    }
    if (this._choicesFor !== entry) return; // another frame was chosen meanwhile
    this._members = found.members || [];
    this._slots = found.meal_slots || [];
    this._update();
  }
  _toForm() {
    const data = { ...this._editor.defaults };
    for (const [key, value] of Object.entries(this._config)) if (value !== undefined) data[key] = value;
    if (SIDEKICK_TO_FORM.has(data.sidekick)) data.sidekick = SIDEKICK_TO_FORM.get(data.sidekick);
    if (data.people) {
      // Names match in any case, and ids work too, so show them as the same choice.
      data.people = [].concat(data.people).map((person) => {
        const wanted = String(person).toLowerCase();
        const member = this._members.find((m) => m.id === String(person) || m.name.toLowerCase() === wanted);
        return member ? this._memberValue(member) : String(person);
      });
    }
    if (data.meal_slots) {
      data.meal_slots = []
        .concat(data.meal_slots)
        .map((slot) => this._slots.find((s) => s.toLowerCase() === String(slot).toLowerCase()) || String(slot));
    }
    return data;
  }
  // Only the fields on the form are touched, so any other YAML is kept as it is.
  _fromForm(data, names) {
    const config = { ...this._config };
    const shown = this._toForm();
    for (const name of names) {
      let value = data[name];
      if (JSON.stringify(value) === JSON.stringify(shown[name])) continue; // not edited
      const empty = value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length);
      if (empty || value === this._editor.defaults[name]) delete config[name];
      else config[name] = name === "sidekick" ? SIDEKICK_FROM_FORM[value] : value;
    }
    return config;
  }
  _update() {
    if (!this._hass || !this._config || !this._editor) return;
    if (this._editor.usesChoices) this._loadChoices();
    const people = this._members.map((m) => ({ value: this._memberValue(m), label: m.name }));
    const slots = this._slots.map((slot) => ({ value: slot, label: slot }));
    const schema = this._editor.schema(this._hass, people, slots);
    const frames = new Set(skylightEntities(this._hass, "todo", "recipe_box").map((id) => this._hass.entities[id].device_id));
    if (frames.size > 1 || this._config.config_entry_id) {
      schema.push({ name: "config_entry_id", selector: { config_entry: { integration: "skylight" } } });
    }
    if (!this._form) {
      this._form = document.createElement("ha-form");
      const words = (name) => this._editor.labels?.[name] || FIELDS[name] || [name];
      this._form.computeLabel = (field) => words(field.name)[0];
      this._form.computeHelper = (field) => words(field.name)[1];
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        const config = this._fromForm(ev.detail.value, this._schema.map((field) => field.name));
        this._config = config;
        this._update();
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    // Home Assistant updates hass constantly. A new schema would redraw open menus.
    if (JSON.stringify(schema) !== JSON.stringify(this._schema)) this._form.schema = this._schema = schema;
    this._form.hass = this._hass;
    const data = this._toForm();
    if (JSON.stringify(data) !== JSON.stringify(this._form.data)) this._form.data = data;
  }
}

// Home Assistant only loads its form component when something needs it. The
// edit dialog normally has by now; if not, a built-in card's editor loads it.
async function createEditor() {
  if (!customElements.get("ha-form") && window.loadCardHelpers) {
    try {
      const helpers = await window.loadCardHelpers();
      const card = await helpers.createCardElement({ type: "button" });
      await card.constructor.getConfigElement?.();
    } catch (err) {
      // The form appears if Home Assistant loads it later. YAML always works.
    }
  }
  return document.createElement("skylight-card-editor");
}

// ── Card picker ──────────────────────────────────────────────────────────

const DOCS = "https://github.com/chx2/skylight-ha#";

// Cards to offer when someone starts from a Skylight entity.
function suggestFor(type) {
  return (hass, entityId) => {
    const entity = hass.entities?.[entityId];
    if (entity?.platform !== "skylight") return null;
    const domain = entityId.split(".")[0];
    const key = entity.translation_key;
    const make = (config) => ({ config: { type: `custom:${type}`, ...config } });
    if (type === "skylight-chores-card") {
      if (key === "member_rewards") return make({ default_view: "rewards" });
      return CHORE_KEYS.includes(key) ? make({}) : null;
    }
    if (type === "skylight-lists-card") return domain === "todo" && !key ? make({ lists: [entityId] }) : null;
    if (domain === "todo" && key === "recipe_box") {
      if (type === "skylight-recipe-card") return make(recipeStub(hass, entityId));
      if (type === "skylight-add-recipe-card") return make({});
    }
    if (domain === "calendar") {
      if (key === "meal_plan") return type === "skylight-meal-plan-card" ? make(mealPlanStub(hass, entityId)) : null;
      if (type === "skylight-calendar-card") return make({});
    }
    return null;
  };
}

for (const [name, card] of [
  ["skylight-card-editor", SkylightCardEditor],
  ["skylight-recipe-card", SkylightRecipeCard],
  ["skylight-meal-plan-card", SkylightMealPlanCard],
  ["skylight-calendar-card", SkylightCalendarCard],
  ["skylight-add-recipe-card", SkylightAddRecipeCard],
  ["skylight-chores-card", SkylightChoresCard],
  ["skylight-lists-card", SkylightListsCard],
]) {
  if (!customElements.get(name)) customElements.define(name, card);
}

window.customCards = window.customCards || [];
window.customCards.push(
  ...[
    {
      type: "skylight-calendar-card",
      name: "Skylight calendar",
      description: "Family calendar with people and meal filters. Choose who new events are for.",
      documentationURL: `${DOCS}the-skylight-calendar-card`,
    },
    {
      type: "skylight-recipe-card",
      name: "Skylight recipes",
      description: "Search your recipes and filter them by meal type. Each has its own page.",
      documentationURL: `${DOCS}recipe-pages`,
    },
    {
      type: "skylight-add-recipe-card",
      name: "Skylight add recipe",
      description: "Add a recipe from a link, a photo or a description with Sidekick, or write it yourself.",
      documentationURL: `${DOCS}adding-recipes`,
    },
    {
      type: "skylight-meal-plan-card",
      name: "Skylight meal plan",
      description: "Plan your meals for the week.",
      documentationURL: `${DOCS}meal-planning`,
    },
    {
      type: "skylight-chores-card",
      name: "Skylight chores and rewards",
      description: "Tick off chores, see everyone's stars and redeem rewards. Add, edit and delete them too.",
      documentationURL: `${DOCS}the-skylight-chores-and-rewards-card`,
    },
    {
      type: "skylight-lists-card",
      name: "Skylight lists",
      description: "Grocery and to-do lists. Ticks show at once, even several in a row. Add, rename and delete items too.",
      documentationURL: `${DOCS}the-skylight-lists-card`,
    },
  ].map((card) => ({ ...card, preview: true, getEntitySuggestion: suggestFor(card.type) }))
);
