from aiogram.fsm.state import State, StatesGroup


class DeleteRoom(StatesGroup):
    waiting_conformation = State()


class CreateRoom(StatesGroup):
    waiting_for_room_name = State()
    waiting_for_room_budget = State()
    waiting_for_delivery_mode = State()
    waiting_for_owner_plays = State()
    waiting_for_room_wishes = State()


class ChangeOwner(StatesGroup):
    waiting_for_owner_name = State()


class JoinRoom(StatesGroup):
    waiting_for_room_number = State()
    waiting_for_pin = State()
    waiting_for_wishes = State()


class SetRoomPin(StatesGroup):
    waiting_for_pin = State()


class ChangeRoomName(StatesGroup):
    waiting_for_room_name = State()


class ChangeBudget(StatesGroup):
    waiting_for_budget = State()


class TrackingNumber(StatesGroup):
    waiting_for_number = State()


class ExchangeDatePicker(StatesGroup):
    picking_date = State()
