"""
The scheduler keeps in Redis the import path of a job's function: a renamed or
moved function loses every draw scheduled before the upgrade.
"""
import pytest
from apscheduler.util import obj_to_ref, ref_to_obj

from app.bot.communication.contacts_cleanup import delete_old_contacts
from app.bot.communication.draw_recovery import recover_draws
from app.bot.communication.draw_reminder import send_draw_reminder
from app.bot.communication.exchange_reminder import send_exchange_followup, send_exchange_reminder
from app.bot.communication.group_cards import refresh_cards
from app.bot.communication.result_mailing import send_result_of_game

# do not change a path here: keep the old name importable instead
STORED = {
    "app.bot.communication.result_mailing:send_result_of_game": send_result_of_game,
    "app.bot.communication.draw_reminder:send_draw_reminder": send_draw_reminder,
    "app.bot.communication.exchange_reminder:send_exchange_reminder": send_exchange_reminder,
    "app.bot.communication.exchange_reminder:send_exchange_followup": send_exchange_followup,
    "app.bot.communication.draw_recovery:recover_draws": recover_draws,
    "app.bot.communication.group_cards:refresh_cards": refresh_cards,
    "app.bot.communication.contacts_cleanup:delete_old_contacts": delete_old_contacts,
}


@pytest.mark.parametrize("path", STORED)
def test_a_stored_job_finds_its_function(path):
    assert ref_to_obj(path) is STORED[path]
    assert obj_to_ref(STORED[path]) == path
