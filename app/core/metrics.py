"""
The metrics of the bot in the format of Prometheus, served by app/runtimes/monitoring.py when METRICS_ENABLED is set.

No names, ids or room numbers here: a label must have few values, and the metrics are not a place for personal data.
Counters start from zero with the process; what lives in the database is read when Prometheus asks.
"""
import logging

from prometheus_client import Counter, Gauge, Histogram

INFO = Gauge('santa_info', 'Always 1; the version and the mode of the bot', ['version', 'mode'])

SERVICE_UP = Gauge('santa_service_up', '1 while the service answers', ['service'])
LOCK_HELD = Gauge('santa_instance_lock_held', '1 while this instance is the one that works with Redis')

UPDATE_SECONDS = Histogram('santa_update_seconds', 'Handling of an update of Telegram', ['type'],
                           buckets=(.05, .1, .25, .5, 1, 2.5, 5, 10, 30))
UNHANDLED_ERRORS = Counter('santa_unhandled_errors', 'Updates that ended with an error no handler expected')
LOG_RECORDS = Counter('santa_log_records', 'Records of the log from WARNING up', ['level'])

MESSAGES = Counter('santa_messages', 'Messages the bot sent on its own: results, reminders, notices, broadcasts',
                   ['result'])
SEND_RETRIES = Counter('santa_message_retries', 'Attempts to send a message that are repeated', ['reason'])

# not "job": Prometheus keeps this label for itself and would rename ours
JOBS = Counter('santa_jobs', 'Jobs the scheduler ran', ['task', 'result'])
JOBS_SCHEDULED = Gauge('santa_jobs_scheduled', 'Jobs waiting in the scheduler', ['task'])

DRAWS = Counter('santa_draws', 'Draws whose time came', ['result'])
DRAWS_OVERDUE = Gauge('santa_draws_overdue', 'Draws more than 5 minutes late or not finished')
RESULTS_UNDELIVERED = Gauge('santa_results_undelivered', 'Santas whose result of a finished draw did not arrive yet')

USERS = Gauge('santa_users', 'Users by state', ['state'])
ROOMS = Gauge('santa_rooms', 'Rooms by state', ['state'])

# the values known beforehand start at 0: an alert sees the very first increase
for _result in ('delivered', 'blocked', 'failed'):
    MESSAGES.labels(_result)
for _reason in ('flood_limit', 'connection'):
    SEND_RETRIES.labels(_reason)
for _result in ('held', 'not_enough_players', 'postponed'):
    DRAWS.labels(_result)
for _level in ('WARNING', 'ERROR', 'CRITICAL'):
    LOG_RECORDS.labels(_level)


class LogCounter(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        LOG_RECORDS.labels(record.levelname).inc()
