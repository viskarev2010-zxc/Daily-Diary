"""Форматирование длительности и границы периодов статистики."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

MONTHS_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]
MONTHS_NOMINATIVE = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
]


def format_duration(seconds: int) -> str:
    """Секунды → «2 ч 15 мин» / «45 мин» / «0 мин»."""
    seconds = max(0, int(seconds))
    if seconds == 0:
        return "0 мин"
    if seconds < 60:
        return "< 1 мин"
    hours, minutes = divmod(seconds // 60, 60)
    if hours and minutes:
        return f"{hours} ч {minutes} мин"
    if hours:
        return f"{hours} ч"
    return f"{minutes} мин"


def next_full_hour(moment: datetime | None = None) -> datetime:
    """Ближайший следующий целый час (минимальное начало плана)."""
    now = moment or datetime.now()
    return (now + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)


def period_bounds(mode: str, anchor: date) -> tuple[date, date]:
    """Границы периода (включительно) для режима day/week/month."""
    if mode == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    if mode == "month":
        start = anchor.replace(day=1)
        last_day = calendar.monthrange(start.year, start.month)[1]
        return start, start.replace(day=last_day)
    return anchor, anchor


def shift_anchor(mode: str, anchor: date, direction: int) -> date:
    """Сдвиг выбранной даты на один период вперёд/назад."""
    if mode == "week":
        return anchor + timedelta(weeks=direction)
    if mode == "month":
        month_index = anchor.year * 12 + (anchor.month - 1) + direction
        year, month = divmod(month_index, 12)
        month += 1
        day = min(anchor.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)
    return anchor + timedelta(days=direction)


def period_label(mode: str, start: date, end: date) -> str:
    """Подпись периода для заголовка."""
    if mode == "day":
        return f"{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year}"
    if mode == "month":
        return f"{MONTHS_NOMINATIVE[start.month - 1]} {start.year}"
    if start.month == end.month:
        return f"{start.day} — {end.day} {MONTHS_GENITIVE[start.month - 1]} {end.year}"
    if start.year == end.year:
        return (
            f"{start.day} {MONTHS_GENITIVE[start.month - 1]} — "
            f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
        )
    return (
        f"{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year} — "
        f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
    )
