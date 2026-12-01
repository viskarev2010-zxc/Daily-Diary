"""Вкладка «Статистика»: трекер активности и выполненные записи календаря."""

from __future__ import annotations

from datetime import date

from PySide6.QtCharts import QChart, QChartView, QPieSeries
from PySide6.QtCore import QMargins, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core import tracker_state
from core.time_utils import (
    format_duration,
    period_bounds,
    period_label,
    shift_anchor,
)
from database import crud

PALETTE = [
    "#4F7CF0", "#4CAF87", "#E0A458", "#E5686C",
    "#A57BE0", "#3FB8C4", "#7A8CA8", "#D98C4A",
]
OTHER_COLOR = "#3A4152"
SOURCE_LABELS = (("tracker", "Трекер"), ("calendar", "Календарь"))
MODE_LABELS = (("day", "День"), ("week", "Неделя"), ("month", "Месяц"))


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    frame.setAttribute(Qt.WA_StyledBackground, True)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    return frame, layout


def _card_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("CardTitle")
    return label


class StatsPage(QWidget):
    """Статистика ПК-активности и выполненных записей с фильтрами периода."""

    def __init__(self, db, profile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = profile
        self._source = "tracker"
        self._mode = "day"
        self._anchor = date.today()
        self._tick = 0
        self._tracker_running: bool | None = None

        self._build_ui()
        self._refresh()
        self._update_tracker_ui()

        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        root.addLayout(self._build_source_row())
        root.addLayout(self._build_period_row())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0, 0, 6, 0)
        body.setSpacing(14)
        body.addWidget(self._build_summary())
        body.addLayout(self._build_charts_row())
        body.addWidget(self._build_details())
        body.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _build_source_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        group = QButtonGroup(self)
        group.setExclusive(True)
        self._source_buttons: dict[str, QPushButton] = {}
        for source, label in SOURCE_LABELS:
            button = QPushButton(label)
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, s=source: self._set_source(s))
            group.addButton(button)
            row.addWidget(button)
            self._source_buttons[source] = button
            if source == self._source:
                button.setChecked(True)

        row.addStretch(1)

        self._tracker_dot = QLabel("●")
        self._tracker_dot.setStyleSheet(
            "color: #5a6274; font-size: 13pt; background: transparent;"
        )
        self._tracker_text = QLabel("Трекер остановлен")
        self._tracker_text.setObjectName("Hint")

        self._tracker_btn = QPushButton("Запустить")
        self._tracker_btn.setCursor(Qt.PointingHandCursor)
        self._tracker_btn.clicked.connect(self._toggle_tracker)

        self._tracker_widgets = [
            self._tracker_dot,
            self._tracker_text,
            self._tracker_btn,
        ]
        for widget in self._tracker_widgets:
            row.addWidget(widget)
        return row

    def _build_period_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        group = QButtonGroup(self)
        group.setExclusive(True)
        self._mode_buttons: dict[str, QPushButton] = {}
        for mode, label in MODE_LABELS:
            button = QPushButton(label)
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, m=mode: self._set_mode(m))
            group.addButton(button)
            row.addWidget(button)
            self._mode_buttons[mode] = button
            if mode == self._mode:
                button.setChecked(True)

        row.addSpacing(10)

        prev_btn = QPushButton("‹")
        prev_btn.setObjectName("IconButton")
        prev_btn.setToolTip("Предыдущий период")
        prev_btn.clicked.connect(lambda: self._shift(-1))

        next_btn = QPushButton("›")
        next_btn.setObjectName("IconButton")
        next_btn.setToolTip("Следующий период")
        next_btn.clicked.connect(lambda: self._shift(1))

        self._period_label = QLabel("")
        self._period_label.setObjectName("WeekRange")

        today_btn = QPushButton("Сегодня")
        today_btn.clicked.connect(self._go_today)

        row.addWidget(prev_btn)
        row.addWidget(self._period_label)
        row.addWidget(next_btn)
        row.addWidget(today_btn)
        row.addStretch(1)
        return row

    def _build_summary(self) -> QWidget:
        card, layout = _card()
        self._summary_caption = QLabel("Активное время за период")
        self._summary_caption.setObjectName("Hint")

        self._total_label = QLabel("0 мин")
        self._total_label.setObjectName("StatValue")

        self._total_sub = QLabel("")
        self._total_sub.setObjectName("Hint")

        layout.addWidget(self._summary_caption)
        layout.addWidget(self._total_label)
        layout.addWidget(self._total_sub)
        return card

    def _build_charts_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(14)

        chart_card, chart_layout = _card()
        chart_card.setMinimumWidth(360)
        chart_card.setMaximumWidth(430)
        self._chart_title = _card_title("Распределение по приложениям")
        chart_layout.addWidget(self._chart_title)

        self._chart_view = QChartView()
        self._chart_view.setRenderHint(QPainter.Antialiasing, True)
        self._chart_view.setBackgroundBrush(QColor("#1a1e29"))
        self._chart_view.setFrameShape(QFrame.NoFrame)
        self._chart_view.setMinimumHeight(230)

        self._chart_empty = QLabel("Нет данных за выбранный период")
        self._chart_empty.setObjectName("Hint")
        self._chart_empty.setAlignment(Qt.AlignCenter)

        self._chart_stack = QStackedWidget()
        self._chart_stack.addWidget(self._chart_view)
        self._chart_stack.addWidget(self._chart_empty)
        chart_layout.addWidget(self._chart_stack, 1)

        self._legend_box = QVBoxLayout()
        self._legend_box.setSpacing(5)
        chart_layout.addLayout(self._legend_box)

        apps_card, apps_layout = _card()
        self._apps_title = _card_title("Топ приложений")
        apps_layout.addWidget(self._apps_title)
        self._apps_box = QVBoxLayout()
        self._apps_box.setSpacing(10)
        apps_layout.addLayout(self._apps_box)
        apps_layout.addStretch(1)

        row.addWidget(chart_card, 2)
        row.addWidget(apps_card, 3)
        return row

    def _build_details(self) -> QWidget:
        card, layout = _card()
        self._details_title = _card_title("Детализация по окнам и вкладкам")
        layout.addWidget(self._details_title)

        self._details_hint = QLabel("Топ-20 по времени за период")
        self._details_hint.setObjectName("Hint")
        layout.addWidget(self._details_hint)

        self._table = QTableWidget(0, 4)
        self._table.verticalHeader().setVisible(False)
        self._table.setShowGrid(False)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setFocusPolicy(Qt.NoFocus)
        self._table.setMinimumHeight(220)
        self._table.horizontalHeader().setDefaultAlignment(
            Qt.AlignLeft | Qt.AlignVCenter
        )
        self._configure_table("tracker")

        layout.addWidget(self._table)
        return card

    # ------------------------------------------------------------ фильтры
    def _set_source(self, source: str) -> None:
        if source == self._source:
            return
        self._source = source
        button = self._source_buttons.get(source)
        if button is not None:
            button.setChecked(True)

        for widget in self._tracker_widgets:
            widget.setVisible(source == "tracker")

        if source == "calendar":
            self._summary_caption.setText("Учтённое время за период")
            self._chart_title.setText("Распределение по записям")
            self._apps_title.setText("Топ записей")
            self._details_title.setText("Выполненные записи")
            self._details_hint.setText("Хронологический список за период")
        else:
            self._summary_caption.setText("Активное время за период")
            self._chart_title.setText("Распределение по приложениям")
            self._apps_title.setText("Топ приложений")
            self._details_title.setText("Детализация по окнам и вкладкам")
            self._details_hint.setText("Топ-20 по времени за период")

        self._refresh()

    def _set_mode(self, mode: str) -> None:
        self._mode = mode
        button = self._mode_buttons.get(mode)
        if button is not None:
            button.setChecked(True)
        self._refresh()

    def _shift(self, direction: int) -> None:
        self._anchor = shift_anchor(self._mode, self._anchor, direction)
        self._refresh()

    def _go_today(self) -> None:
        self._anchor = date.today()
        self._refresh()

    # -------------------------------------------------------------- данные
    def on_shown(self) -> None:
        self._refresh()
        self._update_tracker_ui()

    def _refresh(self) -> None:
        start, end = period_bounds(self._mode, self._anchor)
        self._period_label.setText(period_label(self._mode, start, end))
        self._total_sub.setText(
            f"{start:%d.%m.%Y}" if start == end else f"{start:%d.%m.%Y} — {end:%d.%m.%Y}"
        )

        if self._source == "calendar":
            self._refresh_calendar(start, end)
        else:
            self._refresh_tracker(start, end)

    def _refresh_tracker(self, start: date, end: date) -> None:
        with self.db.session() as session:
            apps = crud.activity_apps(session, self.profile.id, start, end)
            windows = crud.activity_windows(
                session, self.profile.id, start, end, limit=20
            )

        total = sum(item.seconds for item in apps)
        self._total_label.setText(format_duration(total))

        items = [(item.app_name, item.seconds) for item in apps]
        self._fill_chart(items, total)
        self._fill_top(items, "Данных пока нет — запустите трекер.")
        self._fill_tracker_table(windows, total)

    def _refresh_calendar(self, start: date, end: date) -> None:
        from datetime import datetime, time, timedelta

        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end + timedelta(days=1), time.min)
        with self.db.session() as session:
            stats = crud.calendar_stats(session, self.profile.id, start_dt, end_dt)

        self._total_label.setText(format_duration(stats.total_seconds))
        items = [(item.title, item.seconds) for item in stats.titles]
        self._fill_chart(items, stats.total_seconds)
        self._fill_top(items, "Нет выполненных записей за период.")
        self._fill_calendar_table(stats.entries, stats.total_seconds)

    # ------------------------------------------------------------ виджеты
    def _fill_chart(self, items: list[tuple[str, int]], total: int) -> None:
        self._clear_layout(self._legend_box)
        if total <= 0 or not items:
            self._chart_stack.setCurrentWidget(self._chart_empty)
            return
        self._chart_stack.setCurrentWidget(self._chart_view)

        top = list(items[:7])
        rest = sum(seconds for _, seconds in items[7:])
        slices: list[tuple[str, int, str]] = [
            (name, seconds, PALETTE[i % len(PALETTE)])
            for i, (name, seconds) in enumerate(top)
        ]
        if rest > 0:
            slices.append(("Другие", rest, OTHER_COLOR))

        series = QPieSeries()
        series.setHoleSize(0.55)
        series.setPieSize(0.92)
        for name, seconds, color in slices:
            piece = series.append(name, seconds)
            piece.setColor(QColor(color))
            piece.setBorderColor(QColor("#1a1e29"))
            piece.setBorderWidth(2)
            piece.setLabelVisible(False)

        chart = QChart()
        chart.addSeries(series)
        chart.setBackgroundVisible(False)
        chart.setPlotAreaBackgroundVisible(False)
        chart.legend().setVisible(False)
        chart.setMargins(QMargins(0, 0, 0, 0))
        chart.setAnimationOptions(QChart.NoAnimation)
        self._chart_view.setChart(chart)

        for name, seconds, color in slices:
            self._legend_box.addLayout(self._legend_row(name, seconds, color, total))

    def _legend_row(self, name: str, seconds: int, color: str, total: int) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        dot = QLabel("●")
        dot.setStyleSheet(f"color: {color}; font-size: 10pt; background: transparent;")

        label = QLabel(name)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        label.setStyleSheet("background: transparent;")

        percent = QLabel(f"{seconds / total * 100:.0f}%" if total else "0%")
        percent.setObjectName("Hint")

        time_label = QLabel(format_duration(seconds))
        time_label.setObjectName("Hint")
        time_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        row.addWidget(dot)
        row.addWidget(label, 1)
        row.addWidget(percent)
        row.addWidget(time_label)
        return row

    def _fill_top(self, items: list[tuple[str, int]], empty_text: str) -> None:
        self._clear_layout(self._apps_box)
        if not items:
            hint = QLabel(empty_text)
            hint.setObjectName("Hint")
            self._apps_box.addWidget(hint)
            return

        max_seconds = max(seconds for _, seconds in items[:10]) or 1
        for index, (name, seconds) in enumerate(items[:10]):
            color = PALETTE[index % len(PALETTE)]

            block = QVBoxLayout()
            block.setSpacing(3)

            top = QHBoxLayout()
            name_label = QLabel(name)
            name_label.setStyleSheet("background: transparent; font-size: 9.5pt;")
            value = QLabel(format_duration(seconds))
            value.setObjectName("Hint")
            value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            top.addWidget(name_label, 1)
            top.addWidget(value)

            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(seconds / max_seconds * 1000))
            bar.setTextVisible(False)
            bar.setFixedHeight(6)
            bar.setStyleSheet(
                "QProgressBar { background: #232838; border: none; border-radius: 3px; }"
                f"QProgressBar::chunk {{ background: {color}; border-radius: 3px; }}"
            )

            block.addLayout(top)
            block.addWidget(bar)
            self._apps_box.addLayout(block)

    def _configure_table(self, source: str) -> None:
        if source == "calendar":
            headers = ["Дата", "Время", "Запись", "Комментарий", "Длительность"]
            modes = [
                QHeaderView.ResizeToContents,
                QHeaderView.ResizeToContents,
                QHeaderView.ResizeToContents,
                QHeaderView.Stretch,
                QHeaderView.ResizeToContents,
            ]
        else:
            headers = ["Окно / вкладка", "Приложение", "Время", "Доля"]
            modes = [
                QHeaderView.Stretch,
                QHeaderView.ResizeToContents,
                QHeaderView.ResizeToContents,
                QHeaderView.ResizeToContents,
            ]

        self._table.setColumnCount(len(headers))
        self._table.setHorizontalHeaderLabels(headers)
        header = self._table.horizontalHeader()
        for index, mode in enumerate(modes):
            header.setSectionResizeMode(index, mode)

    def _fill_tracker_table(self, windows, total: int) -> None:
        self._configure_table("tracker")
        self._table.setRowCount(len(windows))
        for row, item in enumerate(windows):
            title = item.window_title or "—"
            share = f"{item.seconds / total * 100:.0f}%" if total else "0%"
            values = (title, item.app_name, format_duration(item.seconds), share)
            for column, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setToolTip(title)
                if column >= 2:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self._table.setItem(row, column, cell)
            self._table.setRowHeight(row, 30)
        self._resize_table(len(windows))

    def _fill_calendar_table(self, entries, total: int) -> None:
        self._configure_table("calendar")
        self._table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            values = (
                f"{entry.start:%d.%m}",
                f"{entry.start:%H:%M}–{entry.end:%H:%M}",
                entry.title,
                entry.comment or "—",
                format_duration(entry.seconds),
            )
            for column, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setToolTip(entry.comment or entry.title)
                if column == 4:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self._table.setItem(row, column, cell)
            self._table.setRowHeight(row, 30)
        self._resize_table(len(entries))

    def _resize_table(self, rows: int) -> None:
        height = 42 + rows * 30
        self._table.setFixedHeight(min(460, max(220, height)))

    # ------------------------------------------------------------- трекер
    def _toggle_tracker(self) -> None:
        if tracker_state.is_running():
            tracker_state.stop_tracker()
            self._tracker_text.setText("Останавливается…")
        elif tracker_state.start_tracker():
            self._tracker_text.setText("Запускается…")
        else:
            self._tracker_text.setText("Не удалось запустить трекер")

        self._tracker_btn.setEnabled(False)
        QTimer.singleShot(1500, self._after_tracker_action)

    def _after_tracker_action(self) -> None:
        self._tracker_btn.setEnabled(True)
        self._update_tracker_ui()

    def _update_tracker_ui(self) -> None:
        running = tracker_state.is_running()
        if running == self._tracker_running:
            return
        self._tracker_running = running

        if running:
            self._tracker_dot.setStyleSheet(
                "color: #4CAF87; font-size: 13pt; background: transparent;"
            )
            self._tracker_text.setText("Трекер работает")
            self._tracker_btn.setText("Остановить")
            self._tracker_btn.setStyleSheet(
                "QPushButton { background: transparent; border: 1px solid #3d2a30;"
                " color: #e5686c; border-radius: 8px; padding: 6px 14px; }"
                "QPushButton:hover { background: #2a1c22; }"
            )
        else:
            self._tracker_dot.setStyleSheet(
                "color: #5a6274; font-size: 13pt; background: transparent;"
            )
            self._tracker_text.setText("Трекер остановлен")
            self._tracker_btn.setText("Запустить")
            self._tracker_btn.setStyleSheet(
                "QPushButton { background: #4f7cf0; border: 1px solid #4f7cf0;"
                " color: #ffffff; font-weight: 600; border-radius: 8px;"
                " padding: 6px 14px; }"
                "QPushButton:hover { background: #5f8bf5; }"
            )

    def _on_tick(self) -> None:
        self._tick += 1
        self._update_tracker_ui()
        if (
            self._tick % 15 == 0
            and self._source == "tracker"
            and tracker_state.is_running()
        ):
            self._refresh()

    # ------------------------------------------------------------ helpers
    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
                continue
            child = item.layout()
            if child is not None:
                self._clear_layout(child)
                child.deleteLater()
