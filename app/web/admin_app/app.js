"use strict";
// The admin panel (Telegram Mini App). Every value from the API is put into
// the page as text (textContent), never as HTML.

const tg = window.Telegram && window.Telegram.WebApp;
const MAX_LENGTH = 4096;

const TEXTS = {
  eng: {
    stars: "Stars donated", payments: "payments",
    title: "Secret Santa · Admin", tab_overview: "Overview", tab_users: "Users", tab_rooms: "Rooms",
    tab_broadcast: "Broadcast", status: "Status", next_draws: "Next draws",
    users: "Users", active: "active", new_users: "new in 7 days", rooms: "Rooms", open_rooms: "open",
    drawn_rooms: "with a draw", scheduled: "Draws scheduled", players: "Players in draws", sent: "sent",
    received: "received", uptime: "Uptime", instance: "Instance", jobs: "Jobs",
    jobs_value: "draws {draws} · reminders {reminders} · gift day {exchanges} · other {other_jobs}",
    waiting: "Santas waiting for their result", broadcast: "Broadcast",
    search_users: "Id, @username or name", search_rooms: "Room number or name",
    nothing: "Nothing found", inactive: "blocked the bot", superuser: "superuser", rooms_of: "rooms: {n}",
    owner: "owner", members: "members: {n}", organizer: "owner only organizes", by_post: "by post",
    in_person: "in person", open: "open", closed: "closed", draw_at: "draw {date}",
    gifts: "pairs {pairs} · sent {sent} · received {received}", revealed: "Santas revealed",
    gift_day: "gift day {date}", no_owner: "no owner",
    broadcast_running: "Broadcast in progress", stop: "Stop the broadcast",
    broadcast_placeholder: "The message for every active user",
    send: "Send to every active user", broadcast_hint: "Sent as plain text, at most 20 messages a second. " +
      "You'll get the report in the chat with the bot.",
    confirm: "Send this message to every active user?", started: "The broadcast has started: {n} users",
    stopping: "The broadcast will stop after the current message",
    err_running: "Another broadcast is in progress", err_nobody: "No active users",
    err_too_long: "The text is too long", err_auth: "Open the panel from the bot: /admin",
    err_forbidden: "The panel is for the administrators only", err_network: "No connection, try again",
    progress: "{done} of {total} · delivered {delivered} · blocked {blocked} · failed {failed}",
  },
  ru: {
    stars: "Stars в донатах", payments: "платежей",
    title: "Тайный Санта · Админка", tab_overview: "Обзор", tab_users: "Пользователи", tab_rooms: "Комнаты",
    tab_broadcast: "Рассылка", status: "Состояние", next_draws: "Ближайшие жеребьёвки",
    users: "Пользователи", active: "активных", new_users: "новых за 7 дней", rooms: "Комнаты", open_rooms: "открытых",
    drawn_rooms: "с жеребьёвкой", scheduled: "Жеребьёвок запланировано", players: "Игроков в жеребьёвках",
    sent: "отправлено", received: "получено", uptime: "Работает", instance: "Экземпляр", jobs: "Задачи",
    jobs_value: "жеребьёвки {draws} · напоминания {reminders} · день вручения {exchanges} · прочие {other_jobs}",
    waiting: "Сант ждут результата", broadcast: "Рассылка",
    search_users: "Id, @username или имя", search_rooms: "Номер или название комнаты",
    nothing: "Ничего не найдено", inactive: "заблокировал бота", superuser: "суперпользователь",
    rooms_of: "комнат: {n}", owner: "владелец", members: "участников: {n}",
    organizer: "владелец только организует", by_post: "почтой", in_person: "лично", open: "открыта",
    closed: "закрыта", draw_at: "жеребьёвка {date}",
    gifts: "пар {pairs} · отправлено {sent} · получено {received}", revealed: "Санты раскрыты",
    gift_day: "вручение {date}", no_owner: "без владельца",
    broadcast_running: "Идёт рассылка", stop: "Остановить рассылку",
    broadcast_placeholder: "Сообщение всем активным пользователям",
    send: "Отправить всем активным", broadcast_hint: "Отправляется простым текстом, не больше 20 сообщений " +
      "в секунду. Отчёт придёт в чат с ботом.",
    confirm: "Отправить это сообщение всем активным пользователям?",
    started: "Рассылка началась: {n} пользователей",
    stopping: "Рассылка остановится после текущего сообщения",
    err_running: "Уже идёт другая рассылка", err_nobody: "Нет активных пользователей",
    err_too_long: "Слишком длинный текст", err_auth: "Откройте панель из бота: /admin",
    err_forbidden: "Панель только для администраторов", err_network: "Нет связи, попробуйте ещё раз",
    progress: "{done} из {total} · доставлено {delivered} · заблокировали {blocked} · ошибки {failed}",
  },
  uk: {
    stars: "Stars у донатах", payments: "платежів",
    title: "Таємний Санта · Адмінка", tab_overview: "Огляд", tab_users: "Користувачі", tab_rooms: "Кімнати",
    tab_broadcast: "Розсилка", status: "Стан", next_draws: "Найближчі жеребкування",
    users: "Користувачі", active: "активних", new_users: "нових за 7 днів", rooms: "Кімнати", open_rooms: "відкритих",
    drawn_rooms: "з жеребкуванням", scheduled: "Жеребкувань заплановано", players: "Гравців у жеребкуваннях",
    sent: "надіслано", received: "отримано", uptime: "Працює", instance: "Екземпляр", jobs: "Завдання",
    jobs_value: "жеребкування {draws} · нагадування {reminders} · день вручення {exchanges} · інші {other_jobs}",
    waiting: "Сант чекають на результат", broadcast: "Розсилка",
    search_users: "Id, @username або ім'я", search_rooms: "Номер або назва кімнати",
    nothing: "Нічого не знайдено", inactive: "заблокував бота", superuser: "суперкористувач",
    rooms_of: "кімнат: {n}", owner: "власник", members: "учасників: {n}",
    organizer: "власник лише організовує", by_post: "поштою", in_person: "особисто", open: "відкрита",
    closed: "закрита", draw_at: "жеребкування {date}",
    gifts: "пар {pairs} · надіслано {sent} · отримано {received}", revealed: "Санти розкриті",
    gift_day: "вручення {date}", no_owner: "без власника",
    broadcast_running: "Іде розсилка", stop: "Зупинити розсилку",
    broadcast_placeholder: "Повідомлення всім активним користувачам",
    send: "Надіслати всім активним", broadcast_hint: "Надсилається простим текстом, не більше 20 повідомлень " +
      "на секунду. Звіт прийде в чат із ботом.",
    confirm: "Надіслати це повідомлення всім активним користувачам?",
    started: "Розсилка почалася: {n} користувачів",
    stopping: "Розсилка зупиниться після поточного повідомлення",
    err_running: "Уже йде інша розсилка", err_nobody: "Немає активних користувачів",
    err_too_long: "Задовгий текст", err_auth: "Відкрийте панель із бота: /admin",
    err_forbidden: "Панель лише для адміністраторів", err_network: "Немає зв'язку, спробуйте ще раз",
    progress: "{done} з {total} · доставлено {delivered} · заблокували {blocked} · помилки {failed}",
  },
  kaz: {
    stars: "Донат Stars", payments: "төлемдер",
    title: "Жасырын Санта · Әкімші", tab_overview: "Шолу", tab_users: "Пайдаланушылар", tab_rooms: "Бөлмелер",
    tab_broadcast: "Тарату", status: "Күйі", next_draws: "Жақын жеребелер",
    users: "Пайдаланушылар", active: "белсенді", new_users: "7 күнде жаңа", rooms: "Бөлмелер", open_rooms: "ашық",
    drawn_rooms: "жеребесі өткен", scheduled: "Жоспарланған жеребелер", players: "Жеребедегі ойыншылар",
    sent: "жіберілді", received: "алынды", uptime: "Жұмыс уақыты", instance: "Дана", jobs: "Тапсырмалар",
    jobs_value: "жеребелер {draws} · еске салулар {reminders} · сыйлық күні {exchanges} · басқа {other_jobs}",
    waiting: "Нәтижесін күтетін Санталар", broadcast: "Тарату",
    search_users: "Id, @username немесе аты", search_rooms: "Бөлме нөмірі немесе атауы",
    nothing: "Ештеңе табылмады", inactive: "ботты бұғаттаған", superuser: "суперпайдаланушы",
    rooms_of: "бөлмелер: {n}", owner: "иесі", members: "қатысушылар: {n}",
    organizer: "иесі тек ұйымдастырады", by_post: "поштамен", in_person: "қолма-қол", open: "ашық",
    closed: "жабық", draw_at: "жеребе {date}",
    gifts: "жұптар {pairs} · жіберілді {sent} · алынды {received}", revealed: "Санталар ашылды",
    gift_day: "сыйлық күні {date}", no_owner: "иесі жоқ",
    broadcast_running: "Тарату жүріп жатыр", stop: "Таратуды тоқтату",
    broadcast_placeholder: "Барлық белсенді пайдаланушыларға хабарлама",
    send: "Барлық белсенділерге жіберу", broadcast_hint: "Қарапайым мәтінмен, секундына 20 хабарламадан " +
      "аспай жіберіледі. Есеп ботпен чатқа келеді.",
    confirm: "Бұл хабарламаны барлық белсенді пайдаланушыларға жіберу керек пе?",
    started: "Тарату басталды: {n} пайдаланушы",
    stopping: "Тарату ағымдағы хабарламадан кейін тоқтайды",
    err_running: "Басқа тарату жүріп жатыр", err_nobody: "Белсенді пайдаланушылар жоқ",
    err_too_long: "Мәтін тым ұзын", err_auth: "Панельді боттан ашыңыз: /admin",
    err_forbidden: "Панель тек әкімшілерге арналған", err_network: "Байланыс жоқ, қайталап көріңіз",
    progress: "{done} / {total} · жеткізілді {delivered} · бұғаттады {blocked} · қателер {failed}",
  },
};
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
  if (tg && tg.showAlert) tg.showAlert(text); else window.alert(text);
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

// --- users and rooms --------------------------------------------------------

function nothing() { return el("div", { className: "notice" }, t("nothing")); }

function userCard(u) {
  const title = el("div", { className: "item-title" }, u.name || u.username || u.user_id, " ",
    u.username ? el("span", { className: "muted" }, `@${u.username}`) : null);
  const chips = el("div", { className: "chips" },
    el("span", { className: "chip" }, `ID ${u.user_id}`),
    u.language ? el("span", { className: "chip" }, u.language) : null,
    el("span", { className: "chip" }, t("rooms_of", { n: u.rooms })),
    !u.active ? el("span", { className: "chip warn" }, t("inactive")) : null,
    u.superuser ? el("span", { className: "chip" }, t("superuser")) : null,
    u.registered_at ? el("span", { className: "chip" }, formatDate(u.registered_at)) : null);
  return el("div", { className: "card" }, title, chips);
}

function roomCard(r) {
  const owner = r.owner ? (r.owner.name || (r.owner.username && `@${r.owner.username}`) || r.owner.user_id)
    : t("no_owner");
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
    r.revealed ? el("span", { className: "chip" }, t("revealed")) : null);
  return el("div", { className: "card" }, title, el("div", { className: "muted" }, state), chips);
}

function searchable(kind, render) {
  const input = document.getElementById(`${kind}-q`);
  const list = document.getElementById(`${kind}-list`);
  let timer = null, seq = 0;
  async function run() {
    const mine = ++seq;
    try {
      const found = await api(`${kind}?q=${encodeURIComponent(input.value.trim())}`);
      if (mine !== seq) return;
      list.replaceChildren(...(found.length ? found.map(render) : [nothing()]));
    } catch (e) {
      if (e.status === 401 || e.status === 403) fatal(e); else alertText(t("err_network"));
    }
  }
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 300); });
  return run;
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
  pollTimer = setTimeout(() => loadOverview().catch(() => {}), 2000);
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
sendButton.addEventListener("click", () => {
  if (tg && tg.showConfirm) tg.showConfirm(t("confirm"), (ok) => { if (ok) sendBroadcast(); });
  else if (window.confirm(t("confirm"))) sendBroadcast();
});
document.getElementById("broadcast-stop").addEventListener("click", async () => {
  try {
    await api("broadcast/stop", { method: "POST" });
    alertText(t("stopping"));
  } catch (e) {
    if (e.status === 401 || e.status === 403) fatal(e); else alertText(t("err_network"));
  }
});

// --- tabs -------------------------------------------------------------------------

const loaders = { overview: loadOverview, users: searchable("users", userCard), rooms: searchable("rooms", roomCard) };
const loaded = new Set();

function openTab(name) {
  document.querySelectorAll("nav button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === name)));
  document.querySelectorAll("main section").forEach((s) => { s.hidden = s.id !== name; });
  if (loaders[name] && (name === "overview" || !loaded.has(name))) {
    loaded.add(name);
    loaders[name]().catch((e) => (e.status === 401 || e.status === 403 ? fatal(e) : alertText(t("err_network"))));
  }
}

document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => openTab(b.dataset.tab)));

if (tg) { tg.ready(); tg.expand(); }
applyTexts();
updateCounter();
loadOverview().catch(fatal);
