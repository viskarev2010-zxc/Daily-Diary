"""Совместимая обёртка над ui.theme (историческое имя модуля)."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from ui.theme import apply_theme, load_stylesheet

__all__ = ["apply_theme", "load_stylesheet"]
