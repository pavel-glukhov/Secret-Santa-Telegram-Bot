from aiogram.fsm.state import State, StatesGroup


class ChangeAddress(StatesGroup):
    waiting_for_address_information = State()


class ChangeUserName(StatesGroup):
    waiting_for_first_name = State()
    waiting_for_last_name = State()


class ChangePhoneNumber(StatesGroup):
    waiting_for_phone_number = State()


# the old misspelled name, kept for code that still imports it
ChangePhoneNuber = ChangePhoneNumber


class DeleteUserInformation(StatesGroup):
    waiting_for_conformation = State()
