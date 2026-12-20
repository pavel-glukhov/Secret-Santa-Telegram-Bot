import math
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

INERT_CALLBACK = 'ignore'  # buttons that only show something (page counter, filler)


class Pagination:
    """
    One button per object, page_size objects a page, and a navigation row
    ``◀️ (page/total) ➡️`` when there is more than one page. Navigation
    buttons send ``<prefix>:<current page>``.
    """

    def __init__(
            self, objects: Any,
            page_size: int,
            callback_next_prefix: str,
            callback_back_prefix: str,
            callback_prefix: str | None = None,
            keyboard_name_or_method: str | None = None,
            callback_name_or_method: str | None = None
    ):
        self.objects = list(objects)
        self.page_size = page_size
        self.callback_next_prefix = callback_next_prefix
        self.callback_back_prefix = callback_back_prefix
        self.callback_prefix = callback_prefix
        self.object_attribute_for_keyboard_name = keyboard_name_or_method
        self.object_attribute_for_callback = callback_name_or_method

    @property
    def total_pages(self) -> int:
        return max(1, math.ceil(len(self.objects) / self.page_size))

    def inline_pagination(self, page: int) -> InlineKeyboardMarkup:
        # page comes from callback data: show the nearest existing page
        page = min(max(page, 1), self.total_pages)
        start = (page - 1) * self.page_size

        builder = InlineKeyboardBuilder()
        for item in self.objects[start:start + self.page_size]:
            builder.row(InlineKeyboardButton(
                text=self._value(item, self.object_attribute_for_keyboard_name),
                callback_data=f'{self.callback_prefix}:{self._value(item, self.object_attribute_for_callback)}',
            ))
        if self.total_pages > 1:
            builder.row(*self._navigation_row(page))
        return builder.as_markup()

    def _navigation_row(self, page: int) -> list[InlineKeyboardButton]:
        def inert(text: str) -> InlineKeyboardButton:
            return InlineKeyboardButton(text=text, callback_data=INERT_CALLBACK)

        prev_button = (InlineKeyboardButton(text='◀️', callback_data=f'{self.callback_back_prefix}:{page}')
                       if page > 1 else inert('  '))
        next_button = (InlineKeyboardButton(text='➡️', callback_data=f'{self.callback_next_prefix}:{page}')
                       if page < self.total_pages else inert('  '))
        return [prev_button, inert(f'({page}/{self.total_pages})'), next_button]

    @staticmethod
    def _value(item: Any, attribute: str | None) -> str:
        return str(getattr(item, attribute) if attribute else item)
