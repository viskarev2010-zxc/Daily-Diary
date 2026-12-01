"""Определение каталога данных: папка проекта или %LOCALAPPDATA%\\DailyDiary."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "DailyDiary"
PROJECT_DIR = Path(__file__).resolve().parent.parent

_cached_dir: Path | None = None


def _is_writable(directory: Path) -> bool:
    probe = directory / ".dd_write_probe"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def data_dir() -> Path:
    """Каталог для БД и служебных файлов (создаётся при первом обращении)."""
    global _cached_dir
    if _cached_dir is not None:
        return _cached_dir

    if PROJECT_DIR.exists() and _is_writable(PROJECT_DIR):
        _cached_dir = PROJECT_DIR
        return _cached_dir

    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    fallback = Path(base) / APP_NAME
    fallback.mkdir(parents=True, exist_ok=True)
    _cached_dir = fallback
    return _cached_dir


def database_path() -> Path:
    return data_dir() / "diary.db"
