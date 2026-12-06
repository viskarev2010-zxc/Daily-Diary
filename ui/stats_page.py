"""Вкладка «Статистика»: трекер активности и выполненные записи календаря."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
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
from ui import theme
from ui.anim import make_shadow

PALETTE = [
    "#4F7CF0", "#4CAF87", "#E0A458", "#E5686C",
    "#A57BE0", "#3FB8C4", "#7A8CA8", "#D98C4A",
]
OTHER_COLOR = "#3A4152"
SOURCE_LABELS = (
    ("tracker", "Трекер"),
    ("calendar", "Календарь"),
    ("focus", "Фокусировка"),
)
MODE_LABELS = (("day", "День"), ("week", "Неделя"), ("month", "Месяц"))


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    frame.setAttribute(Qt.WA_StyledBackground, True)
    make_shadow(frame, blur=14, dy=2, alpha=60)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(10)
    return frame, layout


def _card_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("CardTitle")
    return label


class HeatmapWidget(QWidget):
    """GitHub-сетка активности: 26 недель × 7 дней, цвет пресета."""

    CELL = 12
    GAP = 3
    WEEKS = 26

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = QColor("#4CAF87")
        self._days: dict[date, int] = {}
        self._grid_start: date | None = None
        self._period_start: date | None = None
        self._period_end: date | None = None
        self._hover_day: date | None = None

        self.setMouseTracking(True)
        self.setFixedHeight(7 * (self.CELL + self.GAP))
        self.setMinimumWidth(self.WEEKS * (self.CELL + self.GAP))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(
            self.WEEKS * (self.CELL + self.GAP),
            7 * (self.CELL + self.GAP),
        )

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_data(
        self,
        color_hex: str,
        days: dict[date, int],
        period_start: date,
        period_end: date,
    ) -> None:
        color = QColor(color_hex or "#4CAF87")
        self._color = color if color.isValid() else QColor("#4CAF87")
        self._days = dict(days)
        self._period_start = period_start
        self._period_end = period_end
        end_week = period_end - timedelta(days=period_end.weekday())
        self._grid_start = end_week - timedelta(weeks=self.WEEKS - 1)
        self.update()

    def _cell_day(self, x: float, y: float) -> date | None:
        if self._grid_start is None:
            return None
        col = int(x) // (self.CELL + self.GAP)
        row = int(y) // (self.CELL + self.GAP)
        if not (0 <= col < self.WEEKS and 0 <= row < 7):
            return None
        day = self._grid_start + timedelta(weeks=col, days=row)
        if day < self._period_start or day > self._period_end:
            return None
        return day

    @staticmethod
    def _alpha(seconds: int) -> int:
        if seconds <= 0:
            return 0
        if seconds <= 3600:
            return 76
        if seconds <= 3 * 3600:
            return 153
        if seconds <= 5 * 3600:
            return 217
        return 255

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        if self._grid_start is None:
            return

        empty = theme.qcolor("heat_empty")
        outside = theme.qcolor("heat_outside")
        step = self.CELL + self.GAP
        for col in range(self.WEEKS):
            for row in range(7):
                day = self._grid_start + timedelta(weeks=col, days=row)
                rect = QRectF(col * step, row * step, self.CELL, self.CELL)
                if day < self._period_start or day > self._period_end:
                    painter.setBrush(outside)
                else:
                    alpha = self._alpha(self._days.get(day, 0))
                    if alpha == 0:
                        painter.setBrush(empty)
                    else:
                        color = QColor(self._color)
                        color.setAlpha(alpha)
                        painter.setBrush(color)
                painter.drawRoundedRect(rect, 2.5, 2.5)

        if self._hover_day is not None:
            offset = (self._hover_day - self._grid_start).days
            col, row = offset // 7, offset % 7
            if 0 <= col < self.WEEKS:
                rect = QRectF(col * step, row * step, self.CELL, self.CELL)
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(theme.qcolor("accent"), 1.5))
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 2.5, 2.5)

    def mouseMoveEvent(self, event) -> None:
        day = self._cell_day(event.position().x(), event.position().y())
        if day != self._hover_day:
            self._hover_day = day
            self.update()
        if day is None:
            QToolTip.hideText()
        else:
            seconds = self._days.get(day, 0)
            text = f"{day:%d.%m.%Y} — " + (
                format_duration(seconds) if seconds > 0 else "нет записей"
            )
            QToolTip.showText(event.globalPosition().toPoint(), text, self)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        QToolTip.hideText()
        if self._hover_day is not None:
            self._hover_day = None
            self.update()
        super().leaveEvent(event)


class DonutChart(QWidget):
    """Кольцевая диаграмма на QPainter (без QtCharts)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slices: list[tuple[int, str]] = []
        self._progress = 1.0
        self._animated_once = False
        self._anim: QVariantAnimation | None = None
        self.setMinimumHeight(230)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_slices(self, slices: list[tuple[int, str]]) -> None:
        self._slices = list(slices)
        if not self._slices:
            self._animated_once = False
        elif not self._animated_once:
            self._animated_once = True
            self._start_animation()
        self.update()

    def _start_animation(self) -> None:
        if self._anim is not None and (
            self._anim.state() == QVariantAnimation.State.Running
        ):
            self._anim.stop()
        self._progress = 0.0
        anim = QVariantAnimation(self)
        anim.setDuration(theme.DURATION["chart"])
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(theme.EASING["out_cubic"])
        anim.valueChanged.connect(self._on_progress)
        anim.start()
        self._anim = anim

    def _on_progress(self, value) -> None:
        self._progress = float(value)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        background = theme.qcolor("card")
        painter.fillRect(self.rect(), background)

        total = sum(seconds for seconds, _ in self._slices)
        if total <= 0:
            return

        side = max(10, min(self.width(), self.height()) - 16)
        radius = side / 2
        center = self.rect().center()
        rect = QRectF(
            center.x() - radius,
            center.y() - radius,
            side,
            side,
        )

        angle = 90 * 16
        for seconds, color in self._slices:
            span = -int(round(seconds / total * 360 * 16 * self._progress))
            if span == 0:
                continue
            painter.setBrush(QColor(color))
            painter.setPen(QPen(background, 2))
            painter.drawPie(rect, angle, span)
            angle += span

        painter.setPen(Qt.NoPen)
        painter.setBrush(background)
        hole = radius * 0.55
        painter.drawEllipse(
            QRectF(center.x() - hole, center.y() - hole, hole * 2, hole * 2)
        )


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
        body.setSizeConstraint(QLayout.SetMinimumSize)
        body.addWidget(self._build_summary())
        body.addLayout(self._build_charts_row())
        body.addWidget(self._build_heatmaps())
        body.addWidget(self._build_details())
        body.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll, 1)

    def _build_heatmaps(self) -> QWidget:
        card, layout = _card()
        layout.addWidget(_card_title("Активность по пресетам (за 6 месяцев)"))

        hint = QLabel(
            "Суммарное время выполненных записей по дням. Наведите курсор на клетку,"
            " чтобы увидеть точное время."
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._heatmaps_box = QVBoxLayout()
        self._heatmaps_box.setSpacing(14)
        layout.addLayout(self._heatmaps_box)

        self._heatmaps_card = card
        card.setVisible(False)
        return card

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
            f"color: {theme.color('muted')}; font-size: 13pt; background: transparent;"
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

        self._chart_view = DonutChart()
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
        elif source == "focus":
            self._summary_caption.setText("Время фокусировки за период")
            self._chart_title.setText("Распределение по задачам")
            self._apps_title.setText("Приложения во время сессий")
            self._details_title.setText("Сессии фокусировки")
            self._details_hint.setText("Хронологический список за период")
        else:
            self._summary_caption.setText("Активное время за период")
            self._chart_title.setText("Распределение по приложениям")
            self._apps_title.setText("Топ приложений")
            self._details_title.setText("Детализация по окнам и вкладкам")
            self._details_hint.setText("Топ-20 по времени за период")

        self._heatmaps_card.setVisible(source == "calendar")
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
        elif self._source == "focus":
            self._refresh_focus(start, end)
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
        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end + timedelta(days=1), time.min)
        with self.db.session() as session:
            stats = crud.calendar_stats(session, self.profile.id, start_dt, end_dt)

        self._total_label.setText(format_duration(stats.total_seconds))
        items = [(item.title, item.seconds) for item in stats.titles]
        self._fill_chart(items, stats.total_seconds)
        self._fill_top(items, "Нет выполненных записей за период.")
        self._fill_calendar_table(stats.entries, stats.total_seconds)
        self._fill_heatmaps()

    def _refresh_focus(self, start: date, end: date) -> None:
        start_dt = datetime.combine(start, time.min)
        end_dt = datetime.combine(end + timedelta(days=1), time.min)
        with self.db.session() as session:
            stats = crud.focus_stats(session, self.profile.id, start_dt, end_dt)

        self._total_label.setText(format_duration(stats.work_seconds))
        self._total_sub.setText(
            self._total_sub.text()
            + f"   ·   перерывы {format_duration(stats.break_seconds)}"
        )
        items = [(item.title, item.seconds) for item in stats.titles]
        self._fill_chart(items, stats.total_seconds)
        app_items = [(item.title, item.seconds) for item in stats.apps]
        self._fill_top(
            app_items,
            "Приложения за сессии не зафиксированы — трекер не работал.",
        )
        self._fill_focus_table(stats.sessions)

    # ------------------------------------------------------------ теплокарта
    def _fill_heatmaps(self) -> None:
        self._clear_layout(self._heatmaps_box)

        end = date.today()
        start = end - timedelta(weeks=HeatmapWidget.WEEKS)
        with self.db.session() as session:
            rows = crud.preset_heatmaps(session, self.profile.id, start, end)

        if not rows:
            hint = QLabel("Пресетов пока нет — добавьте их в календаре кнопкой ⚙.")
            hint.setObjectName("Hint")
            self._heatmaps_box.addWidget(hint)
            return

        for preset, days in rows:
            block = QVBoxLayout()
            block.setSpacing(4)

            head = QHBoxLayout()
            head.setSpacing(8)
            dot = QLabel("●")
            dot.setStyleSheet(
                f"color: {preset.color_hex}; font-size: 11pt; background: transparent;"
            )
            name = QLabel(preset.title)
            name.setStyleSheet(
                f"background: transparent; font-weight: 600;"
                f" color: {theme.color('title')};"
            )
            total = QLabel(format_duration(sum(days.values())))
            total.setObjectName("Hint")
            head.addWidget(dot)
            head.addWidget(name)
            head.addStretch(1)
            head.addWidget(total)

            heatmap = HeatmapWidget()
            heatmap.set_data(preset.color_hex, days, start, end)

            block.addLayout(head)
            block.addWidget(heatmap)
            self._heatmaps_box.addLayout(block)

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

        series = [(seconds, color) for _, seconds, color in slices]
        self._chart_view.set_slices(series)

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
                "QProgressBar {"
                f" background: {theme.color('heat_empty')}; border: none;"
                " border-radius: 4px; }"
                f"QProgressBar::chunk {{ background: {color}; border-radius: 4px; }}"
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
        elif source == "focus":
            headers = ["Дата", "Время", "Задача", "Работа", "Перерыв", "Приложения"]
            modes = [
                QHeaderView.ResizeToContents,
                QHeaderView.ResizeToContents,
                QHeaderView.Stretch,
                QHeaderView.ResizeToContents,
                QHeaderView.ResizeToContents,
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

    def _fill_focus_table(self, sessions) -> None:
        self._configure_table("focus")
        self._table.setRowCount(len(sessions))
        for row, item in enumerate(sessions):
            apps = ", ".join(name for name, _ in item.apps[:3]) or "—"
            values = (
                f"{item.start:%d.%m}",
                f"{item.start:%H:%M}–{item.end:%H:%M}",
                item.title or "Без названия",
                format_duration(item.work_seconds),
                format_duration(item.break_seconds),
                apps,
            )
            for column, text in enumerate(values):
                cell = QTableWidgetItem(text)
                cell.setToolTip(apps if column == 5 else text)
                if column in (3, 4):
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self._table.setItem(row, column, cell)
            self._table.setRowHeight(row, 30)
        self._resize_table(len(sessions))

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

    def _update_tracker_ui(self, force: bool = False) -> None:
        running = tracker_state.is_running()
        if running == self._tracker_running and not force:
            return
        self._tracker_running = running

        if running:
            self._tracker_dot.setStyleSheet(
                f"color: {theme.color('success')}; font-size: 13pt;"
                " background: transparent;"
            )
            self._tracker_text.setText("Трекер работает")
            self._tracker_btn.setText("Остановить")
            self._tracker_btn.setStyleSheet(
                "QPushButton { background: transparent;"
                f" border: 1px solid {theme.color('danger')};"
                f" color: {theme.color('danger')}; border-radius: 8px;"
                " padding: 6px 14px; }"
                f"QPushButton:hover {{ background: {theme.color('danger_soft')}; }}"
            )
        else:
            self._tracker_dot.setStyleSheet(
                f"color: {theme.color('muted')}; font-size: 13pt;"
                " background: transparent;"
            )
            self._tracker_text.setText("Трекер остановлен")
            self._tracker_btn.setText("Запустить")
            accent = theme.color("accent")
            self._tracker_btn.setStyleSheet(
                f"QPushButton {{ background: {accent};"
                f" border: 1px solid {accent}; color: #ffffff; font-weight: 600;"
                " border-radius: 8px; padding: 6px 14px; }"
                f"QPushButton:hover {{ background: {theme.color('accent_hover')}; }}"
            )

    def refresh_theme(self) -> None:
        self._update_tracker_ui(force=True)
        self._refresh()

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
