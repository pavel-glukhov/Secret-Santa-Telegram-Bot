from app.bot.formatting import SafeHtml, escape, format_html
from app.bot.languages.schemes import TranslationMainSchema
from app.core.database.models import Room, User


def get_full_name(user: User) -> str | None:
    if not user.first_name:
        return user.username

    if all([user.first_name, user.last_name]):
        return f'{user.first_name} {user.last_name}'
    else:
        return user.first_name


def user_information_formatter(
        user: User,
        lang: TranslationMainSchema) -> list:
    address = (user.get_address()
                     or lang.formatter.address_is_not_specified)
    phone_number = (user.get_number()
                    or lang.formatter.number_is_not_specified)
    timezone = (user.timezone
                or lang.formatter.timezone_is_not_specified)

    full_name = get_full_name(user) or lang.formatter.name_is_not_specified
    return [full_name, address, phone_number, timezone]


def delivery_mode_line(room: Room, lang: TranslationMainSchema) -> str:
    """How the gifts of the room are given, as one line of plain text."""
    texts = lang.messages.rooms_menu.main
    return texts.delivery_mail_line if room.gifts_are_sent else texts.delivery_in_person_line


EXCHANGE_DATE_FORMAT = "%d.%m.%Y"


def exchange_date_line(room: Room, lang: TranslationMainSchema) -> SafeHtml | None:
    """The gift day of the room as one line, None when it is not set."""
    if room.exchange_date is None:
        return None
    return format_html(lang.messages.rooms_menu.exchange_date.line,
                       date=room.exchange_date.strftime(EXCHANGE_DATE_FORMAT))


def recipient_name_line(user: User, lang: TranslationMainSchema) -> SafeHtml:
    """Only the name: for gifts handed over in person."""
    full_name = get_full_name(user) or lang.formatter.name_is_not_specified
    return SafeHtml(f"{lang.formatter.full_name}: {escape(full_name)}\n")


def profile_information_formatter(
        user: User,
        lang: TranslationMainSchema) -> SafeHtml:
    full_name, address, number, timezone = user_information_formatter(
        user, lang)
    formatted_text = (
        f"{lang.formatter.full_name}: {escape(full_name)}\n"
        f"{lang.formatter.address}: {escape(address)}\n"
        f"{lang.formatter.number}: {escape(number)}\n"
        f"{lang.formatter.timezone}: {escape(timezone)}\n"
    )
    return SafeHtml(formatted_text)
