"""Модульный виджет календаря: недельный таймлайн, планы и быстрые записи."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from PySide6.QtCore import (
    QAbstractAnimation,
    QDate,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.time_utils import next_full_hour
from database import crud
from database.crud import EntryData
from ui import theme
from ui.anim import HoverShadow, fade_in, press_opacity
from ui.entry_dialog import EntryDialog
from ui.presets_dialog import PresetsDialog

HOUR_HEIGHT = 56
TIME_GUTTER = 58
SCROLLBAR_WIDTH = 12
DAY_NAMES = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
MODES = (("done", "Сделанное"), ("plan", "Планирование"))
MONTHS_GENITIVE = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]


def _minutes_of_day(moment: datetime) -> float:
    return moment.hour * 60 + moment.minute + moment.second / 60


def _week_start_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _week_range_text(start: date) -> str:
    end = start + timedelta(days=6)
    if start.month == end.month:
        return f"{start.day} — {end.day} {MONTHS_GENITIVE[start.month - 1]} {end.year}"
    if start.year == end.year:
        return (
            f"{start.day} {MONTHS_GENITIVE[start.month - 1]} — "
            f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
        )
    return (
        f"{start.day} {MONTHS_GENITIVE[start.month - 1]} {start.year} — "
        f"{end.day} {MONTHS_GENITIVE[end.month - 1]} {end.year}"
    )


def _entry_tooltip(entry: EntryData, start: datetime, end: datetime) -> str:
    """Подсказка записи: для многодневной — полный интервал с датами."""
    if entry.start.date() != entry.end.date():
        interval = f"{entry.start:%d.%m.%Y %H:%M} → {entry.end:%d.%m.%Y %H:%M}"
    else:
        interval = f"{start:%H:%M}–{end:%H:%M}"
    parts = [entry.title, interval, entry.comment]
    return "\n".join(part for part in parts if part)


def _assign_lanes(items: list[tuple[EntryData, datetime, datetime]]):
    """Раскладка пересекающихся записей по «дорожкам» внутри дня."""
    clusters: list[tuple[list, datetime]] = []
    for item in items:
        _, start, end = item
        if clusters and start < clusters[-1][1]:
            clusters[-1][0].append(item)
            clusters[-1] = (clusters[-1][0], max(clusters[-1][1], end))
        else:
            clusters.append(([item], end))

    result: list[tuple[EntryData, datetime, datetime, float, float]] = []
    for cluster_items, _ in clusters:
        lane_ends: list[datetime] = []
        assigned: list[tuple[tuple[EntryData, datetime, datetime], int]] = []
        for item in cluster_items:
            _, start, end = item
            for lane, lane_end in enumerate(lane_ends):
                if start >= lane_end:
                    lane_ends[lane] = end
                    assigned.append((item, lane))
                    break
            else:
                assigned.append((item, len(lane_ends)))
                lane_ends.append(end)
        total = max(1, len(lane_ends))
        for item, lane in assigned:
            entry, start, end = item
            result.append((entry, start, end, lane / total, 1 / total))
    return result


class HourCell(QWidget):
    """Часовая ячейка: клик по пустому месту создаёт запись."""

    clicked = Signal(object, int)

    def __init__(self, day: QDate, hour: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.day = day
        self.hour = hour
        self.setObjectName("HourCell")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.day, self.hour)
            event.accept()
            return
        super().mousePressEvent(event)


class EntryBlock(QFrame):
    """Яркая карточка активного слоя."""

    clicked = Signal(int)

    def __init__(
        self,
        entry: EntryData,
        start: datetime,
        end: datetime,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.entry_id = entry.id
        self.setObjectName("EntryBlock")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(_entry_tooltip(entry, start, end))

        color = QColor(entry.color or "#5B8DEF")
        if not color.isValid():
            color = QColor("#5B8DEF")
        r, g, b = color.red(), color.green(), color.blue()
        radius = theme.RADIUS["small"]
        self.setStyleSheet(
            f"#EntryBlock {{ background: rgba({r}, {g}, {b}, 46);"
            f" border-left: 3px solid {color.name()}; border-radius: {radius}px; }}"
            f"#EntryBlock:hover {{ background: rgba({r}, {g}, {b}, 82); }}"
        )
        HoverShadow(self, blur=8, hover_blur=18, dy=1, hover_dy=3, alpha=70)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 3, 5, 3)
        layout.setSpacing(0)

        time_label = QLabel(f"{start:%H:%M}–{end:%H:%M}")
        time_label.setStyleSheet(
            f"background: transparent; color: {theme.color('entry_time')};"
            " font-size: 7.5pt;"
        )
        title_label = QLabel(entry.title)
        title_label.setWordWrap(True)
        title_label.setStyleSheet(
            f"background: transparent; color: {theme.color('entry_text')};"
            " font-size: 8.5pt; font-weight: 600;"
        )
        for label in (time_label, title_label):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        layout.addWidget(time_label)
        layout.addWidget(title_label)
        if entry.attachments:
            clip = QLabel(f"📎 {len(entry.attachments)}")
            clip.setStyleSheet(
                f"background: transparent; color: {theme.color('entry_time')};"
                " font-size: 7.5pt;"
            )
            clip.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            layout.addWidget(clip)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.entry_id)
            event.accept()
            return
        super().mousePressEvent(event)


class GhostBlock(QFrame):
    """Тусклый слой противоположного режима: без текста, без кликов."""

    def __init__(
        self,
        entry: EntryData,
        start: datetime,
        end: datetime,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("GhostBlock")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setToolTip("")

        color = QColor(entry.color or "#5B8DEF")
        if not color.isValid():
            color = QColor("#5B8DEF")
        r, g, b = color.red(), color.green(), color.blue()
        radius = theme.RADIUS["small"]
        self.setStyleSheet(
            f"#GhostBlock {{ background: rgba({r}, {g}, {b}, 16);"
            f" border: 1px dashed rgba({r}, {g}, {b}, 110);"
            f" border-radius: {radius}px; }}"
        )


class DayColumn(QFrame):
    """Колонка дня: активные карточки + тусклый слой противоположного типа."""

    new_entry = Signal(object, int)
    entry_clicked = Signal(int)

    def __init__(self, day: QDate, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DayColumn")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedHeight(24 * HOUR_HEIGHT)
        self.setMinimumWidth(70)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self._cells: list[HourCell] = []
        self._widgets: list[QWidget] = []
        self._placed: list[tuple[QWidget, datetime, datetime, float, float]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for hour in range(24):
            cell = HourCell(day, hour)
            cell.clicked.connect(self.new_entry)
            layout.addWidget(cell, 1)
            self._cells.append(cell)

    def set_date(self, day: QDate) -> None:
        for cell in self._cells:
            cell.day = day

    def day_date(self) -> QDate:
        return self._cells[0].day

    def set_entries(self, entries: list[EntryData], active_type: str = "done") -> None:
        for widget in self._widgets:
            widget.setParent(None)
            widget.deleteLater()
        self._widgets.clear()
        self._placed.clear()
        if not entries:
            return

        qday = self.day_date()
        day_start = datetime(qday.year(), qday.month(), qday.day())
        day_end = day_start + timedelta(days=1)

        def prepare(items: list[EntryData]):
            clamped = []
            for entry in items:
                start = max(entry.start, day_start)
                end = min(entry.end, day_end)
                if end > start:
                    clamped.append((entry, start, end))
            clamped.sort(key=lambda item: item[1])
            return clamped

        ghosts = prepare([e for e in entries if e.entry_type != active_type])
        for entry, start, end, x, width in _assign_lanes(ghosts):
            ghost = GhostBlock(entry, start, end, self)
            ghost.show()
            ghost.lower()
            self._widgets.append(ghost)
            self._placed.append((ghost, start, end, x, width))

        active = prepare([e for e in entries if e.entry_type == active_type])
        for entry, start, end, x, width in _assign_lanes(active):
            block = EntryBlock(entry, start, end, self)
            block.clicked.connect(self.entry_clicked)
            block.show()
            self._widgets.append(block)
            self._placed.append((block, start, end, x, width))

        self._relayout()

    def _relayout(self) -> None:
        width = max(1, self.width())
        for widget, start, end, x, share in self._placed:
            top = _minutes_of_day(start) / 60 * HOUR_HEIGHT
            height = max(22.0, (end - start).total_seconds() / 3600 * HOUR_HEIGHT - 1)
            left = int(x * width)
            block_width = max(38, int(share * width) - 2)
            widget.setGeometry(left, int(round(top)), block_width, int(round(height)))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()


class TimeScale(QWidget):
    """Вертикальная шкала 00:00 … 24:00."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(TIME_GUTTER)
        self.setFixedHeight(24 * HOUR_HEIGHT)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        font = painter.font()
        font.setPointSizeF(7.8)
        painter.setFont(font)

        for hour in range(24):
            y = hour * HOUR_HEIGHT
            painter.setPen(theme.qcolor("muted"))
            painter.drawText(
                QRectF(0, y - 9, TIME_GUTTER - 14, 18),
                Qt.AlignRight | Qt.AlignVCenter,
                f"{hour:02d}:00",
            )
            painter.setPen(theme.qcolor("grid_strong"))
            painter.drawLine(TIME_GUTTER - 10, y, TIME_GUTTER, y)

        painter.setPen(theme.qcolor("muted"))
        painter.drawText(
            QRectF(0, 24 * HOUR_HEIGHT - 18, TIME_GUTTER - 14, 18),
            Qt.AlignRight | Qt.AlignVCenter,
            "24:00",
        )


class NowLine(QWidget):
    """Пульсирующая линия текущего времени поверх колонок."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._alpha = 0.4
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.4)
        self._anim.setEndValue(0.8)
        self._anim.setDuration(theme.DURATION["pulse"])
        self._anim.setEasingCurve(theme.EASING["in_out_sine"])
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_value)
        self._anim.currentLoopChanged.connect(self._on_loop)
        self._anim.start()

    def _on_loop(self, loop: int) -> None:
        direction = (
            QAbstractAnimation.Direction.Backward
            if loop % 2
            else QAbstractAnimation.Direction.Forward
        )
        self._anim.setDirection(direction)

    def _on_value(self, value) -> None:
        self._alpha = float(value)
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = theme.qcolor("now")
        color.setAlphaF(self._alpha)
        painter.setPen(QPen(color, 2))
        y = self.height() / 2
        painter.drawLine(0, int(y), self.width(), int(y))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(0, y - 3, 6, 6))


class TimelineWidget(QWidget):
    """Шкала + 7 колонок дней."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(24 * HOUR_HEIGHT)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(TimeScale(self))

        self.columns: list[DayColumn] = []
        for _ in range(7):
            column = DayColumn(QDate.currentDate(), self)
            root.addWidget(column, 1)
            self.columns.append(column)

        self._now_line = NowLine(self)
        self._now_line.raise_()
        self._now_timer = QTimer(self)
        self._now_timer.setInterval(60_000)
        self._now_timer.timeout.connect(self._update_now)
        self._now_timer.start()
        QTimer.singleShot(0, self._update_now)

    def _update_now(self) -> None:
        now = datetime.now()
        y = int(_minutes_of_day(now) / 60 * HOUR_HEIGHT)
        width = max(1, self.width() - TIME_GUTTER)
        self._now_line.setGeometry(TIME_GUTTER, y - 1, width, 3)
        self._now_line.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_now()


class CalendarPage(QWidget):
    """Страница «Календарь»: неделя, режимы plan/done, пресеты."""

    def __init__(self, db, profile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = profile
        self._mode = "done"
        self._week_start = _week_start_of(date.today())
        self._scrolled_once = False
        self._presets: list = []

        self._build_ui()
        self._refresh_week()
        self._reload_presets()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        root.addLayout(self._build_toolbar())
        root.addLayout(self._build_quick_row())

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.timeline = TimelineWidget()
        self._scroll.setWidget(self.timeline)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)
        header_layout.addSpacing(TIME_GUTTER)

        self._day_headers: list[QLabel] = []
        for _ in range(7):
            label = QLabel("")
            label.setAlignment(Qt.AlignCenter)
            label.setFixedHeight(34)
            header_layout.addWidget(label, 1)
            self._day_headers.append(label)
        header_layout.addSpacing(SCROLLBAR_WIDTH)
        root.addWidget(header)
        root.addWidget(self._scroll, 1)

        for column in self.timeline.columns:
            column.new_entry.connect(self._on_new_entry)
            column.entry_clicked.connect(self._on_entry_clicked)

    def _build_toolbar(self) -> QHBoxLayout:
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        group = QButtonGroup(self)
        group.setExclusive(True)
        self._mode_buttons: dict[str, QPushButton] = {}
        for mode, label in MODES:
            button = QPushButton(label)
            button.setObjectName("Segment")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, m=mode: self._set_mode(m))
            group.addButton(button)
            toolbar.addWidget(button)
            self._mode_buttons[mode] = button
            if mode == self._mode:
                button.setChecked(True)

        toolbar.addSpacing(10)

        prev_btn = QPushButton("‹  Предыдущая")
        prev_btn.setToolTip("Предыдущая неделя")
        prev_btn.clicked.connect(lambda: self._shift_week(-1))

        today_btn = QPushButton("Сегодня")
        today_btn.clicked.connect(self._go_today)

        next_btn = QPushButton("Следующая  ›")
        next_btn.setToolTip("Следующая неделя")
        next_btn.clicked.connect(lambda: self._shift_week(1))

        self.range_label = QLabel("")
        self.range_label.setObjectName("WeekRange")

        add_btn = QPushButton("+ Запись")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self.add_entry_now)

        toolbar.addWidget(prev_btn)
        toolbar.addWidget(today_btn)
        toolbar.addWidget(next_btn)
        toolbar.addSpacing(8)
        toolbar.addWidget(self.range_label)
        toolbar.addStretch(1)
        toolbar.addWidget(add_btn)
        return toolbar

    def _build_quick_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        caption = QLabel("Быстрые записи:")
        caption.setObjectName("Hint")

        self._presets_box = QHBoxLayout()
        self._presets_box.setSpacing(8)

        gear = QPushButton("⚙")
        gear.setObjectName("IconButton")
        gear.setToolTip("Настроить пресеты")
        gear.setCursor(Qt.PointingHandCursor)
        gear.clicked.connect(self._manage_presets)

        row.addWidget(caption)
        row.addLayout(self._presets_box)
        row.addWidget(gear)
        row.addStretch(1)
        return row

    # ------------------------------------------------------------- режимы
    def _set_mode(self, mode: str) -> None:
        if mode == self._mode:
            return
        self._mode = mode
        button = self._mode_buttons.get(mode)
        if button is not None:
            button.setChecked(True)
        self.reload()
        if getattr(self, "_mode_fade", None) is not None:
            self._mode_fade.stop()
        self._mode_fade = fade_in(
            self.timeline, start=0.35, end=1.0, duration=theme.DURATION["fade"]
        )

    def _default_slot(self) -> tuple[date, int]:
        if self._mode == "plan":
            floor = next_full_hour()
            return floor.date(), floor.hour
        now = datetime.now()
        return now.date(), now.hour

    # ------------------------------------------------------------- пресеты
    def _reload_presets(self) -> None:
        while self._presets_box.count():
            item = self._presets_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        with self.db.session() as session:
            self._presets = crud.list_presets(session, self.profile.id)

        if not self._presets:
            hint = QLabel("нет пресетов — нажмите ⚙")
            hint.setObjectName("Hint")
            self._presets_box.addWidget(hint)
            return

        for preset in self._presets:
            self._presets_box.addWidget(self._preset_button(preset))

    def _preset_button(self, preset) -> QPushButton:
        color = QColor(preset.color_hex)
        if not color.isValid():
            color = QColor("#3b82f6")
        r, g, b = color.red(), color.green(), color.blue()

        button = QPushButton(f"+ {preset.title}")
        button.setObjectName("Preset")
        button.setCursor(Qt.PointingHandCursor)
        radius = theme.RADIUS["control"]
        button.setStyleSheet(
            f"QPushButton#Preset {{ background: rgba({r}, {g}, {b}, 28);"
            f" border: 1px solid rgba({r}, {g}, {b}, 110);"
            f" color: {theme.color('entry_text')};"
            f" border-radius: {radius}px; padding: 6px 12px; font-size: 9pt; }}"
            f"QPushButton#Preset:hover {{ background: rgba({r}, {g}, {b}, 62); }}"
        )
        press_opacity(button)
        button.clicked.connect(lambda _=False, p=preset: self._quick_add(p))
        return button

    def _manage_presets(self) -> None:
        dialog = PresetsDialog(self.db, self.profile.id, self)
        dialog.exec()
        self._reload_presets()

    def _quick_add(self, preset) -> None:
        day, hour = self._default_slot()
        dialog = EntryDialog(
            self.db,
            self.profile.id,
            default_date=day,
            default_hour=hour,
            entry_type=self._mode,
            default_title=preset.title,
            default_color=preset.color_hex,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            selected = dialog.start_date_edit.date()
            chosen = date(selected.year(), selected.month(), selected.day())
            if not (
                self._week_start <= chosen <= self._week_start + timedelta(days=6)
            ):
                self._week_start = _week_start_of(chosen)
                self._refresh_week()
            else:
                self.reload()

    # ------------------------------------------------------------- неделя
    def _shift_week(self, delta: int) -> None:
        self._week_start += timedelta(weeks=delta)
        self._refresh_week()

    def _go_today(self) -> None:
        self._week_start = _week_start_of(date.today())
        self._refresh_week()

    def _refresh_week(self) -> None:
        days = [self._week_start + timedelta(days=i) for i in range(7)]
        today = date.today()

        for column, day in zip(self.timeline.columns, days):
            column.set_date(QDate(day.year, day.month, day.day))

        for label, day in zip(self._day_headers, days):
            label.setText(f"{DAY_NAMES[day.weekday()]}   {day.day:02d}.{day.month:02d}")
            if day == today:
                accent = theme.color("accent")
                label.setStyleSheet(
                    f"color: {accent}; font-weight: 700; font-size: 9.5pt;"
                    f" border-bottom: 2px solid {accent}; background: transparent;"
                )
            else:
                label.setStyleSheet(
                    f"color: {theme.color('hint')}; font-weight: 600;"
                    " font-size: 9.5pt; background: transparent;"
                )

        self.range_label.setText(_week_range_text(self._week_start))
        self.reload()

    def reload(self) -> None:
        start = datetime.combine(self._week_start, time.min)
        end = start + timedelta(days=7)
        with self.db.session() as session:
            crud.promote_expired_plans(session, self.profile.id)
            entries = crud.list_entries(session, self.profile.id, start, end)

        for index, column in enumerate(self.timeline.columns):
            day_start = start + timedelta(days=index)
            day_end = day_start + timedelta(days=1)
            column.set_entries(
                [e for e in entries if e.start < day_end and e.end > day_start],
                self._mode,
            )

    # ------------------------------------------------------------ события
    def refresh_theme(self) -> None:
        self._refresh_week()
        self._reload_presets()
        self.timeline.update()

    def _on_new_entry(self, qday: QDate, hour: int) -> None:
        day = date(qday.year(), qday.month(), qday.day())
        if self._mode == "plan":
            moment = datetime(day.year, day.month, day.day, hour)
            if moment < next_full_hour():
                return

        dialog = EntryDialog(
            self.db,
            self.profile.id,
            default_date=day,
            default_hour=hour,
            entry_type=self._mode,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            self.reload()

    def _on_entry_clicked(self, entry_id: int) -> None:
        dialog = EntryDialog(
            self.db,
            self.profile.id,
            entry_id=entry_id,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            self.reload()

    def add_entry_now(self) -> None:
        day, hour = self._default_slot()
        dialog = EntryDialog(
            self.db,
            self.profile.id,
            default_date=day,
            default_hour=hour,
            entry_type=self._mode,
            parent=self,
        )
        if dialog.exec() == QDialog.Accepted:
            self.reload()

    # ------------------------------------------------------------ скролл
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._scrolled_once:
            self._scrolled_once = True
            now = datetime.now()
            y = _minutes_of_day(now) / 60 * HOUR_HEIGHT
            self._scroll.verticalScrollBar().setValue(
                max(0, int(y - HOUR_HEIGHT * 1.5))
            )
