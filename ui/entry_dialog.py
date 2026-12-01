"""Диалоги записей: создание/просмотр/редактирование и быстрые пресеты."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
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

from core.system_utils import reveal_in_explorer
from core.time_utils import next_full_hour
from database import crud
from ui.palette import COLOR_PALETTE

PLAN_FLOOR_HINT = "Планировать можно с ближайшего целого часа"


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


class AttachmentsEditor(QWidget):
    """Список путей к файлам с кнопкой «открыть папку» у каждого."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._paths: list[str] = []
        self._read_only = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self._counter = QLabel("Файлы не прикреплены")
        self._counter.setObjectName("Hint")
        self._add_btn = QPushButton("+ Добавить файл")
        self._add_btn.setObjectName("Ghost")
        self._add_btn.clicked.connect(self._pick_files)
        head.addWidget(self._counter)
        head.addStretch(1)
        head.addWidget(self._add_btn)
        root.addLayout(head)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setMaximumHeight(150)
        self._scroll.setVisible(False)

        container = QWidget()
        self._rows = QVBoxLayout(container)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)
        self._rows.addStretch(1)
        self._scroll.setWidget(container)
        root.addWidget(self._scroll)

    # ---------------------------------------------------------------- API
    def paths(self) -> list[str]:
        return list(self._paths)

    def set_paths(self, paths: list[str]) -> None:
        self._paths = [str(p) for p in paths if str(p).strip()]
        self._rebuild()

    def set_read_only(self, read_only: bool) -> None:
        self._read_only = read_only
        self._add_btn.setVisible(not read_only)
        self._rebuild()

    # ------------------------------------------------------------ helpers
    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Прикрепить файлы")
        if not files:
            return
        for path in files:
            normalized = str(Path(path))
            if normalized not in self._paths:
                self._paths.append(normalized)
        self._rebuild()

    def _remove(self, path: str) -> None:
        if path in self._paths:
            self._paths.remove(path)
            self._rebuild()

    def _rebuild(self) -> None:
        while self._rows.count() > 1:
            item = self._rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        for path in self._paths:
            self._rows.insertWidget(self._rows.count() - 1, self._make_row(path))

        count = len(self._paths)
        self._counter.setText(
            "Файлы не прикреплены" if count == 0 else f"Прикреплено файлов: {count}"
        )
        self._scroll.setVisible(count > 0)

    def _make_row(self, path: str) -> QWidget:
        row = QFrame()
        row.setObjectName("AttachRow")
        row.setAttribute(Qt.WA_StyledBackground, True)

        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.setSpacing(8)

        icon = QLabel("📄")
        icon.setStyleSheet("background: transparent;")
        name = QLabel(Path(path).name)
        name.setToolTip(path)
        name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        name.setStyleSheet("background: transparent;")

        open_btn = QPushButton("Папка")
        open_btn.setObjectName("Ghost")
        open_btn.setToolTip("Открыть папку с файлом")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda _=False, p=path: reveal_in_explorer(p))

        remove_btn = QPushButton("✕")
        remove_btn.setObjectName("Ghost")
        remove_btn.setToolTip("Убрать из записи")
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.setFixedSize(28, 28)
        remove_btn.setVisible(not self._read_only)
        remove_btn.clicked.connect(lambda _=False, p=path: self._remove(p))

        layout.addWidget(icon)
        layout.addWidget(name, 1)
        layout.addWidget(open_btn)
        layout.addWidget(remove_btn)
        return row


class EntryDialog(QDialog):
    """Создание, просмотр и редактирование записи (plan/done)."""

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
        self._color = default_color or COLOR_PALETTE[0][0]
        self._read_only = False
        self._default_title = default_title

        self.setMinimumWidth(580)
        self.setModal(True)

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
        self.title_edit.setPlaceholderText("Заголовок, например: Встреча с командой")
        root.addWidget(_field_label("Заголовок"))
        root.addWidget(self.title_edit)

        row = QHBoxLayout()
        row.setSpacing(12)

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd.MM.yyyy")
        self.date_edit.setDate(QDate.currentDate())

        self.start_edit = QTimeEdit()
        self.start_edit.setDisplayFormat("HH:mm")
        self.start_edit.setTime(QTime(9, 0))

        self.end_edit = QTimeEdit()
        self.end_edit.setDisplayFormat("HH:mm")
        self.end_edit.setTime(QTime(10, 0))

        for widget, text in (
            (self.date_edit, "Дата"),
            (self.start_edit, "Начало"),
            (self.end_edit, "Окончание"),
        ):
            column = QVBoxLayout()
            column.setSpacing(4)
            column.addWidget(_field_label(text))
            column.addWidget(widget)
            row.addLayout(column, 1)
        root.addLayout(row)

        self._floor_hint = QLabel(PLAN_FLOOR_HINT)
        self._floor_hint.setObjectName("Hint")
        self._floor_hint.setVisible(False)
        root.addWidget(self._floor_hint)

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
        self.comment_edit.setFixedHeight(112)
        root.addWidget(_field_label("Комментарий"))
        root.addWidget(self.comment_edit)

        self.attachments = AttachmentsEditor()
        root.addWidget(_field_label("Вложенные файлы (пути на диске)"))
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

        self.date_edit.setDate(QDate(day.year, day.month, day.day))
        self.start_edit.setTime(QTime(hour % 24, 0))
        self.end_edit.setTime(QTime((hour + 1) % 24, 0) if hour < 23 else QTime(23, 59))

        if self._default_title:
            self.title_edit.setText(self._default_title)
        if self._color.lower() in self._swatches:
            self._swatches[self._color.lower()].setChecked(True)
        else:
            self._swatches[COLOR_PALETTE[0][0].lower()].setChecked(True)
            self._color = COLOR_PALETTE[0][0]

        self._update_mode_ui()
        self.title_edit.setFocus()

    def _update_mode_ui(self) -> None:
        is_plan = self.entry_type == "plan"
        self._heading.setText("План" if is_plan else "Запись дневника")
        self._floor_hint.setVisible(is_plan and not self._read_only)
        self._complete_btn.setVisible(is_plan and self.entry_id is not None)
        self.setWindowTitle(self._window_title())

    def _load_entry(self) -> None:
        with self.db.session() as session:
            data = crud.get_entry(session, self.entry_id)
        if data is None:
            self.reject()
            return

        self.entry_type = data.entry_type
        self._original_start = data.start
        self._read_only = data.entry_type == "plan" and data.start < datetime.now()

        self.title_edit.setText(data.title)
        self.comment_edit.setPlainText(data.comment)
        self.date_edit.setDate(QDate(data.start.year, data.start.month, data.start.day))
        self.start_edit.setTime(QTime(data.start.hour, data.start.minute))
        self.end_edit.setTime(QTime(data.end.hour, data.end.minute))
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
            self.date_edit,
            self.start_edit,
            self.end_edit,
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

        qdate = self.date_edit.date()
        start_time = self.start_edit.time()
        end_time = self.end_edit.time()

        start = datetime(
            qdate.year(), qdate.month(), qdate.day(),
            start_time.hour(), start_time.minute(),
        )
        end = datetime(
            qdate.year(), qdate.month(), qdate.day(),
            end_time.hour(), end_time.minute(),
        )
        if end <= start:
            self._error("Время окончания должно быть позже времени начала.")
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

    def _save(self) -> None:
        self.error_label.setVisible(False)
        times = self._collect()
        if times is None:
            return
        start, end = times
        title = self.title_edit.text().strip()
        comment = self.comment_edit.toPlainText().strip()
        paths = self.attachments.paths()

        with self.db.session() as session:
            if self.entry_id is None:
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
            crud.delete_entry(session, self.entry_id)
        self.accept()


class QuickEntryDialog(QDialog):
    """Компактное добавление записи по пресету: только дата и интервал."""

    def __init__(
        self,
        db,
        profile_id: int,
        title: str,
        color: str,
        entry_type: str = "done",
        default_date: date | None = None,
        default_hour: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.profile_id = profile_id
        self._title = title
        self._color = color or COLOR_PALETTE[0][0]
        self._entry_type = entry_type if entry_type in crud.ENTRY_TYPES else "done"

        self.setWindowTitle(f"Быстрая запись — {title}")
        self.setMinimumWidth(430)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(10)
        dot = QLabel("●")
        dot.setStyleSheet(
            f"color: {self._color}; font-size: 14pt; background: transparent;"
        )
        name = QLabel(title)
        name.setObjectName("SectionTitle")
        head.addWidget(dot)
        head.addWidget(name)
        head.addStretch(1)
        root.addLayout(head)

        caption = QLabel(
            "Планирование" if self._entry_type == "plan" else "Быстрая запись"
        )
        caption.setObjectName("Hint")
        root.addWidget(caption)

        row = QHBoxLayout()
        row.setSpacing(12)

        floor = next_full_hour()
        if self._entry_type == "plan":
            day = default_date or floor.date()
            hour = default_hour if default_hour is not None else floor.hour
            if datetime(day.year, day.month, day.day, hour) < floor:
                day, hour = floor.date(), floor.hour
        else:
            day = default_date or date.today()
            hour = default_hour if default_hour is not None else datetime.now().hour

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd.MM.yyyy")
        self.date_edit.setDate(QDate(day.year, day.month, day.day))

        self.start_edit = QTimeEdit()
        self.start_edit.setDisplayFormat("HH:mm")
        self.start_edit.setTime(QTime(hour % 24, 0))

        self.end_edit = QTimeEdit()
        self.end_edit.setDisplayFormat("HH:mm")
        self.end_edit.setTime(
            QTime((hour + 1) % 24, 0) if hour < 23 else QTime(23, 59)
        )

        for widget, text in (
            (self.date_edit, "Дата"),
            (self.start_edit, "Начало"),
            (self.end_edit, "Окончание"),
        ):
            column = QVBoxLayout()
            column.setSpacing(4)
            column.addWidget(_field_label(text))
            column.addWidget(widget)
            row.addLayout(column, 1)
        root.addLayout(row)

        if self._entry_type == "plan":
            hint = QLabel(PLAN_FLOOR_HINT)
            hint.setObjectName("Hint")
            root.addWidget(hint)

        self.error_label = QLabel("")
        self.error_label.setObjectName("Error")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("Primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        root.addLayout(buttons)

        self.end_edit.returnPressed.connect(self._save)

    def _save(self) -> None:
        self.error_label.setVisible(False)
        qdate = self.date_edit.date()
        start_time = self.start_edit.time()
        end_time = self.end_edit.time()

        start = datetime(
            qdate.year(), qdate.month(), qdate.day(),
            start_time.hour(), start_time.minute(),
        )
        end = datetime(
            qdate.year(), qdate.month(), qdate.day(),
            end_time.hour(), end_time.minute(),
        )
        if end <= start:
            self.error_label.setText("Время окончания должно быть позже начала.")
            self.error_label.setVisible(True)
            return

        if self._entry_type == "plan":
            floor = next_full_hour()
            if start < floor:
                self.error_label.setText(
                    f"Планировать можно с {floor:%d.%m в %H:%M}."
                )
                self.error_label.setVisible(True)
                return

        with self.db.session() as session:
            crud.create_entry(
                session,
                self.profile_id,
                title=self._title,
                comment="",
                start=start,
                end=end,
                color=self._color,
                entry_type=self._entry_type,
                attachments=(),
            )
        self.accept()
