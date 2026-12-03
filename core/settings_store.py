"""Пользовательские настройки приложения: JSON в папке данных, без БД."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.paths import data_dir

SETTINGS_FILENAME = "settings.json"
CLOSE_QUIT = "quit"
CLOSE_TRAY = "tray"
DEFAULTS = {"close_behavior": CLOSE_QUIT}


def settings_path() -> Path:
    return data_dir() / SETTINGS_FILENAME


def load() -> dict:
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    result = dict(DEFAULTS)
    if isinstance(data, dict) and data.get("close_behavior") in (CLOSE_QUIT, CLOSE_TRAY):
        result["close_behavior"] = data["close_behavior"]
    return result


def save(settings: dict) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(DEFAULTS)
    payload.update({key: value for key, value in settings.items() if key in DEFAULTS})
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def get_close_behavior() -> str:
    return load()["close_behavior"]


def set_close_behavior(value: str) -> None:
    save({"close_behavior": value if value in (CLOSE_QUIT, CLOSE_TRAY) else CLOSE_QUIT})
