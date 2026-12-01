"""Модели SQLAlchemy 2.0: профили, записи, вложения, активность, пресеты."""

from __future__ import annotations

import datetime as dt
from typing import List

from sqlalchemy import (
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
