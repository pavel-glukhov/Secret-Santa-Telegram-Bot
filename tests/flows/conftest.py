"""
The global error handler (app.bot.handlers.errors) catches every exception of
a handler, so a crash would no longer reach the test. Any error it reports
fails the test, unless the test is marked ``bot_errors_expected``.
"""
import logging

import pytest

ERRORS_LOGGER = "app.bot.handlers.errors"


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "bot_errors_expected: the test provokes an error the global error handler must catch",
    )


class _Collector(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.ERROR)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture(autouse=True)
def bot_errors(request):
    collector = _Collector()
    logger = logging.getLogger(ERRORS_LOGGER)
    logger.addHandler(collector)
    yield collector.records
    logger.removeHandler(collector)
    if collector.records and not request.node.get_closest_marker("bot_errors_expected"):
        formatter = logging.Formatter()
        details = "\n\n".join(
            record.getMessage() + ("\n" + formatter.formatException(record.exc_info) if record.exc_info else "")
            for record in collector.records
        )
        pytest.fail("A handler raised, the global error handler caught it:\n" + details)
