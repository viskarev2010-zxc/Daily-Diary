"""Daily Diary — лёгкий фоновый трекер активности (WinAPI через ctypes).

Запуск:  pythonw.exe tracker.py   (без консольного окна)
Опрос:   5 секунд, AFK-пауза после 5 минут без ввода,
Сброс в БД: 1 раз в 60 секунд одной транзакцией.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
if not getattr(sys, "frozen", False) and str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from core.active_session import get_active_profile
from core.paths import data_dir
from core.tracker_state import (
    clear_status,
    clear_stop_request,
    is_running,
    is_stop_requested,
    write_status,
)
from database import crud
from database.connection import Database

POLL_SECONDS = 5
FLUSH_SECONDS = 60
AFK_SECONDS = 300
MAX_APP_LEN = 64
MAX_TITLE_LEN = 256
LOG_MAX_BYTES = 512 * 1024

BROWSER_SUFFIXES: dict[str, tuple[str, ...]] = {
    "chrome.exe": (" - Google Chrome", " – Google Chrome", " — Google Chrome"),
    "msedge.exe": (" - Microsoft Edge", " – Microsoft Edge", " — Microsoft Edge"),
    "firefox.exe": (" — Mozilla Firefox", " - Mozilla Firefox"),
    "brave.exe": (" - Brave", " — Brave"),
    "opera.exe": (" - Opera", " — Opera"),
    "vivaldi.exe": (" - Vivaldi", " — Vivaldi"),
    "yandex.exe": (" - Яндекс.Браузер", " — Яндекс.Браузер", " - Yandex"),
}


def _log(message: str) -> None:
    try:
        path = data_dir() / "tracker.log"
        if path.exists() and path.stat().st_size > LOG_MAX_BYTES:
            path.write_text("", encoding="utf-8")
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{stamp}  {message}\n")
    except OSError:
        pass


# ------------------------------------------------------------------ WinAPI
if sys.platform == "win32":
    import ctypes.wintypes as wt

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]

    _user32.GetForegroundWindow.restype = wt.HWND
    _user32.GetWindowTextLengthW.argtypes = [wt.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wt.DWORD
    _user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
    _user32.GetLastInputInfo.restype = wt.BOOL

    _kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _kernel32.OpenProcess.restype = wt.HANDLE
    _kernel32.CloseHandle.argtypes = [wt.HANDLE]
    _kernel32.CloseHandle.restype = wt.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wt.HANDLE,
        wt.DWORD,
        wt.LPWSTR,
        ctypes.POINTER(wt.DWORD),
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wt.BOOL
    _kernel32.GetTickCount64.restype = ctypes.c_ulonglong

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def idle_seconds() -> float:
    """Секунды с последнего ввода пользователя (мышь/клавиатура)."""
    if sys.platform != "win32":
        return 0.0
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    if not _user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    elapsed_ms = (_kernel32.GetTickCount64() - info.dwTime) & 0xFFFFFFFF
    return elapsed_ms / 1000.0


def process_name(pid: int) -> str:
    """Имя .exe по PID активного процесса."""
    handle = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wt.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not _kernel32.QueryFullProcessImageNameW(
            handle, 0, buffer, ctypes.byref(size)
        ):
            return ""
        return Path(buffer.value).name
    finally:
        _kernel32.CloseHandle(handle)


def foreground_info() -> tuple[str, str] | None:
    """(имя exe в нижнем регистре, заголовок окна) активного окна."""
    if sys.platform != "win32":
        return None
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return None

    length = _user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 2)
    _user32.GetWindowTextW(hwnd, buffer, length + 2)
    title = buffer.value.strip()

    pid = wt.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return None

    exe = process_name(pid.value)
    if not exe:
        return None
    return exe.lower(), title


def clean_title(exe: str, title: str) -> str:
    """Убрать суффикс браузера (« - Google Chrome») из заголовка вкладки."""
    title = " ".join(title.split())
    for suffix in BROWSER_SUFFIXES.get(exe, ()):
        if title.endswith(suffix):
            title = title[: -len(suffix)].strip()
            break
    return title[:MAX_TITLE_LEN] or exe


# ------------------------------------------------------------------ запись
def flush(db: Database, accumulator: dict[tuple[int, date, str, str], int]) -> None:
    """Один UPSERT-батч за транзакцию; при ошибке данные остаются в ОЗУ."""
    if not accumulator:
        return
    rows = [
        (profile_id, day, app, title, seconds)
        for (profile_id, day, app, title), seconds in accumulator.items()
    ]
    try:
        with db.session() as session:
            crud.add_activity_batch(session, rows)
    except Exception as exc:  # noqa: BLE001 — трекер не должен падать
        _log(f"flush failed: {exc!r}")
        return
    accumulator.clear()


def collect_once(
    accumulator: dict[tuple[int, date, str, str], int], paused: bool
) -> None:
    if paused:
        return
    profile_id = get_active_profile()
    if profile_id is None:
        return
    info = foreground_info()
    if info is None:
        return
    exe, title = info
    app = exe[:MAX_APP_LEN]
    key = (profile_id, date.today(), app, clean_title(app, title))
    accumulator[key] += POLL_SECONDS


def main() -> int:
    if sys.platform != "win32":
        _log("tracker supports Windows only")
        return 1

    if is_running():
        _log("another tracker instance is already running")
        return 0

    clear_stop_request()
    db = Database()
    accumulator: dict[tuple[int, date, str, str], int] = defaultdict(int)
    last_flush = time.monotonic()
    _log(f"tracker started (pid={os.getpid()})")

    try:
        while True:
            if is_stop_requested():
                break

            paused = idle_seconds() >= AFK_SECONDS
            collect_once(accumulator, paused)
            write_status()

            if time.monotonic() - last_flush >= FLUSH_SECONDS:
                flush(db, accumulator)
                last_flush = time.monotonic()

            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        pass
    except Exception as exc:  # noqa: BLE001
        _log(f"fatal: {exc!r}")
    finally:
        flush(db, accumulator)
        clear_stop_request()
        clear_status()
        db.close()
        _log("tracker stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
