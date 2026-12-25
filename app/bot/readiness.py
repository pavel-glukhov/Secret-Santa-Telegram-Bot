"""What a member still has to fill in before the draw."""
from app.core.database.models import User

WISH = 'wish'
ADDRESS = 'address'
NUMBER = 'number'


def missing_details(user: User, wish: str | None, gifts_are_sent: bool = True) -> list[str]:
    """
    WISH, ADDRESS, NUMBER that the member has not given, in this order.
    The address and the phone are needed only when the gifts are sent; ones
    that cannot be decrypted have to be entered again.
    """
    missing = [] if wish else [WISH]
    if gifts_are_sent:
        if not user.get_address():
            missing.append(ADDRESS)
        if not user.get_number():
            missing.append(NUMBER)
    return missing
