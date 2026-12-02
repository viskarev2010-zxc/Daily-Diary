"""Пути приложения: единая папка данных, папка exe и папка ресурсов."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "DailyDiary"
PROJECT_DIR = Path(__file__).resolve().parent.parent

# Единая папка данных для запуска из исходников и из собранных .exe.
DATA_DIR = Path(r"C:\Users\Gamer\Documents\My Games\Daily Diary")

_prepared = False


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Папка рядом с исполняемым файлом (или корень проекта при запуске из .py)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return PROJECT_DIR


def resource_dir() -> Path:
    """Папка с ресурсами: _MEIPASS (frozen) или корень проекта."""
    if is_frozen():
        bundled = getattr(sys, "_MEIPASS", None)
        if bundled:
            return Path(bundled)
    return PROJECT_DIR


def _legacy_database_dirs() -> list[Path]:
    """Где могли остаться старые БД: корень проекта, LOCALAPPDATA, папка exe."""
    candidates = [PROJECT_DIR]

    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / APP_NAME)

    if is_frozen():
        candidates.append(app_dir())

    unique: list[Path] = []
    for folder in candidates:
        if folder != DATA_DIR and folder not in unique:
            unique.append(folder)
    return unique


def _migrate_database() -> None:
    """Один раз перенести существующую diary.db в папку данных."""
    target = DATA_DIR / "diary.db"
    if target.exists():
        return

    for folder in _legacy_database_dirs():
        source = folder / "diary.db"
        if not source.exists():
            continue
        try:
            shutil.copy2(source, target)
            for suffix in ("-wal", "-shm"):
                side = folder / f"diary.db{suffix}"
                if side.exists():
                    shutil.copy2(side, DATA_DIR / f"diary.db{suffix}")
        except OSError:
            for name in ("diary.db", "diary.db-wal", "diary.db-shm"):
                try:
                    (DATA_DIR / name).unlink()
                except OSError:
                    pass
        return


def data_dir() -> Path:
    """Единый каталог данных (создаётся при первом обращении)."""
    global _prepared
    if not _prepared:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _migrate_database()
        _prepared = True
    return DATA_DIR


def database_path() -> Path:
    return data_dir() / "diary.db"
