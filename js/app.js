// User interface. All stored text is inserted with textContent, never innerHTML,
// so text that came from the API can never run as code.
import { openStore } from "./store.js";
import { syncAll } from "./sync.js";

const $ = (id) => document.getElementById(id);
const state = { type: "", q: "", selected: null };
const STAT_LABELS = { hp: "HP", attack: "Attack", defense: "Defense", "special-attack": "Sp. Atk", "special-defense": "Sp. Def", speed: "Speed" };
const store = openStore();

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function avatar(p, cls) {
  const letter = () => el("div", "avatar", p.name.charAt(0).toUpperCase());
  if (!p.sprite_url) return letter();
  const img = el("img", cls || "avatar");
  img.alt = "";
  img.src = p.sprite_url;
  img.addEventListener("error", () => img.replaceWith(letter()));
  return img;
}

function chips(types) {
  const box = el("div", "chips");
  types.forEach((t) => box.append(el("span", "chip type-" + t.replace(/[^a-z0-9-]/g, ""), t)));
  return box;
}

function banner(message, isError) {
  const b = $("banner");
  b.textContent = message;
  b.className = "banner" + (isError ? " error" : "");
  b.hidden = false;
}

async function loadStatus() {
  const s = await store.status();
  $("status").textContent = s.last_sync
    ? `${s.pokemon} Pokémon stored on this device. Last sync: ${new Date(s.last_sync).toLocaleString()}`
    : "Nothing stored yet. Press the sync button to load the Pokémon.";
}

async function loadTypes() {
  const select = $("type");
  const types = await store.typesSummary();
  select.replaceChildren(new Option("All types", ""));
  types.forEach((t) => select.add(new Option(`${t.type} (${t.count})`, t.type)));
  select.value = types.some((t) => t.type === state.type) ? state.type : "";
  state.type = select.value;
}

async function loadList() {
  const list = await store.list({ type: state.type, q: state.q });
  const grid = $("grid");
  grid.replaceChildren();
  if (!list.length) {
    grid.append(el("p", "empty", "No Pokémon to show."));
    return;
  }
  list.forEach((p) => {
    const card = el("button", "card" + (p.id === state.selected ? " active" : ""));
    card.type = "button";
    card.append(avatar(p), el("div", "num", "#" + String(p.id).padStart(3, "0")), el("div", "name", p.name), chips(p.types));
    card.addEventListener("click", () => showPokemon(p.id));
    grid.append(card);
  });
}

async function showPokemon(id) {
  state.selected = id;
  const p = await store.get(id);
  if (!p) return;
  const body = $("detail-body");
  body.replaceChildren();
  if (p.sprite_url) body.append(avatar(p, "hero"));
  body.append(
    el("h2", "", p.name),
    el("p", "meta", `#${String(p.id).padStart(3, "0")} · ${p.height_m} m · ${p.weight_kg} kg · base exp ${p.base_experience ?? "?"}`),
    chips(p.types),
    el("h3", "", "Abilities")
  );
  p.abilities.forEach((a) => {
    const row = el("div", "ability");
    row.append(el("span", "", a.name.replace(/-/g, " ")));
    if (a.is_hidden) row.append(el("small", "", "hidden"));
    body.append(row);
  });
  body.append(el("h3", "", "Base stats"));
  p.stats.forEach((s) => {
    const row = el("div", "stat");
    const fill = el("span", "fill");
    fill.style.width = Math.min(100, Math.round((s.value / 255) * 100)) + "%";
    const bar = el("div", "bar");
    bar.append(fill);
    row.append(el("span", "", STAT_LABELS[s.name] || s.name), el("span", "", String(s.value)), bar);
    body.append(row);
  });
  $("detail").hidden = false;
  loadList();
}

async function runSync() {
  const button = $("sync");
  button.disabled = true;
  button.textContent = "Syncing...";
  try {
    const r = await syncAll({
      store,
      onProgress: (done, total) => { button.textContent = `Syncing ${done}/${total}...`; },
    });
    banner(`Sync finished: ${r.saved} saved, ${r.cached} already stored, ${r.skipped} skipped out of ${r.received} received.`, false);
  } catch (e) {
    banner("Sync failed: " + e.message + " (showing the data already stored)", true);
  } finally {
    button.disabled = false;
    button.textContent = "Sync from pokeapi.co";
  }
  await refresh();
}

async function refresh() {
  await loadStatus();
  await loadTypes();
  await loadList();
}

let timer;
$("search").addEventListener("input", (e) => {
  clearTimeout(timer);
  timer = setTimeout(() => { state.q = e.target.value.trim(); loadList(); }, 200);
});
$("type").addEventListener("change", (e) => { state.type = e.target.value; loadList(); });
$("sync").addEventListener("click", runSync);
$("close").addEventListener("click", () => { $("detail").hidden = true; state.selected = null; loadList(); });

refresh().catch((e) => banner("Could not open the local database: " + e.message, true));
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
