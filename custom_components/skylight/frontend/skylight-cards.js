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
 * Both accept config_entry_id when several frames are set up.
 */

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

const BASE_CSS = `
  :host { display:block; }
  ha-card { padding: 12px 16px 16px; }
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
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._msg = null;
    this._busy = false;
  }
  setConfig(config) {
    if (!config || !config.entity) throw new Error("Set 'entity'");
    this._config = config;
    this._render();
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
      await fn();
      this._msg = label ? { ok: true, text: label } : null;
      // Edits don't always change the entity's state, so reload explicitly.
      if (this._load) await this._load();
    } catch (err) {
      this._msg = { ok: false, text: err?.message || String(err) };
    }
    this._busy = false;
    this._render();
  }
  _message() {
    if (!this._msg) return "";
    return `<div class="${this._msg.ok ? "ok" : "error"}">${esc(this._msg.text)}</div>`;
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
  static getStubConfig(hass) {
    const todo = Object.keys(hass.states).find((e) => e.startsWith("todo.") && e.endsWith("recipe_box"));
    const slot = Object.keys(hass.states).find((e) => e.startsWith("select.") && e.endsWith("meal_slot"));
    return { entity: todo || "todo.recipe_box", meal_slot_entity: slot };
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
      const res = await this._hass.callWS({ type: "todo/item/list", entity_id: this._config.entity });
      this._items = (res.items || []).map((i) => ({ id: i.uid, name: i.summary, description: i.description || "" }));
      this._items.sort((a, b) => a.name.localeCompare(b.name));
    } catch (err) {
      this._msg = { ok: false, text: `Couldn't load recipes: ${err.message || err}` };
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
    this.shadowRoot.innerHTML = `<style>${BASE_CSS}
      .list { list-style:none; margin:8px 0 0; padding:0; max-height: 420px; overflow:auto; }
      .list li { padding:10px 4px; border-bottom:1px solid var(--divider-color); cursor:pointer; }
      .list li:hover { background: var(--secondary-background-color); }
      ul.ing, ol.steps { padding-left: 20px; }
      .grow { flex:1; min-width: 140px; }
      label { display:block; margin: 10px 0 4px; font-size:.9em; color: var(--secondary-text-color); }
    </style><ha-card><h2>${title}</h2>${this._message()}${body}</ha-card>`;
    this._bind();
  }
  _listHtml() {
    const q = this._query.toLowerCase();
    const items = this._items.filter((i) => !q || i.name.toLowerCase().includes(q) || i.description.toLowerCase().includes(q));
    return `
      <div class="row">
        <input class="grow" id="search" placeholder="Search recipes or ingredients" value="${esc(this._query)}">
        <button id="new">New</button>
        <button class="flat" id="import">Import URL</button>
      </div>
      <ul class="list">${items.map((i) => `<li data-id="${esc(i.id)}">${esc(i.name)}</li>`).join("") || `<li class="muted">No recipes</li>`}</ul>`;
  }
  _viewHtml(r) {
    const p = parseRecipe(r.description);
    const slots = this._slots();
    const today = localDate(new Date());
    return `
      <div class="row"><button class="flat" id="back">← Back</button><strong class="grow">${esc(r.name)}</strong></div>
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
        const pos = e.target.selectionStart;
        this._render();
        const s = this.shadowRoot.getElementById("search");
        s.focus();
        s.setSelectionRange(pos, pos);
      });
    }
    this.shadowRoot.querySelectorAll(".list li[data-id]").forEach((li) =>
      li.addEventListener("click", () => {
        this._selected = li.dataset.id;
        this._mode = "view";
        this._msg = null;
        this._render();
      })
    );
    on("back", () => {
      this._mode = this._mode === "edit" ? "view" : "list";
      this._msg = null;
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
        this._mode = "list";
      });
    });
    on("plan", () => {
      const date = $("plan-date").value;
      const slot = $("plan-slot").value;
      this._run(`Planned for ${slot} on ${date}`, () =>
        this._service("plan_meal", { recipe: this._selected, date, meal_slot: slot })
      );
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
  }
  static getStubConfig(hass) {
    const find = (d, s) => Object.keys(hass.states).find((e) => e.startsWith(d) && e.endsWith(s));
    return {
      entity: find("calendar.", "meal_plan") || "calendar.meal_plan",
      recipe_entity: find("todo.", "recipe_box"),
      meal_slot_entity: find("select.", "meal_slot"),
    };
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
    const start = this._start();
    const end = new Date(start);
    end.setDate(end.getDate() + (this._config.days || 7));
    try {
      this._events = await this._hass.callApi(
        "GET",
        `calendars/${this._config.entity}?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`
      );
      if (this._config.recipe_entity) {
        const res = await this._hass.callWS({ type: "todo/item/list", entity_id: this._config.recipe_entity });
        this._recipes = (res.items || []).map((i) => i.summary).sort((a, b) => a.localeCompare(b));
      }
    } catch (err) {
      this._msg = { ok: false, text: `Couldn't load meals: ${err.message || err}` };
    }
    this._render();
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
    this.shadowRoot.innerHTML = `<style>${BASE_CSS}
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
      ${this._message()}
      <div class="scroll"><table>
        <thead><tr><th></th>${cols.map((s) => `<th>${esc(s || "Meals")}</th>`).join("")}</tr></thead>
        <tbody>${rows}</tbody>
      </table></div>
      ${slots.length ? "" : `<p class="muted">Set meal_slot_entity to add meals from this card.</p>`}
    </ha-card>`;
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
      });
    });
    this.shadowRoot.querySelectorAll("a.x").forEach((a) =>
      a.addEventListener("click", () => {
        const msg = { type: "calendar/event/delete", entity_id: this._config.entity, uid: a.dataset.uid };
        if (a.dataset.rid) msg.recurrence_id = a.dataset.rid;
        this._run(null, () => this._hass.callWS(msg));
      })
    );
  }
}

if (!customElements.get("skylight-recipe-card")) customElements.define("skylight-recipe-card", SkylightRecipeCard);
if (!customElements.get("skylight-meal-plan-card")) customElements.define("skylight-meal-plan-card", SkylightMealPlanCard);

window.customCards = window.customCards || [];
window.customCards.push(
  { type: "skylight-recipe-card", name: "Skylight recipes", description: "Browse, edit and plan Skylight recipes." },
  { type: "skylight-meal-plan-card", name: "Skylight meal plan", description: "Weekly Skylight meal plan." }
);
