"""Активная сессия: какой профиль сейчас должен писать статистику."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.paths import data_dir

SESSION_FILENAME = "active_session.json"


def session_path() -> Path:
    return data_dir() / SESSION_FILENAME


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def set_active_profile(profile_id: int) -> None:
    _atomic_write(session_path(), json.dumps({"profile_id": int(profile_id)}))


def clear_active_profile() -> None:
    try:
        session_path().unlink()
    except OSError:
        pass


def get_active_profile() -> int | None:
    try:
        raw = session_path().read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        return int(data["profile_id"])
    except (KeyError, TypeError, ValueError):
        return None
