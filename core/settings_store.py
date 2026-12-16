"""Пользовательские настройки приложения: JSON в папке данных, без БД."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.paths import data_dir

SETTINGS_FILENAME = "settings.json"
THEME_DARK = "dark"
THEME_LIGHT = "light"
DEFAULTS = {"theme": THEME_DARK}


def settings_path() -> Path:
    return data_dir() / SETTINGS_FILENAME


def load() -> dict:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    result = dict(DEFAULTS)
    if isinstance(data, dict) and data.get("theme") in (THEME_DARK, THEME_LIGHT):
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


def get_theme() -> str:
    return load()["theme"]


def set_theme(value: str) -> None:
    save({"theme": value if value in (THEME_DARK, THEME_LIGHT) else THEME_DARK})
