"""Подключение к SQLite через SQLAlchemy (WAL + авто-миграция)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from core.paths import database_path
from database.models import Base


class Database:
    """Владелец engine и фабрики сессий."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.path = Path(db_path) if db_path is not None else database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(
            f"sqlite:///{self.path.as_posix()}",
            future=True,
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        event.listen(self.engine, "connect", self._configure_connection)
        self._session_factory = sessionmaker(
            bind=self.engine, expire_on_commit=False, future=True
        )
        Base.metadata.create_all(self.engine)
        self._migrate()
        self._seed_presets()

    @staticmethod
    def _configure_connection(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    def _migrate(self) -> None:
        """Добавить недостающие колонки в существующую БД (idempotent)."""
        with self.engine.begin() as connection:
            columns = {
                row[1]
                for row in connection.exec_driver_sql("PRAGMA table_info(entries)")
            }
            if "entry_type" not in columns:
                connection.exec_driver_sql(
                    "ALTER TABLE entries ADD COLUMN entry_type VARCHAR(10)"
                    " NOT NULL DEFAULT 'done'"
                )
            if "series_id" not in columns:
                connection.exec_driver_sql(
                    "ALTER TABLE entries ADD COLUMN series_id VARCHAR(36)"
                )
                connection.exec_driver_sql(
                    "CREATE INDEX IF NOT EXISTS ix_entries_series_id"
                    " ON entries (series_id)"
                )

    def _seed_presets(self) -> None:
        """Дефолтные пресеты для профилей, у которых список пуст."""
        from database.crud import ensure_default_presets_all

        with self.session() as session:
            ensure_default_presets_all(session)

    def session(self) -> Session:
        """Новая сессия (использовать через `with db.session() as s:`)."""
        return self._session_factory()

    def close(self) -> None:
        self.engine.dispose()
