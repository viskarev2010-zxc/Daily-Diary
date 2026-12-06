"""Пользовательские настройки приложения: JSON в папке данных, без БД."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.paths import data_dir

SETTINGS_FILENAME = "settings.json"
CLOSE_QUIT = "quit"
CLOSE_TRAY = "tray"
THEME_DARK = "dark"
THEME_LIGHT = "light"
DEFAULTS = {"close_behavior": CLOSE_QUIT, "theme": THEME_DARK}


def settings_path() -> Path:
    return data_dir() / SETTINGS_FILENAME


def load() -> dict:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    result = dict(DEFAULTS)
    if isinstance(data, dict):
        if data.get("close_behavior") in (CLOSE_QUIT, CLOSE_TRAY):
            result["close_behavior"] = data["close_behavior"]
        if data.get("theme") in (THEME_DARK, THEME_LIGHT):
            result["theme"] = data["theme"]
    return result


def save(settings: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = load()
    payload.update({key: value for key, value in settings.items() if key in DEFAULTS})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def get_close_behavior() -> str:
    return load()["close_behavior"]


def set_close_behavior(value: str) -> None:
    save({"close_behavior": value if value in (CLOSE_QUIT, CLOSE_TRAY) else CLOSE_QUIT})


def get_theme() -> str:
    return load()["theme"]


def set_theme(value: str) -> None:
    save({"theme": value if value in (THEME_DARK, THEME_LIGHT) else THEME_DARK})
