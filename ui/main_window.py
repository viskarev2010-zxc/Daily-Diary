"""Главное окно: боковая навигация + модульные страницы."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from core import settings_store
from core.paths import data_dir, resource_dir
from core.system_utils import open_folder
from ui.calendar_page import CalendarPage
from ui.focus_page import FocusPage
from ui.notes_page import NotesPage
from ui.settings_page import SettingsPage
from ui.stats_page import StatsPage

NAV_ITEMS = [
    ("Календарь", True),
    ("Заметки", True),
    ("Фокусировка", True),
    ("Статистика", True),
    ("Настройки", True),
]


class MainWindow(QMainWindow):
    def __init__(self, db, profile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = profile
        self.switch_requested = False
        self._force_close = False
        self._tray_hint_shown = False

        self.setWindowTitle(f"Daily Diary — {profile.name}")
        self.resize(1320, 860)
        self.setMinimumSize(1080, 680)
        self.setWindowIcon(self._app_icon())

        self._build_ui()
        self._build_tray()

        shortcut = QShortcut(QKeySequence("Ctrl+N"), self)
        shortcut.activated.connect(self.calendar.add_entry_now)

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.stack = QStackedWidget()
        self.calendar = CalendarPage(self.db, self.profile)
        self.notes = NotesPage(self.db, self.profile)
        self.focus = FocusPage(self.db, self.profile)
        self.stats = StatsPage(self.db, self.profile)
        self.settings = SettingsPage(self.db, self.profile)
        self._pages = {
            "Календарь": self.calendar,
            "Заметки": self.notes,
            "Фокусировка": self.focus,
            "Статистика": self.stats,
            "Настройки": self.settings,
        }

        root.addWidget(self._build_sidebar())
        root.addWidget(self.stack, 1)

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(236)
        sidebar.setAttribute(Qt.WA_StyledBackground, True)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 22, 14, 16)
        layout.setSpacing(4)

        brand = QLabel("Daily Diary")
        brand.setObjectName("BrandTitle")
        sub = QLabel("ЛИЧНЫЙ ДНЕВНИК")
        sub.setObjectName("BrandSub")
        layout.addWidget(brand)
        layout.addWidget(sub)
        layout.addSpacing(20)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[int, QPushButton] = {}
        first_enabled = True
        for text, enabled in NAV_ITEMS:
            button = QPushButton(text)
            button.setObjectName("NavItem")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setEnabled(enabled)
            if not enabled:
                button.setToolTip("Раздел в разработке")
            else:
                index = self.stack.addWidget(self._pages[text])
                button.clicked.connect(lambda _=False, i=index: self._show_page(i))
                self._nav_buttons[index] = button
                if first_enabled:
                    button.setChecked(True)
                    first_enabled = False
            self._nav_group.addButton(button)
            layout.addWidget(button)

        layout.addStretch(1)

        folder_btn = QPushButton("📁   Папка данных")
        folder_btn.setObjectName("Ghost")
        folder_btn.setCursor(Qt.PointingHandCursor)
        folder_btn.setToolTip(str(data_dir()))
        folder_btn.clicked.connect(lambda: open_folder(data_dir()))
        layout.addWidget(folder_btn)

        layout.addSpacing(8)
        layout.addWidget(self._build_profile_card())
        return sidebar

    def _build_profile_card(self) -> QWidget:
        card = QFrame()
        card.setObjectName("ProfileCard")
        card.setAttribute(Qt.WA_StyledBackground, True)

        layout = QHBoxLayout(card)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        avatar = QLabel(self.profile.name[:1].upper())
        avatar.setAlignment(Qt.AlignCenter)
        avatar.setFixedSize(36, 36)
        avatar.setStyleSheet(
            "background: #4f7cf0; border-radius: 18px; color: #ffffff;"
            " font-weight: 700; font-size: 12pt;"
        )

        info = QVBoxLayout()
        info.setSpacing(0)
        name = QLabel(self.profile.name)
        name.setStyleSheet("background: transparent; font-weight: 600; color: #f2f5fc;")

        switch_btn = QPushButton("Сменить профиль")
        switch_btn.setCursor(Qt.PointingHandCursor)
        switch_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; padding: 0;"
            " text-align: left; color: #7aa2ff; font-size: 8.5pt; }"
            "QPushButton:hover { color: #a6c0ff; }"
        )
        switch_btn.clicked.connect(self._switch_profile)

        info.addWidget(name)
        info.addWidget(switch_btn)

        layout.addWidget(avatar)
        layout.addLayout(info, 1)
        return card

    # ---------------------------------------------------------------- трей
    def _app_icon(self) -> QIcon:
        icon_file = resource_dir() / "app.ico"
        if icon_file.is_file():
            icon = QIcon(str(icon_file))
            if not icon.isNull():
                return icon
        return self.style().standardIcon(QStyle.SP_ComputerIcon)

    def _build_tray(self) -> None:
        self._tray = QSystemTrayIcon(self._app_icon(), self)
        self._tray.setToolTip(f"Daily Diary — {self.profile.name}")
        self._tray.activated.connect(self._on_tray_activated)

        menu = QMenu(self)
        open_action = menu.addAction("Открыть Daily Diary")
        open_action.triggered.connect(self._restore_window)
        new_action = menu.addAction("+ Новая запись")
        new_action.triggered.connect(self._new_entry_from_tray)
        focus_action = menu.addAction("Фокусировка")
        focus_action.triggered.connect(self._focus_from_tray)
        menu.addSeparator()
        switch_action = menu.addAction("Сменить профиль")
        switch_action.triggered.connect(self._switch_profile)
        quit_action = menu.addAction("Выход")
        quit_action.triggered.connect(self._quit_app)

        self._tray_menu = menu
        self._tray.setContextMenu(menu)
        self._tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._restore_window()

    def _restore_window(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _new_entry_from_tray(self) -> None:
        self._restore_window()
        self._show_page(self.stack.indexOf(self.calendar))
        self.calendar.add_entry_now()

    def _focus_from_tray(self) -> None:
        self._restore_window()
        self._show_page(self.stack.indexOf(self.focus))

    def _quit_app(self) -> None:
        self._force_close = True
        self._hide_tray()
        self.close()
        QApplication.instance().quit()

    def _hide_tray(self) -> None:
        if hasattr(self, "_tray"):
            self._tray.hide()

    # ----------------------------------------------------------- действия
    def _show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        button = self._nav_buttons.get(index)
        if button is not None:
            button.setChecked(True)
        page = self.stack.widget(index)
        if hasattr(page, "on_shown"):
            page.on_shown()

    def _switch_profile(self) -> None:
        self.switch_requested = True
        self._force_close = True
        self._hide_tray()
        self.close()
        QApplication.instance().quit()

    def closeEvent(self, event) -> None:
        if not self._force_close and not self.switch_requested:
            if settings_store.get_close_behavior() == settings_store.CLOSE_TRAY:
                event.ignore()
                self.hide()
                if not self._tray_hint_shown:
                    self._tray_hint_shown = True
                    self._tray.showMessage(
                        "Daily Diary",
                        "Daily Diary свернут в трей",
                        QSystemTrayIcon.Information,
                        3000,
                    )
                return
            self._force_close = True

        if hasattr(self, "focus"):
            self.focus.shutdown()
        if hasattr(self, "settings"):
            self.settings.shutdown()
        self._hide_tray()
        super().closeEvent(event)
        QApplication.instance().quit()
