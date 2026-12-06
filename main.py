"""Daily Diary — точка входа приложения."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QDialog

from core.active_session import clear_active_profile, set_active_profile
from core.paths import data_dir
from core import settings_store
from database import crud
from database.connection import Database
from ui.login_window import LoginWindow
from ui.main_window import MainWindow
from ui.theme import apply_theme


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Daily Diary")
    app.setApplicationDisplayName("Daily Diary")
    app.setOrganizationName("DailyDiary")
    app.setQuitOnLastWindowClosed(False)
    apply_theme(app, settings_store.get_theme())

    data_dir().mkdir(parents=True, exist_ok=True)
    db = Database()

    # Прошедшие планы автоматически становятся выполненными.
    with db.session() as session:
        crud.promote_expired_plans(session)

    # Вход → главное окно → (при смене профиля) снова вход.
    while True:
        login = LoginWindow(db)
        if login.exec() != QDialog.Accepted or login.profile is None:
            clear_active_profile()
            break

        set_active_profile(login.profile.id)
        window = MainWindow(db, login.profile)
        window.show()
        app.exec()
        clear_active_profile()

        if not window.switch_requested:
            break
        window.deleteLater()

    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
