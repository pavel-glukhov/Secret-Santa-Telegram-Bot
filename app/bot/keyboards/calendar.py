"""The calendar of a month and the time ranges of a day."""
from calendar import monthrange
from datetime import date, datetime, time

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from dateutil.relativedelta import relativedelta

from app.bot.languages.schemes import TranslationMainSchema
from app.services.draw_time import TIME_RANGES, random_draw_time

TIME_RANGE_CALLBACKS = {f"cal_time_{start.replace(':', '')}_{end.replace(':', '')}" for start, end in TIME_RANGES}


def generate_calendar(year: int,
                      month: int,
                      today: date,
                      lang: TranslationMainSchema,
                      footer: list[InlineKeyboardButton] | None = None) -> InlineKeyboardMarkup:
    """Month calendar; days before today cannot be chosen. footer: the buttons under it, Cancel by default."""
    builder = InlineKeyboardBuilder()
    month_start = date(year, month, 1)
    prev_month = month_start - relativedelta(months=1)
    next_month = month_start + relativedelta(months=1)

    can_go_back = month_start > today.replace(day=1)
    builder.row(
        InlineKeyboardButton(
            text="⬅️" if can_go_back else " ",
            callback_data=f"cal_month_{prev_month.year}_{prev_month.month}" if can_go_back else "ignore"
        ),
        InlineKeyboardButton(text=f"{month:02d}.{year}", callback_data="ignore"),
        InlineKeyboardButton(text="➡️", callback_data=f"cal_month_{next_month.year}_{next_month.month}")
    )
    builder.row(
        *[InlineKeyboardButton(text=d, callback_data="ignore")
          for d in lang.messages.game_menu.start_game.days_short]
    )

    # days_short starts with Monday, as date.weekday() does
    row = [InlineKeyboardButton(text=" ", callback_data="ignore")
           for _ in range(month_start.weekday())]
    for day in range(1, monthrange(year, month)[1] + 1):
        current = date(year, month, day)
        if current < today:
            row.append(InlineKeyboardButton(text="·", callback_data="ignore"))
        else:
            row.append(InlineKeyboardButton(text=str(day), callback_data=f"cal_day_{current.isoformat()}"))
        if len(row) == 7:
            builder.row(*row)
            row = []
    if row:
        row += [InlineKeyboardButton(text=" ", callback_data="ignore") for _ in range(7 - len(row))]
        builder.row(*row)

    for button in footer or [InlineKeyboardButton(text=lang.buttons.cancel_button, callback_data="cancel")]:
        builder.row(button)
    return builder.as_markup()


def generate_time_ranges(day: date,
                         now: datetime,
                         lang: TranslationMainSchema) -> InlineKeyboardMarkup:
    """Ranges of the chosen day that are not over yet (now is naive wall time)."""
    builder = InlineKeyboardBuilder()
    for start, end in TIME_RANGES:
        start_time, end_time = time.fromisoformat(start), time.fromisoformat(end)
        if random_draw_time(day, start_time, end_time, now) is None:
            continue
        label = lang.messages.game_menu.start_game.between.format(start=start, end=end)
        builder.button(text=label,
                       callback_data=f"cal_time_{start.replace(':', '')}_{end.replace(':', '')}")
    builder.button(text=lang.buttons.cancel_button, callback_data="cancel")
    builder.adjust(1)
    return builder.as_markup()
