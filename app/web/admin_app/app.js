"use strict";
// The admin panel (Telegram Mini App). Every value from the API is put into
// the page as text (textContent), never as HTML.

const tg = window.Telegram && window.Telegram.WebApp;
// an older Telegram has the methods of the popups, but they throw
const hasPopups = Boolean(tg && tg.isVersionAtLeast && tg.isVersionAtLeast("6.2"));
const MAX_LENGTH = 4096;
// the server gives this many users, rooms or donations at once (LIMIT in admin_search.py)
const PAGE_SIZE = 30;

const TEXTS = {
  eng: {
    tab_log: "Log",
    tab_settings: "Settings",
    chart_users: "New users",
    chart_rooms: "New rooms",
    chart_draws: "Draws",
    last_days: "{n} days",
    chart_table: "Show as a table",
    day: "Day",
    contacts_title: "Old addresses and phones",
    contacts_text: "Every night the bot deletes the address and the phone of the users who have no open room and whose last game ended long enough ago. They are told. Names and wishes stay.",
    contacts_label: "Days after the last game (0: never)",
    contacts_never: "Now: nothing is deleted",
    contacts_now: "Now: deleted after {n} days",
    save: "Save",
    ask_contacts: "Delete addresses and phones {n} days after the last game? The first deletion is tonight, users affected: {users}. It cannot be undone: a Santa who has not sent the gift by then will not see the address.",
    ask_contacts_never: "Stop deleting addresses and phones?",
    err_days: "A whole number from 0 to 3650",
    the_bot: "the bot",
    log_draw_set: "Set the draw",
    log_draw_cancel: "Cancelled the draw",
    log_room_close: "Closed the room",
    log_room_reopen: "Reopened the room",
    log_ban: "Blocked the user",
    log_unban: "Unblocked the user",
    log_refund: "Refunded a donation",
    log_broadcast: "Started a broadcast",
    log_broadcast_stop: "Stopped the broadcast",
    log_contacts_days: "Deletion of contacts, days",
    log_contacts_deleted: "Deleted old contacts, users",
    tab_donations: "Donations",
    back: "◀ Back",
    more: "Show more",
    banned: "blocked by an administrator",
    admin: "administrator",
    people: "Members",
    ready: "ready",
    miss_wish: "no wishes",
    miss_address: "no address",
    miss_number: "no phone",
    in_rooms: "In the rooms",
    no_rooms: "Not in any room",
    draw: "Draw",
    draw_set: "Set the draw",
    draw_move: "Move the draw",
    draw_cancel: "Cancel the draw",
    room_close: "Close the room",
    room_reopen: "Reopen the room",
    ban: "Block the user",
    unban: "Unblock the user",
    few_players: "A draw needs at least {n} players",
    ask_draw: "Set the draw for {date}? The members will be told.",
    ask_draw_cancel: "Cancel the draw? The members will be told.",
    ask_close: "Close the room? Its draw will be cancelled and the members told.",
    ask_reopen: "Reopen the room? The members will be told.",
    ask_ban: "Block the user? The bot will stop working for them, and they will take no part in draws.",
    ask_unban: "Unblock the user?",
    refund: "Refund",
    ask_refund: "Refund {n} Stars? This cannot be undone.",
    refunded: "refunded {date}",
    deleted_user: "deleted account",
    done: "Done",
    err_past: "This time has passed",
    err_few_players: "Too few players for a draw",
    err_drawn: "The draw has already taken place",
    err_closed: "The room is closed",
    err_open: "The room is open already",
    err_no_draw: "No draw is scheduled",
    err_is_admin: "An administrator cannot be blocked",
    err_refunded: "Refunded already",
    err_refund_failed: "Telegram did not make the refund",
    err_not_found: "Not found: it may have been deleted",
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
    tab_log: "Журнал",
    tab_settings: "Настройки",
    chart_users: "Новые пользователи",
    chart_rooms: "Новые комнаты",
    chart_draws: "Жеребьёвки",
    last_days: "{n} дней",
    chart_table: "Показать таблицей",
    day: "День",
    contacts_title: "Старые адреса и телефоны",
    contacts_text: "Каждую ночь бот удаляет адрес и телефон у тех, кто не состоит в открытых комнатах и чья последняя игра закончилась достаточно давно. Пользователи получают уведомление. Имена и пожелания остаются.",
    contacts_label: "Через сколько дней после последней игры (0 — никогда)",
    contacts_never: "Сейчас: ничего не удаляется",
    contacts_now: "Сейчас: удаление через {n} дн.",
    save: "Сохранить",
    ask_contacts: "Удалять адреса и телефоны через {n} дн. после последней игры? Первое удаление — ближайшей ночью, затронет пользователей: {users}. Отменить его нельзя: Санта, который к этому времени не отправил подарок, адрес уже не увидит.",
    ask_contacts_never: "Больше не удалять адреса и телефоны?",
    err_days: "Целое число от 0 до 3650",
    the_bot: "бот",
    log_draw_set: "Назначена жеребьёвка",
    log_draw_cancel: "Отменена жеребьёвка",
    log_room_close: "Закрыта комната",
    log_room_reopen: "Снова открыта комната",
    log_ban: "Заблокирован пользователь",
    log_unban: "Разблокирован пользователь",
    log_refund: "Возвращён донат",
    log_broadcast: "Запущена рассылка, получателей",
    log_broadcast_stop: "Остановлена рассылка",
    log_contacts_days: "Удаление контактов, дней",
    log_contacts_deleted: "Удалены старые контакты, пользователей",
    tab_donations: "Донаты",
    back: "◀ Назад",
    more: "Показать ещё",
    banned: "заблокирован администратором",
    admin: "администратор",
    people: "Участники",
    ready: "готов",
    miss_wish: "нет пожеланий",
    miss_address: "нет адреса",
    miss_number: "нет телефона",
    in_rooms: "В комнатах",
    no_rooms: "Не состоит в комнатах",
    draw: "Жеребьёвка",
    draw_set: "Назначить жеребьёвку",
    draw_move: "Перенести жеребьёвку",
    draw_cancel: "Отменить жеребьёвку",
    room_close: "Закрыть комнату",
    room_reopen: "Снова открыть комнату",
    ban: "Заблокировать пользователя",
    unban: "Разблокировать пользователя",
    few_players: "Для жеребьёвки нужно минимум {n} игрока",
    ask_draw: "Назначить жеребьёвку на {date}? Участники получат уведомление.",
    ask_draw_cancel: "Отменить жеребьёвку? Участники получат уведомление.",
    ask_close: "Закрыть комнату? Жеребьёвка отменится, участники получат уведомление.",
    ask_reopen: "Снова открыть комнату? Участники получат уведомление.",
    ask_ban: "Заблокировать пользователя? Бот перестанет для него работать, в жеребьёвках он участвовать не будет.",
    ask_unban: "Разблокировать пользователя?",
    refund: "Вернуть",
    ask_refund: "Вернуть {n} Stars? Отменить возврат нельзя.",
    refunded: "возвращён {date}",
    deleted_user: "удалённый аккаунт",
    done: "Готово",
    err_past: "Это время уже прошло",
    err_few_players: "Мало игроков для жеребьёвки",
    err_drawn: "Жеребьёвка уже прошла",
    err_closed: "Комната закрыта",
    err_open: "Комната уже открыта",
    err_no_draw: "Жеребьёвка не назначена",
    err_is_admin: "Администратора заблокировать нельзя",
    err_refunded: "Уже возвращён",
    err_refund_failed: "Telegram не выполнил возврат",
    err_not_found: "Не найдено: возможно, уже удалено",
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
    tab_log: "Журнал",
    tab_settings: "Налаштування",
    chart_users: "Нові користувачі",
    chart_rooms: "Нові кімнати",
    chart_draws: "Жеребкування",
    last_days: "{n} днів",
    chart_table: "Показати таблицею",
    day: "День",
    contacts_title: "Старі адреси й телефони",
    contacts_text: "Щоночі бот видаляє адресу й телефон у тих, хто не перебуває у відкритих кімнатах і чия остання гра закінчилася досить давно. Користувачі отримують сповіщення. Імена та побажання залишаються.",
    contacts_label: "Через скільки днів після останньої гри (0 — ніколи)",
    contacts_never: "Зараз: нічого не видаляється",
    contacts_now: "Зараз: видалення через {n} дн.",
    save: "Зберегти",
    ask_contacts: "Видаляти адреси й телефони через {n} дн. після останньої гри? Перше видалення — найближчої ночі, користувачів: {users}. Скасувати його не можна: Санта, який до того часу не надіслав подарунок, адреси вже не побачить.",
    ask_contacts_never: "Більше не видаляти адреси й телефони?",
    err_days: "Ціле число від 0 до 3650",
    the_bot: "бот",
    log_draw_set: "Призначено жеребкування",
    log_draw_cancel: "Скасовано жеребкування",
    log_room_close: "Закрито кімнату",
    log_room_reopen: "Знову відкрито кімнату",
    log_ban: "Заблоковано користувача",
    log_unban: "Розблоковано користувача",
    log_refund: "Повернено донат",
    log_broadcast: "Запущено розсилку, одержувачів",
    log_broadcast_stop: "Зупинено розсилку",
    log_contacts_days: "Видалення контактів, днів",
    log_contacts_deleted: "Видалено старі контакти, користувачів",
    tab_donations: "Донати",
    back: "◀ Назад",
    more: "Показати ще",
    banned: "заблокований адміністратором",
    admin: "адміністратор",
    people: "Учасники",
    ready: "готовий",
    miss_wish: "немає побажань",
    miss_address: "немає адреси",
    miss_number: "немає телефону",
    in_rooms: "У кімнатах",
    no_rooms: "Не перебуває в кімнатах",
    draw: "Жеребкування",
    draw_set: "Призначити жеребкування",
    draw_move: "Перенести жеребкування",
    draw_cancel: "Скасувати жеребкування",
    room_close: "Закрити кімнату",
    room_reopen: "Знову відкрити кімнату",
    ban: "Заблокувати користувача",
    unban: "Розблокувати користувача",
    few_players: "Для жеребкування потрібно щонайменше {n} гравці",
    ask_draw: "Призначити жеребкування на {date}? Учасники отримають сповіщення.",
    ask_draw_cancel: "Скасувати жеребкування? Учасники отримають сповіщення.",
    ask_close: "Закрити кімнату? Жеребкування скасується, учасники отримають сповіщення.",
    ask_reopen: "Знову відкрити кімнату? Учасники отримають сповіщення.",
    ask_ban: "Заблокувати користувача? Бот перестане для нього працювати, у жеребкуваннях він участі не братиме.",
    ask_unban: "Розблокувати користувача?",
    refund: "Повернути",
    ask_refund: "Повернути {n} Stars? Скасувати повернення не можна.",
    refunded: "повернено {date}",
    deleted_user: "видалений акаунт",
    done: "Готово",
    err_past: "Цей час уже минув",
    err_few_players: "Замало гравців для жеребкування",
    err_drawn: "Жеребкування вже відбулося",
    err_closed: "Кімната закрита",
    err_open: "Кімната вже відкрита",
    err_no_draw: "Жеребкування не призначено",
    err_is_admin: "Адміністратора заблокувати не можна",
    err_refunded: "Уже повернено",
    err_refund_failed: "Telegram не виконав повернення",
    err_not_found: "Не знайдено: можливо, вже видалено",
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
    tab_log: "Журнал",
    tab_settings: "Баптаулар",
    chart_users: "Жаңа пайдаланушылар",
    chart_rooms: "Жаңа бөлмелер",
    chart_draws: "Жеребелер",
    last_days: "{n} күн",
    chart_table: "Кесте түрінде көрсету",
    day: "Күні",
    contacts_title: "Ескі мекенжайлар мен телефондар",
    contacts_text: "Бот әр түнде ашық бөлмесі жоқ және соңғы ойыны әлдеқашан аяқталған пайдаланушылардың мекенжайы мен телефонын жояды. Оларға хабарланады. Аттары мен тілектері қалады.",
    contacts_label: "Соңғы ойыннан кейін неше күннен соң (0 — ешқашан)",
    contacts_never: "Қазір: ештеңе жойылмайды",
    contacts_now: "Қазір: {n} күннен кейін жойылады",
    save: "Сақтау",
    ask_contacts: "Мекенжайлар мен телефондарды соңғы ойыннан кейін {n} күннен соң жою керек пе? Алғашқы жою — осы түні, пайдаланушылар: {users}. Мұны болдырмау мүмкін емес: сыйлықты әлі жібермеген Санта мекенжайды көрмейді.",
    ask_contacts_never: "Мекенжайлар мен телефондарды жоюды тоқтату керек пе?",
    err_days: "0-ден 3650-ге дейінгі бүтін сан",
    the_bot: "бот",
    log_draw_set: "Жеребе белгіленді",
    log_draw_cancel: "Жеребе болдырылмады",
    log_room_close: "Бөлме жабылды",
    log_room_reopen: "Бөлме қайта ашылды",
    log_ban: "Пайдаланушы бұғатталды",
    log_unban: "Пайдаланушы бұғаттан шығарылды",
    log_refund: "Донат қайтарылды",
    log_broadcast: "Тарату басталды, алушылар",
    log_broadcast_stop: "Тарату тоқтатылды",
    log_contacts_days: "Контактілерді жою, күн",
    log_contacts_deleted: "Ескі контактілер жойылды, пайдаланушылар",
    tab_donations: "Донаттар",
    back: "◀ Артқа",
    more: "Тағы көрсету",
    banned: "әкімші бұғаттаған",
    admin: "әкімші",
    people: "Қатысушылар",
    ready: "дайын",
    miss_wish: "тілектері жоқ",
    miss_address: "мекенжайы жоқ",
    miss_number: "телефоны жоқ",
    in_rooms: "Бөлмелері",
    no_rooms: "Ешбір бөлмеде жоқ",
    draw: "Жеребе",
    draw_set: "Жеребені белгілеу",
    draw_move: "Жеребені ауыстыру",
    draw_cancel: "Жеребені болдырмау",
    room_close: "Бөлмені жабу",
    room_reopen: "Бөлмені қайта ашу",
    ban: "Пайдаланушыны бұғаттау",
    unban: "Бұғаттан шығару",
    few_players: "Жеребеге кемінде {n} ойыншы керек",
    ask_draw: "Жеребені {date} уақытына белгілеу керек пе? Қатысушыларға хабарланады.",
    ask_draw_cancel: "Жеребені болдырмау керек пе? Қатысушыларға хабарланады.",
    ask_close: "Бөлмені жабу керек пе? Жеребе болмайды, қатысушыларға хабарланады.",
    ask_reopen: "Бөлмені қайта ашу керек пе? Қатысушыларға хабарланады.",
    ask_ban: "Пайдаланушыны бұғаттау керек пе? Бот оған жұмыс істемейді, ол жеребеге қатыспайды.",
    ask_unban: "Бұғаттан шығару керек пе?",
    refund: "Қайтару",
    ask_refund: "{n} Stars қайтару керек пе? Мұны болдырмау мүмкін емес.",
    refunded: "қайтарылды {date}",
    deleted_user: "жойылған аккаунт",
    done: "Дайын",
    err_past: "Бұл уақыт өтіп кетті",
    err_few_players: "Жеребеге ойыншы аз",
    err_drawn: "Жеребе өтіп қойған",
    err_closed: "Бөлме жабық",
    err_open: "Бөлме ашық тұр",
    err_no_draw: "Жеребе белгіленбеген",
    err_is_admin: "Әкімшіні бұғаттауға болмайды",
    err_refunded: "Қайтарылып қойған",
    err_refund_failed: "Telegram қайтаруды орындамады",
    err_not_found: "Табылмады: жойылған болуы мүмкін",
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

async function loadSettings() {
  try {
    const { contacts_days: days } = await api("settings");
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
