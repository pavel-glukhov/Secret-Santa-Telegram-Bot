"use strict";
// The admin panel (Telegram Mini App). Every value from the API is put into
// the page as text (textContent), never as HTML.

const tg = window.Telegram && window.Telegram.WebApp;
// an older Telegram has the methods of the popups, but they throw
const hasPopups = Boolean(tg && tg.isVersionAtLeast && tg.isVersionAtLeast("6.2"));
const MAX_LENGTH = 4096;
// the server gives this many users, rooms or donations at once (LIMIT in admin_search.py)
const PAGE_SIZE = 30;

// TEXTS, the texts in every language, comes from /admin/texts.js (admin_app/texts/*.json)
const LANGUAGE_OF = { en: "eng", eng: "eng", ru: "ru", uk: "uk", kk: "kaz", kaz: "kaz" };

let texts = TEXTS[LANGUAGE_OF[(tg && tg.initDataUnsafe && tg.initDataUnsafe.user || {}).language_code] || "eng"];
let pollTimer = null;

function t(key, values) {
  let text = texts[key] || TEXTS.eng[key] || key;
  for (const [name, value] of Object.entries(values || {})) text = text.split(`{${name}}`).join(String(value));
  return text;
}

function el(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (name === "className") node.className = value;
    else node.setAttribute(name, value);
  }
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function applyTexts() {
  document.querySelectorAll("[data-t]").forEach((node) => { node.textContent = t(node.dataset.t); });
  document.querySelectorAll("[data-tp]").forEach((node) => { node.placeholder = t(node.dataset.tp); });
  document.title = t("title");
}

class ApiError extends Error {
  constructor(status, detail) { super(detail); this.status = status; this.detail = detail; }
}

async function api(path, options = {}) {
  let response;
  try {
    response = await fetch(`/admin/api/${path}`, {
      ...options,
      headers: { "X-Telegram-Init-Data": tg ? tg.initData : "", "Content-Type": "application/json" },
    });
  } catch (e) {
    throw new ApiError(0, "network");
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new ApiError(response.status, body.detail);
  return body;
}

function fatal(error) {
  const key = error.status === 401 ? "err_auth" : error.status === 403 ? "err_forbidden" : "err_network";
  document.querySelector("nav").hidden = true;
  document.querySelectorAll("section").forEach((s) => { s.hidden = true; });
  const box = document.getElementById("fatal");
  box.textContent = t(key);
  box.hidden = false;
}

function alertText(text) {
  if (hasPopups) tg.showAlert(text); else window.alert(text);
}

function formatDate(iso, withTime) {
  if (!iso) return "";
  const date = new Date(iso);
  const options = withTime
    ? { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }
    : { day: "2-digit", month: "2-digit", year: "numeric" };
  return date.toLocaleString(undefined, options);
}

// --- overview -------------------------------------------------------------

function tile(value, label, sub) {
  return el("div", { className: "tile" }, el("div", { className: "value" }, value),
    el("div", { className: "label" }, label), sub ? el("div", { className: "sub muted" }, sub) : null);
}

function row(label, value) {
  return el("div", { className: "row" }, el("span", { className: "muted" }, label), el("span", {}, value));
}

async function loadOverview() {
  const data = await api("overview");
  if (data.admin.language && TEXTS[LANGUAGE_OF[data.admin.language]]) {
    texts = TEXTS[LANGUAGE_OF[data.admin.language]];
    applyTexts();
  }
  const s = data.stats, st = data.status;
  document.getElementById("version").textContent = `v ${st.version}`;
  document.getElementById("tiles").replaceChildren(
    tile(s.users, t("users"), `${t("active")} ${s.active} · ${t("new_users")} ${s.new_users}`),
    tile(s.rooms, t("rooms"), `${t("open_rooms")} ${s.open_rooms} · ${t("drawn_rooms")} ${s.drawn_rooms}`),
    tile(st.draws, t("scheduled")),
    tile(s.players, t("players"), `${t("sent")} ${s.sent} · ${t("received")} ${s.received}`),
    tile(`⭐ ${s.stars}`, t("stars"), `${t("payments")} ${s.donations}`),
  );
  document.getElementById("status").replaceChildren(
    row("PostgreSQL", st.database), row("Redis", st.redis), row(t("instance"), st.lock),
    row(t("uptime"), st.uptime), row(t("jobs"), t("jobs_value", st)),
    row(t("broadcast"), st.broadcast), row(t("waiting"), st.waiting),
  );
  document.getElementById("next-draws").textContent = st.next_draws.split("\n").map((l) => l.trim()).join("\n");
  showBroadcast(data.broadcast);
}

// --- charts -----------------------------------------------------------------

const SVG = "http://www.w3.org/2000/svg";

function svg(tag, attributes, ...children) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

// a calendar day of the server, whatever the timezone of this device
function dayLabel(iso) {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { day: "2-digit", month: "2-digit" });
}

// One column a day; the total in the head, a day's number on touch, hover or focus.
function columnChart(title, days, key) {
  const width = 360, height = 84, slot = width / days.length;
  const thick = Math.min(24, slot - 2);
  const highest = Math.max(1, ...days.map((d) => d[key]));
  const tip = el("div", { className: "tip" });
  tip.hidden = true;
  const plot = svg("svg", { viewBox: `0 0 ${width} ${height}`, preserveAspectRatio: "none", role: "img", "aria-label": title });
  days.forEach((d, i) => {
    const x = i * slot + (slot - thick) / 2, tall = (d[key] / highest) * (height - 4);
    const round = Math.min(4, thick / 2, tall);
    const column = svg("g", { tabindex: "0", "aria-label": `${dayLabel(d.date)}: ${d[key]}` },
      svg("rect", { class: "hit", x: i * slot, y: 0, width: slot, height }));
    if (d[key]) {
      column.append(svg("path", { class: "bar-mark", d: `M${x} ${height}V${height - tall + round}` +
        `Q${x} ${height - tall} ${x + round} ${height - tall}H${x + thick - round}` +
        `Q${x + thick} ${height - tall} ${x + thick} ${height - tall + round}V${height}Z` }));
    }
    const show = () => {
      tip.textContent = `${dayLabel(d.date)}: ${d[key]}`;
      tip.style.left = `${Math.min(88, Math.max(12, (100 * (i + 0.5)) / days.length))}%`;
      tip.hidden = false;
    };
    column.addEventListener("pointerenter", show);
    column.addEventListener("focus", show);
    column.addEventListener("pointerleave", () => { tip.hidden = true; });
    column.addEventListener("blur", () => { tip.hidden = true; });
    plot.append(column);
  });
  plot.append(svg("line", { x1: 0, x2: width, y1: height, y2: height, "vector-effect": "non-scaling-stroke" }));
  return el("div", { className: "card" },
    el("div", { className: "chart-head" }, el("h2", {}, `${title} · ${t("last_days", { n: days.length })}`),
      el("b", {}, days.reduce((sum, d) => sum + d[key], 0))),
    el("div", { className: "chart" }, plot, tip),
    el("div", { className: "chart-axis" }, el("span", {}, dayLabel(days[0].date)),
      el("span", {}, dayLabel(days[days.length - 1].date))));
}

async function loadCharts() {
  const days = await api("charts?days=30");
  const series = [["users", t("chart_users")], ["rooms", t("chart_rooms")], ["draws", t("chart_draws")]];
  const table = el("table", {},
    el("tr", {}, el("th", {}, t("day")), ...series.map(([, title]) => el("th", {}, title))),
    ...[...days].reverse().map((d) => el("tr", {}, el("td", {}, dayLabel(d.date)),
      ...series.map(([key]) => el("td", {}, d[key])))));
  document.getElementById("charts").replaceChildren(
    ...series.map(([key, title]) => columnChart(title, days, key)),
    el("details", { className: "card" }, el("summary", {}, t("chart_table")), table));
}

// --- users and rooms --------------------------------------------------------

function nothing() { return el("div", { className: "notice" }, t("nothing")); }

function linkCard(open, ...children) {
  const card = el("div", { className: "card link", role: "button", tabindex: "0" }, ...children);
  card.addEventListener("click", open);
  card.addEventListener("keydown", (e) => { if (e.key === "Enter") open(); });
  return card;
}

function userCard(u) {
  const title = el("div", { className: "item-title" }, u.name || u.username || u.user_id, " ",
    u.username ? el("span", { className: "muted" }, `@${u.username}`) : null);
  const chips = el("div", { className: "chips" },
    el("span", { className: "chip" }, `ID ${u.user_id}`),
    u.language ? el("span", { className: "chip" }, u.language) : null,
    el("span", { className: "chip" }, t("rooms_of", { n: u.rooms })),
    !u.active ? el("span", { className: "chip warn" }, t("inactive")) : null,
    u.banned ? el("span", { className: "chip warn" }, t("banned")) : null,
    u.superuser ? el("span", { className: "chip" }, t("superuser")) : null,
    u.registered_at ? el("span", { className: "chip" }, formatDate(u.registered_at)) : null);
  return linkCard(() => openDetails("users", u.user_id), title, chips);
}

function personName(p) { return p.name || (p.username && `@${p.username}`) || p.user_id; }

function roomCard(r) {
  const owner = r.owner ? personName(r.owner) : t("no_owner");
  const title = el("div", { className: "item-title" }, r.name, " ", el("span", { className: "muted" }, `#${r.number}`));
  const state = r.drawn ? t("gifts", r) : r.draw_at ? t("draw_at", { date: formatDate(r.draw_at, true) })
    : r.closed ? t("closed") : t("open");
  const chips = el("div", { className: "chips" },
    el("span", { className: "chip" }, `${t("owner")}: ${owner}`),
    el("span", { className: "chip" }, t("members", { n: r.members })),
    el("span", { className: "chip" }, r.delivery_mode === "in_person" ? t("in_person") : t("by_post")),
    el("span", { className: "chip" }, r.budget),
    !r.owner_plays ? el("span", { className: "chip" }, t("organizer")) : null,
    r.exchange_date ? el("span", { className: "chip" }, t("gift_day", { date: formatDate(r.exchange_date) })) : null,
    r.pin ? el("span", { className: "chip" }, `🔐 ${t("with_pin")}`) : null,
    r.revealed ? el("span", { className: "chip" }, t("revealed")) : null);
  return linkCard(() => openDetails("rooms", r.number), title, el("div", { className: "muted" }, state), chips);
}

// A list the server gives PAGE_SIZE at a time; query() is the text of its search field.
function pagedList(kind, render, query) {
  const list = document.getElementById(`${kind}-list`);
  let seq = 0;
  async function load(offset) {
    const mine = ++seq;
    try {
      const found = await api(`${kind}?offset=${offset}&q=${encodeURIComponent(query())}`);
      if (mine !== seq) return;
      const nodes = found.map(render);
      if (found.length === PAGE_SIZE) {
        const more = el("button", { className: "plain more" }, t("more"));
        more.addEventListener("click", () => { more.disabled = true; load(offset + PAGE_SIZE); });
        nodes.push(more);
      }
      const previous = list.querySelector(".more");
      if (previous) previous.remove();
      if (offset) list.append(...nodes);
      else list.replaceChildren(...(nodes.length ? nodes : [nothing()]));
    } catch (e) {
      const more = list.querySelector(".more");
      if (more) more.disabled = false;
      failed(e);
    }
  }
  return () => load(0);
}

function searchable(kind, render) {
  const input = document.getElementById(`${kind}-q`);
  const run = pagedList(kind, render, () => input.value.trim());
  let timer = null;
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 300); });
  return run;
}

// --- one room, one user -------------------------------------------------------

const detailsBody = document.getElementById("details-body");
let currentTab = "overview";
let detailsStack = [];

function failed(e) {
  if (e.status === 401 || e.status === 403) return fatal(e);
  const key = `err_${e.detail}`;
  alertText(typeof e.detail === "string" && TEXTS.eng[key] ? t(key) : t("err_network"));
}

function confirmText(text) {
  return new Promise((resolve) => {
    if (hasPopups) tg.showConfirm(text, resolve); else resolve(window.confirm(text));
  });
}

// ask, send, show the new state
async function act(button, question, path, body) {
  if (!(await confirmText(question))) return;
  button.disabled = true;
  try {
    await api(path, { method: "POST", body: JSON.stringify(body || {}) });
    alertText(t("done"));
  } catch (e) {
    failed(e);
  }
  button.disabled = false;
  if (!document.getElementById("fatal").hidden) return;
  if (detailsStack.length) await showDetails(); else loaders[currentTab]();
}

function actionButton(className, label, question, path, body) {
  const button = el("button", { className }, label);
  button.addEventListener("click", () => act(button, question, path, body));
  return button;
}

function openDetails(kind, id) {
  detailsStack.push({ kind, id });
  showDetails();
}

async function showDetails() {
  const target = detailsStack[detailsStack.length - 1];
  try {
    const data = await api(`${target.kind}/${target.id}`);
    if (target !== detailsStack[detailsStack.length - 1]) return;
    detailsBody.replaceChildren(...(target.kind === "rooms" ? roomDetails(data) : userDetails(data)));
    showSection("details");
    window.scrollTo(0, 0);
  } catch (e) {
    if (target === detailsStack[detailsStack.length - 1]) goBack();
    failed(e);
  }
}

function goBack() {
  detailsStack.pop();
  if (detailsStack.length) return showDetails();
  showSection(currentTab);
  // what was changed in the details shows in the list
  if (loaders[currentTab]) loaders[currentTab]();
}

function memberCard(m) {
  const missing = m.missing.map((item) => el("span", { className: "chip warn" }, t(`miss_${item}`)));
  return linkCard(() => openDetails("users", m.user_id),
    el("div", { className: "item-title" }, personName(m), " ",
      m.name && m.username ? el("span", { className: "muted" }, `@${m.username}`) : null),
    el("div", { className: "chips" },
      m.owner ? el("span", { className: "chip" }, t("owner")) : null,
      !m.plays ? el("span", { className: "chip" }, t("organizer")) : null,
      m.plays && !missing.length ? el("span", { className: "chip" }, t("ready")) : null, ...missing,
      !m.active ? el("span", { className: "chip warn" }, t("inactive")) : null,
      m.banned ? el("span", { className: "chip warn" }, t("banned")) : null));
}

// the value of a datetime-local field: the time of this device
function localValue(date) {
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function drawForm(r) {
  const label = t(r.draw_at ? "draw_move" : "draw_set");
  if (r.people.filter((m) => m.plays).length < r.min_players) {
    return el("div", { className: "muted" }, t("few_players", { n: r.min_players }));
  }
  const input = el("input", { type: "datetime-local", min: localValue(new Date()), "aria-label": label });
  if (r.draw_at) input.value = localValue(new Date(r.draw_at));
  const button = el("button", { className: "primary" }, label);
  button.addEventListener("click", () => {
    const date = new Date(input.value);
    if (Number.isNaN(date.getTime())) return input.focus();
    if (date <= new Date()) return alertText(t("err_past"));
    act(button, t("ask_draw", { date: formatDate(date.toISOString(), true) }), `rooms/${r.number}/draw`,
      { draw_at: date.toISOString() });
  });
  return el("div", { className: "actions" }, input, button,
    r.draw_at ? actionButton("secondary", t("draw_cancel"), t("ask_draw_cancel"), `rooms/${r.number}/draw/cancel`) : null);
}

function roomDetails(r) {
  const nodes = [plainCard(roomCard(r))];
  if (!r.drawn && !r.closed) {
    nodes.push(el("div", { className: "card" }, el("h2", {}, t("draw")), drawForm(r)));
  }
  nodes.push(el("div", { className: "card" }, el("h2", {}, t("people")), el("div", {}, r.people.filter((m) => m.plays).length)));
  nodes.push(...r.people.map(memberCard));
  if (!r.drawn) {
    nodes.push(r.closed
      ? actionButton("primary", t("room_reopen"), t("ask_reopen"), `rooms/${r.number}/reopen`)
      : actionButton("secondary", t("room_close"), t("ask_close"), `rooms/${r.number}/close`));
  }
  return nodes;
}

function userDetails(u) {
  const nodes = [plainCard(userCard(u))];
  if (u.admin) nodes[0].querySelector(".chips").append(el("span", { className: "chip" }, t("admin")));
  nodes.push(el("div", { className: "card" }, el("h2", {}, t("in_rooms")),
    el("div", {}, u.in_rooms.length || t("no_rooms"))));
  nodes.push(...u.in_rooms.map(roomCard));
  if (u.banned) {
    nodes.push(actionButton("primary", t("unban"), t("ask_unban"), `users/${u.user_id}/ban`, { banned: false }));
  } else if (!u.admin) {
    nodes.push(actionButton("secondary", t("ban"), t("ask_ban"), `users/${u.user_id}/ban`, { banned: true }));
  }
  return nodes;
}

// the same card, not a link to itself
function plainCard(card) { return el("div", { className: "card" }, ...card.childNodes); }

// --- donations ------------------------------------------------------------------

function donationCard(d) {
  const refund = !d.refunded_at && d.donor
    ? actionButton("secondary", t("refund"), t("ask_refund", { n: d.amount }), `donations/${d.id}/refund`) : null;
  return el("div", { className: "card" },
    el("div", { className: "item-title" }, `⭐ ${d.amount} `,
      el("span", { className: "muted" }, d.donor ? personName(d.donor) : t("deleted_user"))),
    el("div", { className: "chips" },
      el("span", { className: "chip" }, formatDate(d.created_at, true)),
      d.donor ? el("span", { className: "chip" }, `ID ${d.donor.user_id}`) : null,
      d.refunded_at ? el("span", { className: "chip warn" }, t("refunded", { date: formatDate(d.refunded_at) })) : null),
    refund);
}

// --- broadcast ----------------------------------------------------------------

const textArea = document.getElementById("broadcast-text");
const sendButton = document.getElementById("broadcast-send");
const counter = document.getElementById("broadcast-counter");

function showBroadcast(running) {
  const box = document.getElementById("broadcast-progress");
  document.getElementById("broadcast-form").hidden = Boolean(running);
  box.hidden = !running;
  clearTimeout(pollTimer);
  if (!running) return;
  const done = running.total - running.left;
  document.getElementById("broadcast-bar").style.width = `${running.total ? (100 * done) / running.total : 100}%`;
  document.getElementById("broadcast-counts").textContent = t("progress", { done, ...running });
  pollTimer = setTimeout(pollBroadcast, 2000);
}

// a lost connection must not freeze the progress: try again until the panel answers
function pollBroadcast() {
  loadOverview().catch((e) => {
    if (e.status === 401 || e.status === 403) return fatal(e);
    clearTimeout(pollTimer);
    pollTimer = setTimeout(pollBroadcast, 5000);
  });
}

function updateCounter() {
  const length = textArea.value.trim().length;
  counter.textContent = `${textArea.value.length} / ${MAX_LENGTH}`;
  counter.classList.toggle("over", textArea.value.length > MAX_LENGTH);
  sendButton.disabled = length === 0 || textArea.value.length > MAX_LENGTH;
}

async function sendBroadcast() {
  sendButton.disabled = true;
  try {
    const result = await api("broadcast", { method: "POST", body: JSON.stringify({ text: textArea.value }) });
    textArea.value = "";
    alertText(t("started", { n: result.total }));
    await loadOverview();
  } catch (e) {
    if (e.status === 401 || e.status === 403) return fatal(e);
    const key = { running: "err_running", nobody: "err_nobody", too_long: "err_too_long" }[e.detail];
    alertText(t(key || "err_network"));
  } finally {
    updateCounter();
  }
}

textArea.addEventListener("input", updateCounter);
sendButton.addEventListener("click", async () => {
  if (await confirmText(t("confirm"))) sendBroadcast();
});
document.getElementById("broadcast-stop").addEventListener("click", async () => {
  try {
    await api("broadcast/stop", { method: "POST" });
    alertText(t("stopping"));
  } catch (e) {
    if (e.status === 401 || e.status === 403) fatal(e); else alertText(t("err_network"));
  }
});

// --- the log and the settings -----------------------------------------------------

const ROOM_ACTIONS = new Set(["draw_set", "draw_cancel", "room_close", "room_reopen"]);

function logCard(entry) {
  let details = entry.details;
  if (entry.action === "draw_set") details = formatDate(details, true);
  const target = entry.target && (ROOM_ACTIONS.has(entry.action) ? `#${entry.target}` : `ID ${entry.target}`);
  return el("div", { className: "card" },
    el("div", { className: "item-title" }, [t(`log_${entry.action}`), target].filter(Boolean).join(" ")),
    el("div", { className: "chips" },
      details ? el("span", { className: "chip" }, details) : null,
      el("span", { className: "chip" }, entry.admin ? personName(entry.admin) : t("the_bot")),
      el("span", { className: "chip" }, formatDate(entry.created_at, true))));
}

const contactsDays = document.getElementById("contacts-days");
const contactsSave = document.getElementById("contacts-save");

const joinPin = document.getElementById("join-pin");
const joinAttempts = document.getElementById("join-attempts");
const joinPause = document.getElementById("join-pause");
const joinSave = document.getElementById("join-save");

async function loadSettings() {
  try {
    const { contacts_days: days, pin_enabled: pin, join_attempts: attempts, join_pause: pause } = await api("settings");
    joinPin.checked = pin;
    joinAttempts.value = attempts;
    joinPause.value = pause;
    contactsDays.value = days;
    document.getElementById("contacts-state").textContent = days ? t("contacts_now", { n: days }) : t("contacts_never");
  } catch (e) {
    failed(e);
  }
}

contactsSave.addEventListener("click", async () => {
  const days = Number(contactsDays.value);
  if (contactsDays.value === "" || !Number.isInteger(days) || days < 0 || days > 3650) return alertText(t("err_days"));
  contactsSave.disabled = true;
  try {
    const { users } = await api(`settings/contacts?days=${days}`);
    const question = days ? t("ask_contacts", { n: days, users }) : t("ask_contacts_never");
    if (await confirmText(question)) {
      await api("settings/contacts", { method: "POST", body: JSON.stringify({ days }) });
      alertText(t("done"));
    }
    await loadSettings();
  } catch (e) {
    failed(e);
  } finally {
    contactsSave.disabled = false;
  }
});

joinSave.addEventListener("click", async () => {
  // checkValidity: a whole number inside min and max, as the server wants it
  if ([joinAttempts, joinPause].some((input) => input.value === "" || !input.checkValidity())) return alertText(t("err_join"));
  joinSave.disabled = true;
  try {
    await api("settings/join", {
      method: "POST",
      body: JSON.stringify({
        pin_enabled: joinPin.checked, attempts: Number(joinAttempts.value), pause: Number(joinPause.value),
      }),
    });
    alertText(t("done"));
    await loadSettings();
  } catch (e) {
    failed(e);
  } finally {
    joinSave.disabled = false;
  }
});

// --- tabs -------------------------------------------------------------------------

const loaders = {
  overview: () => Promise.all([loadOverview(), loadCharts()]).catch(failed),
  users: searchable("users", userCard),
  rooms: searchable("rooms", roomCard),
  donations: pagedList("donations", donationCard, () => ""),
  log: pagedList("log", logCard, () => ""),
  settings: loadSettings,
};

function showSection(name) {
  document.querySelectorAll("main section").forEach((s) => { s.hidden = s.id !== name; });
  if (!tg || !tg.BackButton) return;
  if (name === "details") tg.BackButton.show(); else tg.BackButton.hide();
}

function openTab(name) {
  currentTab = name;
  detailsStack = [];
  document.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
  showSection(name);
  if (loaders[name]) loaders[name]();
}

document.getElementById("back").addEventListener("click", goBack);
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => openTab(b.dataset.tab)));

if (tg) { tg.ready(); tg.expand(); }
if (tg && tg.BackButton) tg.BackButton.onClick(goBack);
function applyScheme() { document.documentElement.dataset.scheme = (tg && tg.colorScheme) || "light"; }

if (tg && tg.onEvent) tg.onEvent("themeChanged", applyScheme);
applyScheme();
applyTexts();
updateCounter();
loadOverview().then(loadCharts).catch(fatal);
