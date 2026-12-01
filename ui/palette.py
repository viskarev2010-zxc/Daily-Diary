"""Общая палитра цветов для записей и пресетов."""

from __future__ import annotations

COLOR_PALETTE: tuple[tuple[str, str], ...] = (
    ("#3b82f6", "Синий"),
    ("#10b981", "Зелёный"),
    ("#e0a458", "Оранжевый"),
    ("#e5686c", "Красный"),
    ("#a57be0", "Фиолетовый"),
    ("#3fb8c4", "Бирюзовый"),
    ("#f472b6", "Розовый"),
    ("#7a8ca8", "Серый"),
)


def palette_color(index: int) -> str:
    return COLOR_PALETTE[index % len(COLOR_PALETTE)][0]


def color_name(hex_color: str) -> str:
    for value, name in COLOR_PALETTE:
        if value.lower() == hex_color.lower():
            return name
    return "Свой цвет"
