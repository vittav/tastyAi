// TastyAI web app: a page over the chat API (src/tastyai/server). The conversation is the
// source of truth: every button sends a real chat message in the chat's language.
"use strict";

// ------------------------------------------------------------------ messages the buttons send

const SAY = {
  en: {
    choose: (n, t) => (n ? `I'll take option ${n}: ${t}` : `I'll take ${t}`),
    details: (n, t) => `Show me the details of option ${n}: ${t}`,
    compare: (a, b) => `Compare options ${a} and ${b}`,
    nutrition: () => "Show me the nutrition information of these recipes",
  },
  es: {
    choose: (n, t) => (n ? `Me quedo con la opción ${n}: ${t}` : `Me quedo con ${t}`),
    details: (n, t) => `Muéstrame los detalles de la opción ${n}: ${t}`,
    compare: (a, b) => `Compara las opciones ${a} y ${b}`,
    nutrition: () => "Muéstrame la información nutricional de estas recetas",
  },
  pt: {
    choose: (n, t) => (n ? `Fico com a opção ${n}: ${t}` : `Fico com ${t}`),
    details: (n, t) => `Mostre os detalhes da opção ${n}: ${t}`,
    compare: (a, b) => `Compare as opções ${a} e ${b}`,
    nutrition: () => "Mostre a informação nutricional dessas receitas",
  },
  fr: {
    choose: (n, t) => (n ? `Je prends l'option ${n} : ${t}` : `Je prends ${t}`),
    details: (n, t) => `Montre-moi les détails de l'option ${n} : ${t}`,
    compare: (a, b) => `Compare les options ${a} et ${b}`,
    nutrition: () => "Montre-moi les informations nutritionnelles de ces recettes",
  },
  it: {
    choose: (n, t) => (n ? `Prendo l'opzione ${n}: ${t}` : `Prendo ${t}`),
    details: (n, t) => `Mostrami i dettagli dell'opzione ${n}: ${t}`,
    compare: (a, b) => `Confronta le opzioni ${a} e ${b}`,
    nutrition: () => "Mostrami le informazioni nutrizionali di queste ricette",
  },
  de: {
    choose: (n, t) => (n ? `Ich nehme Option ${n}: ${t}` : `Ich nehme ${t}`),
    details: (n, t) => `Zeig mir die Details zu Option ${n}: ${t}`,
    compare: (a, b) => `Vergleiche die Optionen ${a} und ${b}`,
    nutrition: () => "Zeig mir die Nährwertinformationen dieser Rezepte",
  },
};
const say = () => SAY[S.lang] || SAY.en;

const WAITING = "Looking through the recipe box…";
const WAITING_IMAGE = "Preparing your recipe and its image… this takes a few seconds";

// ------------------------------------------------------------------ state

const S = {
  name: null,        // as typed
  user: null,        // as the API keys it
  thread: null,
  lang: "en",
  busy: false,
  gen: 0,            // bumps on every switch: late replies of another chat are dropped
  options: [],       // the latest options, numbered as the chat numbers them
  comparisonEl: null,
  picked: [],
  profileBits: [],
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const thread = () => $("#thread");

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

function md(text) {
  const html = esc(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\n]+)\*(?=[^*\w]|$)/g, "$1<em>$2</em>");
  return html.split(/\n{2,}/).map((p) => `<p>${p.replace(/\n/g, "<br>")}</p>`).join("");
}

function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

// ------------------------------------------------------------------ labels

const DIETS = { vegetarian: "Vegetarian", vegan: "Vegan", gluten_free: "Gluten-free",
                dairy_free: "Dairy-free" };
const dietLabel = (d) => DIETS[d] || (d.charAt(0).toUpperCase() + d.slice(1)).replace(/_/g, "-");
const carbLabel = (level) => (level ? `${level.charAt(0).toUpperCase()}${level.slice(1)} carb` : "");
const grams = (g) => (g === null || g === undefined ? null : `${Math.round(g)} g`);
const minutes = (m, estimated) => `${estimated ? "~" : ""}${m} min`;
const dietTags = (tags) => (tags || []).map((d) => `<span class="diet-tag">${esc(dietLabel(d))}</span>`).join("");
const now = () => new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

function carbBadge(level, g, extraClass = "") {
  if (!level) return "";
  const text = grams(g) ? `${carbLabel(level)} · ${grams(g)}` : carbLabel(level);
  return `<span class="badge ${extraClass} carb-${esc(level)}">${esc(text)}</span>`;
}

// ------------------------------------------------------------------ names in the browser

const NAMES_KEY = "tastyai.names";
const userKey = (name) => name.trim().toLowerCase();
const threadKey = (user) => `tastyai.thread.${user}`;

function savedNames() {
  try {
    return JSON.parse(localStorage.getItem(NAMES_KEY)) || [];
  } catch {
    return [];
  }
}

function saveNames(names) {
  localStorage.setItem(NAMES_KEY, JSON.stringify(names));
}

function rememberName(name) {
  const rest = savedNames().filter((n) => userKey(n) !== userKey(name));
  saveNames([name, ...rest]);
}

function removeName(name) {
  saveNames(savedNames().filter((n) => userKey(n) !== userKey(name)));
  localStorage.removeItem(threadKey(userKey(name)));
  renderSavedNames();
}

function renderSavedNames() {
  const names = savedNames();
  $("#saved-names").hidden = names.length === 0;
  const list = $("#saved-list");
  list.innerHTML = "";
  for (const name of names) {
    const item = el(`<li class="saved-name">
      <button type="button" class="pick">${esc(name)}</button>
      <button type="button" class="remove" aria-label="Remove ${esc(name)}" title="Remove">×</button>
    </li>`);
    $(".pick", item).addEventListener("click", () => startAs(name));
    $(".remove", item).addEventListener("click", () => removeName(name));
    list.append(item);
  }
}

function showNameScreen() {
  S.gen += 1;
  setBusy(false);
  closeDrawer();
  $("#chat-screen").hidden = true;
  $("#name-screen").hidden = false;
  for (const id of ["#remembered-pill", "#new-chat", "#switch-user"]) $(id).hidden = true;
  renderSavedNames();
  $("#name-input").value = "";
  $("#name-input").focus();
}

async function startAs(name) {
  name = name.trim();
  if (!name) return;
  rememberName(name);
  S.gen += 1;
  const gen = S.gen;
  Object.assign(S, { name, user: userKey(name), thread: null, lang: "en", options: [],
                     comparisonEl: null, picked: [], profileBits: [] });
  setBusy(false);
  closeDrawer();
  thread().innerHTML = "";
  $("#name-screen").hidden = true;
  $("#chat-screen").hidden = false;
  for (const id of ["#remembered-pill", "#new-chat", "#switch-user"]) $(id).hidden = false;
  renderPill();
  loadProfile(gen);

  const saved = localStorage.getItem(threadKey(S.user));
  if (saved) await resume(saved, gen);
  if (gen === S.gen && !thread().children.length) greet();
  $("#composer-input").focus();
}

function newChat() {
  if (!S.user) return;
  localStorage.removeItem(threadKey(S.user));
  S.gen += 1;
  Object.assign(S, { thread: null, options: [], comparisonEl: null, picked: [] });
  setBusy(false);
  closeDrawer();
  thread().innerHTML = "";
  greet();
  $("#composer-input").focus();
}

function greet() {
  thread().append(el(`<div class="greeting-wrap fade-up">
    <p class="greeting">What would you like to eat, ${esc(S.name)}?</p>
    <p class="greeting-sub">Describe a meal in any language: a craving, a time limit, what's in your fridge.</p>
  </div>`));
}

// ------------------------------------------------------------------ remembered pill

function renderPill() {
  $("#remembered-pill").textContent = [S.name, ...S.profileBits].join(" · ");
}

function setProfileBits(profile) {
  if (!profile) return;
  const bits = [];
  if (profile.diet) bits.push(dietLabel(profile.diet));
  const carbs = profile.carb_level || profile.carb_preference;
  if (carbs) bits.push(carbLabel(carbs));
  S.profileBits = bits;
  renderPill();
}

async function loadProfile(gen) {
  try {
    const response = await fetch(`/api/profile/${encodeURIComponent(S.user)}`);
    if (!response.ok || gen !== S.gen) return;
    setProfileBits((await response.json()).profile);
  } catch {
    /* the pill keeps the name */
  }
}

// ------------------------------------------------------------------ resume a chat

async function resume(threadId, gen) {
  let data;
  try {
    const response = await fetch(`/api/threads/${encodeURIComponent(threadId)}`);
    if (response.status === 404) {
      localStorage.removeItem(threadKey(S.user));
      return;
    }
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    data = await response.json();
  } catch (error) {
    if (gen === S.gen) addNote(`Couldn't load your last chat (${error.message}).`);
    return;
  }
  if (gen !== S.gen) return;
  S.thread = data.thread_id;
  S.lang = data.language || "en";
  let last = null;
  for (const m of data.messages) {
    if (m.role === "user") addUser(m.text);
    else last = addAssistant(m.text);
  }
  if (last) {
    if (data.options && data.options.length) showOptions(last, data.options);
    if (data.comparison) showComparison(last, data.comparison);
    if (data.recipe) {
      const recipe = data.recipe;
      const open = el(`<button type="button" class="link-btn open-card">Open the recipe card: ${esc(recipe.title)}</button>`);
      open.addEventListener("click", () => openCard(recipe));
      $(".msg-foot", last).append(open);
    }
  }
  refreshButtons();
  scrollDown();
}

// ------------------------------------------------------------------ messages

function addUser(text) {
  const node = el(`<div class="msg user fade-up"><div class="bubble"></div></div>`);
  $(".bubble", node).textContent = text;
  thread().append(node);
  return node;
}

function addAssistant(text, { error = false } = {}) {
  const node = el(`<div class="msg assistant fade-up">
    <div class="text${error ? " error" : ""}">${md(text)}</div>
    <div class="msg-foot"></div>
  </div>`);
  thread().append(node);
  return node;
}

function addNote(text) {
  return addAssistant(text, { error: true });
}

function scrollDown() {
  const viewport = $("#viewport");
  viewport.scrollTop = viewport.scrollHeight;
}

function setBusy(on, image = false) {
  S.busy = on;
  $("#composer-input").disabled = on;
  $("#send").disabled = on;
  $("#waiting").hidden = !on;
  $("#waiting-text").textContent = image ? WAITING_IMAGE : WAITING;
  refreshButtons();
  if (on) scrollDown();
}

function refreshButtons() {
  for (const button of $$(".action")) {
    button.disabled = S.busy || !!button.closest(".stale");
  }
}

async function send(text, { image = false } = {}) {
  text = (text || "").trim();
  if (!text || S.busy || !S.user) return;
  $(".greeting-wrap")?.remove();
  addUser(text);
  setBusy(true, image);
  const gen = S.gen;
  try {
    const body = { user: S.name, message: text };
    if (S.thread) body.thread_id = S.thread;
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    if (gen !== S.gen) return;
    if (response.status === 403) {
      localStorage.removeItem(threadKey(S.user));
      S.thread = null;
      addNote("That chat belongs to another name, so I started a new one. Please send it again.");
      return;
    }
    if (!response.ok) {
      addNote(`The server didn't take that message (HTTP ${response.status}).`);
      return;
    }
    showTurn(await response.json());
  } catch (error) {
    if (gen === S.gen) addNote(`Couldn't reach the TastyAI server (${error.message}).`);
  } finally {
    if (gen === S.gen) {
      setBusy(false);
      scrollDown();
      $("#composer-input").focus();
    }
  }
}

function showTurn(data) {
  S.thread = data.thread_id;
  S.lang = data.language || S.lang;
  localStorage.setItem(threadKey(S.user), data.thread_id);
  if (data.remembered) setProfileBits(data.remembered);

  const node = addAssistant(data.reply, { error: !!data.metrics?.error });
  if (data.options) showOptions(node, data.options);
  if (data.comparison) showComparison(node, data.comparison);
  if (data.details) openDetails(data.details);
  if (data.recipe) openCard(data.recipe);

  const foot = $(".msg-foot", node);
  foot.innerHTML = `<span>${esc(now())}</span><span aria-hidden="true">·</span>`;
  const link = el(`<button type="button" class="trace-link">trace</button>`);
  link.addEventListener("click", () => openTrace(data.metrics, data.language));
  foot.append(link);
}

// ------------------------------------------------------------------ option strips

function optionNumber(id) {
  const i = S.options.findIndex((o) => o.id === id);
  return i < 0 ? null : i + 1;
}

function showOptions(node, options) {
  for (const group of $$(".strips")) group.classList.add("stale");
  S.options = options;
  S.picked = [];
  const group = el(`<div class="strips"></div>`);
  options.forEach((o, i) => group.append(strip(o, i + 1)));
  $(".msg-foot", node).before(group);
  refreshButtons();
}

function strip(o, n) {
  const listed = [...(o.used_ingredients || []), ...(o.missing_ingredients || [])];
  const uses = listed.length
    ? `<div class="uses">Uses <strong>${esc(o.used_ingredients.join(", ") || "none")}</strong>
         (${o.used_ingredients.length}/${listed.length})${o.missing_ingredients.length
           ? ` · <span class="missing">not ${esc(o.missing_ingredients.join(", "))}</span>` : ""}</div>`
    : "";
  const node = el(`<article class="strip carb-${esc(o.carb_level)}" data-id="${o.id}">
    <div class="strip-main">
      <h3 class="strip-title">${esc(o.title)}</h3>
      <div class="strip-meta">
        <span class="strip-time">${esc(minutes(o.total_time_min))}</span>
        <span aria-hidden="true">·</span>
        ${carbBadge(o.carb_level, o.carbs_g, "carb-badge")}
        ${dietTags(o.diet_tags)}
      </div>
      ${uses}
    </div>
    <div class="strip-actions">
      <button type="button" class="action btn-details">View details</button>
      <button type="button" class="action btn-compare">Compare</button>
      <button type="button" class="action btn-choose">Choose this →</button>
    </div>
  </article>`);
  $(".btn-details", node).addEventListener("click", () => send(say().details(n, o.title)));
  $(".btn-choose", node).addEventListener("click", () => send(say().choose(n, o.title), { image: true }));
  $(".btn-compare", node).addEventListener("click", () => pick(node, n));
  return node;
}

function pick(node, n) {
  const group = node.closest(".strips");
  if (S.picked.includes(n)) {
    S.picked = S.picked.filter((p) => p !== n);
    node.classList.remove("picked");
  } else {
    S.picked.push(n);
    node.classList.add("picked");
  }
  if (S.picked.length === 2) {
    const [a, b] = [...S.picked].sort((x, y) => x - y);
    S.picked = [];
    $$(".strip.picked", group).forEach((s) => s.classList.remove("picked"));
    group.classList.remove("picking");
    send(say().compare(a, b));
    return;
  }
  group.classList.toggle("picking", S.picked.length === 1);
  group.dataset.hint = "Pick one more recipe to compare it with.";
}

// ------------------------------------------------------------------ comparison

function nutritionGrid(n) {
  if (n.calories_kcal === null || n.calories_kcal === undefined) {
    return `<div class="nutrition unavailable">Not available</div>`; // never "0 kcal"
  }
  const cell = (value, label) => `<div><div class="n-value">${esc(value)}</div><div class="n-label">${label}</div></div>`;
  return `<div class="nutrition">
    ${cell(Math.round(n.calories_kcal), "kcal")}
    ${cell(grams(n.protein_g), "Protein")}
    ${cell(grams(n.carbs_g), "Carbs")}
    ${cell(grams(n.fat_g), "Fat")}
  </div>`;
}

function compareColumn(r) {
  const n = optionNumber(r.id);
  const label = n ? `Option ${n}` : "Recipe";
  if (r.status) {
    return `<div class="compare-col"><div class="col-label">${label}</div>
      <h4 class="col-title">${esc(r.title || `Recipe ${r.id}`)}</h4><p>${esc(r.status)}</p></div>`;
  }
  const tone = { low: "olive", medium: "apricot", high: "cocoa" }[r.carb_level] || "";
  const level = r.carb_level ? r.carb_level.charAt(0).toUpperCase() + r.carb_level.slice(1) : "?";
  const uses = r.ingredients_used
    ? `<div class="col-uses">Your ingredients: <strong>${esc(r.ingredients_used.join(", ") || "none")}</strong></div>`
    : "";
  return `<div class="compare-col">
    <div class="col-label">${label}</div>
    <h4 class="col-title">${esc(r.title)}</h4>
    <div class="facts">
      <div class="fact fact-time"><div class="value apricot">${esc(minutes(r.total_time_min))}</div><div class="label">Total time</div></div>
      <div class="fact fact-carbs"><div class="value ${tone}">${esc(level)}</div><div class="label">${esc(grams(r.carbs_g) || "?")} carbs</div></div>
      <div class="fact fact-ingredients"><div class="value">${esc(r.n_ingredients)}</div><div class="label">Ingredients</div></div>
      <div class="fact fact-steps"><div class="value">${esc(r.n_steps)}</div><div class="label">Steps</div></div>
    </div>
    <div class="col-tags">${dietTags(r.diet_tags)}</div>
    ${uses}
    ${r.nutrition ? nutritionGrid(r.nutrition) : ""}
  </div>`;
}

function fillComparison(view, comparison) {
  const rows = comparison.recipes || [];
  const withNutrition = rows.some((r) => r.nutrition);
  view.dataset.ids = rows.map((r) => r.id).join(",");
  view.style.setProperty("--cols", Math.max(rows.length, 1));
  view.innerHTML = `<div class="compare-grid">${rows.map(compareColumn).join("")}</div>
    <div class="compare-foot">
      <span class="estimate-label">${withNutrition
        ? "Nutrition: Estimated per serving, not measured" : "Carbs per serving from the recipe"}</span>
      ${withNutrition ? "" : `<button type="button" class="action show-nutrition">Show nutrition</button>`}
    </div>`;
  $(".show-nutrition", view)?.addEventListener("click", () => send(say().nutrition()));
  refreshButtons();
}

function showComparison(node, comparison) {
  const ids = (comparison.recipes || []).map((r) => r.id).join(",");
  const hasNutrition = (comparison.recipes || []).some((r) => r.nutrition);
  if (hasNutrition && S.comparisonEl && S.comparisonEl.dataset.ids === ids) {
    fillComparison(S.comparisonEl, comparison); // nutrition joins the view it was asked from
    return;
  }
  if (S.comparisonEl) S.comparisonEl.classList.add("stale");
  const view = el(`<div class="comparison"></div>`);
  fillComparison(view, comparison);
  $(".msg-foot", node).before(view);
  S.comparisonEl = view;
  refreshButtons();
}

// ------------------------------------------------------------------ drawer

function closeDrawer() {
  const drawer = $("#drawer");
  drawer.hidden = true;
  drawer.innerHTML = "";
}

function showDrawer(html, wire) {
  const drawer = $("#drawer");
  drawer.innerHTML = html;
  drawer.hidden = false;
  drawer.scrollTop = 0;
  // replay the slide-in
  drawer.style.animation = "none";
  void drawer.offsetWidth;
  drawer.style.animation = "";
  $(".close-drawer", drawer).addEventListener("click", closeDrawer);
  wire?.(drawer);
  refreshButtons();
}

function openDetails(r) {
  const meta = [
    `<span>Total: <strong>${esc(minutes(r.total_time_min, r.time_is_estimated))}</strong></span>`,
    carbBadge(r.carb_level, r.carbs_g),
    dietTags(r.diet_tags),
  ].join(" ");
  showDrawer(`<div class="details">
    <div class="drawer-head"><span class="drawer-label">Recipe details</span>
      <button type="button" class="close-drawer">Close ✕</button></div>
    <h2>${esc(r.title)}</h2>
    <div class="meta">${meta}</div>
    <h3>Ingredients</h3>
    <ul class="ingredients">${r.ingredients.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>
    <h3>Preparation steps</h3>
    <ol class="steps">${r.steps.map((s) => `<li><span>${esc(s)}</span></li>`).join("")}</ol>
    <button type="button" class="action choose-recipe">Choose this recipe</button>
  </div>`, (drawer) => {
    $(".choose-recipe", drawer).addEventListener("click", () => {
      const n = optionNumber(r.id);
      const title = n ? S.options[n - 1].title : r.title;
      send(say().choose(n, title), { image: true });
    });
  });
}

function openCard(r) {
  const image = r.image_url
    ? `<img src="${esc(r.image_url)}" alt="${esc(r.title)}" />`
    : `<span class="no-image">${esc(r.image_error ? "No image this time." : "")}</span>`;
  const tags = [
    dietTags(r.diet_tags),
    carbBadge(r.carb_level, r.carbs_g),
    `<span class="badge plain">${esc(minutes(r.total_time_min, r.time_is_estimated))}</span>`,
  ].join("");
  showDrawer(`<div class="recipe-card"><div class="card-inner">
    <div class="drawer-head"><span class="drawer-label">Chosen recipe</span>
      <button type="button" class="close-drawer">Close ✕</button></div>
    <div class="dish">${image}</div>
    <h2 class="card-title">${esc(r.title)}</h2>
    <p class="description">${esc(r.description)}</p>
    <div class="tags">${tags}</div>
    <hr />
    <h3>Ingredients</h3>
    <div class="ingredients">${r.ingredients.map((i) => `<label><input type="checkbox" /><span>${esc(i)}</span></label>`).join("")}</div>
    <h3>Steps</h3>
    <ol class="steps">${r.steps.map((s) => `<li><span>${esc(s)}</span></li>`).join("")}</ol>
    <div class="card-nutrition">
      <span class="estimate-label">Estimated per serving</span>
      ${nutritionGrid(r.nutrition)}
    </div>
  </div></div>`, (drawer) => {
    const img = $(".dish img", drawer);
    img?.addEventListener("error", () => img.replaceWith(el(`<span class="no-image">The image couldn't load.</span>`)));
  });
}

// ------------------------------------------------------------------ trace panel

function openTrace(m, language) {
  const tokens = m.tokens || {};
  const rows = [
    ["intent", m.intent || "—"],
    ["language", language || "—"],
    ["latency", `${m.latency_ms} ms`],
    ["tokens", `${tokens.total} (${tokens.input} in · ${tokens.output} out)`],
    ["cost", `$${Number(m.cost_usd || 0).toFixed(6)}`],
    ["trace id", m.trace_id || "—"],
  ];
  if (m.error) rows.push(["error", m.error]);
  $("#trace-body").innerHTML = `<dl>${rows.map(([k, v]) =>
    `<dt>${esc(k)}</dt><dd${k === "error" ? ' class="err"' : ""}>${esc(v)}</dd>`).join("")}</dl>
    ${m.trace_url
      ? `<a href="${esc(m.trace_url)}" target="_blank" rel="noopener">Open the trace in Langfuse ↗</a>`
      : `<div class="no-link">No Langfuse trace for this turn (tracing is off).</div>`}`;
  $("#trace-backdrop").hidden = false;
  $("#trace-panel").hidden = false;
}

function closeTrace() {
  $("#trace-backdrop").hidden = true;
  $("#trace-panel").hidden = true;
}

// ------------------------------------------------------------------ wiring

document.addEventListener("DOMContentLoaded", () => {
  $("#name-form").addEventListener("submit", (event) => {
    event.preventDefault();
    startAs($("#name-input").value);
  });
  $("#composer").addEventListener("submit", (event) => {
    event.preventDefault();
    const input = $("#composer-input");
    const text = input.value;
    if (!text.trim() || S.busy) return;
    input.value = "";
    send(text);
  });
  $("#switch-user").addEventListener("click", showNameScreen);
  $("#brand").addEventListener("click", showNameScreen);
  $("#new-chat").addEventListener("click", newChat);
  $("#trace-close").addEventListener("click", closeTrace);
  $("#trace-backdrop").addEventListener("click", (event) => {
    if (event.target.id === "trace-backdrop") closeTrace();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeTrace();
  });
  showNameScreen();
});
