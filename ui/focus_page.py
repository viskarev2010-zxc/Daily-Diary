"""Вкладка «Фокусировка»: интервальный таймер работы/отдыха + авто-трекинг."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QPoint, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core import tracker_state
from core.time_utils import format_duration
from database import crud
from ui import theme
from ui.anim import make_shadow

try:  # системный звук Windows
    import winsound
except ImportError:  # pragma: no cover
    winsound = None

INTERVALS = (15, 20, 25, 30)
BREAKS = (5, 10, 15)


def _beep() -> None:
    if winsound is not None:
        try:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            return
        except RuntimeError:
            pass
    QApplication.beep()


def _clock(seconds: int) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _notify(parent: QWidget, title: str, text: str, button: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Information)
    box.setWindowTitle(title)
    box.setText(text)
    box.addButton(button, QMessageBox.AcceptRole)
    box.setWindowOpacity(0.0)

    fade = QPropertyAnimation(box, b"windowOpacity", box)
    fade.setDuration(theme.DURATION["notify"])
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setEasingCurve(theme.EASING["out_cubic"])

    def start() -> None:
        window = parent.window() if parent is not None else None
        if window is not None:
            frame = window.frameGeometry()
            target = QPoint(frame.center().x() - box.width() // 2, frame.top() + 80)
        else:
            target = box.pos()
        slide = QPropertyAnimation(box, b"pos", box)
        slide.setDuration(theme.DURATION["notify"])
        slide.setStartValue(target + QPoint(0, -16))
        slide.setEndValue(target)
        slide.setEasingCurve(theme.EASING["out_cubic"])
        slide.start()
        fade.start()

    QTimer.singleShot(0, start)
    box.exec()


class SessionSummaryDialog(QDialog):
    """Итоги сессии: уточнение названия задачи и сохранение."""

    def __init__(
        self,
        title: str,
        started: datetime,
        ended: datetime,
        work_seconds: int,
        break_seconds: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Итоги сессии")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        heading = QLabel("Сессия завершена")
        heading.setObjectName("SectionTitle")
        root.addWidget(heading)

        info = QLabel(
            f"{started:%d.%m.%Y %H:%M} — {ended:%H:%M}\n"
            f"Работа: {format_duration(work_seconds)}   ·   "
            f"Перерывы: {format_duration(break_seconds)}"
        )
        info.setObjectName("Hint")
        root.addWidget(info)

        label = QLabel("Чем занимались")
        label.setObjectName("FieldLabel")
        root.addWidget(label)

        self.title_edit = QLineEdit(title)
        self.title_edit.setPlaceholderText("Например: отчёт за квартал")
        self.title_edit.selectAll()
        root.addWidget(self.title_edit)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)

        skip_btn = QPushButton("Не сохранять")
        skip_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("Primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self.accept)

        buttons.addWidget(skip_btn)
        buttons.addWidget(save_btn)
        root.addLayout(buttons)

    def value(self) -> str:
        return self.title_edit.text().strip()


class FocusPage(QWidget):
    """Таймер фокусировки: работа → перерыв → работа, авто-трекинг активности."""

    session_saved = Signal()

    def __init__(self, db, profile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = profile

        self._state = "idle"  # idle | work | break
        self._paused = False
        self._started_at: datetime | None = None
        self._work_total = 0
        self._work_elapsed = 0
        self._break_elapsed = 0
        self._phase_total = 0
        self._phase_left = 0
        self._interval_sec = 25 * 60
        self._break_sec = 5 * 60
        self._started_tracker = False

        self._build_ui()
        self._update_display()

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick)

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("Фокусировка")
        title.setObjectName("SectionTitle")
        subtitle = QLabel(
            "Работайте интервалами: таймер напомнит о перерыве и вернёт к задаче."
        )
        subtitle.setObjectName("Hint")
        head.addWidget(title)
        head.addWidget(subtitle)
        root.addLayout(head)

        root.addWidget(self._build_settings())
        root.addWidget(self._build_timer(), 1)

        hint = QLabel("Завершённые сессии и статистика — во вкладке «Статистика» → «Фокусировка».")
        hint.setObjectName("Hint")
        root.addWidget(hint)

    def _build_settings(self) -> QWidget:
        card = QFrame()
        card.setObjectName("Card")
        card.setAttribute(Qt.WA_StyledBackground, True)
        self._settings_card = card
        make_shadow(card, blur=14, dy=2, alpha=60)

        grid = QGridLayout(card)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        title_label = QLabel("Чем занимаюсь")
        title_label.setObjectName("FieldLabel")
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Например: подготовка отчёта")
        grid.addWidget(title_label, 0, 0)
        grid.addWidget(self._title_edit, 0, 1, 1, 5)

        work_label = QLabel("Длительность работы")
        work_label.setObjectName("FieldLabel")
        self._hours_spin = QSpinBox()
        self._hours_spin.setRange(0, 12)
        self._hours_spin.setValue(1)
        self._hours_spin.setSuffix(" ч")
        self._minutes_spin = QSpinBox()
        self._minutes_spin.setRange(0, 59)
        self._minutes_spin.setSingleStep(5)
        self._minutes_spin.setValue(30)
        self._minutes_spin.setSuffix(" мин")

        self._interval_combo = QComboBox()
        for value in INTERVALS:
            self._interval_combo.addItem(f"{value} мин", value)
        self._interval_combo.setCurrentIndex(INTERVALS.index(25))

        self._break_combo = QComboBox()
        for value in BREAKS:
            self._break_combo.addItem(f"{value} мин", value)
        self._break_combo.setCurrentIndex(BREAKS.index(5))

        interval_label = QLabel("Перерыв каждые")
        interval_label.setObjectName("FieldLabel")
        break_label = QLabel("Длительность отдыха")
        break_label.setObjectName("FieldLabel")

        work_row = QHBoxLayout()
        work_row.setSpacing(8)
        work_row.addWidget(self._hours_spin)
        work_row.addWidget(self._minutes_spin)
        work_row.addStretch(1)

        grid.addWidget(work_label, 1, 0)
        grid.addLayout(work_row, 1, 1)
        grid.addWidget(interval_label, 1, 2)
        grid.addWidget(self._interval_combo, 1, 3)
        grid.addWidget(break_label, 1, 4)
        grid.addWidget(self._break_combo, 1, 5)
        grid.setColumnStretch(6, 1)
        return card

    def _build_timer(self) -> QWidget:
        card = QFrame()
        card.setObjectName("Card")
        card.setAttribute(Qt.WA_StyledBackground, True)
        make_shadow(card, blur=16, dy=3, alpha=65)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 24, 24, 22)
        layout.setSpacing(10)
        layout.addStretch(1)

        self._phase_label = QLabel("Готов к старту")
        self._phase_label.setObjectName("Hint")
        self._phase_label.setAlignment(Qt.AlignCenter)

        self._timer_label = QLabel("00:00")
        self._timer_label.setAlignment(Qt.AlignCenter)
        self._style_timer_label()

        self._progress = QProgressBar()
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(10)
        self._progress.setMaximumWidth(620)

        self._info_label = QLabel("")
        self._info_label.setObjectName("Hint")
        self._info_label.setAlignment(Qt.AlignCenter)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)

        self._start_btn = QPushButton("Начать")
        self._start_btn.setObjectName("Primary")
        self._start_btn.setMinimumWidth(150)
        self._start_btn.clicked.connect(self.start)

        self._pause_btn = QPushButton("Пауза")
        self._pause_btn.setMinimumWidth(120)
        self._pause_btn.setVisible(False)
        self._pause_btn.clicked.connect(self._toggle_pause)

        self._finish_btn = QPushButton("Завершить")
        self._finish_btn.setObjectName("Danger")
        self._finish_btn.setMinimumWidth(130)
        self._finish_btn.setVisible(False)
        self._finish_btn.clicked.connect(self._finish)

        buttons.addWidget(self._start_btn)
        buttons.addWidget(self._pause_btn)
        buttons.addWidget(self._finish_btn)
        buttons.addStretch(1)

        layout.addWidget(self._phase_label)
        layout.addWidget(self._timer_label)
        layout.addWidget(self._progress, 0, Qt.AlignHCenter)
        layout.addWidget(self._info_label)
        layout.addSpacing(6)
        layout.addLayout(buttons)
        layout.addStretch(1)
        return card

    # ----------------------------------------------------------- управление
    def start(self) -> None:
        if self._state != "idle":
            return

        work_seconds = self._hours_spin.value() * 3600 + self._minutes_spin.value() * 60
        if work_seconds <= 0:
            QMessageBox.warning(self, "Фокусировка", "Укажите длительность работы.")
            return

        self._work_total = work_seconds
        self._work_elapsed = 0
        self._break_elapsed = 0
        self._interval_sec = int(self._interval_combo.currentData()) * 60
        self._break_sec = int(self._break_combo.currentData()) * 60
        self._started_at = datetime.now()
        self._paused = False

        self._started_tracker = False
        if not tracker_state.is_running():
            self._started_tracker = tracker_state.start_tracker()

        self._settings_card.setEnabled(False)
        self._start_btn.setVisible(False)
        self._pause_btn.setVisible(True)
        self._pause_btn.setText("Пауза")
        self._finish_btn.setVisible(True)

        self._begin_work()
        self._timer.start()
        self._update_display()

    def _begin_work(self) -> None:
        remaining = self._work_total - self._work_elapsed
        if remaining <= 0:
            self._finish()
            return
        self._state = "work"
        self._phase_total = min(self._interval_sec, remaining)
        self._phase_left = self._phase_total
        self._phase_label.setText("Работа")
        self._update_display()

    def _begin_break(self) -> None:
        self._state = "break"
        self._phase_total = max(1, self._break_sec)
        self._phase_left = self._phase_total
        self._phase_label.setText("Перерыв")
        self._update_display()

    def _toggle_pause(self) -> None:
        if self._state == "idle":
            return
        self._paused = not self._paused
        if self._paused:
            self._timer.stop()
            self._pause_btn.setText("Продолжить")
            self._phase_label.setText("Пауза")
        else:
            self._timer.start()
            self._pause_btn.setText("Пауза")
            self._phase_label.setText("Работа" if self._state == "work" else "Перерыв")

    def _on_tick(self) -> None:
        if self._state == "work":
            self._work_elapsed += 1
        elif self._state == "break":
            self._break_elapsed += 1
        else:
            return

        self._phase_left -= 1
        if self._phase_left > 0:
            self._update_display()
            return

        if self._state == "work":
            if self._work_elapsed >= self._work_total:
                self._finish()
                return
            self._timer.stop()
            _beep()
            _notify(
                self,
                "Время передохнуть!",
                "Сделайте короткий перерыв — глазам и спине тоже нужен отдых.",
                "Хорошо",
            )
            self._begin_break()
            self._timer.start()
        else:
            self._timer.stop()
            _beep()
            _notify(
                self,
                "Отдых окончен",
                "Пора продолжать работу. Следующий интервал уже ждёт.",
                "Продолжить работу",
            )
            self._begin_work()
            if self._state != "idle":
                self._timer.start()

    # ------------------------------------------------------------- итоги
    def _collect_apps(self, started: datetime, ended: datetime) -> list[tuple[str, int]]:
        first = started.date()
        last = ended.date()
        try:
            with self.db.session() as session:
                apps = crud.activity_apps(session, self.profile.id, first, last)
        except Exception:  # noqa: BLE001 - статистика не должна ломать сессию
            return []
        return [(item.app_name, int(item.seconds)) for item in apps[:10] if item.seconds]

    def _finish(self) -> None:
        if self._state == "idle":
            return
        self._timer.stop()

        started = self._started_at or datetime.now()
        ended = datetime.now()
        work_seconds = self._work_elapsed
        break_seconds = self._break_elapsed
        title = self._title_edit.text().strip()

        if self._started_tracker:
            tracker_state.stop_tracker()
            self._started_tracker = False

        if work_seconds > 0:
            dialog = SessionSummaryDialog(
                title, started, ended, work_seconds, break_seconds, self
            )
            if dialog.exec() == QDialog.Accepted:
                apps = self._collect_apps(started, ended)
                with self.db.session() as session:
                    crud.create_focus_session(
                        session,
                        self.profile.id,
                        title=dialog.value(),
                        started_at=started,
                        ended_at=ended,
                        work_seconds=work_seconds,
                        break_seconds=break_seconds,
                        apps=apps,
                    )
                self.session_saved.emit()

        self._reset()

    def _reset(self) -> None:
        self._state = "idle"
        self._paused = False
        self._started_at = None
        self._work_total = 0
        self._work_elapsed = 0
        self._break_elapsed = 0
        self._phase_total = 0
        self._phase_left = 0
        self._settings_card.setEnabled(True)
        self._start_btn.setVisible(True)
        self._pause_btn.setVisible(False)
        self._pause_btn.setText("Пауза")
        self._finish_btn.setVisible(False)
        self._phase_label.setText("Готов к старту")
        self._update_display()

    # ------------------------------------------------------------ отрисовка
    def _style_timer_label(self) -> None:
        self._timer_label.setStyleSheet(
            f"background: transparent; color: {theme.color('title')};"
            " font-size: 46pt; font-weight: 700;"
        )

    def refresh_theme(self) -> None:
        self._style_timer_label()
        self.update()

    def shutdown(self) -> None:
        """Закрытие приложения: остановить таймер и трекер, начатый фокусировкой."""
        if self._state == "idle":
            return
        self._timer.stop()
        if self._started_tracker:
            tracker_state.stop_tracker()
            self._started_tracker = False
        self._state = "idle"

    def _update_display(self) -> None:
        if self._state == "idle":
            self._timer_label.setText("00:00")
            self._progress.setValue(0)
            self._info_label.setText("Настройте интервалы и нажмите «Начать».")
            return

        self._timer_label.setText(_clock(self._phase_left))
        if self._phase_total > 0:
            done = self._phase_total - self._phase_left
            self._progress.setValue(max(0, min(1000, int(done / self._phase_total * 1000))))
        remaining_work = max(0, self._work_total - self._work_elapsed)
        self._info_label.setText(
            f"Работа: {format_duration(self._work_elapsed)} из "
            f"{format_duration(self._work_total)}   ·   "
            f"Перерывы: {format_duration(self._break_elapsed)}   ·   "
            f"Осталось работы: {format_duration(remaining_work)}"
        )
