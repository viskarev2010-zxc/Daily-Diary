"""Системные утилиты Windows: Проводник, папки, файлы."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _normalize(path: str | Path) -> str:
    """Абсолютный путь с обратными слешами Windows (как ждёт explorer.exe)."""
    try:
        resolved = Path(path).expanduser().resolve()
    except OSError:
        resolved = Path(os.path.abspath(str(path)))
    return os.path.normpath(str(resolved))


def open_folder(path: str | Path) -> bool:
    """Открыть папку системным приложением."""
    target = _normalize(path)
    if not os.path.isdir(target):
        return False
    try:
        if sys.platform == "win32":
            os.startfile(target)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
        return True
    except OSError:
        return False


def reveal_in_explorer(path: str | Path) -> bool:
    """Открыть Проводник с выделением файла: explorer /select,"путь"."""
    target = _normalize(path)

    if sys.platform != "win32":
        parent = target if os.path.isdir(target) else os.path.dirname(target)
        return open_folder(parent)

    try:
        if os.path.exists(target):
            # Строкой без shell=True: CreateProcess сам разбирает кавычки вокруг пути,
            # а список аргументов ломает `/select,` и открывает «Документы».
            subprocess.Popen(f'explorer /select,"{target}"')
            return True
        parent = os.path.dirname(target)
        if os.path.isdir(parent):
            return open_folder(parent)
    except OSError:
        return False
    return False
