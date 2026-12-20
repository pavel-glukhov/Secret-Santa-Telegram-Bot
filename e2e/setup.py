"""
Settings of the e2e stack: .env.e2e with generated passwords and keys.
The bot talks to the Telegram emulator (e2e/telegram_server.py), so neither
a real bot token nor real accounts are needed. Values already in .env.e2e
are kept.

    python e2e/setup.py
"""
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env.e2e"

# the five emulated users: (id, first name, last name, username, language of the Telegram app)
USERS = [
    (5000001, "Olga", "Owner", "olga_e2e", "en"),
    (5000002, "Alice", "Player", "alice_e2e", "ru"),
    (5000003, "Boris", "Player", "boris_e2e", "en"),
    (5000004, "Chloe", "Player", None, "en"),
    (5000005, "Dan", "Admin", "dan_e2e", "en"),
]
ADMIN_ID = USERS[-1][0]

SETTINGS = {
    "TELEGRAM_API_SERVER": "http://telegram:8081",
    "TELEGRAM_TEST_SERVER": "false",
    "TELEGRAM_TOKEN": "7000000001:E2E-emulated-token-not-a-real-one-xx",
    "TELEGRAM_LOGIN": "santa_e2e_bot",
    "TELEGRAM_CHAT_ID": str(ADMIN_ID),
    "SUPPORT_ACCOUNT": "santa_e2e_support",
    "ROOM_NUMBER_LENGTH": "6",
    "USER_ROOMS_LIMIT": "3",
    "DATABASE_NAME": "santa_e2e",
    "DATABASE_USER": "santa",
    "DATABASE_PORT": "5432",
    "DATABASE_HOST": "db",
    "POOL_SIZE": "5",
    "MAX_OVERFLOW": "10",
    "REDIS_DB": "0",
    "REDIS_HOST": "redis",
    "REDIS_PORT": "6379",
    "DOMAIN_NAME": "example.com",
    "EMAIL": "e2e@example.com",
    "SERVER_TIMEZONE": "Asia/Almaty",
}


def read_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}
    pairs = (line.split("=", 1) for line in ENV_FILE.read_text(encoding="utf-8").splitlines()
             if "=" in line and not line.lstrip().startswith("#"))
    return {key.strip(): value.strip() for key, value in pairs}


def main() -> None:
    env = read_env()
    for key, value in SETTINGS.items():
        env[key] = value
    env.setdefault("ENCRYPT_SECRET_KEY", Fernet.generate_key().decode())
    env.setdefault("DATABASE_PASSWORD", secrets.token_urlsafe(16))
    env.setdefault("REDIS_PASSWORD", secrets.token_urlsafe(16))
    lines = ["# made by e2e/setup.py: the bot of the e2e stack talks to the Telegram emulator", ""]
    lines += [f"{key}={value}" for key, value in env.items()]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"Written: {ENV_FILE.name}")


if __name__ == "__main__":
    main()
