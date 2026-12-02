"""Диалоги записей: создание/просмотр/редактирование, серии и пресеты."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.system_utils import open_folder, reveal_in_explorer
from core.time_utils import next_full_hour
from database import crud
from ui.palette import COLOR_PALETTE

PLAN_FLOOR_HINT = "Планировать можно с ближайшего целого часа"
WEEKDAY_LABELS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


def _open_attachment(path: str, is_dir: bool) -> None:
    if is_dir or Path(path).is_dir():
        open_folder(path)
    else:
        reveal_in_explorer(path)


def _path_key(path: str) -> str:
    """Ключ для защиты от дубликатов (без учёта регистра на Windows)."""
    return os.path.normcase(os.path.abspath(str(path)))


def local_paths(mime) -> list[str]:
    """Локальные файлы и папки из перетаскивания."""
    if not mime.hasUrls():
        return []
    return [
        url.toLocalFile()
        for url in mime.urls()
        if url.isLocalFile() and url.toLocalFile()
    ]


class AttachmentRow(QFrame):
    """Строка вложения: клик открывает папку или выделяет файл."""

    def __init__(
        self,
        path: str,
        is_dir: bool,
        on_remove,
        read_only: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.is_dir = is_dir
        self.setObjectName("AttachRow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(path)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.setSpacing(8)

        icon = QLabel("📁" if is_dir else "📄")
        icon.setStyleSheet("background: transparent;")
        name = QLabel(("[Папка] " if is_dir else "") + Path(path).name)
        name.setToolTip(path)
        name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        name.setStyleSheet("background: transparent;")
        for label in (icon, name):
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        open_btn = QPushButton("Открыть")
        open_btn.setObjectName("Ghost")
        open_btn.setToolTip("Открыть папку" if is_dir else "Показать файл в Проводнике")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda _=False: _open_attachment(path, is_dir))

        layout.addWidget(icon)
        layout.addWidget(name, 1)
        layout.addWidget(open_btn)

        if not read_only:
            remove_btn = QPushButton("✕")
            remove_btn.setObjectName("Ghost")
            remove_btn.setToolTip("Удалить вложение (файл на диске останется)")
            remove_btn.setCursor(Qt.PointingHandCursor)
            remove_btn.setFixedSize(28, 28)
            remove_btn.setStyleSheet(
                "QPushButton { background: transparent; border: none;"
                " color: #e5686c; font-size: 11pt; padding: 0; }"
                "QPushButton:hover { color: #ff8a8e; }"
            )
            remove_btn.clicked.connect(lambda _=False: on_remove(path))
            layout.addWidget(remove_btn)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            _open_attachment(self.path, self.is_dir)
            event.accept()
            return
        super().mousePressEvent(event)


class AttachmentsEditor(QWidget):
    """Список вложений: файлы и папки (открытие, удаление, drag & drop)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._items: list[tuple[str, bool]] = []
        self._read_only = False
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._zone = QFrame()
        self._zone.setObjectName("AttachDropZone")
        self._zone.setAttribute(Qt.WA_StyledBackground, True)
        zone = QVBoxLayout(self._zone)
        zone.setContentsMargins(10, 8, 10, 8)
        zone.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self._counter = QLabel("Вложений нет")
        self._counter.setObjectName("Hint")

        self._add_file_btn = QPushButton("+ Файл")
        self._add_file_btn.setObjectName("Ghost")
        self._add_file_btn.setCursor(Qt.PointingHandCursor)
        self._add_file_btn.clicked.connect(self._pick_files)

        self._add_dir_btn = QPushButton("+ Папка")
        self._add_dir_btn.setObjectName("Ghost")
        self._add_dir_btn.setCursor(Qt.PointingHandCursor)
        self._add_dir_btn.clicked.connect(self._pick_folder)

        head.addWidget(self._counter)
        head.addStretch(1)
        head.addWidget(self._add_file_btn)
        head.addWidget(self._add_dir_btn)
        zone.addLayout(head)

        self._empty_hint = QLabel("Перетащите файлы или папки сюда")
        self._empty_hint.setObjectName("Hint")
        self._empty_hint.setAlignment(Qt.AlignCenter)
        zone.addWidget(self._empty_hint)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setMinimumHeight(104)
        self._scroll.setMaximumHeight(170)
        self._scroll.setVisible(False)

        container = QWidget()
        self._rows = QVBoxLayout(container)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)
        self._rows.addStretch(1)
        self._scroll.setWidget(container)
        zone.addWidget(self._scroll)
        root.addWidget(self._zone)

    # ---------------------------------------------------------------- API
    def entries(self) -> list[tuple[str, bool]]:
        return list(self._items)

    def set_entries(self, items) -> None:
        cleaned: list[tuple[str, bool]] = []
        seen: set[str] = set()
        for item in items:
            if isinstance(item, tuple):
                path, is_dir = item
            else:
                path, is_dir = item, Path(str(item)).is_dir()
            path = str(path).strip()
            key = _path_key(path) if path else ""
            if path and key not in seen:
                seen.add(key)
                cleaned.append((path, bool(is_dir)))
        self._items = cleaned
        self._rebuild()

    def set_paths(self, paths) -> None:
        self.set_entries([(str(path), Path(str(path)).is_dir()) for path in paths])

    def add_paths(self, paths) -> int:
        """Добавить перетащенные пути, пропуская дубликаты."""
        if self._read_only:
            return 0
        added = 0
        for raw in paths:
            path = str(raw).strip()
            if not path:
                continue
            key = _path_key(path)
            if any(_path_key(existing) == key for existing, _ in self._items):
                continue
            self._items.append((path, Path(path).is_dir()))
            added += 1
        if added:
            self._rebuild()
        return added

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = read_only
        self._add_file_btn.setVisible(not read_only)
        self._add_dir_btn.setVisible(not read_only)
        self._set_drop_active(False)
        self._rebuild()

    def set_drop_active(self, active: bool) -> None:
        self._set_drop_active(active)

    # ------------------------------------------------------- drag & drop
    def dragEnterEvent(self, event) -> None:
        if not self._read_only and local_paths(event.mimeData()):
            self._set_drop_active(True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not self._read_only and local_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drop_active(False)
        paths = local_paths(event.mimeData())
        if not self._read_only and paths:
            self.add_paths(paths)
            event.acceptProposedAction()
            return
        event.ignore()

    # ------------------------------------------------------------ helpers
    def _set_drop_active(self, active: bool) -> None:
        if self._zone.property("dropActive") == active:
            return
        self._zone.setProperty("dropActive", active)
        style = self._zone.style()
        style.unpolish(self._zone)
        style.polish(self._zone)
        self._zone.update()

    def _add(self, path: str, is_dir: bool) -> None:
        self.add_paths([path])

    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Прикрепить файлы")
        for path in files:
            self._add(str(Path(path)), False)

    def _pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Прикрепить папку")
        if folder:
            self._add(str(Path(folder)), True)

    def _remove(self, path: str) -> None:
        key = _path_key(path)
        self._items = [item for item in self._items if _path_key(item[0]) != key]
        self._rebuild()

    def _rebuild(self) -> None:
        while self._rows.count() > 1:
            item = self._rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        for path, is_dir in self._items:
            row = AttachmentRow(path, is_dir, self._remove, self._read_only)
            self._rows.insertWidget(self._rows.count() - 1, row)

        count = len(self._items)
        self._counter.setText("Вложений нет" if count == 0 else f"Вложений: {count}")
        self._empty_hint.setVisible(count == 0 and not self._read_only)
        self._scroll.setVisible(count > 0)


class EntryDialog(QDialog):
    """Создание, просмотр и редактирование записи (plan/done) и серий."""

    def __init__(
        self,
        db,
        profile_id: int,
        entry_id: int | None = None,
        default_date: date | None = None,
        default_hour: int | None = None,
        entry_type: str = "done",
        default_title: str = "",
        default_color: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.profile_id = profile_id
        self.entry_id = entry_id
        self.entry_type = entry_type if entry_type in crud.ENTRY_TYPES else "done"
        self.completed = False
        self._original_start: datetime | None = None
        self._series_id: str | None = None
        self._color = default_color or COLOR_PALETTE[0][0]
        self._read_only = False
        self._default_title = default_title

        self.setMinimumWidth(620)
        self.setModal(True)
        self.setAcceptDrops(True)

        self._build_ui()

        if entry_id is not None:
            self._load_entry()
        else:
            self._apply_defaults(default_date, default_hour)

        self.setWindowTitle(self._window_title())

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        self._heading = QLabel("Запись дневника")
        self._heading.setObjectName("SectionTitle")
        root.addWidget(self._heading)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Заголовок, например: Сон, Встреча с командой")
        self.title_edit.setAcceptDrops(False)
        root.addWidget(_field_label("Заголовок"))
        root.addWidget(self.title_edit)

        self.start_date_edit = QDateEdit()
        self.start_date_edit.setCalendarPopup(True)
        self.start_date_edit.setDisplayFormat("dd.MM.yyyy")
        self.start_date_edit.setDate(QDate.currentDate())

        self.start_time_edit = QTimeEdit()
        self.start_time_edit.setDisplayFormat("HH:mm")
        self.start_time_edit.setTime(QTime(9, 0))

        self.end_date_edit = QDateEdit()
        self.end_date_edit.setCalendarPopup(True)
        self.end_date_edit.setDisplayFormat("dd.MM.yyyy")
        self.end_date_edit.setDate(QDate.currentDate())

        self.end_time_edit = QTimeEdit()
        self.end_time_edit.setDisplayFormat("HH:mm")
        self.end_time_edit.setTime(QTime(10, 0))

        start_row = QHBoxLayout()
        start_row.setSpacing(10)
        start_row.addWidget(_field_label("Начало"))
        start_row.addWidget(self.start_date_edit, 2)
        start_row.addWidget(self.start_time_edit, 1)
        start_row.addSpacing(14)
        start_row.addWidget(_field_label("Окончание"))
        start_row.addWidget(self.end_date_edit, 2)
        start_row.addWidget(self.end_time_edit, 1)
        root.addLayout(start_row)

        hint = QLabel("Можно указать несколько дней: например, 22:00 → 08:00 следующего дня.")
        hint.setObjectName("Hint")
        root.addWidget(hint)

        self._floor_hint = QLabel(PLAN_FLOOR_HINT)
        self._floor_hint.setObjectName("Hint")
        self._floor_hint.setVisible(False)
        root.addWidget(self._floor_hint)

        self._build_repeat_section(root)

        root.addWidget(_field_label("Цветовой тег"))
        colors_row = QHBoxLayout()
        colors_row.setSpacing(10)
        self._color_group = QButtonGroup(self)
        self._color_group.setExclusive(True)
        self._swatches: dict[str, QPushButton] = {}
        for hex_color, name in COLOR_PALETTE:
            colors_row.addWidget(self._make_swatch(hex_color, name))
        colors_row.addStretch(1)
        root.addLayout(colors_row)

        self.comment_edit = QTextEdit()
        self.comment_edit.setPlaceholderText("Комментарий, детали, ощущения…")
        self.comment_edit.setFixedHeight(90)
        self.comment_edit.setAcceptDrops(False)
        root.addWidget(_field_label("Комментарий"))
        root.addWidget(self.comment_edit)

        self.attachments = AttachmentsEditor()
        root.addWidget(_field_label("Вложения (файлы и папки)"))
        root.addWidget(self.attachments)

        self.error_label = QLabel("")
        self.error_label.setObjectName("Error")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)

        self._delete_btn = QPushButton("Удалить")
        self._delete_btn.setObjectName("Danger")
        self._delete_btn.clicked.connect(self._delete)
        self._delete_btn.setVisible(self.entry_id is not None)
        buttons.addWidget(self._delete_btn)

        self._complete_btn = QPushButton("Выполнено")
        self._complete_btn.setObjectName("Primary")
        self._complete_btn.clicked.connect(self._complete)
        self._complete_btn.setVisible(False)
        buttons.addWidget(self._complete_btn)

        buttons.addStretch(1)

        self._cancel_btn = QPushButton("Отмена")
        self._cancel_btn.clicked.connect(self.reject)

        self._save_btn = QPushButton("Сохранить")
        self._save_btn.setObjectName("Primary")
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self._save)

        buttons.addWidget(self._cancel_btn)
        buttons.addWidget(self._save_btn)
        root.addLayout(buttons)

    # ------------------------------------------------------- drag & drop
    def dragEnterEvent(self, event) -> None:
        if not self._read_only and local_paths(event.mimeData()):
            self.attachments.set_drop_active(True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not self._read_only and local_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.attachments.set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.attachments.set_drop_active(False)
        paths = local_paths(event.mimeData())
        if not self._read_only and paths:
            self.attachments.add_paths(paths)
            event.acceptProposedAction()
            return
        event.ignore()

    def _build_repeat_section(self, root: QVBoxLayout) -> None:
        self._repeat_check = QCheckBox("Повторять по расписанию")
        self._repeat_check.setCursor(Qt.PointingHandCursor)
        self._repeat_check.toggled.connect(self._on_repeat_toggled)
        root.addWidget(self._repeat_check)

        self._repeat_panel = QFrame()
        self._repeat_panel.setObjectName("RepeatPanel")
        self._repeat_panel.setAttribute(Qt.WA_StyledBackground, True)
        self._repeat_panel.setStyleSheet(
            "#RepeatPanel { background: #1b2030; border: 1px solid #2a3040;"
            " border-radius: 0; }"
        )
        panel = QVBoxLayout(self._repeat_panel)
        panel.setContentsMargins(12, 10, 12, 10)
        panel.setSpacing(8)

        end_row = QHBoxLayout()
        end_row.setSpacing(10)
        end_row.addWidget(_field_label("Повторять до"))
        self.repeat_end_edit = QDateEdit()
        self.repeat_end_edit.setCalendarPopup(True)
        self.repeat_end_edit.setDisplayFormat("dd.MM.yyyy")
        self.repeat_end_edit.setMinimumWidth(140)
        self.repeat_end_edit.setDate(QDate.currentDate().addDays(30))
        end_row.addWidget(self.repeat_end_edit)
        end_row.addStretch(1)
        panel.addLayout(end_row)

        panel.addWidget(_field_label("Дни недели"))
        days_row = QHBoxLayout()
        days_row.setSpacing(6)
        self._weekday_checks: list[QCheckBox] = []
        for index, label in enumerate(WEEKDAY_LABELS):
            check = QCheckBox(label)
            check.setCursor(Qt.PointingHandCursor)
            check.setChecked(index < 6)
            days_row.addWidget(check)
            self._weekday_checks.append(check)
        days_row.addStretch(1)
        panel.addLayout(days_row)

        self._repeat_panel.setVisible(False)
        root.addWidget(self._repeat_panel)

    def _make_swatch(self, hex_color: str, name: str) -> QPushButton:
        swatch = QPushButton()
        swatch.setObjectName("ColorSwatch")
        swatch.setCheckable(True)
        swatch.setToolTip(name)
        swatch.setCursor(Qt.PointingHandCursor)
        swatch.setStyleSheet(
            f"#ColorSwatch {{ background: {hex_color}; border: 2px solid transparent;"
            f" border-radius: 14px; }}"
            f"#ColorSwatch:checked {{ border: 2px solid #ffffff; }}"
        )
        swatch.clicked.connect(lambda _=False, c=hex_color: self._set_color(c))
        self._color_group.addButton(swatch)
        self._swatches[hex_color.lower()] = swatch
        return swatch

    # ------------------------------------------------------------ данные
    def _window_title(self) -> str:
        if self.entry_id is None:
            return "Новая запись" if self.entry_type == "done" else "Новый план"
        return "Запись" if self.entry_type == "done" else "План"

    def _set_color(self, color: str) -> None:
        self._color = color

    def _set_interval(self, start: datetime, end: datetime) -> None:
        self.start_date_edit.setDate(QDate(start.year, start.month, start.day))
        self.start_time_edit.setTime(QTime(start.hour, start.minute))
        self.end_date_edit.setDate(QDate(end.year, end.month, end.day))
        self.end_time_edit.setTime(QTime(end.hour, end.minute))

    def _apply_defaults(self, default_date: date | None, default_hour: int | None) -> None:
        floor = next_full_hour()
        if self.entry_type == "plan":
            day = default_date or floor.date()
            hour = default_hour if default_hour is not None else floor.hour
            if datetime(day.year, day.month, day.day, hour) < floor:
                day, hour = floor.date(), floor.hour
        else:
            day = default_date or date.today()
            hour = default_hour if default_hour is not None else datetime.now().hour

        start = datetime(day.year, day.month, day.day, hour % 24, 0)
        self._set_interval(start, start + timedelta(hours=1))
        self.repeat_end_edit.setDate(QDate(day.year, day.month, day.day).addDays(30))

        if self._default_title:
            self.title_edit.setText(self._default_title)
        if self._color.lower() in self._swatches:
            self._swatches[self._color.lower()].setChecked(True)
        else:
            self._swatches[COLOR_PALETTE[0][0].lower()].setChecked(True)
            self._color = COLOR_PALETTE[0][0]

        self._update_mode_ui()
        if self._default_title:
            self.start_time_edit.setFocus()
        else:
            self.title_edit.setFocus()

    def _update_mode_ui(self) -> None:
        is_plan = self.entry_type == "plan"
        self._heading.setText("План" if is_plan else "Запись дневника")
        self._floor_hint.setVisible(is_plan and not self._read_only)
        self._complete_btn.setVisible(is_plan and self.entry_id is not None)

        repeat_available = is_plan and self.entry_id is None and not self._read_only
        self._repeat_check.setVisible(repeat_available)
        self._repeat_panel.setVisible(repeat_available and self._repeat_check.isChecked())
        self.setWindowTitle(self._window_title())

    def _on_repeat_toggled(self, checked: bool) -> None:
        self._repeat_panel.setVisible(checked)
        if checked:
            base = self.start_date_edit.date().addDays(30)
            if self.repeat_end_edit.date() < base:
                self.repeat_end_edit.setDate(base)

    def _load_entry(self) -> None:
        with self.db.session() as session:
            data = crud.get_entry(session, self.entry_id)
        if data is None:
            self.reject()
            return

        self.entry_type = data.entry_type
        self._original_start = data.start
        self._series_id = data.series_id
        self._read_only = data.entry_type == "plan" and data.start < datetime.now()

        self.title_edit.setText(data.title)
        self.comment_edit.setPlainText(data.comment)
        self._set_interval(data.start, data.end)
        self.attachments.set_paths(data.attachments)

        self._color = data.color if data.color else COLOR_PALETTE[0][0]
        swatch = self._swatches.get(self._color.lower())
        if swatch is not None:
            swatch.setChecked(True)
        else:
            self._swatches[COLOR_PALETTE[0][0].lower()].setChecked(True)

        self._update_mode_ui()
        if self._read_only:
            self._apply_read_only()

    def _apply_read_only(self) -> None:
        for widget in (
            self.title_edit,
            self.comment_edit,
            self.start_date_edit,
            self.start_time_edit,
            self.end_date_edit,
            self.end_time_edit,
        ):
            widget.setEnabled(False)
        for swatch in self._swatches.values():
            swatch.setEnabled(False)
        self.attachments.set_read_only(True)
        self._save_btn.setVisible(False)
        self._cancel_btn.setText("Закрыть")
        self._floor_hint.setVisible(False)
        self._heading.setText("План (прошёл)")

    # ----------------------------------------------------------- действия
    def _error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _collect(self) -> tuple[datetime, datetime] | None:
        title = self.title_edit.text().strip()
        if not title:
            self._error("Укажите заголовок записи.")
            return None

        qs = self.start_date_edit.date()
        qe = self.end_date_edit.date()
        ts = self.start_time_edit.time()
        te = self.end_time_edit.time()

        start = datetime(qs.year(), qs.month(), qs.day(), ts.hour(), ts.minute())
        end = datetime(qe.year(), qe.month(), qe.day(), te.hour(), te.minute())
        if end <= start:
            self._error("Окончание должно быть позже начала.")
            return None
        if end - start > timedelta(days=7):
            self._error("Слишком длинная запись: максимум 7 дней.")
            return None

        if self.entry_type == "plan" and (
            self._original_start is None or start != self._original_start
        ):
            floor = next_full_hour()
            if start < floor:
                self._error(
                    f"Планировать можно с {floor:%d.%m в %H:%M} (следующий целый час)."
                )
                return None
        return start, end

    def _weekly_selection(self) -> tuple[date, list[int]] | None:
        end_qdate = self.repeat_end_edit.date()
        end_date = date(end_qdate.year(), end_qdate.month(), end_qdate.day())
        weekdays = [
            index
            for index, check in enumerate(self._weekday_checks)
            if check.isChecked()
        ]
        if not weekdays:
            self._error("Выберите хотя бы один день недели.")
            return None
        start_qdate = self.start_date_edit.date()
        if end_date < date(start_qdate.year(), start_qdate.month(), start_qdate.day()):
            self._error("Дата окончания повтора должна быть не раньше даты начала.")
            return None
        return end_date, weekdays

    def _ask_scope(self, title: str, text: str) -> str | None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(title)
        box.setText(text)
        one_btn = box.addButton("Только этот день", QMessageBox.AcceptRole)
        next_btn = box.addButton("Этот и все последующие дни", QMessageBox.AcceptRole)
        box.addButton("Отмена", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is one_btn:
            return "one"
        if clicked is next_btn:
            return "next"
        return None

    def _save(self) -> None:
        self.error_label.setVisible(False)
        times = self._collect()
        if times is None:
            return
        start, end = times
        title = self.title_edit.text().strip()
        comment = self.comment_edit.toPlainText().strip()
        paths = [path for path, _ in self.attachments.entries()]

        if self.entry_id is None:
            if self.entry_type == "plan" and self._repeat_check.isChecked():
                selection = self._weekly_selection()
                if selection is None:
                    return
                end_date, weekdays = selection
                with self.db.session() as session:
                    series_id = crud.create_series_entries(
                        session,
                        self.profile_id,
                        title=title,
                        comment=comment,
                        start=start,
                        end=end,
                        color=self._color,
                        start_date=start.date(),
                        end_date=end_date,
                        weekdays=weekdays,
                        entry_type="plan",
                        floor=next_full_hour(),
                        attachments=paths,
                    )
                if series_id is None:
                    self._error("Нет подходящих дат: выберите дни в будущем периоде.")
                    return
            else:
                with self.db.session() as session:
                    crud.create_entry(
                        session,
                        self.profile_id,
                        title=title,
                        comment=comment,
                        start=start,
                        end=end,
                        color=self._color,
                        entry_type=self.entry_type,
                        attachments=paths,
                    )
            self.accept()
            return

        scope = "one"
        if self._series_id:
            scope = self._ask_scope(
                "Изменить серию",
                "Эта запись входит в серию. Что изменить?",
            )
            if scope is None:
                return

        with self.db.session() as session:
            if scope == "next":
                crud.update_following_series(
                    session,
                    self.entry_id,
                    title=title,
                    comment=comment,
                    start=start,
                    end=end,
                    color=self._color,
                    attachments=paths,
                )
            else:
                crud.update_entry(
                    session,
                    self.entry_id,
                    title=title,
                    comment=comment,
                    start=start,
                    end=end,
                    color=self._color,
                    entry_type=self.entry_type,
                    detach_series=self._series_id is not None,
                    attachments=paths,
                )
        self.accept()

    def _complete(self) -> None:
        if self.entry_id is None:
            return
        with self.db.session() as session:
            crud.complete_plan_entry(session, self.entry_id)
        self.completed = True
        self.accept()

    def _delete(self) -> None:
        if self.entry_id is None:
            return

        scope = "one"
        if self._series_id:
            scope = self._ask_scope(
                "Удалить из серии",
                "Эта запись входит в серию. Что удалить?",
            )
            if scope is None:
                return
        else:
            answer = QMessageBox.question(
                self,
                "Удалить запись",
                "Удалить эту запись? Действие необратимо.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return

        with self.db.session() as session:
            if scope == "next":
                crud.delete_series_from(session, self.entry_id)
            else:
                crud.delete_entry(session, self.entry_id)
        self.accept()
