"""Загрузка QSS-темы."""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from core.paths import resource_dir

_THEME_FILE = resource_dir() / "ui" / "theme.qss"
_FONT_DIR = resource_dir() / "ui" / "fonts"


def _load_fonts() -> None:
    """Подключить встроенные шрифты Roboto (Regular/Medium/Bold)."""
    if not _FONT_DIR.is_dir():
        return
    for path in sorted(_FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))

_FALLBACK = """
QWidget { background: #14161d; color: #e6e9f2; }
QPushButton { background: #232838; border: 1px solid #2e3548; border-radius: 0; padding: 7px 14px; }
"""


def load_stylesheet() -> str:
    try:
        return _THEME_FILE.read_text(encoding="utf-8")
    except OSError:
        return _FALLBACK


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    _load_fonts()
    app.setFont(QFont("Roboto", 10))
    app.setStyleSheet(load_stylesheet())
