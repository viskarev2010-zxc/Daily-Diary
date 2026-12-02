# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller --onedir: DailyDiary.exe + DailyDiaryTracker.exe в одной папке."""

from pathlib import Path

ROOT = Path(SPECPATH)
ICON = str(ROOT / "app.ico") if (ROOT / "app.ico").exists() else None

DATAS = [
    (str(ROOT / "ui" / "theme.qss"), "ui"),
    (str(ROOT / "ui" / "fonts"), "ui/fonts"),
]
if ICON:
    DATAS.append((ICON, "."))
EXCLUDES = ["tkinter", "pytest", "setuptools._distutils"]


def _merge(*tocs):
    merged = {}
    for toc in tocs:
        for entry in toc:
            merged[entry[0]] = entry
    return list(merged.values())


app_analysis = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=DATAS,
    hiddenimports=["core.paths", "core.tracker_state"],
    excludes=EXCLUDES,
    noarchive=False,
)
app_pyz = PYZ(app_analysis.pure)

app_exe = EXE(
    app_pyz,
    app_analysis.scripts,
    [],
    exclude_binaries=True,
    name="DailyDiary",
    icon=ICON,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
)

tracker_analysis = Analysis(
    [str(ROOT / "tracker.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=DATAS,
    hiddenimports=["core.paths", "core.tracker_state"],
    excludes=EXCLUDES,
    noarchive=False,
)
tracker_pyz = PYZ(tracker_analysis.pure)

tracker_exe = EXE(
    tracker_pyz,
    tracker_analysis.scripts,
    [],
    exclude_binaries=True,
    name="DailyDiaryTracker",
    icon=ICON,
    console=False,
    disable_windowed_traceback=False,
    upx=False,
)

COLLECT(
    app_exe,
    tracker_exe,
    _merge(app_analysis.binaries, tracker_analysis.binaries),
    _merge(app_analysis.datas, tracker_analysis.datas),
    strip=False,
    upx=False,
    name="DailyDiary",
)
