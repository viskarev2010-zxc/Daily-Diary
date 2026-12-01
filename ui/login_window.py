"""Окно входа: выбор профиля, создание и удаление профилей."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.paths import APP_NAME
from database import crud


class CreateProfileDialog(QDialog):
    """Создание нового профиля с паролем/PIN."""

    def __init__(self, db, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.created = None

        self.setWindowTitle("Новый профиль")
        self.setMinimumWidth(400)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)

        heading = QLabel("Новый профиль")
        heading.setObjectName("SectionTitle")
        root.addWidget(heading)

        hint = QLabel("Данные профиля полностью изолированы от других профилей.")
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Имя профиля")
        root.addWidget(self.name_edit)

        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText("Пароль или PIN (мин. 4 символа)")
        self.password_edit.setEchoMode(QLineEdit.Password)
        root.addWidget(self.password_edit)

        self.confirm_edit = QLineEdit()
        self.confirm_edit.setPlaceholderText("Повторите пароль")
        self.confirm_edit.setEchoMode(QLineEdit.Password)
        root.addWidget(self.confirm_edit)

        self.error_label = QLabel("")
        self.error_label.setObjectName("Error")
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)
        create_btn = QPushButton("Создать")
        create_btn.setObjectName("Primary")
        create_btn.setDefault(True)
        create_btn.clicked.connect(self._create)
        buttons.addWidget(cancel_btn)
        buttons.addWidget(create_btn)
        root.addLayout(buttons)

        self.confirm_edit.returnPressed.connect(self._create)

    def _error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.setVisible(True)

    def _create(self) -> None:
        self.error_label.setVisible(False)
        name = self.name_edit.text().strip()
        password = self.password_edit.text()
        confirm = self.confirm_edit.text()

        if not name:
            self._error("Введите имя профиля.")
            return
        if len(password) < 4:
            self._error("Пароль или PIN должен содержать минимум 4 символа.")
            return
        if password != confirm:
            self._error("Пароли не совпадают.")
            return

        try:
            with self.db.session() as session:
                self.created = crud.create_profile(session, name, password)
        except ValueError as exc:
            self._error(str(exc))
            return
        self.accept()


class LoginWindow(QDialog):
    """Экран выбора профиля при запуске приложения."""

    def __init__(self, db, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.profile = None

        self.setWindowTitle(f"{APP_NAME} — вход")
        self.setFixedSize(820, 500)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)

        self._build_ui()
        self._reload_profiles()

        if not self._profiles:
            self._show_empty_hint()

    # ---------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        hero = QFrame()
        hero.setObjectName("LoginHero")
        hero.setFixedWidth(340)
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(34, 40, 34, 32)
        hero_layout.setSpacing(10)

        logo = QLabel("Daily Diary")
        logo.setObjectName("HeroTitle")
        subtitle = QLabel("Личный дневник времени")
        subtitle.setObjectName("HeroText")
        subtitle.setWordWrap(True)

        features = QLabel(
            "• Недельный таймлайн 24 часа\n"
            "• Цветовые теги и комментарии\n"
            "• Вложения — ссылки на файлы\n"
            "• Локальная база SQLite\n"
            "• Отдельные данные для профилей"
        )
        features.setObjectName("HeroText")
        features.setStyleSheet("color: #a7b0c6; line-height: 160%;")

        version = QLabel("v1.0 · локальное хранение")
        version.setObjectName("BrandSub")

        hero_layout.addWidget(logo)
        hero_layout.addWidget(subtitle)
        hero_layout.addSpacing(18)
        hero_layout.addWidget(features)
        hero_layout.addStretch(1)
        hero_layout.addWidget(version)
        root.addWidget(hero)

        form = QWidget()
        form_layout = QVBoxLayout(form)
        form_layout.setContentsMargins(40, 40, 40, 32)
        form_layout.setSpacing(12)

        heading = QLabel("Выберите профиль")
        heading.setObjectName("SectionTitle")
        form_layout.addWidget(heading)

        self.profiles_list = QListWidget()
        self.profiles_list.setMinimumHeight(180)
        self.profiles_list.itemDoubleClicked.connect(
            lambda _item: self.password_edit.setFocus()
        )
        form_layout.addWidget(self.profiles_list, 1)

        self.password_edit = QLineEdit()
        self.password_edit.setPlaceholderText("Пароль или PIN-код")
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.returnPressed.connect(self._login)
        form_layout.addWidget(self.password_edit)

        self.error_label = QLabel("")
        self.error_label.setObjectName("Error")
        self.error_label.setVisible(False)
        form_layout.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        delete_btn = QPushButton("Удалить")
        delete_btn.setObjectName("Danger")
        delete_btn.clicked.connect(self._delete_profile)

        create_btn = QPushButton("Создать профиль")
        create_btn.setObjectName("Ghost")
        create_btn.clicked.connect(self._create_profile)

        login_btn = QPushButton("Войти")
        login_btn.setObjectName("Primary")
        login_btn.setDefault(True)
        login_btn.clicked.connect(self._login)

        buttons.addWidget(delete_btn)
        buttons.addStretch(1)
        buttons.addWidget(create_btn)
        buttons.addWidget(login_btn)
        form_layout.addLayout(buttons)

        root.addWidget(form, 1)

    # ------------------------------------------------------------ профили
    def _reload_profiles(self) -> None:
        with self.db.session() as session:
            self._profiles = crud.list_profiles(session)

        self.profiles_list.clear()
        for profile in self._profiles:
            item = QListWidgetItem(profile.name)
            item.setData(Qt.UserRole, profile.id)
            self.profiles_list.addItem(item)

        if self._profiles:
            self.profiles_list.setCurrentRow(0)
            self.password_edit.setFocus()

    def _selected_profile_id(self) -> int | None:
        item = self.profiles_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _error(self, text: str) -> None:
        self.error_label.setText(text)
        self.error_label.setVisible(True)

    def _show_empty_hint(self) -> None:
        self._error("Профилей пока нет — создайте первый.")

    # ----------------------------------------------------------- действия
    def _login(self) -> None:
        self.error_label.setVisible(False)
        profile_id = self._selected_profile_id()
        if profile_id is None:
            self._error("Выберите профиль.")
            return

        password = self.password_edit.text()
        if not password:
            self._error("Введите пароль или PIN-код.")
            return

        with self.db.session() as session:
            profile = crud.authenticate(session, profile_id, password)

        if profile is None:
            self.password_edit.clear()
            self._error("Неверный пароль. Попробуйте ещё раз.")
            return

        self.profile = profile
        self.accept()

    def _create_profile(self) -> None:
        self.error_label.setVisible(False)
        dialog = CreateProfileDialog(self.db, self)
        if dialog.exec() == QDialog.Accepted and dialog.created is not None:
            self._reload_profiles()
            for row in range(self.profiles_list.count()):
                item = self.profiles_list.item(row)
                if item.data(Qt.UserRole) == dialog.created.id:
                    self.profiles_list.setCurrentRow(row)
                    break
            self.password_edit.clear()
            self.password_edit.setFocus()

    def _delete_profile(self) -> None:
        self.error_label.setVisible(False)
        profile_id = self._selected_profile_id()
        if profile_id is None:
            self._error("Выберите профиль.")
            return

        password = self.password_edit.text()
        if not password:
            self._error("Введите пароль профиля, чтобы удалить его.")
            return

        with self.db.session() as session:
            if crud.authenticate(session, profile_id, password) is None:
                self._error("Неверный пароль — удаление отменено.")
                return

        answer = QMessageBox.question(
            self,
            "Удаление профиля",
            "Удалить профиль вместе со всеми записями? Действие необратимо.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        with self.db.session() as session:
            crud.delete_profile(session, profile_id)

        self.password_edit.clear()
        self._reload_profiles()
        if not self._profiles:
            self._show_empty_hint()
