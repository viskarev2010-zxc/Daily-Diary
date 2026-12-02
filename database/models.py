"""Модели SQLAlchemy 2.0: профили, записи, вложения, активность, пресеты."""

from __future__ import annotations

import datetime as dt
from typing import List

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> dt.datetime:
    return dt.datetime.now()


class Base(DeclarativeBase):
    pass


class Profile(Base):
    """Профиль пользователя. Пароль хранится только как PBKDF2-хеш + соль."""

    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    salt: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    entries: Mapped[List["Entry"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    activity_logs: Mapped[List["ActivityLog"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    presets: Mapped[List["QuickPreset"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="QuickPreset.id",
    )
    focus_sessions: Mapped[List["FocusSession"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    notes: Mapped[List["Note"]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Profile {self.id} {self.name!r}>"


class Entry(Base):
    """Запись дневника: интервал времени + заголовок, цвет, тип plan/done."""

    __tablename__ = "entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="")
    comment: Mapped[str] = mapped_column(Text, default="")
    start_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    end_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    color: Mapped[str] = mapped_column(String(9), default="#5B8DEF")
    entry_type: Mapped[str] = mapped_column(
        String(10), default="done", server_default="done", index=True
    )
    series_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=_utcnow)

    profile: Mapped["Profile"] = relationship(back_populates="entries")
    attachments: Mapped[List["Attachment"]] = relationship(
        back_populates="entry",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Attachment.id",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Entry {self.id} {self.entry_type} {self.title!r}>"


class Attachment(Base):
    """Путь к файлу на диске (файлы не копируются в проект)."""

    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("entries.id", ondelete="CASCADE"), index=True
    )
    path: Mapped[str] = mapped_column(Text)

    entry: Mapped["Entry"] = relationship(back_populates="attachments")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Attachment {self.id} {self.path!r}>"


class ActivityLog(Base):
    """Агрегированное время активности: одна строка на ключ за день."""

    __tablename__ = "activity_logs"
    __table_args__ = (
        UniqueConstraint(
            "profile_id", "date", "app_name", "window_title", name="uq_activity_key"
        ),
        Index("ix_activity_profile_date", "profile_id", "date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    date: Mapped[dt.date] = mapped_column(Date, index=True)
    app_name: Mapped[str] = mapped_column(String(64))
    window_title: Mapped[str] = mapped_column(String(256), default="")
    duration_sec: Mapped[int] = mapped_column(Integer, default=0)

    profile: Mapped["Profile"] = relationship(back_populates="activity_logs")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ActivityLog {self.date} {self.app_name!r} {self.duration_sec}s>"


class QuickPreset(Base):
    """Пресет быстрой записи: название + цвет."""

    __tablename__ = "quick_presets"
    __table_args__ = (
        UniqueConstraint("profile_id", "title", name="uq_preset_profile_title"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(64))
    color_hex: Mapped[str] = mapped_column(String(9), default="#3b82f6")

    profile: Mapped["Profile"] = relationship(back_populates="presets")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<QuickPreset {self.id} {self.title!r}>"


class FocusSession(Base):
    """Сессия фокусировки: работа/перерывы + сводка приложений за интервал."""

    __tablename__ = "focus_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="")
    started_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    ended_at: Mapped[dt.datetime] = mapped_column(DateTime, index=True)
    work_duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    break_duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    tracked_apps_json: Mapped[str] = mapped_column(Text, default="[]")

    profile: Mapped["Profile"] = relationship(back_populates="focus_sessions")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<FocusSession {self.id} {self.title!r} {self.work_duration_sec}s>"


class Note(Base):
    """Заметка: заголовок, текст и вложения (файлы/папки)."""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    profile_id: Mapped[int] = mapped_column(
        ForeignKey("profiles.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=_utcnow, onupdate=_utcnow, index=True
    )

    profile: Mapped["Profile"] = relationship(back_populates="notes")
    attachments: Mapped[List["NoteAttachment"]] = relationship(
        back_populates="note",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="NoteAttachment.id",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Note {self.id} {self.title!r}>"


class NoteAttachment(Base):
    """Вложение заметки: путь + признак папки."""

    __tablename__ = "note_attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[int] = mapped_column(
        ForeignKey("notes.id", ondelete="CASCADE"), index=True
    )
    path: Mapped[str] = mapped_column(Text)
    is_dir: Mapped[bool] = mapped_column(Boolean, default=False)

    note: Mapped["Note"] = relationship(back_populates="attachments")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<NoteAttachment {self.id} {self.path!r} dir={self.is_dir}>"
