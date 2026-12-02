"""Состояние фонового трекера: heartbeat-файл, запуск и мягкая остановка."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from core.paths import PROJECT_DIR, data_dir, is_frozen

STATUS_FILENAME = "tracker_status.json"
STOP_FILENAME = "tracker.stop"
HEARTBEAT_TIMEOUT = 20.0
TRACKER_SCRIPT = PROJECT_DIR / "tracker.py"
TRACKER_EXE = "DailyDiaryTracker.exe"


def status_path() -> Path:
    return data_dir() / STATUS_FILENAME


def stop_path() -> Path:
    return data_dir() / STOP_FILENAME


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_status(pid: int | None = None) -> None:
    payload = {"pid": int(pid if pid is not None else os.getpid()), "updated": time.time()}
    _atomic_write(status_path(), json.dumps(payload))


def read_status() -> dict | None:
    try:
        data = json.loads(status_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def clear_status() -> None:
    try:
        status_path().unlink()
    except OSError:
        pass


def is_running() -> bool:
    """Трекер жив, если heartbeat обновлялся не позднее HEARTBEAT_TIMEOUT секунд назад."""
    data = read_status()
    if not data:
        return False
    try:
        updated = float(data.get("updated", 0))
    except (TypeError, ValueError):
        return False
    return (time.time() - updated) < HEARTBEAT_TIMEOUT


def request_stop() -> None:
    _atomic_write(stop_path(), str(time.time()))


def is_stop_requested() -> bool:
    return stop_path().exists()


def clear_stop_request() -> None:
    try:
        stop_path().unlink()
    except OSError:
        pass


def _launcher() -> str:
    """pythonw.exe из текущего окружения (без консольного окна)."""
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe":
        candidate = exe.with_name("pythonw.exe")
        if candidate.exists():
            return str(candidate)
    return str(exe)


def start_tracker() -> bool:
    """Запустить трекер отдельным процессом без консоли.

    В сборке используется DailyDiaryTracker.exe рядом с DailyDiary.exe,
    при запуске из исходников — pythonw.exe tracker.py.
    """
    if is_running():
        return False
    clear_stop_request()
    clear_status()

    if is_frozen():
        tracker_exe = Path(sys.executable).parent / TRACKER_EXE
        if not tracker_exe.exists():
            return False
        command = [str(tracker_exe)]
        workdir = tracker_exe.parent
    else:
        if not TRACKER_SCRIPT.exists():
            return False
        command = [_launcher(), str(TRACKER_SCRIPT)]
        workdir = PROJECT_DIR

    flags = 0
    if sys.platform == "win32":
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
        flags = 0x00000008 | 0x00000200 | 0x08000000

    try:
        subprocess.Popen(
            command,
            cwd=str(workdir),
            creationflags=flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError:
        return False
    return True


def stop_tracker() -> bool:
    """Мягкая остановка: трекер сам дописывает данные и завершается."""
    if not is_running():
        clear_status()
        clear_stop_request()
        return False
    request_stop()
    return True
