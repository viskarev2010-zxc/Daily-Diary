"""Мини-диалог управления пресетами быстрых записей."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from database import crud
from ui.palette import COLOR_PALETTE


class PresetsDialog(QDialog):
    """Добавление и удаление пресетов профиля (изменения применяются сразу)."""

    def __init__(self, db, profile_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile_id = profile_id
        self._color = COLOR_PALETTE[0][0]

        self.setWindowTitle("Пресеты быстрых записей")
        self.setMinimumWidth(460)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        heading = QLabel("Пресеты быстрых записей")
        heading.setObjectName("SectionTitle")
        root.addWidget(heading)

        hint = QLabel("Кнопки пресетов появятся на панели календаря.")
        hint.setObjectName("Hint")
        root.addWidget(hint)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setMaximumHeight(220)

        container = QWidget()
        self._rows = QVBoxLayout(container)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)
        self._rows.addStretch(1)
        self._scroll.setWidget(container)
        root.addWidget(self._scroll)

        divider = QFrame()
        divider.setObjectName("Separator")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        root.addWidget(self._field_label("Новый пресет"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Например: Код, Спорт, Чтение")
        self.name_edit.returnPressed.connect(self._add)
        root.addWidget(self.name_edit)

        colors_row = QHBoxLayout()
        colors_row.setSpacing(10)
        self._color_group = QButtonGroup(self)
        self._color_group.setExclusive(True)
        for hex_color, name in COLOR_PALETTE:
            swatch = QPushButton()
            swatch.setObjectName("ColorSwatch")
            swatch.setCheckable(True)
            swatch.setToolTip(name)
            swatch.setCursor(Qt.PointingHandCursor)
            swatch.setStyleSheet(
                f"#ColorSwatch {{ background: {hex_color};"
                f" border: 2px solid transparent; border-radius: 14px; }}"
                f"#ColorSwatch:checked {{ border: 2px solid #ffffff; }}"
            )
            swatch.clicked.connect(lambda _=False, c=hex_color: self._set_color(c))
            self._color_group.addButton(swatch)
            colors_row.addWidget(swatch)
            if hex_color == COLOR_PALETTE[0][0]:
                swatch.setChecked(True)
        colors_row.addStretch(1)
        root.addLayout(colors_row)

        self.error_label = QLabel("")
        self.error_label.setObjectName("Error")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        add_btn = QPushButton("Добавить пресет")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add)
        done_btn = QPushButton("Готово")
        done_btn.setDefault(True)
        done_btn.clicked.connect(self.accept)
        buttons.addWidget(add_btn)
        buttons.addStretch(1)
        buttons.addWidget(done_btn)
        root.addLayout(buttons)

        self._reload()

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _field_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        return label

    def _set_color(self, color: str) -> None:
        self._color = color

    def _error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _reload(self) -> None:
        while self._rows.count() > 1:
            item = self._rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        with self.db.session() as session:
            presets = crud.list_presets(session, self.profile_id)

        if not presets:
            empty = QLabel("Пресетов пока нет")
            empty.setObjectName("Hint")
            self._rows.insertWidget(0, empty)
            return

        for preset in presets:
            self._rows.insertWidget(self._rows.count() - 1, self._make_row(preset))

    def _make_row(self, preset) -> QWidget:
        row = QFrame()
        row.setObjectName("AttachRow")
        row.setAttribute(Qt.WA_StyledBackground, True)

        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.setSpacing(8)

        dot = QLabel("●")
        dot.setStyleSheet(
            f"color: {preset.color_hex}; font-size: 11pt; background: transparent;"
        )
        title = QLabel(preset.title)
        title.setStyleSheet("background: transparent;")

        remove_btn = QPushButton("✕")
        remove_btn.setObjectName("Ghost")
        remove_btn.setToolTip("Удалить пресет")
        remove_btn.setCursor(Qt.PointingHandCursor)
        remove_btn.setFixedSize(28, 28)
        remove_btn.clicked.connect(lambda _=False, pid=preset.id: self._delete(pid))

        layout.addWidget(dot)
        layout.addWidget(title, 1)
        layout.addWidget(remove_btn)
        return row

    # ----------------------------------------------------------- действия
    def _add(self) -> None:
        self.error_label.setVisible(False)
        title = self.name_edit.text().strip()
        try:
            with self.db.session() as session:
                crud.add_preset(session, self.profile_id, title, self._color)
        except ValueError as exc:
            self._error(str(exc))
            return
        self.name_edit.clear()
        self._reload()

    def _delete(self, preset_id: int) -> None:
        with self.db.session() as session:
            crud.delete_preset(session, preset_id)
        self._reload()
