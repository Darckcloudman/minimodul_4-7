# -*- coding: utf-8 -*-
"""
Локальное хранилище KUBATRON на SQLite (M6).

Один файл ``data/kubatron.sqlite3`` на 57 ВЭУ: метаданные записей и
виброскорость/зоны по датчикам 01–08. Сырые архивы в БД не попадают.

Схема (5 таблиц, ``PRAGMA user_version = 3``)
---------------------------------------------
- ``turbines``      — справочник ВЭУ (WTG1 … WTG57);
- ``records``       — одна строка = одна запись SMP12C (номер, дата/время,
                      RPM, кВт, режим ``operating_mode`` M4, путь к архиву,
                      sha256, ``created_at`` — UTC-время занесения);
- ``sensor_levels`` — виброскорость (мм/с) и зона A/B/C/D по датчикам 01–08;
- ``baselines``     — кэш baseline по парку (медиана, MAD, p05/p95, n) по
                      ВЭУ и датчикам 01–08 (M6);
- ``scan_runs``     — история сканов папки архива (итоги ``ScanResult``:
                      файлы, добавлено, дубли, ошибки, ``day`` — локальная
                      дата завершения скана).

Миграция v1 → v2: добавляет колонку ``records.operating_mode`` (бэкфилл
по RPM/мощности через M4), таблицу ``baselines`` и индекс; существующие
данные не перезаписываются. Миграция v2 → v3: добавляет таблицу
``scan_runs`` и индексы по ``records.created_at``.

Время и сутки
-------------
``records.created_at`` заполняется SQLite ``datetime('now')`` — это UTC.
Отчётные «сутки» в журнале — календарные локальные сутки [00:00, 00:00):
границы переводятся в UTC функциями :func:`local_day_bounds_utc` и
:func:`local_to_utc_str`. ``scan_runs.started_at``/``finished_at``/``day``
хранятся в локальном времени (как ``datetime.now()`` в ``MonitorService``);
скан, пересёкший полночь, относится к суткам завершения.

Дедупликация
------------
``UNIQUE (wtg_id, record_number, recorded_at)`` и ``file_hash`` (sha256).
Повторное открытие того же архива не размножает данные: возвращается
``inserted=False`` и идентификатор уже существующей записи.

Путь к файлу БД
---------------
1. Явный аргумент ``path``;
2. переменная окружения ``KUBATRON_SQLITE_DB``;
3. ``<корень репозитория>/data/kubatron.sqlite3``.
"""

from __future__ import annotations

import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple, Union

SCHEMA_VERSION = 3
_DB_TIME_FMT = '%Y-%m-%d %H:%M:%S'

DEFAULT_DB_RELATIVE = Path('data') / 'kubatron.sqlite3'

SCHEMA = """
CREATE TABLE IF NOT EXISTS turbines (
    wtg_id TEXT PRIMARY KEY,
    name   TEXT
);

CREATE TABLE IF NOT EXISTS records (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    wtg_id         TEXT NOT NULL REFERENCES turbines(wtg_id),
    record_number  TEXT NOT NULL,
    recorded_at    TEXT NOT NULL,
    rpm            REAL,
    power_kw       REAL,
    source_path    TEXT,
    file_hash      TEXT,
    operating_mode TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (wtg_id, record_number, recorded_at)
);

CREATE TABLE IF NOT EXISTS sensor_levels (
    record_id      INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    sensor_id      INTEGER NOT NULL CHECK (sensor_id BETWEEN 1 AND 8),
    zone           TEXT NOT NULL CHECK (zone IN ('A', 'B', 'C', 'D', 'NOT_COMPUTED')),
    velocity_mm_s  REAL,
    source_channel TEXT,
    status         TEXT NOT NULL DEFAULT 'OK'
                   CHECK (status IN ('OK', 'PRELIMINARY', 'NOT_COMPUTED')),
    PRIMARY KEY (record_id, sensor_id)
);

CREATE TABLE IF NOT EXISTS baselines (
    wtg_id         TEXT NOT NULL,
    sensor_id      INTEGER NOT NULL CHECK (sensor_id BETWEEN 1 AND 8),
    channel        TEXT NOT NULL DEFAULT 'ANY',
    metric         TEXT NOT NULL DEFAULT 'velocity_mm_s',
    window_weeks   REAL NOT NULL,
    median         REAL,
    mad            REAL,
    p05            REAL,
    p95            REAL,
    n_records      INTEGER,
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (wtg_id, sensor_id, channel, metric, window_weeks)
);

CREATE TABLE IF NOT EXISTS scan_runs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at      TEXT NOT NULL,
    finished_at     TEXT NOT NULL,
    day             TEXT NOT NULL,
    root            TEXT,
    files_seen      INTEGER NOT NULL DEFAULT 0,
    candidates      INTEGER NOT NULL DEFAULT 0,
    new_files       INTEGER NOT NULL DEFAULT 0,
    added           INTEGER NOT NULL DEFAULT 0,
    duplicates      INTEGER NOT NULL DEFAULT 0,
    errors_count    INTEGER NOT NULL DEFAULT 0,
    elapsed_seconds REAL NOT NULL DEFAULT 0,
    errors_text     TEXT
);

CREATE INDEX IF NOT EXISTS idx_records_wtg_date ON records (wtg_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_records_date     ON records (recorded_at);
CREATE INDEX IF NOT EXISTS idx_records_hash     ON records (file_hash);
CREATE INDEX IF NOT EXISTS idx_records_created  ON records (created_at);
CREATE INDEX IF NOT EXISTS idx_records_wtg_created ON records (wtg_id, created_at);
CREATE INDEX IF NOT EXISTS idx_baselines_wtg    ON baselines (wtg_id, sensor_id);
CREATE INDEX IF NOT EXISTS idx_scan_runs_day    ON scan_runs (day);
"""

_WTG_NUMBER_RE = re.compile(r'(\d+)')


def default_db_path() -> Path:
    """Путь к локальной БД по умолчанию (переопределяется KUBATRON_SQLITE_DB)."""
    env_path = os.environ.get('KUBATRON_SQLITE_DB')
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parents[2] / DEFAULT_DB_RELATIVE


def wtg_sort_key(wtg_id: str) -> Tuple[int, str]:
    """Ключ сортировки ВЭУ: WTG1, WTG2, … WTG10, а не WTG1, WTG10, WTG2."""
    text = str(wtg_id or '')
    match = _WTG_NUMBER_RE.search(text)
    number = int(match.group(1)) if match else 10 ** 9
    return number, text


def format_size(num_bytes: int) -> str:
    """Человекочитаемый вес файла: ``1.2 МБ``, ``350.0 КБ``, ``12 Б``."""
    value = float(max(0, int(num_bytes)))
    if value < 1024:
        return f'{int(value)} Б'
    for unit in ('КБ', 'МБ', 'ГБ', 'ТБ'):
        value /= 1024.0
        if value < 1024 or unit == 'ТБ':
            return f'{value:.1f} {unit}'
    return f'{value:.1f} ТБ'


def format_db_stats(stats: Dict[str, Any]) -> str:
    """Строка состояния БД: подключение, путь, вес, всего записей, ВЭУ."""
    path = stats.get('db_path', '')
    if not stats.get('connected'):
        error = stats.get('error') or 'нет связи'
        return f'SQLite: НЕТ ПОДКЛЮЧЕНИЯ • {path} • {error}'
    return (
        f'SQLite: подключена • {path} • '
        f'{format_size(int(stats.get("size_bytes", 0)))} • '
        f'записей: {int(stats.get("records_total", 0))} • '
        f'ВЭУ: {int(stats.get("turbines_total", 0))}'
    )


def local_to_utc_str(local_dt: datetime) -> str:
    """Локальное naive-время → UTC-строка формата БД (``created_at``)."""
    return datetime.fromtimestamp(
        local_dt.timestamp(), timezone.utc).strftime(_DB_TIME_FMT)


def local_day_bounds_utc(day: Union[date, datetime]) -> Tuple[str, str]:
    """UTC-границы локальных суток [00:00:00, 24:00:00) в формате БД.

    «Сутки» в журнале — календарные локальные сутки: с 00:00 до 00:00.
    Возвращает полуинтервал ``(start_utc, end_utc)``: ``created_at``
    хранится в UTC, поэтому фильтр идёт по нему (использует индекс).
    """
    base = day.date() if isinstance(day, datetime) else day
    start = datetime(base.year, base.month, base.day)
    end = start + timedelta(days=1)
    return local_to_utc_str(start), local_to_utc_str(end)


def db_size_bytes(path: Union[str, Path]) -> int:
    """Вес файла БД с учётом WAL/SHM (не открывает файл)."""
    total = 0
    for suffix in ('', '-wal', '-shm'):
        candidate = Path(str(path) + suffix)
        if candidate.exists():
            try:
                total += candidate.stat().st_size
            except OSError:
                continue
    return total


def sqlite_library_version() -> str:
    """Версия библиотеки SQLite, встроенной в текущий Python (stdlib sqlite3)."""
    return str(sqlite3.sqlite_version)


def probe_db_file(path: Union[str, Path]) -> Dict[str, Any]:
    """Read-only проверка файла БД: не создаёт файл и не пишет в него.

    Возвращает ``{'exists', 'connected', 'db_path', 'size_bytes',
    'records_total', 'turbines_total', 'schema_version', 'sqlite_version',
    'error'}``; ``sqlite_version`` — версия библиотеки SQLite (stdlib),
    ``schema_version`` — версия схемы KUBATRON из ``PRAGMA user_version``.
    """
    target = Path(str(path)).expanduser()
    if not target.is_absolute():
        target = Path.cwd() / target
    result: Dict[str, Any] = {
        'exists': target.exists(),
        'connected': False,
        'db_path': str(target),
        'size_bytes': 0,
        'records_total': 0,
        'turbines_total': 0,
        'schema_version': None,
        'sqlite_version': sqlite_library_version(),
        'error': None,
    }
    if target.is_dir():
        result['error'] = 'путь указывает на папку'
        return result
    if not result['exists']:
        result['error'] = 'файл не найден'
        return result
    result['size_bytes'] = db_size_bytes(target)
    conn: Optional[sqlite3.Connection] = None
    try:
        try:
            conn = sqlite3.connect(
                f'{target.as_uri()}?mode=ro', uri=True, timeout=5.0)
        except sqlite3.Error:
            # WAL без -shm или нестандартные права: открыть без записи
            conn = sqlite3.connect(str(target), timeout=5.0)
            conn.execute('PRAGMA query_only = ON')
        conn.row_factory = sqlite3.Row
        result['schema_version'] = int(
            conn.execute('PRAGMA user_version').fetchone()[0])
        result['records_total'] = int(
            conn.execute('SELECT COUNT(*) FROM records').fetchone()[0])
        result['turbines_total'] = int(
            conn.execute('SELECT COUNT(*) FROM turbines').fetchone()[0])
        result['connected'] = True
    except (sqlite3.Error, OSError) as exc:
        result['error'] = str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass
    return result


@dataclass(frozen=True)
class SensorLevel:
    """Виброскорость и зона одного датчика в одной записи."""

    sensor_id: int
    zone: str = 'NOT_COMPUTED'
    velocity_mm_s: Optional[float] = None
    source_channel: Optional[str] = None
    status: str = 'NOT_COMPUTED'

    def to_dict(self) -> Dict[str, Any]:
        return {
            'sensor_id': int(self.sensor_id),
            'zone': self.zone,
            'velocity_mm_s': (round(float(self.velocity_mm_s), 4)
                              if self.velocity_mm_s is not None else None),
            'source_channel': self.source_channel,
            'status': self.status,
        }


@dataclass
class RecordRow:
    """Одна запись SMP12C из локальной БД со всеми уровнями датчиков."""

    id: int
    wtg_id: str
    record_number: str
    recorded_at: str
    rpm: Optional[float] = None
    power_kw: Optional[float] = None
    source_path: Optional[str] = None
    file_hash: Optional[str] = None
    operating_mode: Optional[str] = None
    levels: List[SensorLevel] = field(default_factory=list)

    def level(self, sensor_id: int) -> Optional[SensorLevel]:
        for item in self.levels:
            if item.sensor_id == int(sensor_id):
                return item
        return None

    def zones(self) -> List[str]:
        """Зоны 01–08 по порядку."""
        by_id = {item.sensor_id: item.zone for item in self.levels}
        return [by_id.get(sid, 'NOT_COMPUTED') for sid in range(1, 9)]

    def velocities(self) -> List[Optional[float]]:
        """Виброскорости 01–08 по порядку, мм/с."""
        by_id = {item.sensor_id: item.velocity_mm_s for item in self.levels}
        return [by_id.get(sid) for sid in range(1, 9)]

    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'wtg_id': self.wtg_id,
            'record_number': self.record_number,
            'recorded_at': self.recorded_at,
            'rpm': self.rpm,
            'power_kw': self.power_kw,
            'operating_mode': self.operating_mode,
            'source_path': self.source_path,
            'levels': [item.to_dict() for item in self.levels],
        }


class Store:
    """Локальное хранилище KUBATRON (SQLite, 3 таблицы)."""

    def __init__(self, path: Optional[Union[str, Path]] = None):
        self.path = Path(path) if path is not None else default_db_path()
        self._schema_ready = False
        # Постоянное соединение для change_token (PRAGMA data_version)
        self._token_conn: Optional[sqlite3.Connection] = None
        self._token_thread: Optional[int] = None

    @classmethod
    def open(cls, path: Optional[Union[str, Path]] = None) -> 'Store':
        """Открыть (создать при необходимости) хранилище и применить схему."""
        store = cls(path)
        store.migrate()
        return store

    # ------------------------------------------------------------------
    # Подключение
    # ------------------------------------------------------------------
    def connect(self) -> sqlite3.Connection:
        """Новое соединение (потокобезопасно: соединение на вызов).

        ``journal_mode = WAL`` — свойство файла БД, поэтому выставляется
        один раз при применении схемы (``_apply_schema``), а не на каждом
        соединении.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('PRAGMA synchronous = NORMAL')
        return conn

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    def migrate(self) -> None:
        """Создать таблицы и индексы (идемпотентно), выставить user_version."""
        with self.connection() as conn:
            self._apply_schema(conn)

    def ensure_schema(self, conn: sqlite3.Connection) -> None:
        """Применить схему один раз на экземпляр Store (повторно — no-op)."""
        if self._schema_ready:
            return
        self._apply_schema(conn)

    def _apply_schema(self, conn: sqlite3.Connection) -> None:
        """WAL + схема, если версия схемы устарела или таблиц ещё нет.

        На уже инициализированной БД DDL не выполняется: только проверка
        ``user_version`` и наличия таблицы ``records``.
        """
        conn.execute('PRAGMA journal_mode = WAL').fetchone()
        version = conn.execute('PRAGMA user_version').fetchone()[0]
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'records'"
        ).fetchone()
        if int(version) != SCHEMA_VERSION or has_table is None:
            conn.executescript(SCHEMA)
            self._migrate_columns(conn)
            conn.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
            conn.commit()
        self._schema_ready = True

    @staticmethod
    def _migrate_columns(conn: sqlite3.Connection) -> None:
        """Добавить недостающие колонки и заполнить ``operating_mode`` (v1 → v2).

        ``ALTER TABLE`` выполняется только если колонки ещё нет (SQLite не
        поддерживает ``ADD COLUMN IF NOT EXISTS``); бэкфилл — одним
        ``executemany`` в текущей транзакции миграции.
        """
        columns = {
            str(row[1]) for row in conn.execute('PRAGMA table_info(records)').fetchall()
        }
        if 'operating_mode' not in columns:
            conn.execute('ALTER TABLE records ADD COLUMN operating_mode TEXT')
        rows = conn.execute(
            'SELECT id, rpm, power_kw FROM records WHERE operating_mode IS NULL'
        ).fetchall()
        if not rows:
            return
        from ..quality.config import load_quality_config
        from ..quality.operating_mode import classify_operating_mode

        # Конфиг читается один раз: classify_operating_mode без config
        # каждый раз ищет файл на диске (на 17 тыс. записей — секунды).
        config = load_quality_config()
        updates = [
            (classify_operating_mode(row['rpm'], row['power_kw'],
                                     config=config).mode.value,
             int(row['id']))
            for row in rows
        ]
        conn.executemany(
            'UPDATE records SET operating_mode = ? WHERE id = ?', updates
        )

    def check_connection(self) -> Dict[str, Any]:
        """Проверить подключение и целостность файла БД."""
        try:
            with self.connection() as conn:
                self.ensure_schema(conn)
                integrity = conn.execute('PRAGMA quick_check').fetchone()[0]
            return {
                'connected': integrity == 'ok',
                'path': str(self.path),
                'integrity': integrity,
                'error': None if integrity == 'ok' else f'quick_check: {integrity}',
            }
        except sqlite3.Error as exc:
            return {
                'connected': False,
                'path': str(self.path),
                'integrity': None,
                'error': str(exc),
            }

    def db_size_bytes(self) -> int:
        """Вес файла БД с учётом WAL/SHM."""
        return db_size_bytes(self.path)

    def is_connected(self) -> bool:
        """Лёгкая проверка связи с БД (``SELECT 1``, без подсчётов)."""
        try:
            with self.connection() as conn:
                conn.execute('SELECT 1').fetchone()
            return True
        except (sqlite3.Error, OSError):
            return False

    # ------------------------------------------------------------------
    # Признак изменений БД (для автообновления окон)
    # ------------------------------------------------------------------
    def close(self) -> None:
        """Закрыть служебное соединение отслеживания изменений БД."""
        self._close_token_connection()

    def _close_token_connection(self) -> None:
        conn, self._token_conn = self._token_conn, None
        self._token_thread = None
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    def _token_connection(self) -> sqlite3.Connection:
        """Постоянное соединение текущего потока для ``PRAGMA data_version``.

        ``data_version`` имеет смысл только на постоянном соединении: новое
        соединение всегда возвращает 1 и не сообщает об изменениях.
        """
        thread = threading.get_ident()
        if self._token_conn is not None and self._token_thread == thread:
            return self._token_conn
        self._close_token_connection()
        conn = self.connect()
        self._token_conn = conn
        self._token_thread = thread
        return conn

    def change_token(self) -> Optional[Tuple[int, int]]:
        """Дешёвый признак изменения БД для автообновления окон.

        Возвращает ``(data_version, max_record_id)`` или ``None``, если БД
        недоступна. ``data_version`` меняется при любом коммите другого
        соединения (WAL), ``max_record_id`` страхует пересоздание соединения.
        В отличие от :meth:`stats`, таблицы целиком не читаются.
        """
        try:
            conn = self._token_connection()
            self.ensure_schema(conn)
            data_version = int(
                conn.execute('PRAGMA data_version').fetchone()[0])
            max_id = int(conn.execute(
                'SELECT COALESCE(MAX(id), 0) FROM records').fetchone()[0])
            return data_version, max_id
        except (sqlite3.Error, OSError):
            self._close_token_connection()
            return None

    # ------------------------------------------------------------------
    # Запись
    # ------------------------------------------------------------------
    def upsert_record(
        self,
        *,
        wtg_id: str,
        record_number: str,
        recorded_at: str,
        rpm: Optional[float] = None,
        power_kw: Optional[float] = None,
        levels: Sequence[SensorLevel] = (),
        source_path: Optional[str] = None,
        file_hash: Optional[str] = None,
        operating_mode: Optional[str] = None,
        conn: Optional[sqlite3.Connection] = None,
        commit: bool = True,
    ) -> Tuple[bool, Optional[int]]:
        """
        Вставить запись и её уровни одной транзакцией.

        Дубликат определяется по ``(wtg_id, record_number, recorded_at)``
        или по ``file_hash``. Данные дубликата не перезаписывают существующие.

        Args:
            operating_mode: режим работы (M4); ``None`` — вычислить из
                RPM/мощности через ``classify_operating_mode``.
            conn: готовое соединение для пакетной записи (тогда новое не
                открывается и не закрывается). ``None`` — открыть своё.
            commit: ``True`` — закоммитить сразу; ``False`` — оставить
                транзакцию открытой для пакетного коммита (ошибка одной
                записи откатывается до savepoint и не рушит пакет).

        Returns:
            ``(inserted, record_id)``.
        """
        wtg_id = str(wtg_id or '').strip()
        record_number = str(record_number or '').strip()
        recorded_at = str(recorded_at or '').strip()
        file_hash = str(file_hash).strip() if file_hash else None
        if not wtg_id or not record_number or not recorded_at:
            raise ValueError('wtg_id, record_number и recorded_at обязательны')

        if conn is not None:
            return self._upsert_record(
                conn, wtg_id=wtg_id, record_number=record_number,
                recorded_at=recorded_at, rpm=rpm, power_kw=power_kw,
                levels=levels, source_path=source_path, file_hash=file_hash,
                operating_mode=operating_mode, commit=commit,
            )
        with self.connection() as own:
            return self._upsert_record(
                own, wtg_id=wtg_id, record_number=record_number,
                recorded_at=recorded_at, rpm=rpm, power_kw=power_kw,
                levels=levels, source_path=source_path, file_hash=file_hash,
                operating_mode=operating_mode, commit=commit,
            )

    def _upsert_record(
        self,
        conn: sqlite3.Connection,
        *,
        wtg_id: str,
        record_number: str,
        recorded_at: str,
        rpm: Optional[float],
        power_kw: Optional[float],
        levels: Sequence[SensorLevel],
        source_path: Optional[str],
        file_hash: Optional[str],
        operating_mode: Optional[str] = None,
        commit: bool = True,
    ) -> Tuple[bool, Optional[int]]:
        """Записать запись в переданное соединение (без открытия своего)."""
        self.ensure_schema(conn)
        if operating_mode is None:
            from ..quality.operating_mode import classify_operating_mode
            operating_mode = classify_operating_mode(rpm, power_kw).mode.value
        else:
            operating_mode = str(operating_mode).upper()
        savepoint = None if commit else 'kubatron_upsert'
        if savepoint:
            # RELEASE самого внешнего SAVEPOINT коммитит транзакцию, поэтому
            # сначала открываем транзакцию явно — её закроет батч-коммит.
            if not conn.in_transaction:
                conn.execute('BEGIN')
            conn.execute(f'SAVEPOINT {savepoint}')
        try:
            existing = conn.execute(
                'SELECT id FROM records WHERE wtg_id = ? AND record_number = ? '
                'AND recorded_at = ?',
                (wtg_id, record_number, recorded_at),
            ).fetchone()
            if existing is not None:
                record_id = int(existing['id'])
                self._merge_missing_levels(conn, record_id, levels)
                self._fill_operating_mode(conn, record_id, operating_mode)
                self._finish_write(conn, commit, savepoint)
                return False, record_id

            if file_hash:
                existing = conn.execute(
                    'SELECT id FROM records WHERE file_hash = ?', (file_hash,)
                ).fetchone()
                if existing is not None:
                    record_id = int(existing['id'])
                    self._merge_missing_levels(conn, record_id, levels)
                    self._fill_operating_mode(conn, record_id, operating_mode)
                    self._finish_write(conn, commit, savepoint)
                    return False, record_id

            conn.execute(
                'INSERT OR IGNORE INTO turbines (wtg_id) VALUES (?)', (wtg_id,)
            )
            cursor = conn.execute(
                'INSERT INTO records (wtg_id, record_number, recorded_at, rpm, '
                'power_kw, source_path, file_hash, operating_mode) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (wtg_id, record_number, recorded_at, rpm, power_kw,
                 source_path, file_hash, operating_mode),
            )
            record_id = int(cursor.lastrowid)
            rows = [
                (record_id, int(level.sensor_id), level.zone,
                 level.velocity_mm_s, level.source_channel, level.status)
                for level in levels
            ]
            if rows:
                conn.executemany(
                    'INSERT OR REPLACE INTO sensor_levels '
                    '(record_id, sensor_id, zone, velocity_mm_s, '
                    'source_channel, status) VALUES (?, ?, ?, ?, ?, ?)',
                    rows,
                )
            self._finish_write(conn, commit, savepoint)
            return True, record_id
        except sqlite3.Error:
            self._abort_write(conn, commit, savepoint)
            raise

    @staticmethod
    def _finish_write(conn: sqlite3.Connection, commit: bool,
                      savepoint: Optional[str]) -> None:
        if commit:
            conn.commit()
        elif savepoint:
            conn.execute(f'RELEASE SAVEPOINT {savepoint}')

    @staticmethod
    def _abort_write(conn: sqlite3.Connection, commit: bool,
                     savepoint: Optional[str]) -> None:
        try:
            if commit:
                conn.rollback()
            elif savepoint:
                conn.execute(f'ROLLBACK TO SAVEPOINT {savepoint}')
                conn.execute(f'RELEASE SAVEPOINT {savepoint}')
        except sqlite3.Error:
            pass

    @staticmethod
    def _fill_operating_mode(
        conn: sqlite3.Connection, record_id: int, operating_mode: str
    ) -> None:
        """Заполнить режим у дубля, если он ещё не определён (NULL/UNKNOWN)."""
        conn.execute(
            "UPDATE records SET operating_mode = ? WHERE id = ? "
            "AND (operating_mode IS NULL OR operating_mode = 'UNKNOWN')",
            (operating_mode, record_id),
        )

    @staticmethod
    def _merge_missing_levels(
        conn: sqlite3.Connection, record_id: int, levels: Sequence[SensorLevel]
    ) -> None:
        """Дозаполнить датчики, которых не было при первой записи (NOT_COMPUTED)."""
        if not levels:
            return
        existing = {
            int(row['sensor_id']): str(row['zone'])
            for row in conn.execute(
                'SELECT sensor_id, zone FROM sensor_levels WHERE record_id = ?',
                (record_id,),
            ).fetchall()
        }
        for level in levels:
            if level.status == 'NOT_COMPUTED' or level.zone == 'NOT_COMPUTED':
                continue
            if existing.get(int(level.sensor_id), 'NOT_COMPUTED') != 'NOT_COMPUTED':
                continue
            conn.execute(
                'INSERT OR REPLACE INTO sensor_levels '
                '(record_id, sensor_id, zone, velocity_mm_s, source_channel, status) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                (record_id, int(level.sensor_id), level.zone, level.velocity_mm_s,
                 level.source_channel, level.status),
            )

    # ------------------------------------------------------------------
    # Чтение
    # ------------------------------------------------------------------
    def _read_levels(
        self, conn: sqlite3.Connection, record_ids: Sequence[int]
    ) -> Dict[int, List[SensorLevel]]:
        if not record_ids:
            return {}
        placeholders = ','.join('?' for _ in record_ids)
        rows = conn.execute(
            f'SELECT record_id, sensor_id, zone, velocity_mm_s, source_channel, status '
            f'FROM sensor_levels WHERE record_id IN ({placeholders}) '
            f'ORDER BY record_id, sensor_id',
            tuple(record_ids),
        ).fetchall()
        grouped: Dict[int, List[SensorLevel]] = {}
        for row in rows:
            grouped.setdefault(int(row['record_id']), []).append(SensorLevel(
                sensor_id=int(row['sensor_id']),
                zone=str(row['zone']),
                velocity_mm_s=(float(row['velocity_mm_s'])
                               if row['velocity_mm_s'] is not None else None),
                source_channel=row['source_channel'],
                status=str(row['status']),
            ))
        return grouped

    def list_turbines(self) -> List[Dict[str, Any]]:
        """Список ВЭУ с количеством записей (WTG1, WTG2, …)."""
        with self.connection() as conn:
            self.ensure_schema(conn)
            rows = conn.execute(
                'SELECT t.wtg_id, t.name, COUNT(r.id) AS count '
                'FROM turbines t LEFT JOIN records r ON r.wtg_id = t.wtg_id '
                'GROUP BY t.wtg_id, t.name'
            ).fetchall()
        items = [
            {'wtg_id': row['wtg_id'], 'name': row['name'], 'count': int(row['count'])}
            for row in rows
        ]
        items.sort(key=lambda item: wtg_sort_key(item['wtg_id']))
        return items

    def records_for_wtg(
        self,
        wtg_id: str,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> List[RecordRow]:
        """Записи одной ВЭУ за период (даты — ISO ``YYYY-MM-DD[ HH:MM:SS]``)."""
        clauses = ['wtg_id = ?']
        params: List[Any] = [str(wtg_id)]
        if date_from:
            clauses.append('recorded_at >= ?')
            params.append(str(date_from))
        if date_to:
            clauses.append('recorded_at <= ?')
            params.append(str(date_to))

        with self.connection() as conn:
            self.ensure_schema(conn)
            rows = conn.execute(
                'SELECT id, wtg_id, record_number, recorded_at, rpm, power_kw, '
                'source_path, file_hash, operating_mode FROM records WHERE '
                + ' AND '.join(clauses)
                + ' ORDER BY recorded_at, id',
                tuple(params),
            ).fetchall()
            ids = [int(row['id']) for row in rows]
            levels = self._read_levels(conn, ids)

        return [
            RecordRow(
                id=int(row['id']),
                wtg_id=str(row['wtg_id']),
                record_number=str(row['record_number']),
                recorded_at=str(row['recorded_at']),
                rpm=(float(row['rpm']) if row['rpm'] is not None else None),
                power_kw=(float(row['power_kw']) if row['power_kw'] is not None else None),
                source_path=row['source_path'],
                file_hash=row['file_hash'],
                operating_mode=row['operating_mode'],
                levels=levels.get(int(row['id']), []),
            )
            for row in rows
        ]

    def series_for_wtg(
        self,
        wtg_id: str,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Данные для графика: записи ВЭУ с уровнями по датчикам."""
        return [
            row.to_dict()
            for row in self.records_for_wtg(wtg_id, date_from=date_from, date_to=date_to)
        ]

    # ------------------------------------------------------------------
    # Статистика
    # ------------------------------------------------------------------
    def stats(self) -> Dict[str, Any]:
        """Сводка: подключение, путь, вес, всего записей, по каждой ВЭУ.

        Проверка подключения лёгкая (``SELECT 1``), без ``PRAGMA quick_check``:
        он читает все страницы БД, а ``stats()`` вызывается окнами часто.
        Полная проверка целостности — :meth:`check_connection`.
        """
        result: Dict[str, Any] = {
            'connected': False,
            'db_path': str(self.path),
            'size_bytes': self.db_size_bytes(),
            'records_total': 0,
            'turbines_total': 0,
            'by_wtg': [],
            'error': None,
        }
        try:
            with self.connection() as conn:
                self.ensure_schema(conn)
                conn.execute('SELECT 1').fetchone()
                result['connected'] = True
                result['records_total'] = int(
                    conn.execute('SELECT COUNT(*) FROM records').fetchone()[0]
                )
                result['turbines_total'] = int(
                    conn.execute('SELECT COUNT(*) FROM turbines').fetchone()[0]
                )
                rows = conn.execute(
                    'SELECT wtg_id, COUNT(*) AS count, MIN(recorded_at) AS first_at, '
                    'MAX(recorded_at) AS last_at FROM records GROUP BY wtg_id'
                ).fetchall()
                by_wtg = [
                    {
                        'wtg_id': str(row['wtg_id']),
                        'count': int(row['count']),
                        'first_at': row['first_at'],
                        'last_at': row['last_at'],
                    }
                    for row in rows
                ]
                by_wtg.sort(key=lambda item: wtg_sort_key(item['wtg_id']))
                result['by_wtg'] = by_wtg
        except sqlite3.Error as exc:
            result['error'] = str(exc)
        return result

    # ------------------------------------------------------------------
    # Журнал: история сканов и занесения в БД по суткам
    # ------------------------------------------------------------------
    @staticmethod
    def _scan_time_str(value: Any) -> str:
        """Локальное время скана в формате БД (datetime → строка)."""
        if isinstance(value, datetime):
            return value.strftime(_DB_TIME_FMT)
        text = str(value or '').strip().replace('T', ' ')
        if len(text) >= 19:
            return text[:19]
        if text:
            return text
        return datetime.now().strftime(_DB_TIME_FMT)

    def record_scan_run(self, result: Any) -> None:
        """Сохранить итог скана в ``scan_runs`` (``day`` — дата завершения).

        Duck typing по ``ScanResult``; сбой истории не должен ломать скан —
        вызывающий код оборачивает вызов в ``try/except``.
        """
        started = self._scan_time_str(getattr(result, 'started_at', None))
        finished = self._scan_time_str(getattr(result, 'finished_at', None))
        day = finished[:10]
        added = getattr(result, 'added_count', None)
        if added is None:
            added = len(getattr(result, 'new_records', []) or [])
        errors = list(getattr(result, 'errors', []) or [])
        errors_text = '\n'.join(str(item) for item in errors[:20]) or None
        values = (
            started,
            finished,
            day,
            str(getattr(result, 'root', '') or ''),
            int(getattr(result, 'files_seen', 0) or 0),
            int(getattr(result, 'candidates', 0) or 0),
            int(getattr(result, 'new_files', 0) or 0),
            int(added or 0),
            int(getattr(result, 'duplicates', 0) or 0),
            len(errors),
            float(getattr(result, 'elapsed_seconds', 0.0) or 0.0),
            errors_text,
        )
        with self.connection() as conn:
            self.ensure_schema(conn)
            conn.execute(
                'INSERT INTO scan_runs (started_at, finished_at, day, root, '
                'files_seen, candidates, new_files, added, duplicates, '
                'errors_count, elapsed_seconds, errors_text) '
                'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', values)
            conn.commit()

    def journal_stats(self, *, now: Optional[datetime] = None,
                      wtg_id: Optional[str] = None) -> Dict[str, Any]:
        """Статистика журнала: занесения по суткам (00:00–00:00) и сканы.

        Сутки — календарные локальные ``[00:00, 00:00)``; окно 30 суток —
        ``today-29 … today`` (включая текущие неполные сутки). Записи
        считаются по ``records.created_at`` (UTC) в границах локальных суток;
        дубли/ошибки — по ``scan_runs`` за те же 30 суток (только без
        фильтра по ВЭУ: в истории сканов разреза по ВЭУ нет).
        """
        now = now or datetime.now()
        today = now.date()
        days = [today - timedelta(days=offset) for offset in range(29, -1, -1)]
        start_utc, _ = local_day_bounds_utc(days[0])
        _, end_utc = local_day_bounds_utc(today)
        wtg = str(wtg_id).strip() if wtg_id else None
        by_day: Dict[str, int] = {day.isoformat(): 0 for day in days}
        total = 0
        scan_by_day: Dict[str, Tuple[int, int, int]] = {}
        try:
            with self.connection() as conn:
                self.ensure_schema(conn)
                params: List[Any] = [start_utc, end_utc]
                wtg_sql = ''
                if wtg:
                    wtg_sql = ' AND wtg_id = ?'
                    params.append(wtg)
                rows = conn.execute(
                    "SELECT date(created_at, 'localtime') AS day, COUNT(*) AS c "
                    'FROM records WHERE created_at >= ? AND created_at < ?'
                    + wtg_sql + ' GROUP BY day', params).fetchall()
                for row in rows:
                    key = str(row['day'])
                    if key in by_day:
                        by_day[key] = int(row['c'])
                total_sql = 'SELECT COUNT(*) FROM records'
                total_params: List[Any] = []
                if wtg:
                    total_sql += ' WHERE wtg_id = ?'
                    total_params.append(wtg)
                total = int(
                    conn.execute(total_sql, total_params).fetchone()[0])
                if not wtg:
                    rows = conn.execute(
                        'SELECT day, COALESCE(SUM(added), 0), '
                        'COALESCE(SUM(duplicates), 0), '
                        'COALESCE(SUM(errors_count), 0) FROM scan_runs '
                        'WHERE day >= ? GROUP BY day',
                        (days[0].isoformat(),)).fetchall()
                    for row in rows:
                        scan_by_day[str(row['day'])] = (
                            int(row[1]), int(row[2]), int(row[3]))
        except sqlite3.Error:
            pass

        def scan_sum(keys: Sequence[str]) -> Tuple[int, int, int]:
            """Суммы scan_runs (added, duplicates, errors) по списку суток."""
            added = duplicates = errors = 0
            for key in keys:
                a, d, e = scan_by_day.get(key, (0, 0, 0))
                added += a
                duplicates += d
                errors += e
            return added, duplicates, errors

        scan_1d = scan_sum([days[-1].isoformat()])
        scan_7d = scan_sum([day.isoformat() for day in days[-7:]])
        scan_30d = scan_sum([day.isoformat() for day in days])
        by_day_list = [{'date': key, 'count': value}
                       for key, value in by_day.items()]
        fmt = '%d.%m.%Y'
        return {
            'today': by_day_list[-1]['count'],
            'today_date': today.isoformat(),
            'week': sum(item['count'] for item in by_day_list[-7:]),
            'month': sum(item['count'] for item in by_day_list),
            'total': total,
            'by_day': by_day_list,
            'range_7d': f'{days[-7].strftime(fmt)} — {today.strftime(fmt)}',
            'range_30d': f'{days[0].strftime(fmt)} — {today.strftime(fmt)}',
            'today_span': '00:00–00:00',
            'scan_added_1d': scan_1d[0],
            'scan_duplicates_1d': scan_1d[1],
            'scan_errors_1d': scan_1d[2],
            'scan_added_7d': scan_7d[0],
            'scan_duplicates_7d': scan_7d[1],
            'scan_errors_7d': scan_7d[2],
            'scan_added_30d': scan_30d[0],
            'scan_duplicates_30d': scan_30d[1],
            'scan_errors_30d': scan_30d[2],
            'wtg_id': wtg,
        }

    def records_added_on(self, day: Union[str, date], *,
                         wtg_id: Optional[str] = None,
                         limit: int = 500) -> List[Dict[str, Any]]:
        """Записи, занесённые в БД в указанные локальные сутки (00:00–00:00)."""
        base = date.fromisoformat(str(day)[:10]) if not isinstance(day, date) else day
        start_utc, end_utc = local_day_bounds_utc(base)
        wtg = str(wtg_id).strip() if wtg_id else None
        sql = ('SELECT id, wtg_id, record_number, recorded_at, created_at, '
               'source_path FROM records '
               'WHERE created_at >= ? AND created_at < ?')
        params: List[Any] = [start_utc, end_utc]
        if wtg:
            sql += ' AND wtg_id = ?'
            params.append(wtg)
        sql += ' ORDER BY created_at, id LIMIT ?'
        params.append(int(limit))
        try:
            with self.connection() as conn:
                self.ensure_schema(conn)
                rows = conn.execute(sql, params).fetchall()
        except sqlite3.Error:
            return []
        items: List[Dict[str, Any]] = []
        for row in rows:
            created = str(row['created_at'] or '')
            added_at = created[11:19]
            try:
                dt = datetime.strptime(created[:19], _DB_TIME_FMT).replace(
                    tzinfo=timezone.utc)
                added_at = dt.astimezone().strftime('%H:%M:%S')
            except ValueError:
                pass
            items.append({
                'id': int(row['id']),
                'wtg_id': str(row['wtg_id']),
                'record_number': str(row['record_number']),
                'recorded_at': str(row['recorded_at']),
                'created_at': created,
                'added_at': added_at,
                'source_path': row['source_path'],
            })
        return items

    def scan_runs_on(self, day: Union[str, date]) -> Dict[str, int]:
        """Итоги сканов за локальные сутки: ``runs/added/duplicates/errors``."""
        key = day.isoformat() if isinstance(day, date) else str(day)[:10]
        try:
            with self.connection() as conn:
                self.ensure_schema(conn)
                row = conn.execute(
                    'SELECT COUNT(*), COALESCE(SUM(added), 0), '
                    'COALESCE(SUM(duplicates), 0), '
                    'COALESCE(SUM(errors_count), 0) FROM scan_runs '
                    'WHERE day = ?', (key,)).fetchone()
        except sqlite3.Error:
            return {'runs': 0, 'added': 0, 'duplicates': 0, 'errors': 0}
        return {
            'runs': int(row[0]),
            'added': int(row[1]),
            'duplicates': int(row[2]),
            'errors': int(row[3]),
        }

    def count_added_last_hours(self, hours: float = 12.0, *,
                               wtg_id: Optional[str] = None,
                               now: Optional[datetime] = None) -> int:
        """Сколько записей занесено за последние ``hours`` часов (скользяще)."""
        now = now or datetime.now()
        cutoff = local_to_utc_str(now - timedelta(hours=float(hours)))
        wtg = str(wtg_id).strip() if wtg_id else None
        sql = 'SELECT COUNT(*) FROM records WHERE created_at >= ?'
        params: List[Any] = [cutoff]
        if wtg:
            sql += ' AND wtg_id = ?'
            params.append(wtg)
        try:
            with self.connection() as conn:
                self.ensure_schema(conn)
                return int(conn.execute(sql, params).fetchone()[0])
        except sqlite3.Error:
            return 0


__all__ = [
    'SCHEMA_VERSION',
    'DEFAULT_DB_RELATIVE',
    'SensorLevel',
    'RecordRow',
    'Store',
    'default_db_path',
    'wtg_sort_key',
    'format_size',
    'format_db_stats',
    'local_to_utc_str',
    'local_day_bounds_utc',
    'db_size_bytes',
    'probe_db_file',
    'sqlite_library_version',
]
