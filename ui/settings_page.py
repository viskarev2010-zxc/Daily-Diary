"""Вкладка «Настройки»: трекер, поведение при закрытии, папка данных."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from core import settings_store, tracker_state
from core.paths import data_dir
from core.system_utils import open_folder
from ui import theme
from ui.anim import make_shadow


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    frame.setAttribute(Qt.WA_StyledBackground, True)
    make_shadow(frame, blur=14, dy=2, alpha=60)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(8)
    return frame, layout


def _card_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("CardTitle")
    return label


class SettingsPage(QWidget):
    """Настройки трекера, оформления, закрытия окна и папки данных."""

    theme_changed = Signal(str)

    def __init__(self, db, profile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = profile
        self._started_tracker = False

        self._build_ui()
        self._load_settings()
        self._sync_tracker()

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(3000)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        heading = QLabel("Настройки")
        heading.setObjectName("SectionTitle")
        root.addWidget(heading)

        tracker_card, tracker_layout = _card()
        tracker_layout.addWidget(_card_title("Трекер активности"))
        hint = QLabel("Фоновый процесс собирает статистику окон и приложений.")
        hint.setObjectName("Hint")
        tracker_layout.addWidget(hint)

        tracker_row = QHBoxLayout()
        tracker_row.setSpacing(10)
        self._tracker_check = QCheckBox("Включён")
        self._tracker_check.setCursor(Qt.PointingHandCursor)
        self._tracker_check.toggled.connect(self._on_tracker_toggled)
        tracker_row.addWidget(self._tracker_check)
        tracker_row.addStretch(1)
        self._status = QLabel("")
        tracker_row.addWidget(self._status)
        tracker_layout.addLayout(tracker_row)

        self._log_label = QLabel(f"Журнал: {data_dir() / 'tracker.log'}")
        self._log_label.setObjectName("Hint")
        self._log_label.setWordWrap(True)
        self._log_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        tracker_layout.addWidget(self._log_label)
        root.addWidget(tracker_card)

        theme_card, theme_layout = _card()
        theme_layout.addWidget(_card_title("Оформление"))
        theme_hint = QLabel("Тема интерфейса применяется сразу.")
        theme_hint.setObjectName("Hint")
        theme_layout.addWidget(theme_hint)
        self._dark_radio = QRadioButton("Тёмная")
        self._light_radio = QRadioButton("Светлая")
        for radio in (self._dark_radio, self._light_radio):
            radio.setCursor(Qt.PointingHandCursor)
            radio.toggled.connect(self._on_theme_toggled)
            theme_layout.addWidget(radio)
        root.addWidget(theme_card)

        close_card, close_layout = _card()
        close_layout.addWidget(_card_title("При закрытии окна"))
        self._quit_radio = QRadioButton("Закрывать полностью")
        self._tray_radio = QRadioButton("Сворачивать в трей")
        for radio in (self._quit_radio, self._tray_radio):
            radio.setCursor(Qt.PointingHandCursor)
            radio.toggled.connect(self._on_behavior_toggled)
            close_layout.addWidget(radio)
        close_hint = QLabel("Режим применяется при нажатии на крестик.")
        close_hint.setObjectName("Hint")
        close_layout.addWidget(close_hint)
        root.addWidget(close_card)

        folder_btn = QPushButton("📁   Открыть папку данных")
        folder_btn.setObjectName("Ghost")
        folder_btn.setCursor(Qt.PointingHandCursor)
        folder_btn.setToolTip(str(data_dir()))
        folder_btn.clicked.connect(lambda: open_folder(data_dir()))
        root.addWidget(folder_btn, 0, Qt.AlignLeft)

        root.addStretch(1)

    # ------------------------------------------------------------ данные
    def _load_settings(self) -> None:
        behavior = settings_store.get_close_behavior()
        if behavior == settings_store.CLOSE_TRAY:
            self._tray_radio.setChecked(True)
        else:
            self._quit_radio.setChecked(True)
        if settings_store.get_theme() == settings_store.THEME_LIGHT:
            self._light_radio.setChecked(True)
        else:
            self._dark_radio.setChecked(True)

    def _on_theme_toggled(self, checked: bool) -> None:
        if not checked:
            return
        mode = (
            settings_store.THEME_LIGHT
            if self._light_radio.isChecked()
            else settings_store.THEME_DARK
        )
        settings_store.set_theme(mode)
        self.theme_changed.emit(mode)

    def _on_behavior_toggled(self, checked: bool) -> None:
        if not checked:
            return
        value = (
            settings_store.CLOSE_TRAY
            if self._tray_radio.isChecked()
            else settings_store.CLOSE_QUIT
        )
        settings_store.set_close_behavior(value)

    def _sync_tracker(self) -> None:
        running = tracker_state.is_running()
        self._tracker_check.blockSignals(True)
        self._tracker_check.setChecked(running)
        self._tracker_check.blockSignals(False)
        self._refresh_status()

    def _refresh_status(self) -> None:
        running = tracker_state.is_running()
        self._status.setText("● Запущен" if running else "● Остановлен")
        color = theme.color("success") if running else theme.color("muted")
        self._status.setStyleSheet(f"color: {color}; background: transparent;")

    def _on_tracker_toggled(self, checked: bool) -> None:
        if checked:
            if tracker_state.start_tracker():
                self._started_tracker = True
        else:
            tracker_state.stop_tracker()
            self._started_tracker = False
        self._refresh_status()

    # ----------------------------------------------------------- события
    def on_shown(self) -> None:
        self._sync_tracker()

    def refresh_theme(self) -> None:
        self._refresh_status()

    def shutdown(self) -> None:
        self._status_timer.stop()
        if self._started_tracker:
            tracker_state.stop_tracker()
            self._started_tracker = False
