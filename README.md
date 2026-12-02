# Daily Diary

Десктопный дневник времени: PySide6 + SQLite (SQLAlchemy 2.0) + фоновый трекер активности.

## Установка и запуск

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Без активации: `.venv\Scripts\python.exe main.py`

## Структура

```
main.py            точка входа (БД + окна + active_session.json)
tracker.py         фоновый трекер активности (WinAPI через ctypes)
requirements.txt   зависимости
.venv/             виртуальное окружение (в проект не входит)
database/          connection.py (SQLite WAL), models.py, crud.py
core/              paths.py, security.py (PBKDF2), system_utils.py (Проводник),
                   active_session.py, tracker_state.py, time_utils.py
ui/                theme.qss, styles.py, login_window.py, main_window.py,
                   calendar_page.py (недельный таймлайн), entry_dialog.py,
                   presets_dialog.py, palette.py,
                   stats_page.py (трекер + статистика календаря)
```

Данные (БД, сессия, статусы трекера, лог) хранятся в единой папке
`C:\Users\Gamer\Documents\My Games\Daily Diary` — и для `python main.py`, и для `.exe`.
При первом запуске существующая `diary.db` из корня проекта или `%LOCALAPPDATA%\DailyDiary`
копируется туда автоматически (вместе с `-wal`/`-shm`).
Пароли профилей хранятся только как PBKDF2-HMAC-SHA256 (соль 16 байт, 240 000 итераций).
Вложения — абсолютные пути к файлам, файлы не копируются.
Миграции колонок (`entry_type`, `series_id`) выполняются автоматически при старте.

## Календарь

- Режимы «Сделанное» / «Планирование»; второй слой рисуется тускло и пунктиром.
- Планы создаются только со следующего целого часа; прошедшие планы при запуске
  и при открытии календаря автоматически становятся «сделанными».
- «Повторять по расписанию»: серия планов на диапазон дат по выбранным дням недели
  (общий `series_id`); при правке/удалении — «только этот день» или «этот и все
  последующие».
- Пресеты быстрых записей («Учеба», «Отдых» + свои через ⚙) открывают диалог
  с подставленным названием/цветом и фокусом на времени.

## Статистика

- Источник «Трекер» — активность ПК по приложениям и окнам.
- Источник «Календарь» — только выполненные записи: общее время, круговая диаграмма
  и топ строго по названиям записей, хронологическая таблица. Периоды: день/неделя/месяц.

## Трекер активности

- Кнопка «Запустить / Остановить» на вкладке «Статистика» или вручную:
  `.venv\Scripts\pythonw.exe tracker.py`
- Опрос активного окна раз в 5 секунд (`GetForegroundWindow` + `QueryFullProcessImageNameW`),
  заголовок вкладки браузера очищается от суффикса « - Google Chrome».
- AFK-пауза после 5 минут без ввода (`GetLastInputInfo`), сбор только при наличии
  `active_session.json` (создаётся при входе в профиль, удаляется при выходе).
- Сброс накопленных секунд в `diary.db` раз в 60 секунд одной транзакцией
  (UPSERT с суммированием по `(profile_id, date, app_name, window_title)`).
- Лог: `tracker.log` в папке данных.

### Автозапуск в Windows

Из исходников:
1. `Win+R` → `shell:startup` (откроется папка автозагрузки).
2. Создать ярлык:
   - объект: `"D:\Program Files\Daily Diary\.venv\Scripts\pythonw.exe" "D:\Program Files\Daily Diary\tracker.py"`
   - рабочая папка: `D:\Program Files\Daily Diary`
3. Положить ярлык в открытую папку автозагрузки
   (`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`).

Из сборки: ярлык на `dist\DailyDiary\DailyDiaryTracker.exe` (рабочая папка —
`dist\DailyDiary`). Консольного окна нет.

## Сборка `.exe` (PyInstaller, --onedir)

```
build.bat
```

Скрипт берёт `.venv\Scripts\python.exe` (или `python`), при необходимости
ставит `pyinstaller`, затем выполняет `pyinstaller --clean -y build.spec`.

Результат — одна папка с общими библиотеками PySide6:

```
dist\DailyDiary\DailyDiary.exe          главное приложение
dist\DailyDiary\DailyDiaryTracker.exe   фоновый трекер
dist\DailyDiary\_internal\              Qt/SQLAlchemy/Python и ui\theme.qss
```

- Иконка `app.ico` в корне проекта подхватывается автоматически (оба `.exe`).
- `diary.db`, `active_session.json`, `tracker_status.json`, `tracker.stop` и
  `tracker.log` пишутся в единую папку
  `C:\Users\Gamer\Documents\My Games\Daily Diary` — общую с запуском из исходников.
- Трекер из сборки запускается кнопкой «Запустить» на вкладке «Статистика»
  (процесс `DailyDiaryTracker.exe` рядом с `DailyDiary.exe`, без консоли, флаг
  `CREATE_NO_WINDOW`).
- `build/`, `dist/` и `*.spec.bak` исключены из Git.
