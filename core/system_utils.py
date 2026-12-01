"""Системные утилиты Windows: Проводник, папки, файлы."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_folder(path: str | Path) -> bool:
    """Открыть папку (или файл) системным приложением."""
    target = Path(path)
    if not target.exists():
        return False
    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True
    except OSError:
        return False


def reveal_in_explorer(path: str | Path) -> bool:
    """Открыть Проводник с выделением файла (explorer /select,"path")."""
    target = Path(path).expanduser()
    try:
        target = target.resolve()
    except OSError:
        pass

    if sys.platform != "win32":
        return open_folder(target if target.is_dir() else target.parent)

    try:
        if target.exists():
            subprocess.Popen(["explorer", f"/select,{target}"])
            return True
        if target.parent.exists():
            subprocess.Popen(["explorer", str(target.parent)])
            return True
    except OSError:
        return False
    return False
