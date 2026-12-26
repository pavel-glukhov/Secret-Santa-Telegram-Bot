if __name__ == "__main__":
    # before the application modules: they read the configuration on import
    from app.core.env import load_local_env
    load_local_env()

import asyncio  # noqa: E402
import logging  # noqa: E402
import signal
import sys
from contextlib import suppress

from aiogram.exceptions import TelegramAPIError
from app.bot.communication.broadcast import cancel_broadcast
from app.bot.loader import bot, dp
from app.runtimes import monitoring
from app.runtimes.startup import (StartupError, close_storage, init_application,
                               stop_scheduler, use_redis_storage)
from app.core.config.app_config import load_config, setup_logging

# not __name__: run with "python -m" it is "__main__", a logger logging.yaml does not know
logger = logging.getLogger("app.runtimes.polling")


class PollingApp:
    def __init__(self):
        self._stop_event = asyncio.Event()
        self._polling_task = None

    async def start(self):
        """Raises StartupError when a required service is unavailable."""
        config = load_config()
        setup_logging(config)

        await init_application(config)
        use_redis_storage(config)

        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Bot started in POLLING mode")

        # aiogram's own signal handlers would stop only the polling, and the
        # process would be killed without shutdown(): the instance lock stays held.
        # shutdown() closes the session as well, after it has paused the broadcast
        self._polling_task = asyncio.create_task(dp.start_polling(bot, handle_signals=False,
                                                                  close_bot_session=False),
                                                 name="aiogram-polling")
        # polling that ends by itself (an error) stops the application too
        self._polling_task.add_done_callback(lambda _: self._stop_event.set())

        await self._stop_event.wait()
        logger.info("Shutdown signal received")

        await self.shutdown()

    async def shutdown(self):
        await monitoring.stop()
        logger.info("Cancelling polling task")
        if self._polling_task:
            self._polling_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._polling_task

        logger.info("Pausing the broadcast in progress")
        await cancel_broadcast()

        logger.info("Stopping scheduler")
        stop_scheduler()

        logger.info("Closing FSM storage and bot session")
        await close_storage()
        await bot.session.close()
        logger.info("Polling shutdown completed")

    def stop(self):
        logger.info("Stop signal received")
        self._stop_event.set()


async def release_after_failure() -> None:
    """
    After a failure past the startup checks the scheduler runs, the lock is
    held and the FSM storage and the bot session are open.
    """
    await monitoring.stop()
    await cancel_broadcast()
    stop_scheduler()
    await close_storage()
    await bot.session.close()


async def main() -> int:
    """Run the bot; returns the process exit code."""
    app = PollingApp()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, app.stop)
        except NotImplementedError:
            pass

    try:
        await app.start()
        return 0
    except StartupError as e:
        logger.critical(str(e))
        await bot.session.close()
        return 1
    except TelegramAPIError:
        logger.exception("Telegram API error")
        await release_after_failure()
        return 1
    except Exception:
        logger.exception("Unexpected polling error")
        await release_after_failure()
        return 1
    finally:
        logger.info("Exiting application")


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        logger.info("Application stopped by user")
