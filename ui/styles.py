"""Загрузка QSS-темы."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

_THEME_FILE = Path(__file__).resolve().parent / "theme.qss"

_FALLBACK = """
QWidget { background: #14161d; color: #e6e9f2; }
QPushButton { background: #232838; border: 1px solid #2e3548; border-radius: 8px; padding: 7px 14px; }
"""


def load_stylesheet() -> str:
    try:
        return _THEME_FILE.read_text(encoding="utf-8")
    except OSError:
        return _FALLBACK


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(load_stylesheet())
