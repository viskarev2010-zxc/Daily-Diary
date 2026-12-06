"""Единая тема Daily Diary: токены, QSS-шаблон и переключение light/dark."""

from __future__ import annotations

import re

from PySide6.QtCore import QEasingCurve
from PySide6.QtGui import QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from core.paths import resource_dir

MODE_DARK = "dark"
MODE_LIGHT = "light"
MODES = (MODE_DARK, MODE_LIGHT)

# Тайминги (мс) и геометрия анимаций (px).
DURATION = {
    "page": 140,
    "nav": 150,
    "micro": 140,
    "hover": 120,
    "stagger": 24,
    "chart": 340,
    "pulse": 1500,
    "fade": 150,
    "notify": 180,
}
EASING = {
    "out_cubic": QEasingCurve.Type.OutCubic,
    "in_out_sine": QEasingCurve.Type.InOutSine,
}
PAGE_SLIDE = 10
RADIUS = {"card": 12, "control": 8, "small": 8, "badge": 8}

# Цвета, которые нужны Python-виджетам (QPainter, эффекты, inline-стили).
TOKENS = {
    MODE_DARK: {
        "bg": "#14161d",
        "card": "#1a1e29",
        "card_border": "#242938",
        "text": "#e6e9f2",
        "title": "#f2f5fc",
        "muted": "#7d869b",
        "hint": "#98a2b8",
        "accent": "#4f7cf0",
        "accent_hover": "#5f8bf5",
        "accent_soft": "#232c45",
        "grid": "#1f2433",
        "grid_strong": "#2a3040",
        "heat_empty": "#232838",
        "heat_outside": "#1a1e29",
        "shadow": "#000000",
        "now": "#4f7cf0",
        "danger": "#e5686c",
        "danger_soft": "#2a1c22",
        "success": "#4CAF87",
        "entry_text": "#ffffff",
        "entry_time": "#c6cfe4",
    },
    MODE_LIGHT: {
        "bg": "#f3f5fa",
        "card": "#ffffff",
        "card_border": "#e2e6ef",
        "text": "#1d2433",
        "title": "#141a26",
        "muted": "#6b7488",
        "hint": "#5f6b82",
        "accent": "#3f6ae0",
        "accent_hover": "#355fc9",
        "accent_soft": "#dfe7fb",
        "grid": "#e6eaf2",
        "grid_strong": "#d8dde8",
        "heat_empty": "#e9edf5",
        "heat_outside": "#f7f8fc",
        "shadow": "#1a2436",
        "now": "#3f6ae0",
        "danger": "#d0434a",
        "danger_soft": "#fbe9ea",
        "success": "#2e9a6f",
        "entry_text": "#1d2433",
        "entry_time": "#4f5a70",
    },
}

# Маппинг цветов тёмного QSS-шаблона на светлую палитру.
_LIGHT_MAP = {
    "#14161d": "#f3f5fa",
    "#141821": "#ffffff",
    "#181b24": "#ffffff",
    "#151922": "#f7f8fc",
    "#1a1e29": "#ffffff",
    "#1c2130": "#f7f8fc",
    "#1d2331": "#eef1f8",
    "#1f2433": "#e6eaf2",
    "#161a23": "#f7f8fc",
    "#171b24": "#ffffff",
    "#1b1f2a": "#eef1f7",
    "#1b2030": "#eef2fb",
    "#1b2135": "#e8edfb",
    "#1e2331": "#eef1f8",
    "#202533": "#eaeef7",
    "#222736": "#e9edf6",
    "#232838": "#eef1f7",
    "#232c45": "#dfe7fb",
    "#242938": "#e2e6ef",
    "#2a3145": "#e4e8f2",
    "#2a1c22": "#fbe9ea",
    "#2a3040": "#d8dde8",
    "#2c3347": "#d5dae6",
    "#2c3652": "#d3dcf3",
    "#2e3548": "#d9dee8",
    "#333b50": "#c6cddb",
    "#333c54": "#d5dae6",
    "#33405e": "#c9d2e6",
    "#3a4152": "#c2c9d6",
    "#3a4560": "#b9c2d4",
    "#3d2a30": "#f0c9cc",
    "#445070": "#adb7c9",
    "#565e70": "#9aa3b5",
    "#5a3540": "#e5aeb4",
    "#5a6274": "#8a93a6",
    "#6a7285": "#8b94a7",
    "#7d869b": "#6b7488",
    "#8b93a7": "#697287",
    "#98a2b8": "#5f6b82",
    "#aab2c5": "#4f5a70",
    "#aab3c6": "#4f5a70",
    "#c6cfe4": "#3c465c",
    "#cfd6e6": "#3c465c",
    "#dfe4f0": "#2f394d",
    "#e6e9f2": "#1d2433",
    "#e8ecf6": "#1d2433",
    "#f2f5fc": "#141a26",
    "#ffffff": "#0f141f",
    "#4f7cf0": "#3f6ae0",
    "#5f8bf5": "#4f7af0",
    "#3f6ad8": "#355fc9",
    "#7aa2ff": "#2f5fd0",
    "#a6c0ff": "#4a78e0",
    "#4caf87": "#2e9a6f",
    "#e5686c": "#d0434a",
    "#ef7a7e": "#d0434a",
}

_LIGHT_OVERRIDES = """
QPushButton#Primary, QPushButton#Primary:hover, QPushButton#Primary:pressed {
    color: #ffffff;
}
QLineEdit, QTextEdit, QPlainTextEdit, QTimeEdit, QDateEdit, QSpinBox, QComboBox,
QListWidget, QCalendarWidget QAbstractItemView:enabled, QTableWidget {
    selection-color: #ffffff;
}
"""

_QSS_FILE = resource_dir() / "ui" / "theme.qss"
_FONT_DIR = resource_dir() / "ui" / "fonts"

_FALLBACK = """
QWidget { background: #14161d; color: #e6e9f2; }
QPushButton { background: #232838; border: 1px solid #2e3548; border-radius: 8px;
    padding: 7px 14px; }
"""

_mode = MODE_DARK
_fonts_loaded = False
_hex_re = re.compile(r"#[0-9a-fA-F]{6}")


def current_mode() -> str:
    return _mode


def color(name: str) -> str:
    return TOKENS[_mode][name]


def qcolor(name: str) -> QColor:
    return QColor(TOKENS[_mode][name])


def _light_qss(qss: str) -> str:
    def replace(match: re.Match) -> str:
        return _LIGHT_MAP.get(match.group(0).lower(), match.group(0))

    return _hex_re.sub(replace, qss) + _LIGHT_OVERRIDES


def stylesheet(mode: str = MODE_DARK) -> str:
    try:
        qss = _QSS_FILE.read_text(encoding="utf-8")
    except OSError:
        qss = _FALLBACK
    if mode == MODE_LIGHT:
        return _light_qss(qss)
    return qss


def load_stylesheet(mode: str = MODE_DARK) -> str:
    return stylesheet(mode)


def _load_fonts() -> None:
    global _fonts_loaded
    if _fonts_loaded or not _FONT_DIR.is_dir():
        return
    for path in sorted(_FONT_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    _fonts_loaded = True


def apply_theme(app: QApplication, mode: str = MODE_DARK) -> None:
    global _mode
    _mode = mode if mode in TOKENS else MODE_DARK
    app.setStyle("Fusion")
    _load_fonts()
    app.setFont(QFont("Roboto", 10))
    app.setStyleSheet(stylesheet(_mode))
