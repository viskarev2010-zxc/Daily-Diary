"""Вкладка «Заметки»: карточки, поиск, редактор и вложения (файлы/папки)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from database import crud
from ui.anim import HoverShadow, stagger_in
from ui.entry_dialog import AttachmentsEditor, local_paths

CARD_MIN_WIDTH = 280


def _preview(text: str) -> str:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return " ".join(lines)


class NoteCard(QFrame):
    """Карточка заметки: заголовок, превью, бейджи вложений."""

    clicked = Signal(int)

    def __init__(self, note: crud.NoteData, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.note_id = note.id
        self.setObjectName("NoteCard")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumWidth(CARD_MIN_WIDTH)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(212)
        self.setToolTip(note.title or "Без названия")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 12)
        layout.setSpacing(8)

        title = QLabel(note.title or "Без названия")
        title.setObjectName("NoteTitle")
        title.setWordWrap(True)
        title.setMaximumHeight(48)

        preview_text = _preview(note.content) or "Нет текста"
        preview = QLabel(preview_text)
        preview.setObjectName("NotePreview")
        preview.setWordWrap(True)
        preview.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        preview.setMinimumHeight(56)

        layout.addWidget(title)
        layout.addWidget(preview, 1)

        if note.attachments:
            badges = QHBoxLayout()
            badges.setSpacing(6)
            for path, is_dir in note.attachments[:3]:
                badge = QLabel(("📁 " if is_dir else "📄 ") + Path(path).name)
                badge.setObjectName("NoteBadge")
                badge.setToolTip(path)
                badges.addWidget(badge)
            rest = len(note.attachments) - 3
            if rest > 0:
                more = QLabel(f"+{rest}")
                more.setObjectName("NoteBadge")
                badges.addWidget(more)
            badges.addStretch(1)
            layout.addLayout(badges)

        footer = QLabel(f"Изменено {note.updated_at:%d.%m.%Y %H:%M}")
        footer.setObjectName("Hint")
        layout.addWidget(footer)

        for child in self.findChildren(QLabel):
            child.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.note_id)
            event.accept()
            return
        super().mousePressEvent(event)


class NoteDialog(QDialog):
    """Просмотр и редактирование заметки с вложениями."""

    def __init__(
        self,
        db,
        profile_id: int,
        note_id: int | None = None,
        parent: QWidget | None = None,
        initial_attachments: list[str] | None = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.profile_id = profile_id
        self.note_id = note_id
        self.deleted = False

        self.setModal(True)
        self.resize(720, 640)
        self.setMinimumSize(560, 460)
        self.setAcceptDrops(True)

        self._build_ui()
        if initial_attachments:
            self.attachments.add_paths(initial_attachments)
        if note_id is not None:
            self._load()
        self.setWindowTitle("Заметка" if note_id is not None else "Новая заметка")

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        heading = QLabel("Заметка")
        heading.setObjectName("SectionTitle")
        root.addWidget(heading)

        title_label = QLabel("Заголовок")
        title_label.setObjectName("FieldLabel")
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Короткое название заметки")
        self.title_edit.setAcceptDrops(False)
        root.addWidget(title_label)
        root.addWidget(self.title_edit)

        content_label = QLabel("Текст")
        content_label.setObjectName("FieldLabel")
        self.content_edit = QTextEdit()
        self.content_edit.setPlaceholderText("Текст заметки…")
        self.content_edit.setAcceptDrops(False)
        root.addWidget(content_label)
        root.addWidget(self.content_edit, 1)

        attach_label = QLabel("Вложения (файлы и папки)")
        attach_label.setObjectName("FieldLabel")
        self.attachments = AttachmentsEditor()
        root.addWidget(attach_label)
        root.addWidget(self.attachments)

        self.error_label = QLabel("")
        self.error_label.setObjectName("Error")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)

        self._delete_btn = QPushButton("Удалить")
        self._delete_btn.setObjectName("Danger")
        self._delete_btn.setVisible(self.note_id is not None)
        self._delete_btn.clicked.connect(self._delete)
        buttons.addWidget(self._delete_btn)
        buttons.addStretch(1)

        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Сохранить")
        save.setObjectName("Primary")
        save.setDefault(True)
        save.clicked.connect(self._save)

        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

    # ------------------------------------------------------- drag & drop
    def dragEnterEvent(self, event) -> None:
        if local_paths(event.mimeData()):
            self.attachments.set_drop_active(True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if local_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.attachments.set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self.attachments.set_drop_active(False)
        paths = local_paths(event.mimeData())
        if paths:
            self.attachments.add_paths(paths)
            event.acceptProposedAction()
            return
        event.ignore()

    # ------------------------------------------------------------ данные
    def _load(self) -> None:
        with self.db.session() as session:
            note = crud.get_note(session, self.note_id)
        if note is None:
            self.reject()
            return
        self.title_edit.setText(note.title)
        self.content_edit.setPlainText(note.content)
        self.attachments.set_entries(note.attachments)

    def _save(self) -> None:
        title = self.title_edit.text().strip()
        content = self.content_edit.toPlainText()
        if not title and not content.strip():
            self.error_label.setText("Добавьте заголовок или текст заметки.")
            self.error_label.setVisible(True)
            return

        items = self.attachments.entries()
        with self.db.session() as session:
            if self.note_id is None:
                crud.create_note(
                    session,
                    self.profile_id,
                    title=title,
                    content=content,
                    attachments=items,
                )
            else:
                crud.update_note(
                    session,
                    self.note_id,
                    title=title,
                    content=content,
                    attachments=items,
                )
        self.accept()

    def _delete(self) -> None:
        if self.note_id is None:
            return
        answer = QMessageBox.question(
            self,
            "Удалить заметку",
            "Удалить эту заметку? Действие необратимо.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        with self.db.session() as session:
            crud.delete_note(session, self.note_id)
        self.deleted = True
        self.accept()


class NotesPage(QWidget):
    """Сетка карточек заметок с поиском."""

    def __init__(self, db, profile, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = profile
        self._cards: list[NoteCard] = []
        self._columns = 0
        self._stagger_anim = None
        self.setAcceptDrops(True)

        self._build_ui()
        self.reload()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(10)

        heading = QLabel("Заметки")
        heading.setObjectName("SectionTitle")
        head.addWidget(heading)
        head.addStretch(1)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Поиск по заметкам…")
        self._search.setClearButtonEnabled(True)
        self._search.setMaximumWidth(320)
        self._search.textChanged.connect(lambda _=None: self.reload())
        head.addWidget(self._search)

        add_btn = QPushButton("+ Новая заметка")
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._new_note)
        head.addWidget(add_btn)
        root.addLayout(head)

        self._count_label = QLabel("")
        self._count_label.setObjectName("Hint")
        root.addWidget(self._count_label)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._content = QWidget()
        self._grid = QGridLayout(self._content)
        self._grid.setContentsMargins(0, 0, 6, 0)
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(14)
        self._grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._grid.setSizeConstraint(QLayout.SetMinimumSize)
        self._scroll.setWidget(self._content)
        root.addWidget(self._scroll, 1)

    # ------------------------------------------------------------ данные
    def reload(self) -> None:
        query = self._search.text() if hasattr(self, "_search") else ""
        with self.db.session() as session:
            notes = crud.list_notes(session, self.profile.id, query)

        if self._stagger_anim is not None:
            self._stagger_anim.stop()
            self._stagger_anim = None

        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

        self._cards = []
        if not notes:
            text = (
                "Ничего не найдено. Попробуйте изменить запрос."
                if query.strip()
                else "Заметок пока нет. Нажмите «+ Новая заметка»."
            )
            empty = QLabel(text)
            empty.setObjectName("Hint")
            empty.setAlignment(Qt.AlignCenter)
            empty.setMinimumHeight(180)
            self._grid.addWidget(empty, 0, 0)
            self._count_label.setText("")
            return

        for note in notes:
            card = NoteCard(note)
            card.clicked.connect(self._open_note)
            self._cards.append(card)

        self._count_label.setText(f"Заметок: {len(notes)}")
        self._columns = 0
        self._reflow()

        if self.isVisible():
            self._stagger_anim = stagger_in(self._cards, on_done=self._decorate_card)
            for card in self._cards[8:]:
                self._decorate_card(card)
        else:
            for card in self._cards:
                self._decorate_card(card)

    @staticmethod
    def _decorate_card(card: NoteCard) -> None:
        if getattr(card, "_hover_shadow", None) is None:
            card._hover_shadow = HoverShadow(
                card, blur=10, hover_blur=22, dy=2, hover_dy=5, alpha=70
            )

    def refresh_theme(self) -> None:
        self.reload()

    def _reflow(self) -> None:
        if not self._cards:
            return
        available = max(CARD_MIN_WIDTH, self._scroll.viewport().width() - 8)
        columns = max(1, available // (CARD_MIN_WIDTH + 14))
        if columns == self._columns:
            return
        self._columns = columns

        for card in self._cards:
            self._grid.removeWidget(card)
        for index, card in enumerate(self._cards):
            self._grid.addWidget(card, index // columns, index % columns)
        for column in range(columns):
            self._grid.setColumnStretch(column, 1)

    # ------------------------------------------------------------ события
    def _new_note(self) -> None:
        dialog = NoteDialog(self.db, self.profile.id, parent=self)
        if dialog.exec() == QDialog.Accepted:
            self.reload()

    def _open_note(self, note_id: int) -> None:
        dialog = NoteDialog(self.db, self.profile.id, note_id=note_id, parent=self)
        if dialog.exec() == QDialog.Accepted:
            self.reload()

    # ------------------------------------------------------- drag & drop
    def _set_drop_active(self, active: bool) -> None:
        if active:
            self._scroll.setStyleSheet(
                "QScrollArea { border: 1px dashed #4f7cf0;"
                " background: rgba(79, 124, 240, 24); }"
            )
        else:
            self._scroll.setStyleSheet("")

    def dragEnterEvent(self, event) -> None:
        if local_paths(event.mimeData()):
            self._set_drop_active(True)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if local_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drop_active(False)
        paths = local_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        dialog = NoteDialog(
            self.db,
            self.profile.id,
            parent=self,
            initial_attachments=paths,
        )
        if dialog.exec() == QDialog.Accepted:
            self.reload()
        event.acceptProposedAction()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow()

    def on_shown(self) -> None:
        self.reload()
