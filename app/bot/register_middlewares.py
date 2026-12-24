from app.bot.communication.result_delivery import PendingResultsMiddleware
from app.bot.middlewares.ban_middleware import BanMiddleware
from app.bot.middlewares.callback_answer_middleware import AutoCallbackAnswerMiddleware
from app.bot.middlewares.database_middleware import DatabaseMiddleware
from app.bot.middlewares.languages_middleware import LanguageMiddleware
from app.bot.middlewares.private_chats_middleware import PrivateChatsMiddleware
from app.bot.middlewares.room_number_middleware import RoomNumberMiddleware
from app.core.database.sessions import get_session
from app.core.redis import get_redis_client


# noinspection PyTypeChecker
def register_middlewares(dp) -> None:
    # outer, after aiogram's own one that finds the chat of the update
    dp.update.outer_middleware(PrivateChatsMiddleware())
    dp.update.middleware(DatabaseMiddleware(get_session))
    dp.update.middleware(LanguageMiddleware(get_redis_client, get_session))
    dp.update.middleware(BanMiddleware())
    # a result of the draw that did not reach the user is sent after their update
    dp.update.middleware(PendingResultsMiddleware())
    dp.callback_query.middleware(RoomNumberMiddleware())
    # outer: unhandled and failed callbacks are answered too
    dp.callback_query.outer_middleware(AutoCallbackAnswerMiddleware())