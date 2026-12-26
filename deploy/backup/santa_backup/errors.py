class BackupError(Exception):
    """A text for the administrator: goes to the log and to Telegram, so no passwords in it."""


class ConfigError(BackupError):
    pass
