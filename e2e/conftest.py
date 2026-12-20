import pytest

from e2e.driver import User, emulator
from e2e.setup import USERS


@pytest.fixture(scope="session", autouse=True)
def stack():
    try:
        emulator("health")
    except Exception as e:  # noqa: BLE001
        pytest.exit(f"The e2e stack is not running ({e}): python scripts/e2e.py up", returncode=2)


@pytest.fixture(scope="session")
def users() -> dict[str, User]:
    """Olga owns the room, Dan administers the bot; Chloe's name has HTML characters."""
    names = {}
    for user_id, first_name, last_name, username, language in USERS:
        if first_name == "Chloe":
            first_name = "Chloe <3 & Co"
        names[first_name.split()[0].lower()] = User(user_id, first_name, last_name, username, language)
    return names
