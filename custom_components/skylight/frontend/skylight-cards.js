/*
 * Skylight dashboard cards (served by the Skylight integration).
 *
 *   type: custom:skylight-recipe-card
 *   entity: todo.<frame>_recipe_box        # required
 *   meal_slot_entity: select.<frame>_meal_slot  # optional, for "Plan"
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
  _paint(html) {
    const root = this.shadowRoot;
    const key = this._formKey();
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
  }
  _message() {
    if (!this._msg) return "";
    return `<div class="${this._msg.ok ? "ok" : "error"}" role="${this._msg.ok ? "status" : "alert"}">${esc(this._msg.text)}</div>`;
  }
  _slots() {
    const ent = this._config.meal_slot_entity && this._hass?.states[this._config.meal_slot_entity];
    return ent?.attributes?.options || [];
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
    this._query = "";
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
      this._selected = null;
      this._mode = "list";
      this._render();
    }
  }
  _formKey() {
    return `${this._mode}:${this._selected}`;
  }
  _visible() {
    const q = this._query.toLowerCase();
    return this._items.filter((i) => !q || i.name.toLowerCase().includes(q) || i.description.toLowerCase().includes(q));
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
    try {
      const entity = this._config.entity;
      const res = await this._hass.callWS({ type: "todo/item/list", entity_id: entity });
      if (entity !== this._config.entity) return; // the setting changed meanwhile
      if (this._loadFailed) this._msg = null;
      this._loadFailed = false;
      this._items = (res.items || []).map((i) => ({ id: i.uid, name: i.summary, description: i.description || "" }));
      this._items.sort((a, b) => a.name.localeCompare(b.name));
    } catch (err) {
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
    this._paint(`<style>${BASE_CSS}
      :host { scroll-margin-top: calc(var(--header-height, 56px) + 8px); }
      .list { display:grid; grid-template-columns:repeat(auto-fill, minmax(150px, 1fr)); gap:8px; margin-top:12px; }
      .tile { display:flex; flex-direction:column; justify-content:space-between; gap:8px; min-height:88px; padding:12px; text-align:left;
        border-radius:12px; border:1px solid var(--divider-color); background:transparent; color:var(--primary-text-color); overflow-wrap:anywhere; }
      .tile:hover, .tile:focus-visible { background: var(--secondary-background-color); border-color: var(--primary-color); }
      .page-title { margin:16px 0 4px; font-size:1.6em; font-weight:500; overflow-wrap:anywhere; }
      li { margin: 6px 0; line-height: 1.5; }
      ul.ing, ol.steps { padding-left: 20px; }
      .grow { flex:1; min-width: 140px; }
      label { display:block; margin: 10px 0 4px; font-size:.9em; color: var(--secondary-text-color); }
    </style><ha-card>${body.startsWith("<!--page-->") ? "" : `<h2>${title}</h2>`}${this._message()}${body}</ha-card>`);
    this._bind();
  }
  _listHtml() {
    const items = this._visible();
    const count = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
    const tile = (i) => {
      const p = parseRecipe(i.description);
      return `<button class="tile" data-id="${esc(i.id)}"><strong>${esc(i.name)}</strong>
        <span class="muted">${count(p.ingredients.length, "ingredient")} · ${count(p.instructions.length, "step")}</span></button>`;
    };
    return `
      <div class="row">
        <input class="grow" id="search" placeholder="Search recipes or ingredients" value="${esc(this._query)}">
        <button id="new">New</button>
        <button class="flat" id="import">Import URL</button>
      </div>
      ${items.length ? `<div class="list">${items.map(tile).join("")}</div>` : `<p class="muted">No recipes</p>`}`;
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
    return `
      <div class="row"><button class="flat" id="back">← Back</button><strong>${r ? "Edit recipe" : "New recipe"}</strong></div>
      <label>Name</label><input id="f-name" style="width:100%" value="${esc(r?.name || "")}">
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
      search.addEventListener("input", (e) => {
        this._query = e.target.value;
        this._render();
      });
    }
    this.shadowRoot
      .querySelectorAll(".tile[data-id]")
      .forEach((tile) => tile.addEventListener("click", () => openRecipe(tile.dataset.id)));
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
    return this._adding ? `add:${this._adding.date}:${this._adding.slot}` : "browse";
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
    const rows = days
      .map((d) => {
        const ds = localDate(d);
        const cells = cols
          .map((slot) => {
            const evs = bySlot(ds, slot);
            const items = evs
              .map((ev) => `<span class="meal">${esc(label(ev, slot))}<a class="x" title="Remove" data-uid="${esc(ev.uid)}" data-rid="${esc(ev.recurrence_id || "")}">×</a></span>`)
              .join("");
            const adding = this._adding && this._adding.date === ds && this._adding.slot === slot;
            return `<td>${items}${adding ? this._addForm() : slot ? `<a class="add" data-date="${ds}" data-slot="${esc(slot)}">+</a>` : ""}</td>`;
          })
          .join("");
        return `<tr class="${ds === today ? "today" : ""}"><th>${d.toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</th>${cells}</tr>`;
      })
      .join("");
    const scrolled = this.shadowRoot.querySelector(".scroll")?.scrollLeft || 0;
    this._paint(`<style>${BASE_CSS}
      .scroll { overflow-x:auto; }
      table { border-collapse: collapse; width:100%; min-width: ${120 + cols.length * 120}px; }
      th, td { border-bottom:1px solid var(--divider-color); padding:6px; text-align:left; vertical-align: top; }
      thead th { color: var(--secondary-text-color); font-weight:500; font-size:.9em; }
      tbody th { white-space:nowrap; font-weight:500; }
      tr.today th { color: var(--primary-color); }
      .meal { display:inline-flex; gap:4px; align-items:center; background: var(--secondary-background-color); border-radius:12px; padding:2px 8px; margin:2px; }
      a { cursor:pointer; color: var(--primary-color); }
      a.x { color: var(--secondary-text-color); padding: 0 2px; }
      a.add { display:inline-block; padding:2px 8px; }
      .addform { display:flex; flex-direction:column; gap:4px; }
    </style>
    <ha-card>
      <div class="row"><h2 style="flex:1">${esc(this._config.title || "Meal plan")}</h2>
        <button class="flat" id="prev">‹</button><button class="flat" id="now">Today</button><button class="flat" id="next">›</button></div>
      ${this._message()}${this._loadError ? `<div class="error" role="alert">${esc(this._loadError)}</div>` : ""}
      <div class="scroll"><table>
        <thead><tr><th></th>${cols.map((s) => `<th>${esc(s || "Meals")}</th>`).join("")}</tr></thead>
        <tbody>${rows}</tbody>
      </table></div>
      ${slots.length ? "" : `<p class="muted">Set meal_slot_entity to add meals from this card.</p>`}
    </ha-card>`);
    // On a phone the table scrolls sideways, and a refresh shouldn't move it.
    if (scrolled) this.shadowRoot.querySelector(".scroll").scrollLeft = scrolled;
    this._bind();
  }
  _addForm() {
    const options = this._recipes.map((r) => `<option>${esc(r)}</option>`).join("");
    return `<div class="addform">
      <input id="a-name" list="recipes" placeholder="Recipe or meal name">
      <datalist id="recipes">${options}</datalist>
      <div class="row"><button id="a-save" ${this._busy ? "disabled" : ""}>Add</button><button class="flat" id="a-cancel">Cancel</button></div>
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
    this.shadowRoot.querySelectorAll("a.add").forEach((a) =>
      a.addEventListener("click", () => {
        this._adding = { date: a.dataset.date, slot: a.dataset.slot };
        this._render();
        this.shadowRoot.getElementById("a-name")?.focus();
      })
    );
    $("a-cancel")?.addEventListener("click", () => ((this._adding = null), this._render()));
    $("a-save")?.addEventListener("click", () => {
      const name = $("a-name").value.trim();
      if (!name) return;
      const { date, slot } = this._adding;
      const isRecipe = this._recipes.some((r) => r.toLowerCase() === name.toLowerCase());
      this._run(null, async () => {
        await this._service("plan_meal", { date, meal_slot: slot, ...(isRecipe ? { recipe: name } : { name }) });
        this._adding = null;
        mealsChanged(this);
      });
    });
    this.shadowRoot.querySelectorAll("a.x").forEach((a) =>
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
    this._paint(`<style>${BASE_CSS}
      ha-card { container-type: inline-size; }
      .grow { flex:1; min-width: 120px; }
      .filters, .filter-panel, .filter-group { display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
      .filters { margin:12px 0; }
      .filter-panel { gap:8px 16px; }
      #filters-toggle, .filter-name { display:none; }
      .chip { display:inline-flex; align-items:center; gap:6px; background:transparent; color:var(--primary-text-color); border:1px solid var(--divider-color); }
      .chip[aria-pressed="true"] { background:var(--secondary-background-color); border-color:var(--primary-color); font-weight:500; }
      .dot { width:10px; height:10px; border-radius:50%; background:var(--c, var(--primary-color)); flex:none; }
      .grid { display:grid; grid-template-columns:repeat(7, minmax(0,1fr)); gap:2px; }
      .wd { text-align:center; padding:4px 0; }
      .day { display:flex; flex-direction:column; align-items:stretch; gap:2px; min-height:84px; padding:4px; border-radius:8px; text-align:left;
        background:transparent; color:var(--primary-text-color); border:1px solid var(--divider-color); overflow:hidden; }
      .day.out { opacity:.5; }
      .day.today .num { color:var(--primary-color); font-weight:700; }
      .day[aria-pressed="true"] { border-color:var(--primary-color); box-shadow:inset 0 0 0 1px var(--primary-color); }
      .pills { display:flex; flex-direction:column; gap:2px; min-width:0; }
      .extra { font-size:.75em; }
      .pill { font-size:.75em; line-height:1.4; padding:0 4px; border-left:3px solid var(--c, var(--primary-color)); border-radius:3px;
        background:var(--secondary-background-color); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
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
        .pill { width:8px; height:8px; padding:0; border:0; border-radius:50%; background:var(--c, var(--primary-color)); font-size:0;
          pointer-events:none; /* too small to tap, so a tap chooses the day */ }
        .pills .extra { display:none; }
      }
    </style><ha-card>${this._headerHtml()}${this._message()}${error}${body}</ha-card>`);
    this._bind();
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
          return `<span class="pill" ${action} style="--c:${this._itemColor(it)}">${esc(this._itemTitle(it))}</span>`;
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
  _itemColor(item) {
    return item.meal ? "var(--warning-color, #ffa600)" : safeColor(item.members[0]?.color);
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
        return `<details class="item" id="${esc(this._itemId(item))}"><summary><span class="dot" style="--c:${this._itemColor(item)}"></span>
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
      return `<details class="item" id="${esc(this._itemId(item))}"><summary><span class="dot" style="--c:${this._itemColor(item)}"></span>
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
      <div class="row" style="margin-top:12px"><button type="submit" ${this._busy ? "disabled" : ""}>${this._busy ? busyLabel : label}</button></div>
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
    this._paint(`<style>${BASE_CSS}
      .tabs { margin-bottom: 8px; }
      .chip { background:transparent; color:var(--primary-text-color); border:1px solid var(--divider-color); }
      .chip[aria-pressed="true"] { background:var(--secondary-background-color); border-color:var(--primary-color); font-weight:500; }
      label { display:block; margin: 10px 0 4px; font-size:.9em; color: var(--secondary-text-color); }
      .wide { width:100%; }
    </style><ha-card><h2>${esc(this._config.title || "Add recipe")}</h2>${this._message()}${created}
      ${ready ? `${tabs}${this._formHtml(tab)}` : `<p class="muted">Loading…</p>`}</ha-card>`);
    this._bind();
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

// ── Visual editor ────────────────────────────────────────────────────────

const text = { text: {} };
const oneOf = (options) => ({ select: { mode: "dropdown", options: options.map(([value, label]) => ({ value, label })) } });
const pick = (hass, domain, key) => {
  const found = skylightEntities(hass, domain, key);
  // Without a match, at least keep to Skylight's entities of the right kind.
  return { entity: found.length ? { include_entities: found } : { filter: { domain, integration: "skylight" } } };
};
const daysUpTo = (max) => ({ number: { min: 1, max, step: 1, mode: "box" } });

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
      { name: "days", selector: daysUpTo(60) },
      { name: "people", selector: { select: { mode: "dropdown", multiple: true, custom_value: true, options: people } } },
      { name: "show_meals", selector: { boolean: {} } },
      { name: "meal_slots", selector: { select: { mode: "dropdown", multiple: true, custom_value: true, options: slots } } },
      { name: "recipes_path", selector: { navigation: {} } },
    ],
  },
  "skylight-recipe-card": {
    defaults: {},
    schema: (hass) => [
      { name: "entity", required: true, selector: pick(hass, "todo", "recipe_box") },
      { name: "meal_slot_entity", selector: pick(hass, "select", "meal_slot") },
      { name: "title", selector: text },
    ],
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
      { name: "days", selector: daysUpTo(14) },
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
      description: "Browse your recipes, each on its own page.",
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
  ].map((card) => ({ ...card, preview: true, getEntitySuggestion: suggestFor(card.type) }))
);
