"""Главное окно: боковая навигация + модульные страницы."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QPoint,
    QPropertyAnimation,
    QParallelAnimationGroup,
    QTimer,
    Qt,
)
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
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
from ui import theme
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
        self._page_anim: QParallelAnimationGroup | None = None
        self._page_anim_widget: QWidget | None = None
        self._nav_indicator: QWidget | None = None
        self._nav_anim: QPropertyAnimation | None = None

        self.setWindowTitle(f"Daily Diary — {profile.name}")
        self.resize(1320, 860)
        self.setMinimumSize(1080, 680)
        self.setWindowIcon(self._app_icon())

        self._build_ui()
        self._build_tray()
        self.settings.theme_changed.connect(self._apply_theme)
        QTimer.singleShot(0, self._sync_nav_indicator)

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

        self._nav_indicator = QWidget(sidebar)
        self._nav_indicator.setObjectName("NavIndicator")
        self._nav_indicator.setAttribute(Qt.WA_StyledBackground, True)
        self._nav_indicator.hide()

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

        if self._nav_indicator is not None:
            self._nav_indicator.lower()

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

        self._avatar_label = QLabel(self.profile.name[:1].upper())
        self._avatar_label.setAlignment(Qt.AlignCenter)
        self._avatar_label.setFixedSize(36, 36)

        info = QVBoxLayout()
        info.setSpacing(0)
        self._name_label = QLabel(self.profile.name)

        self._switch_btn = QPushButton("Сменить профиль")
        self._switch_btn.setCursor(Qt.PointingHandCursor)
        self._switch_btn.clicked.connect(self._switch_profile)
        self._style_profile_card()

        info.addWidget(self._name_label)
        info.addWidget(self._switch_btn)

        layout.addWidget(self._avatar_label)
        layout.addLayout(info, 1)
        return card

    def _style_profile_card(self) -> None:
        accent = theme.color("accent")
        self._avatar_label.setStyleSheet(
            f"background: {accent}; border-radius: 18px; color: #ffffff;"
            " font-weight: 700; font-size: 12pt;"
        )
        self._name_label.setStyleSheet(
            f"background: transparent; font-weight: 600; color: {theme.color('title')};"
        )
        self._switch_btn.setStyleSheet(
            "QPushButton { background: transparent; border: none; padding: 0;"
            f" text-align: left; color: {accent}; font-size: 8.5pt; }}"
            f"QPushButton:hover {{ color: {theme.color('accent_hover')}; }}"
        )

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
        self._move_nav_indicator(index)
        button = self._nav_buttons.get(index)
        if button is not None:
            button.setChecked(True)

        current = self.stack.currentIndex()
        if index == current and self._page_anim is None:
            page = self.stack.widget(index)
            if hasattr(page, "on_shown"):
                page.on_shown()
            return

        self._animate_page(index)
        page = self.stack.widget(index)
        if hasattr(page, "on_shown"):
            page.on_shown()

    def _animate_page(self, index: int) -> None:
        self._stop_page_anim()
        widget = self.stack.widget(index)
        if widget is None:
            return
        self.stack.setCurrentIndex(index)

        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(theme.DURATION["page"])
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(theme.EASING["out_cubic"])

        target = widget.pos()
        slide = QPropertyAnimation(widget, b"pos", self)
        slide.setDuration(theme.DURATION["page"])
        slide.setStartValue(QPoint(target.x() + theme.PAGE_SLIDE, target.y()))
        slide.setEndValue(target)
        slide.setEasingCurve(theme.EASING["out_cubic"])

        group = QParallelAnimationGroup(self)
        group.addAnimation(fade)
        group.addAnimation(slide)
        group.finished.connect(self._on_page_anim_done)
        self._page_anim = group
        self._page_anim_widget = widget
        group.start()

    def _on_page_anim_done(self) -> None:
        if self._page_anim_widget is not None:
            self._page_anim_widget.setGraphicsEffect(None)
        self._page_anim_widget = None
        self._page_anim = None

    def _stop_page_anim(self) -> None:
        if self._page_anim is not None:
            self._page_anim.stop()
            self._page_anim = None
        if self._page_anim_widget is not None:
            self._page_anim_widget.setGraphicsEffect(None)
            self._page_anim_widget = None

    def _sync_nav_indicator(self) -> None:
        indicator = getattr(self, "_nav_indicator", None)
        buttons = getattr(self, "_nav_buttons", None)
        stack = getattr(self, "stack", None)
        if indicator is None or buttons is None or stack is None:
            return
        button = buttons.get(stack.currentIndex())
        if button is None:
            return
        indicator.setGeometry(button.geometry())
        indicator.show()
        indicator.lower()

    def _move_nav_indicator(self, index: int) -> None:
        indicator = self._nav_indicator
        button = self._nav_buttons.get(index)
        if indicator is None or button is None:
            return
        target = button.geometry()
        if not indicator.isVisible():
            indicator.setGeometry(target)
            indicator.show()
            indicator.lower()
            return
        if self._nav_anim is not None and (
            self._nav_anim.state() == QAbstractAnimation.State.Running
        ):
            self._nav_anim.stop()
        anim = QPropertyAnimation(indicator, b"geometry", self)
        anim.setDuration(theme.DURATION["nav"])
        anim.setStartValue(indicator.geometry())
        anim.setEndValue(target)
        anim.setEasingCurve(theme.EASING["out_cubic"])
        anim.start()
        self._nav_anim = anim

    def _apply_theme(self, mode: str) -> None:
        theme.apply_theme(QApplication.instance(), mode)
        self._style_profile_card()
        if self._nav_indicator is not None:
            self._nav_indicator.update()
        for page in self._pages.values():
            if hasattr(page, "refresh_theme"):
                page.refresh_theme()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_nav_indicator()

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
