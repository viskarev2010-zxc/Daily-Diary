"""CRUD-операции поверх SQLAlchemy. UI работает только с DTO."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Iterable, Sequence
from uuid import uuid4

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, selectinload

from core.security import hash_password, make_salt, verify_password
from database.models import (
    ActivityLog,
    Attachment,
    Entry,
    FocusSession,
    Note,
    NoteAttachment,
    Profile,
    QuickPreset,
)

DEFAULT_PRESETS: tuple[tuple[str, str], ...] = (
    ("Учеба", "#3b82f6"),
    ("Отдых", "#10b981"),
)
ENTRY_TYPES = ("plan", "done")


@dataclass(frozen=True)
class ProfileData:
    id: int
    name: str


@dataclass(frozen=True)
class PresetData:
    id: int
    title: str
    color_hex: str


@dataclass
class EntryData:
    id: int
    title: str
    comment: str
    start: datetime
    end: datetime
    color: str
    entry_type: str = "done"
    series_id: str | None = None
    attachments: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AppUsage:
    app_name: str
    seconds: int


@dataclass(frozen=True)
class WindowUsage:
    app_name: str
    window_title: str
    seconds: int


@dataclass(frozen=True)
class TitleUsage:
    title: str
    seconds: int


@dataclass(frozen=True)
class DoneEntry:
    id: int
    title: str
    comment: str
    start: datetime
    end: datetime
    color: str
    seconds: int


@dataclass(frozen=True)
class CalendarStats:
    total_seconds: int
    titles: list[TitleUsage]
    entries: list[DoneEntry]


@dataclass(frozen=True)
class FocusSessionData:
    id: int
    title: str
    start: datetime
    end: datetime
    work_seconds: int
    break_seconds: int
    apps: list[tuple[str, int]] = field(default_factory=list)


@dataclass(frozen=True)
class FocusStats:
    total_seconds: int
    work_seconds: int
    break_seconds: int
    titles: list[TitleUsage]
    sessions: list[FocusSessionData]
    apps: list[TitleUsage]


@dataclass(frozen=True)
class NoteData:
    id: int
    title: str
    content: str
    updated_at: datetime
    attachments: list[tuple[str, bool]] = field(default_factory=list)


# ---------------------------------------------------------------- профили

def list_profiles(session: Session) -> list[ProfileData]:
    rows = session.scalars(select(Profile).order_by(Profile.name)).all()
    return [ProfileData(p.id, p.name) for p in rows]


def get_profile(session: Session, profile_id: int) -> ProfileData | None:
    profile = session.get(Profile, profile_id)
    return ProfileData(profile.id, profile.name) if profile else None


def create_profile(session: Session, name: str, password: str) -> ProfileData:
    name = name.strip()
    if not name:
        raise ValueError("Имя профиля не может быть пустым.")
    if len(password) < 4:
        raise ValueError("Пароль или PIN должен содержать минимум 4 символа.")

    existing = session.scalars(select(Profile.name)).all()
    if any(n.casefold() == name.casefold() for n in existing):
        raise ValueError(f"Профиль «{name}» уже существует.")

    salt = make_salt()
    profile = Profile(
        name=name,
        salt=salt,
        password_hash=hash_password(password, salt),
    )
    session.add(profile)
    session.commit()

    ensure_default_presets(session, profile.id)
    return ProfileData(profile.id, profile.name)


def authenticate(session: Session, profile_id: int, password: str) -> ProfileData | None:
    profile = session.get(Profile, profile_id)
    if profile is None:
        return None
    if not verify_password(password, profile.salt, profile.password_hash):
        return None
    return ProfileData(profile.id, profile.name)


def delete_profile(session: Session, profile_id: int) -> None:
    profile = session.get(Profile, profile_id)
    if profile is not None:
        session.delete(profile)
        session.commit()


def rename_profile(session: Session, profile_id: int, name: str) -> None:
    profile = session.get(Profile, profile_id)
    if profile is None:
        return
    profile.name = name.strip()
    session.commit()


# ---------------------------------------------------------------- пресеты

def list_presets(session: Session, profile_id: int) -> list[PresetData]:
    rows = session.scalars(
        select(QuickPreset)
        .where(QuickPreset.profile_id == profile_id)
        .order_by(QuickPreset.id)
    ).all()
    return [PresetData(p.id, p.title, p.color_hex) for p in rows]


def add_preset(
    session: Session, profile_id: int, title: str, color_hex: str
) -> PresetData:
    title = " ".join(title.split())
    if not title:
        raise ValueError("Название пресета не может быть пустым.")
    if len(title) > 64:
        raise ValueError("Название пресета слишком длинное (макс. 64).")

    existing = session.scalars(
        select(QuickPreset.title).where(QuickPreset.profile_id == profile_id)
    ).all()
    if any(t.casefold() == title.casefold() for t in existing):
        raise ValueError(f"Пресет «{title}» уже существует.")

    preset = QuickPreset(
        profile_id=profile_id, title=title, color_hex=color_hex or "#3b82f6"
    )
    session.add(preset)
    session.commit()
    return PresetData(preset.id, preset.title, preset.color_hex)


def delete_preset(session: Session, preset_id: int) -> None:
    preset = session.get(QuickPreset, preset_id)
    if preset is not None:
        session.delete(preset)
        session.commit()


def ensure_default_presets(session: Session, profile_id: int) -> None:
    """Создать дефолтные пресеты, если у профиля их нет."""
    count = session.scalar(
        select(func.count(QuickPreset.id)).where(QuickPreset.profile_id == profile_id)
    )
    if count:
        return
    session.add_all(
        [
            QuickPreset(profile_id=profile_id, title=title, color_hex=color)
            for title, color in DEFAULT_PRESETS
        ]
    )
    session.commit()


def ensure_default_presets_all(session: Session) -> None:
    """Дефолтные пресеты для всех существующих профилей с пустым списком."""
    profile_ids = session.scalars(select(Profile.id)).all()
    for profile_id in profile_ids:
        ensure_default_presets(session, profile_id)


# ---------------------------------------------------------------- записи

def _to_data(entry: Entry) -> EntryData:
    return EntryData(
        id=entry.id,
        title=entry.title,
        comment=entry.comment or "",
        start=entry.start_at,
        end=entry.end_at,
        color=entry.color or "#5B8DEF",
        entry_type=entry.entry_type or "done",
        series_id=entry.series_id,
        attachments=[a.path for a in entry.attachments],
    )


def list_entries(
    session: Session, profile_id: int, start: datetime, end: datetime
) -> list[EntryData]:
    """Записи профиля (plan и done), пересекающиеся с интервалом [start, end)."""
    stmt = (
        select(Entry)
        .where(
            Entry.profile_id == profile_id,
            Entry.start_at < end,
            Entry.end_at > start,
        )
        .options(selectinload(Entry.attachments))
        .order_by(Entry.start_at, Entry.id)
    )
    return [_to_data(e) for e in session.scalars(stmt).all()]


def get_entry(session: Session, entry_id: int) -> EntryData | None:
    entry = session.get(Entry, entry_id, options=[selectinload(Entry.attachments)])
    return _to_data(entry) if entry else None


def _apply_attachments(entry: Entry, paths: Sequence[str]) -> None:
    unique: list[str] = []
    for path in paths:
        path = str(path).strip()
        if path and path not in unique:
            unique.append(path)
    entry.attachments = [Attachment(path=p) for p in unique]


def create_entry(
    session: Session,
    profile_id: int,
    *,
    title: str,
    comment: str,
    start: datetime,
    end: datetime,
    color: str,
    entry_type: str = "done",
    series_id: str | None = None,
    attachments: Sequence[str] = (),
) -> int:
    entry = Entry(
        profile_id=profile_id,
        title=title.strip(),
        comment=comment,
        start_at=start,
        end_at=end,
        color=color,
        entry_type=entry_type if entry_type in ENTRY_TYPES else "done",
        series_id=series_id,
    )
    _apply_attachments(entry, attachments)
    session.add(entry)
    session.commit()
    return entry.id


def update_entry(
    session: Session,
    entry_id: int,
    *,
    title: str,
    comment: str,
    start: datetime,
    end: datetime,
    color: str,
    entry_type: str | None = None,
    series_id: str | None = None,
    detach_series: bool = False,
    attachments: Sequence[str] = (),
) -> None:
    entry = session.get(Entry, entry_id)
    if entry is None:
        return
    entry.title = title.strip()
    entry.comment = comment
    entry.start_at = start
    entry.end_at = end
    entry.color = color
    if entry_type in ENTRY_TYPES:
        entry.entry_type = entry_type
    if detach_series:
        entry.series_id = None
    elif series_id is not None:
        entry.series_id = series_id
    _apply_attachments(entry, attachments)
    session.commit()


def complete_plan_entry(session: Session, plan_id: int) -> int | None:
    """Создать копию плана со статусом done; исходный план остаётся в базе."""
    plan = session.get(Entry, plan_id, options=[selectinload(Entry.attachments)])
    if plan is None or plan.entry_type != "plan":
        return None

    done = Entry(
        profile_id=plan.profile_id,
        title=plan.title,
        comment=plan.comment,
        start_at=plan.start_at,
        end_at=plan.end_at,
        color=plan.color,
        entry_type="done",
        series_id=plan.series_id,
    )
    done.attachments = [Attachment(path=a.path) for a in plan.attachments]
    session.add(done)
    session.commit()
    return done.id


def delete_entry(session: Session, entry_id: int) -> None:
    entry = session.get(Entry, entry_id)
    if entry is not None:
        session.delete(entry)
        session.commit()


# ------------------------------------------------- планы, серии, расписание

def promote_expired_plans(session: Session, profile_id: int | None = None) -> int:
    """Прошедшие планы (end_at строго раньше текущего момента) → done."""
    stmt = (
        update(Entry)
        .where(Entry.entry_type == "plan", Entry.end_at < datetime.now())
        .values(entry_type="done")
    )
    if profile_id is not None:
        stmt = stmt.where(Entry.profile_id == profile_id)
    result = session.execute(stmt)
    session.commit()
    return int(result.rowcount or 0)


def create_series_entries(
    session: Session,
    profile_id: int,
    *,
    title: str,
    comment: str,
    start: datetime,
    end: datetime,
    color: str,
    start_date: date,
    end_date: date,
    weekdays: Sequence[int],
    entry_type: str = "plan",
    floor: datetime | None = None,
    attachments: Sequence[str] = (),
) -> str | None:
    """Создать серию планов по дням недели; вернуть series_id (или None)."""
    days = {int(day) for day in weekdays if 0 <= int(day) <= 6}
    if not days or end_date < start_date:
        return None

    floor_dt = floor or datetime.now()
    duration = end - start
    if duration <= timedelta(0):
        return None

    series_id = str(uuid4())
    kind = entry_type if entry_type in ENTRY_TYPES else "plan"
    created = 0
    current = start_date
    while current <= end_date:
        if current.weekday() in days:
            slot_start = datetime.combine(current, start.time())
            if slot_start >= floor_dt:
                entry = Entry(
                    profile_id=profile_id,
                    title=title.strip(),
                    comment=comment,
                    start_at=slot_start,
                    end_at=slot_start + duration,
                    color=color,
                    entry_type=kind,
                    series_id=series_id,
                )
                _apply_attachments(entry, attachments)
                session.add(entry)
                created += 1
        current += timedelta(days=1)

    if not created:
        session.rollback()
        return None
    session.commit()
    return series_id


def update_following_series(
    session: Session,
    entry_id: int,
    *,
    title: str,
    comment: str,
    start: datetime,
    end: datetime,
    color: str,
    attachments: Sequence[str] = (),
) -> int:
    """Обновить текущий план и все последующие планы его серии."""
    entry = session.get(Entry, entry_id)
    if entry is None:
        return 0

    series_id = entry.series_id
    day_floor = datetime.combine(entry.start_at.date(), time.min)
    rows = [entry]
    if series_id:
        stmt = (
            select(Entry)
            .where(
                Entry.profile_id == entry.profile_id,
                Entry.series_id == series_id,
                Entry.entry_type == "plan",
                Entry.start_at >= day_floor,
            )
            .order_by(Entry.start_at, Entry.id)
        )
        found = session.scalars(stmt).all()
        if entry not in found:
            found = [entry, *found]
        rows = list(found)

    duration = end - start
    for row in rows:
        row.title = title.strip()
        row.comment = comment
        row.color = color
        new_start = datetime.combine(row.start_at.date(), start.time())
        row.start_at = new_start
        row.end_at = new_start + duration
        _apply_attachments(row, attachments)
    session.commit()
    return len(rows)


def delete_series_from(session: Session, entry_id: int) -> int:
    """Удалить текущий план и все последующие планы его серии."""
    entry = session.get(Entry, entry_id)
    if entry is None:
        return 0

    series_id = entry.series_id
    if not series_id:
        session.delete(entry)
        session.commit()
        return 1

    day_floor = datetime.combine(entry.start_at.date(), time.min)
    stmt = select(Entry).where(
        Entry.profile_id == entry.profile_id,
        Entry.series_id == series_id,
        Entry.start_at >= day_floor,
        (Entry.entry_type == "plan") | (Entry.id == entry.id),
    )
    rows = session.scalars(stmt).all()
    for row in rows:
        session.delete(row)
    session.commit()
    return len(rows)


# ------------------------------------------------- статистика календаря

def calendar_stats(
    session: Session, profile_id: int, start: datetime, end: datetime
) -> CalendarStats:
    """Выполненные записи за [start, end): общее время, группы по названию, список."""
    stmt = (
        select(Entry)
        .where(
            Entry.profile_id == profile_id,
            Entry.entry_type == "done",
            Entry.start_at < end,
            Entry.end_at > start,
        )
        .order_by(Entry.start_at, Entry.id)
    )

    total = 0
    groups: dict[str, list] = {}
    entries: list[DoneEntry] = []

    for entry in session.scalars(stmt).all():
        left = max(entry.start_at, start)
        right = min(entry.end_at, end)
        seconds = int((right - left).total_seconds())
        if seconds <= 0:
            continue

        title = " ".join((entry.title or "").split()) or "Без названия"
        key = title.casefold()
        if key not in groups:
            groups[key] = [title, 0]
        groups[key][1] += seconds

        total += seconds
        entries.append(
            DoneEntry(
                id=entry.id,
                title=title,
                comment=entry.comment or "",
                start=left,
                end=right,
                color=entry.color or "#5B8DEF",
                seconds=seconds,
            )
        )

    titles = sorted(
        (TitleUsage(name, seconds) for name, seconds in groups.values()),
        key=lambda item: item.seconds,
        reverse=True,
    )
    return CalendarStats(total_seconds=total, titles=titles, entries=entries)


# ------------------------------------------------------- активность (трекер)

def add_activity_batch(
    session: Session,
    rows: Iterable[tuple[int, date, str, str, int]],
) -> None:
    """Батч-запись секунд: UPSERT с суммированием одинаковых ключей за день."""
    values = [
        {
            "profile_id": profile_id,
            "date": day,
            "app_name": app_name,
            "window_title": window_title,
            "duration_sec": int(seconds),
        }
        for profile_id, day, app_name, window_title, seconds in rows
        if seconds > 0
    ]
    if not values:
        return

    stmt = sqlite_insert(ActivityLog).values(values)
    stmt = stmt.on_conflict_do_update(
        index_elements=["profile_id", "date", "app_name", "window_title"],
        set_={"duration_sec": ActivityLog.duration_sec + stmt.excluded.duration_sec},
    )
    session.execute(stmt)
    session.commit()


def activity_apps(
    session: Session, profile_id: int, start: date, end: date
) -> list[AppUsage]:
    """Суммарное время по приложениям за диапазон дат (включительно)."""
    total = func.sum(ActivityLog.duration_sec)
    stmt = (
        select(ActivityLog.app_name, total)
        .where(
            ActivityLog.profile_id == profile_id,
            ActivityLog.date >= start,
            ActivityLog.date <= end,
        )
        .group_by(ActivityLog.app_name)
        .order_by(total.desc())
    )
    return [AppUsage(app, int(seconds or 0)) for app, seconds in session.execute(stmt)]


def activity_windows(
    session: Session, profile_id: int, start: date, end: date, limit: int = 25
) -> list[WindowUsage]:
    """Топ окон/вкладок (app_name + window_title) за диапазон дат."""
    total = func.sum(ActivityLog.duration_sec)
    stmt = (
        select(ActivityLog.app_name, ActivityLog.window_title, total)
        .where(
            ActivityLog.profile_id == profile_id,
            ActivityLog.date >= start,
            ActivityLog.date <= end,
        )
        .group_by(ActivityLog.app_name, ActivityLog.window_title)
        .order_by(total.desc())
        .limit(limit)
    )
    return [
        WindowUsage(app, title or "", int(seconds or 0))
        for app, title, seconds in session.execute(stmt)
    ]


def activity_total(session: Session, profile_id: int, start: date, end: date) -> int:
    """Общее активное время за диапазон дат."""
    stmt = select(func.sum(ActivityLog.duration_sec)).where(
        ActivityLog.profile_id == profile_id,
        ActivityLog.date >= start,
        ActivityLog.date <= end,
    )
    return int(session.scalar(stmt) or 0)


def activity_days(
    session: Session, profile_id: int, start: date, end: date
) -> list[tuple[date, int]]:
    """Время по дням — для будущих графиков и статистики."""
    total = func.sum(ActivityLog.duration_sec)
    stmt = (
        select(ActivityLog.date, total)
        .where(
            ActivityLog.profile_id == profile_id,
            ActivityLog.date >= start,
            ActivityLog.date <= end,
        )
        .group_by(ActivityLog.date)
        .order_by(ActivityLog.date)
    )
    return [(day, int(seconds or 0)) for day, seconds in session.execute(stmt)]


def clear_activity(session: Session, profile_id: int) -> None:
    """Удалить всю статистику активности профиля."""
    session.execute(delete(ActivityLog).where(ActivityLog.profile_id == profile_id))
    session.commit()


# ------------------------------------------- тепловая карта по пресетам

def _norm_title(value: str) -> str:
    return " ".join((value or "").split()).casefold()


def _split_by_day(start: datetime, end: datetime) -> list[tuple[date, int]]:
    """Разбить интервал по календарным дням (секунды на каждый день)."""
    chunks: list[tuple[date, int]] = []
    left = start
    while left < end:
        day_end = datetime.combine(left.date() + timedelta(days=1), time.min)
        chunk_end = min(end, day_end)
        seconds = int((chunk_end - left).total_seconds())
        if seconds > 0:
            chunks.append((left.date(), seconds))
        left = chunk_end
    return chunks


def preset_heatmaps(
    session: Session, profile_id: int, start_date: date, end_date: date
) -> list[tuple[PresetData, dict[date, int]]]:
    """Для каждого пресета — секунды по дням за [start_date, end_date]."""
    presets = list_presets(session, profile_id)
    if not presets:
        return []

    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min)
    stmt = select(Entry).where(
        Entry.profile_id == profile_id,
        Entry.entry_type == "done",
        Entry.start_at < end_dt,
        Entry.end_at > start_dt,
    )
    by_key = {_norm_title(p.title): p.id for p in presets}
    buckets: dict[int, dict[date, int]] = {p.id: {} for p in presets}

    for entry in session.scalars(stmt).all():
        preset_id = by_key.get(_norm_title(entry.title))
        if preset_id is None:
            continue
        left = max(entry.start_at, start_dt)
        right = min(entry.end_at, end_dt)
        for day, seconds in _split_by_day(left, right):
            bucket = buckets[preset_id]
            bucket[day] = bucket.get(day, 0) + seconds

    return [(preset, buckets[preset.id]) for preset in presets]


# --------------------------------------------------------- фокусировка

def _apps_from_json(raw: str | None) -> list[tuple[str, int]]:
    try:
        data = json.loads(raw or "[]")
    except ValueError:
        return []
    result: list[tuple[str, int]] = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            name = str(item.get("app") or item.get("name") or "").strip()
            try:
                seconds = int(item.get("seconds") or 0)
            except (TypeError, ValueError):
                continue
            if name and seconds > 0:
                result.append((name, seconds))
    return result


def _focus_to_data(session_row: FocusSession) -> FocusSessionData:
    return FocusSessionData(
        id=session_row.id,
        title=session_row.title or "",
        start=session_row.started_at,
        end=session_row.ended_at,
        work_seconds=int(session_row.work_duration_sec or 0),
        break_seconds=int(session_row.break_duration_sec or 0),
        apps=_apps_from_json(session_row.tracked_apps_json),
    )


def create_focus_session(
    session: Session,
    profile_id: int,
    *,
    title: str,
    started_at: datetime,
    ended_at: datetime,
    work_seconds: int,
    break_seconds: int,
    apps: Sequence[tuple[str, int]] = (),
) -> int:
    payload = json.dumps(
        [{"app": name, "seconds": int(seconds)} for name, seconds in apps],
        ensure_ascii=False,
    )
    row = FocusSession(
        profile_id=profile_id,
        title=title.strip(),
        started_at=started_at,
        ended_at=ended_at,
        work_duration_sec=max(0, int(work_seconds)),
        break_duration_sec=max(0, int(break_seconds)),
        tracked_apps_json=payload,
    )
    session.add(row)
    session.commit()
    return row.id


def list_focus_sessions(
    session: Session, profile_id: int, start: datetime, end: datetime
) -> list[FocusSessionData]:
    stmt = (
        select(FocusSession)
        .where(
            FocusSession.profile_id == profile_id,
            FocusSession.started_at < end,
            FocusSession.ended_at > start,
        )
        .order_by(FocusSession.started_at, FocusSession.id)
    )
    return [_focus_to_data(row) for row in session.scalars(stmt).all()]


def focus_stats(
    session: Session, profile_id: int, start: datetime, end: datetime
) -> FocusStats:
    sessions = list_focus_sessions(session, profile_id, start, end)
    groups: dict[str, list] = {}
    apps: dict[str, int] = {}
    work_total = 0
    break_total = 0

    for item in sessions:
        work_total += item.work_seconds
        break_total += item.break_seconds
        title = " ".join(item.title.split()) or "Без названия"
        key = title.casefold()
        if key not in groups:
            groups[key] = [title, 0]
        groups[key][1] += item.work_seconds
        for name, seconds in item.apps:
            apps[name] = apps.get(name, 0) + seconds

    titles = sorted(
        (TitleUsage(name, seconds) for name, seconds in groups.values()),
        key=lambda usage: usage.seconds,
        reverse=True,
    )
    app_usage = sorted(
        (TitleUsage(name, seconds) for name, seconds in apps.items()),
        key=lambda usage: usage.seconds,
        reverse=True,
    )
    return FocusStats(
        total_seconds=work_total,
        work_seconds=work_total,
        break_seconds=break_total,
        titles=titles,
        sessions=sessions,
        apps=app_usage,
    )


# --------------------------------------------------------------- заметки

def _note_to_data(note: Note) -> NoteData:
    return NoteData(
        id=note.id,
        title=note.title or "",
        content=note.content or "",
        updated_at=note.updated_at,
        attachments=[(a.path, bool(a.is_dir)) for a in note.attachments],
    )


def list_notes(session: Session, profile_id: int, query: str = "") -> list[NoteData]:
    stmt = (
        select(Note)
        .where(Note.profile_id == profile_id)
        .options(selectinload(Note.attachments))
        .order_by(Note.updated_at.desc(), Note.id.desc())
    )
    notes = [_note_to_data(note) for note in session.scalars(stmt).all()]
    text = query.strip().casefold()
    if not text:
        return notes
    return [
        note
        for note in notes
        if text in note.title.casefold() or text in note.content.casefold()
    ]


def get_note(session: Session, note_id: int) -> NoteData | None:
    note = session.get(Note, note_id, options=[selectinload(Note.attachments)])
    return _note_to_data(note) if note else None


def _apply_note_attachments(
    note: Note, attachments: Sequence[tuple[str, bool]]
) -> None:
    unique: list[tuple[str, bool]] = []
    for path, is_dir in attachments:
        path = str(path).strip()
        if path and all(path != existing for existing, _ in unique):
            unique.append((path, bool(is_dir)))
    note.attachments = [
        NoteAttachment(path=path, is_dir=is_dir) for path, is_dir in unique
    ]


def create_note(
    session: Session,
    profile_id: int,
    *,
    title: str,
    content: str,
    attachments: Sequence[tuple[str, bool]] = (),
) -> int:
    note = Note(profile_id=profile_id, title=title.strip(), content=content)
    _apply_note_attachments(note, attachments)
    session.add(note)
    session.commit()
    return note.id


def update_note(
    session: Session,
    note_id: int,
    *,
    title: str,
    content: str,
    attachments: Sequence[tuple[str, bool]] = (),
) -> None:
    note = session.get(Note, note_id, options=[selectinload(Note.attachments)])
    if note is None:
        return
    note.title = title.strip()
    note.content = content
    note.updated_at = datetime.now()
    _apply_note_attachments(note, attachments)
    session.commit()


def delete_note(session: Session, note_id: int) -> None:
    note = session.get(Note, note_id)
    if note is not None:
        session.delete(note)
        session.commit()
