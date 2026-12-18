from aiogram.fsm.state import State, StatesGroup


class DateTimePicker(StatesGroup):
    picking_datetime = State()
