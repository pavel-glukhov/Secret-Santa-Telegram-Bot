if __name__ == "__main__":
    # before the application modules: they read the configuration on import
    from app.core.env import load_local_env
    load_local_env()

import argparse  # noqa: E402
import asyncio
import logging
from cryptography.fernet import Fernet
import requests

from app.core.config.app_config import load_config, webhook_settings
from app.core.database.repo.users import UserRepo
from app.core.database.sessions import get_session
logger = logging.getLogger(__name__)


#async def update_user_permissions(telegram_user_id, is_superuser: bool):
#
#    with get_session() as session:
#        user = await UserRepo(session).get_user_or_none(int(telegram_user_id))
#        if user:
#            await UserRepo(session).update_user(int(telegram_user_id),
#                                                is_superuser=is_superuser)
#        return True if user else False

async def update_user_permissions(telegram_user_id, is_superuser: bool):
    async with get_session() as session:
        user_repo = UserRepo(session)

        user = await user_repo.get_user_or_none(int(telegram_user_id))

        if user:
            await user_repo.update_user(
                int(telegram_user_id),
                is_superuser=is_superuser
            )

        return user is not None


def set_superuser(telegram_user_id):
    result = asyncio.run(update_user_permissions(telegram_user_id, True))
    if result:
        return print(f'Superuser rights have been set.')
    return print(f'Check entered telegram ID')


def remove_superuser(telegram_user_id):
    result = asyncio.run(update_user_permissions(telegram_user_id, False))
    if result:
        return print(f'Superuser rights have been removed.')
    return print(f'Check entered telegram ID')


def register_webhook():
    """Point the webhook to the path the webhook runtime listens on."""
    config = load_config()
    params = {'url': webhook_settings(config)['webhook_url']}
    if config.web.webhook_secret:
        params['secret_token'] = config.web.webhook_secret

    response = requests.post(
        f'https://api.telegram.org/bot{config.bot.token}/setWebhook',
        data=params,
        timeout=10,
    )
    data = response.json()
    print(f'Result: {data.get("result")}')
    print(f'Result: {data.get("description")}')

def generate_encryption_key():
    print(Fernet.generate_key().decode())

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description='Secret Santa Bot Configuration.')
    subparsers = parser.add_subparsers(title='Allowed Commands:',
                                       dest='command')
    set_superuser_parser = subparsers.add_parser(
        'set_superuser',
        help='Set administrator rights to user.')
    set_superuser_parser.add_argument('telegram_id', type=int,
                                      help='Administrator TelegramID')
    
    remove_superuser_parser = subparsers.add_parser(
        'remove_superuser',
        help='Remove administrator rights from user.')
    remove_superuser_parser.add_argument('telegram_id', type=int,
                                         help='Administrator TelegramID')
    
    register_webhook_parser = subparsers.add_parser(
        'register_webhook',
        help='Set telegram webhook url.')

    generate_encryption_key_parser = subparsers.add_parser(
        'generate_key',
        help='Generate base64 encryption key')

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
    elif args.command == 'set_superuser':
        set_superuser(args.telegram_id)
    elif args.command == 'remove_superuser':
        remove_superuser(args.telegram_id)
    elif args.command == 'register_webhook':
        register_webhook()
    elif args.command == 'generate_key':
        generate_encryption_key()
    else:
        print("Incorrect command.")
