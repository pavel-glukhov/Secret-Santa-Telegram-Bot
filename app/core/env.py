"""
The local .env file. Only the entry points read it (polling, manage.py,
alembic): importing the configuration must not pull a developer's .env into
other environments such as the tests. In Docker the variables come from
env_file; values already set in the environment always take precedence.
"""
import os

from dotenv import load_dotenv

ROOT_PATH = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


def load_local_env() -> None:
    load_dotenv(os.path.join(ROOT_PATH, '.env'), override=False)
