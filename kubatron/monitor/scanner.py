# -*- coding: utf-8 -*-
"""
Быстрый сканер папки архива сервера диагностики для KUBATRON – Monitor.

Структура папки (ТЗ «KUBATRON – Monitor», раздел 1):
    <корень>/…/YYYYMM/DD/WTGxx/PERIODIC RAWDATA/…
    <корень>/…/YYYYMM/DD/WTGxx/PERIODIC SPECTRA/…
    <корень>/…/YYYYMM/DD/WTGxx/WARNING RAWDATA/…
    <корень>/…/YYYYMM/DD/WTGxx/WARNING SPECTRA/…

Алгоритм сканирования
---------------------
1. Обход дерева ``os.walk`` с пропуском веток, относящихся к датам раньше
   даты запуска мониторинга (папки ``YYYYMM``/``DD``/``YYYY-MM-DD``), —
   это ускоряет работу на огромном архиве.
2. Берутся только файлы с расширениями из ``config/monitor.json``
   (``.zip``, ``.rd2``, ``.rw2``) внутри 4 маркерных папок
   (``PERIODIC RAWDATA``, ``PERIODIC SPECTRA``, ``WARNING RAWDATA``,
   ``WARNING SPECTRA``); тип WARNING помечается флагом.
3. Метаданные для быстрой сверки извлекаются из имени файла и пути:
   ``WTGxx``, ``SMP_YYYYMMDD_NNNNN`` (дата и номер записи), дата из
   пути ``YYYYMM/DD``; запасной вариант — время изменения файла.
   Свежесть файла (``file_freshness_ts``) — максимум из времени изменения
   и времени создания (``st_birthtime``/``st_ctime``): при копировании
   в Windows время изменения сохраняется от исходного файла, а время
   создания — новое, поэтому скопированная старая запись всё равно
   считается появившейся сейчас.
4. Сверка с SQLite: ключ ``(WTG, номер записи, дата)`` и ``source_path``.
   Уже известные записи пропускаются без открытия архива.
5. Новые записи разбираются существующими парсерами:
   ``MultiSensorRD2Parser`` (ZIP записей), ``ArchiveReader`` + адаптер
   (RWD-контейнеры, каталоги .rd2) и записываются в БД через
   ``import_parsed_archive`` (виброскорость 10–1000 Гц по датчикам 01–08).
   Файлы ``.rd2`` одной записи (24 канала) группируются по каталогу.

Режим мониторинга (``newer_than``)
----------------------------------
Обычный цикл службы передаёт порог свежести ``newer_than`` (окно догона
или время прошлой проверки минус запас). Файл, появившийся после порога
(``fresh_by_mtime``), берётся в кандидаты **независимо от даты записи** —
это позволяет импортировать скопированную старую запись. Файл моложе
``settle_seconds`` считается недописанным и откладывается (``deferred``)
до следующего цикла без ошибки. Файлы с расширением записи вне 4
маркерных папок считаются ``ignored_outside`` и попадают в журнал
предупреждением. ``include_old=True`` — полный скан: обход без фильтра
дат и без отсечения старых веток (кнопка «Полный скан»).

Ошибки доступа к сетевой папке и ошибки разбора не роняют скан:
они копятся в ``ScanResult.errors`` и журнале ``ScanResult.log``.
"""

from __future__ import annotations

import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from ..store import Store, file_sha256, import_parsed_archive, record_metadata
from .config import load_monitor_config
from .ranking import normalize_wtg_id, parse_recorded_at

# Имя файла записи: W1436 WTG37 SMP_20250901_38408_SENSOR_01_FILTER_W.rd2
_SMP_RECORD_RE = re.compile(
    r'SMP[_\-\s]+(\d{8})[_\-\s]+(\d+)', re.IGNORECASE)
# RWD-контейнер: W1436 WTG35 SMP_RWD_20251003.zip
_SMP_RWD_RE = re.compile(r'SMP[_\-\s]+RWD[_\-\s]+(\d{8})', re.IGNORECASE)
_WTG_RE = re.compile(r'WTG[\s_\-]*0*(\d+)', re.IGNORECASE)
_YEAR_MONTH_RE = re.compile(r'^(\d{4})[-_]?(\d{2})$')
_DAY_RE = re.compile(r'^(\d{1,2})$')
_ISO_DATE_RE = re.compile(r'(\d{4})-(\d{2})-(\d{2})')
_DMY_DATE_RE = re.compile(r'(\d{2})[.\-](\d{2})[.\-](\d{4})')

# Пакетный коммит импорта: одна транзакция на N новых записей
_COMMIT_BATCH = 20


@dataclass
class ArchiveCandidate:
    """Файл-кандидат на импорт (одна запись или группа .rd2 одной записи)."""

    path: Path
    wtg_id: Optional[str] = None
    record_number: Optional[str] = None
    record_date: Optional[date] = None
    warning: bool = False
    kind: str = 'zip'          # 'zip' | 'rd2'
    folder: str = ''           # маркер папки: PERIODIC RAWDATA / WARNING …
    group_size: int = 1
    fresh_by_mtime: bool = False  # файл появился после порога newer_than

    @property
    def name(self) -> str:
        return self.path.name


@dataclass
class ScanResult:
    """Итог одного цикла сканирования и импорта новых записей."""

    root: str
    started_at: datetime
    finished_at: datetime
    startup_date: date
    files_seen: int = 0
    candidates: int = 0
    new_files: int = 0
    new_records: List[Dict[str, Any]] = field(default_factory=list)
    duplicates: int = 0
    already_in_db: int = 0
    deferred: int = 0
    ignored_outside: int = 0
    ignored_examples: List[str] = field(default_factory=list)
    skipped_old: int = 0
    errors: List[str] = field(default_factory=list)
    log: List[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0

    @property
    def added_count(self) -> int:
        return len(self.new_records)

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.new_records if item.get('warning'))


def normalize_folder_name(name: Any) -> str:
    """``WARNING_RAWDATA`` / ``warning rawdata`` → ``WARNING RAWDATA``."""
    return re.sub(r'[\s_\-]+', ' ', str(name or '').strip().upper())


def _marker_sets(config: Dict[str, Any]) -> Tuple[Set[str], Set[str]]:
    all_markers = {normalize_folder_name(item) for item in config.get('folders', [])}
    warning = {normalize_folder_name(item) for item in config.get('warning_folders', [])}
    return all_markers, warning


def _suffixes(config: Dict[str, Any]) -> Set[str]:
    return {str(item).strip().lower() for item in config.get('archive_suffixes', [])}


def _path_key(path: Any) -> str:
    """Ключ пути для сверки source_path (Windows — без учёта регистра)."""
    return os.path.normcase(os.path.abspath(str(path)))


def _date_from_path_parts(parts: Sequence[str]) -> Optional[date]:
    """Дата из компонентов пути: ``202612/16``, ``2026-12-16``, ``16.12.2026``."""
    year: Optional[int] = None
    month: Optional[int] = None
    for raw in parts:
        text = str(raw).strip()
        match = _YEAR_MONTH_RE.match(text)
        if match:
            y, mo = int(match.group(1)), int(match.group(2))
            if 2000 <= y <= 2100 and 1 <= mo <= 12:
                year, month = y, mo
                continue
        if year is not None and month is not None and _DAY_RE.match(text):
            day = int(text)
            try:
                return date(year, month, day)
            except ValueError:
                pass
            year = month = None
            continue
        match = _ISO_DATE_RE.search(text)
        if match:
            try:
                return date(int(match.group(1)), int(match.group(2)),
                            int(match.group(3)))
            except ValueError:
                pass
        match = _DMY_DATE_RE.search(text)
        if match:
            try:
                return date(int(match.group(3)), int(match.group(2)),
                            int(match.group(1)))
            except ValueError:
                pass
    return None


def _branch_older_than(rel_parts: Sequence[str], start_date: date) -> bool:
    """Ветка пути относится к дате раньше ``start_date`` — её можно пропустить."""
    year: Optional[int] = None
    month: Optional[int] = None
    for raw in rel_parts:
        text = str(raw).strip()
        match = _YEAR_MONTH_RE.match(text)
        if match:
            y, mo = int(match.group(1)), int(match.group(2))
            if 2000 <= y <= 2100 and 1 <= mo <= 12:
                year, month = y, mo
                if (y, mo) < (start_date.year, start_date.month):
                    return True
                continue
        if year is not None and month is not None and _DAY_RE.match(text):
            day = int(text)
            try:
                if date(year, month, day) < start_date:
                    return True
            except ValueError:
                pass
            year = month = None
            continue
        match = _ISO_DATE_RE.search(text)
        if match:
            try:
                if date(int(match.group(1)), int(match.group(2)),
                        int(match.group(3))) < start_date:
                    return True
            except ValueError:
                pass
        match = _DMY_DATE_RE.search(text)
        if match:
            try:
                if date(int(match.group(3)), int(match.group(2)),
                        int(match.group(1))) < start_date:
                    return True
            except ValueError:
                pass
    return False


def file_freshness_ts(path: Any) -> Optional[float]:
    """Момент появления/изменения файла (epoch-секунды).

    Берётся максимум из времени изменения (``st_mtime``) и времени создания
    (``st_birthtime`` на macOS/части Windows-сборок, ``st_ctime`` на
    Windows — время создания файла). При копировании файла в Windows
    ``mtime`` сохраняется от исходника, а время создания — новое, поэтому
    скопированная старая запись всё равно считается свежей. ``None`` —
    файл недоступен.
    """
    try:
        stat = Path(path).stat()
    except OSError:
        return None
    values = [float(stat.st_mtime)]
    for attr in ('st_birthtime', 'st_ctime'):
        value = getattr(stat, attr, None)
        if value is not None:
            try:
                values.append(float(value))
            except (TypeError, ValueError):
                pass
    return max(values)


def extract_metadata(path: Any, *, fallback_mtime: bool = True) -> Dict[str, Any]:
    """
    Быстрые метаданные файла архива без открытия содержимого.

    Returns:
        ``{'wtg_id', 'record_number', 'record_date', 'warning', 'folder'}``.
    """
    file_path = Path(path)
    name = file_path.name
    parts = list(file_path.parts)

    wtg_id: Optional[str] = None
    for text in [name] + list(reversed(parts)):
        match = _WTG_RE.search(str(text))
        if match:
            wtg_id = f'WTG{int(match.group(1))}'
            break

    record_number: Optional[str] = None
    record_date: Optional[date] = None
    match = _SMP_RECORD_RE.search(name)
    if match:
        try:
            record_date = datetime.strptime(match.group(1), '%Y%m%d').date()
        except ValueError:
            record_date = None
        record_number = match.group(2).lstrip('0') or '0'
    else:
        match = _SMP_RWD_RE.search(name)
        if match:
            try:
                record_date = datetime.strptime(match.group(1), '%Y%m%d').date()
            except ValueError:
                record_date = None

    if record_date is None:
        record_date = _date_from_path_parts(file_path.parent.parts)

    if record_date is None and fallback_mtime:
        try:
            record_date = datetime.fromtimestamp(file_path.stat().st_mtime).date()
        except OSError:
            record_date = None

    folder = ''
    warning = False
    for part in parts:
        norm = normalize_folder_name(part)
        if 'WARNING' in norm and ('RAWDATA' in norm or 'SPECTRA' in norm):
            folder = norm
            warning = True
            break
        if 'PERIODIC' in norm and ('RAWDATA' in norm or 'SPECTRA' in norm):
            folder = norm
            break
    if not folder and 'WARNING' in normalize_folder_name(name):
        warning = True

    return {
        'wtg_id': wtg_id,
        'record_number': record_number,
        'record_date': record_date,
        'warning': warning,
        'folder': folder,
    }


def collect_candidates(
    root: Any,
    config: Optional[Dict[str, Any]] = None,
    *,
    start_date: Optional[date] = None,
    today: Optional[date] = None,
    result: Optional[ScanResult] = None,
    newer_than: Optional[datetime] = None,
    include_old: bool = False,
) -> List[ArchiveCandidate]:
    """
    Собрать файлы-кандидаты в папках сервера диагностики.

    Фильтр по дате: файлы с датой раньше ``start_date`` (дата запуска
    мониторинга) и позже ``today`` пропускаются; ветки дерева за старые
    даты не обходятся. Файлы ``.rd2`` одной записи группируются в один
    кандидат (один вызов парсера на запись).

    ``newer_than`` — порог свежести файла (обычный цикл мониторинга):
    файл, у которого ``file_freshness_ts >= newer_than``, становится
    кандидатом независимо от даты записи и ветки (``fresh_by_mtime=True``);
    несвежие файлы фильтруются по дате как раньше. В этом режиме ветки по
    дате не отсекаются: скопированная старая запись может лежать в любой
    папке дерева (родительские каталоги на Windows при копировании не
    обновляют время изменения).

    ``include_old=True`` — полный скан: без фильтра дат и без отсечения
    старых веток (все файлы 4 маркерных папок).

    Файлы с расширением записи вне маркерных папок не обрабатываются;
    они считаются в ``result.ignored_outside`` (с примерами имён).
    """
    data = config if config is not None else load_monitor_config()
    start = start_date or date.today()
    end = today or date.today()
    if include_old:
        newer_than = None
    monitor_by_freshness = newer_than is not None
    all_markers, _warning_markers = _marker_sets(data)
    suffixes = _suffixes(data)

    root_path = Path(root)
    errors = result.errors if result is not None else []
    found: List[ArchiveCandidate] = []

    root_marker = ''
    root_norm = normalize_folder_name(root_path.name)
    if root_norm in all_markers:
        root_marker = root_norm

    def _on_error(exc: OSError) -> None:
        text = f'Ошибка доступа: {exc}'
        errors.append(text)

    def _note_outside(name: str) -> None:
        if result is None:
            return
        result.ignored_outside += 1
        if len(result.ignored_examples) < 3:
            result.ignored_examples.append(name)

    for dirpath, dirnames, filenames in os.walk(
            str(root_path), onerror=_on_error, followlinks=False):
        dirnames.sort()
        directory = Path(dirpath)
        try:
            rel_parts = directory.relative_to(root_path).parts
        except ValueError:
            rel_parts = ()
        prune = not include_old and not monitor_by_freshness
        if prune and rel_parts and _branch_older_than(rel_parts, start):
            dirnames[:] = []
            continue

        marker = root_marker
        for part in rel_parts:
            norm = normalize_folder_name(part)
            if norm in all_markers:
                marker = norm
                break
        if not marker:
            for filename in filenames:
                file_path = directory / filename
                if file_path.suffix.lower() in suffixes:
                    _note_outside(filename)
            continue

        warning_folder = 'WARNING' in marker
        for filename in sorted(filenames):
            file_path = directory / filename
            if file_path.suffix.lower() not in suffixes:
                continue
            if result is not None:
                result.files_seen += 1
            fresh = False
            if monitor_by_freshness:
                freshness = file_freshness_ts(file_path)
                if freshness is not None and freshness >= newer_than.timestamp():
                    fresh = True
            meta = extract_metadata(file_path)
            file_date = meta['record_date']
            if not fresh and not include_old:
                if file_date is not None and file_date < start:
                    if result is not None:
                        result.skipped_old += 1
                    continue
                if file_date is not None and file_date > end:
                    continue
            kind = 'rd2' if file_path.suffix.lower() in ('.rd2', '.rw2') else 'zip'
            found.append(ArchiveCandidate(
                path=file_path,
                wtg_id=meta['wtg_id'],
                record_number=meta['record_number'],
                record_date=file_date,
                warning=bool(meta['warning'] or warning_folder),
                kind=kind,
                folder=marker,
                fresh_by_mtime=fresh,
            ))

    # Файлы .rd2 одной записи (24 канала) — одна группа = один кандидат
    candidates: List[ArchiveCandidate] = []
    groups: Dict[Tuple[Any, ...], ArchiveCandidate] = {}
    for item in found:
        if item.kind != 'rd2':
            candidates.append(item)
            continue
        key = (str(item.path.parent), item.wtg_id, item.record_number,
               item.record_date, item.warning)
        existing = groups.get(key)
        if existing is None:
            groups[key] = item
        else:
            existing.group_size += 1
    candidates.extend(groups.values())
    return candidates


def _candidate_key(candidate: ArchiveCandidate) -> Optional[Tuple[str, str, str]]:
    """Ключ сверки с БД: (WTG, номер записи, дата ISO)."""
    if not candidate.wtg_id or not candidate.record_number or not candidate.record_date:
        return None
    wtg = normalize_wtg_id(candidate.wtg_id)
    if not wtg:
        return None
    return wtg, str(candidate.record_number).lstrip('#'), candidate.record_date.isoformat()


def existing_record_keys(
    store: Store,
    conn: Optional[sqlite3.Connection] = None,
) -> Tuple[Set[Tuple[str, str, str]], Set[str]]:
    """Загрузить ключи ``(WTG, №, дата)`` и ``source_path`` всех записей БД.

    ``conn`` — готовое соединение (тогда своё не открывается и не
    закрывается); ``None`` — открыть своё.
    """
    keys: Set[Tuple[str, str, str]] = set()
    paths: Set[str] = set()
    if conn is None:
        with store.connection() as own:
            store.ensure_schema(own)
            rows = own.execute(
                'SELECT wtg_id, record_number, recorded_at, source_path '
                'FROM records'
            ).fetchall()
    else:
        store.ensure_schema(conn)
        rows = conn.execute(
            'SELECT wtg_id, record_number, recorded_at, source_path '
            'FROM records'
        ).fetchall()
    for row in rows:
        wtg = normalize_wtg_id(row['wtg_id'])
        number = str(row['record_number'] or '').strip().lstrip('#')
        dt = parse_recorded_at(row['recorded_at'])
        if wtg and number and dt is not None:
            keys.add((wtg, number, dt.date().isoformat()))
        if row['source_path']:
            paths.add(_path_key(row['source_path']))
    return keys, paths


def parse_archive_file(path: Any) -> List[Any]:
    """Разобрать ZIP/RWD-архив существующими парсерами (список адаптеров)."""
    file_path = Path(path)
    parsers: List[Any] = []
    if file_path.suffix.lower() == '.zip':
        try:
            from parsers.rd2_parser import MultiSensorRD2Parser
            parser = MultiSensorRD2Parser(str(file_path))
            if parser.parse():
                parsers = [parser]
        except Exception:
            parsers = []
    if parsers:
        return parsers
    return _parse_with_archive_reader(file_path)


def _parse_with_archive_reader(path: Path) -> List[Any]:
    """RWD-контейнеры, смешанные архивы, одиночные файлы через M0."""
    try:
        from kubatron.parsers.archive_reader import ArchiveReader
        from parsers.archive_adapter import adapt_archive_result
        result = ArchiveReader().read(path)
        if not getattr(result, 'ok', False):
            return []
        return adapt_archive_result(result)
    except Exception:
        return []


def _parse_directory(directory: Path) -> List[Any]:
    """Прочитать каталог с .rd2 одной записи через M0 ArchiveReader."""
    try:
        from kubatron.parsers.archive_reader import ArchiveReader
        from parsers.archive_adapter import adapt_archive_result
        result = ArchiveReader().read_directory(directory)
        if not getattr(result, 'ok', False):
            return []
        return adapt_archive_result(result)
    except Exception:
        return []


def _parser_source_path(parser: Any, fallback: Path) -> Path:
    """Путь источника записи: для адаптера — его файл, иначе — fallback."""
    record = getattr(parser, 'record', None)
    source = getattr(record, 'source', None)
    if source:
        try:
            return Path(str(source).split('!', 1)[0])
        except Exception:
            return fallback
    return fallback


def _cached_file_hash(
    path: Any, cache: Optional[Dict[str, Optional[str]]]
) -> Optional[str]:
    """sha256 файла один раз за скан (RWD-контейнер → несколько записей)."""
    if cache is None:
        return file_sha256(path)
    key = _path_key(path)
    if key not in cache:
        cache[key] = file_sha256(path)
    return cache[key]


def _import_parser(
    store: Store,
    parser: Any,
    candidate: ArchiveCandidate,
    *,
    keys: Set[Tuple[str, str, str]],
    source_paths: Set[str],
    start_date: date,
    result: ScanResult,
    log: Callable[[str], None],
    conn: Optional[sqlite3.Connection] = None,
    hash_cache: Optional[Dict[str, Optional[str]]] = None,
    hash_used: Optional[Set[str]] = None,
    allow_old: bool = False,
) -> bool:
    """Проверить метаданные и записать одну разобранную запись в БД.

    ``allow_old=True`` — не отсекать запись по дате шапки (свежий файл в
    режиме мониторинга или полный скан).
    """
    source_path = _parser_source_path(parser, candidate.path)
    meta = record_metadata(parser)
    recorded_at = meta.get('recorded_at')
    dt = parse_recorded_at(recorded_at) if recorded_at else None
    if not allow_old and dt is not None and dt.date() < start_date:
        result.skipped_old += 1
        return False

    key: Optional[Tuple[str, str, str]] = None
    if meta.get('wtg_id') and meta.get('record_number') and dt is not None:
        wtg = normalize_wtg_id(meta['wtg_id'])
        if wtg:
            key = (wtg, str(meta['record_number']).lstrip('#'),
                   dt.date().isoformat())
            if key in keys:
                result.duplicates += 1
                return False

    file_hash: Optional[str] = None
    if hash_cache is not None:
        source_key = _path_key(source_path)
        if hash_used is not None and source_key in hash_used:
            # вторая и следующие записи из того же файла (RWD): без хэша,
            # иначе upsert_record принял бы их за дубль по file_hash
            file_hash = ''
        else:
            file_hash = _cached_file_hash(source_path, hash_cache)
            if hash_used is not None:
                hash_used.add(source_key)

    try:
        # config=None: пороги зон берутся из config/quality_gates.json
        # commit=False при общем соединении: коммит — пакетом в scan_and_import
        report = import_parsed_archive(
            store, source_path, parser, archive=None, config=None,
            file_hash=file_hash, conn=conn, commit=conn is None)
    except Exception as exc:  # noqa: BLE001 - ошибка одной записи не роняет скан
        message = f'✗ {candidate.name}: {exc}'
        result.errors.append(message)
        log(message)
        return False

    if report.get('error'):
        message = f'✗ {candidate.name}: {report["error"]}'
        result.errors.append(message)
        log(message)
        return False

    if report.get('inserted'):
        if key is None and report.get('wtg_id') and report.get('record_number') \
                and report.get('recorded_at'):
            report_dt = parse_recorded_at(report['recorded_at'])
            report_wtg = normalize_wtg_id(report['wtg_id'])
            if report_dt is not None and report_wtg:
                key = (report_wtg, str(report['record_number']).lstrip('#'),
                       report_dt.date().isoformat())
        if key is not None:
            keys.add(key)
        source_paths.add(_path_key(source_path))
        item = {
            'record_id': report.get('record_id'),
            'wtg_id': report.get('wtg_id'),
            'record_number': report.get('record_number'),
            'recorded_at': report.get('recorded_at'),
            'warning': bool(candidate.warning),
            'source_path': str(source_path),
        }
        result.new_records.append(item)
        mark = ' ⚠ WARNING' if candidate.warning else ''
        log(f"+ {item['wtg_id']} #{item['record_number']} "
            f"{item['recorded_at']}{mark}")
        return True

    result.duplicates += 1
    if key is not None:
        keys.add(key)
    return False


def scan_and_import(
    root: Any,
    store: Store,
    *,
    start_date: Optional[date] = None,
    today: Optional[date] = None,
    config: Optional[Dict[str, Any]] = None,
    on_log: Optional[Callable[[str], None]] = None,
    newer_than: Optional[datetime] = None,
    settle_seconds: float = 0.0,
    include_old: bool = False,
    now: Optional[datetime] = None,
) -> ScanResult:
    """
    Один цикл мониторинга: найти новые записи в папке и добавить их в БД.

    Синхронная функция (без Tk); ``MonitorService`` вызывает её в фоновом
    потоке, а UI получает события через очередь.

    ``newer_than`` / ``settle_seconds`` — режим мониторинга по свежести
    файла (см. ``collect_candidates``); ``include_old=True`` — полный скан
    (без фильтра дат, старые записи не отсекаются).
    """
    data = config if config is not None else load_monitor_config()
    start = start_date or date.today()
    end = today or date.today()
    started = now or datetime.now()
    result = ScanResult(
        root=str(root or ''), started_at=started, finished_at=started,
        startup_date=start,
    )

    def log(text: str) -> None:
        result.log.append(text)
        if on_log is not None:
            try:
                on_log(text)
            except Exception:
                pass

    if not root or not str(root).strip():
        message = 'Путь к архивным записям не выбран'
        result.errors.append(message)
        log(message)
        return result
    root_path = Path(root)
    if not root_path.exists() or not root_path.is_dir():
        message = f'Папка недоступна: {root_path}'
        result.errors.append(message)
        log(message)
        result.finished_at = datetime.now()
        result.elapsed_seconds = (result.finished_at - result.started_at).total_seconds()
        return result

    keys, source_paths = existing_record_keys(store)
    candidates = collect_candidates(
        root_path, data, start_date=start, today=end, result=result,
        newer_than=newer_than, include_old=include_old)
    result.candidates = len(candidates)
    log(f'Файлов просмотрено: {result.files_seen}, '
        f'кандидатов: {result.candidates}, '
        f'вне структуры: {result.ignored_outside}')
    if result.ignored_outside:
        examples = ', '.join(result.ignored_examples)
        suffix = f' (например: {examples})' if examples else ''
        log(f'⚠ Вне папок PERIODIC/WARNING найдено архивов: '
            f'{result.ignored_outside} — они не обрабатываются{suffix}')
    now_ts = started.timestamp()

    def _is_settling(candidate: ArchiveCandidate) -> bool:
        """Свежий файл ещё может копироваться — отложить без ошибки."""
        if settle_seconds <= 0 or not candidate.fresh_by_mtime:
            return False
        freshness = file_freshness_ts(candidate.path)
        return (freshness is not None
                and now_ts - freshness < settle_seconds)

    rd2_parents: Dict[Path, List[ArchiveCandidate]] = {}
    hash_cache: Dict[str, Optional[str]] = {}
    hash_used: Set[str] = set()
    conn = store.connect()
    pending = 0
    try:
        for candidate in candidates:
            if candidate.kind == 'rd2':
                rd2_parents.setdefault(candidate.path.parent, []).append(candidate)
                continue
            if _path_key(candidate.path) in source_paths:
                result.duplicates += 1
                result.already_in_db += 1
                continue
            key = _candidate_key(candidate)
            if key is not None and key in keys:
                result.duplicates += 1
                result.already_in_db += 1
                continue
            parsers = parse_archive_file(candidate.path)
            if not parsers:
                if _is_settling(candidate):
                    result.deferred += 1
                    log(f'⏳ {candidate.name}: файл ещё записывается — '
                        f'повторим в следующем цикле')
                    continue
                message = f'✗ {candidate.name}: формат не распознан'
                result.errors.append(message)
                log(message)
                continue
            added_any = False
            for parser in parsers:
                if _import_parser(
                        store, parser, candidate, keys=keys,
                        source_paths=source_paths, start_date=start,
                        result=result, log=log,
                        conn=conn, hash_cache=hash_cache, hash_used=hash_used,
                        allow_old=include_old or candidate.fresh_by_mtime):
                    added_any = True
                    pending += 1
                    if pending >= _COMMIT_BATCH:
                        conn.commit()
                        pending = 0
            if added_any:
                result.new_files += 1

        for parent, group in rd2_parents.items():
            if all(_path_key(item.path) in source_paths for item in group):
                result.duplicates += len(group)
                result.already_in_db += len(group)
                continue
            parsers = _parse_directory(parent)
            if not parsers:
                if any(_is_settling(item) for item in group):
                    result.deferred += 1
                    log(f'⏳ {parent.name}: файлы ещё записываются — '
                        f'повторим в следующем цикле')
                    continue
                message = f'✗ {parent.name}: не удалось разобрать .rd2'
                result.errors.append(message)
                log(message)
                continue
            added_any = False
            for parser in parsers:
                if _import_parser(
                        store, parser, group[0], keys=keys,
                        source_paths=source_paths, start_date=start,
                        result=result, log=log,
                        conn=conn, hash_cache=hash_cache, hash_used=hash_used,
                        allow_old=include_old or any(
                            item.fresh_by_mtime for item in group)):
                    added_any = True
                    pending += 1
                    if pending >= _COMMIT_BATCH:
                        conn.commit()
                        pending = 0
            if added_any:
                result.new_files += 1
    finally:
        try:
            if pending:
                conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        try:
            conn.close()
        except Exception:
            pass

    result.finished_at = datetime.now()
    result.elapsed_seconds = (result.finished_at - result.started_at).total_seconds()
    log(f'Новых файлов: {result.new_files}, добавлено записей: '
        f'{result.added_count}, дублей: {result.duplicates}, '
        f'уже в БД: {result.already_in_db}, '
        f'отложено: {result.deferred}, '
        f'ошибок: {len(result.errors)}')
    return result


def format_scan_summary(result: ScanResult) -> str:
    """Короткая строка итога скана для журнала сканирования Retrospective."""
    return (
        f'Скан {result.elapsed_seconds:.1f} с: файлов {result.files_seen}, '
        f'новых {result.new_files}, записей +{result.added_count}, '
        f'дублей {result.duplicates}, в БД уже {result.already_in_db}, '
        f'отложено {result.deferred}, ошибок {len(result.errors)}'
    )


__all__ = [
    'ArchiveCandidate',
    'ScanResult',
    'normalize_folder_name',
    'extract_metadata',
    'file_freshness_ts',
    'collect_candidates',
    'existing_record_keys',
    'parse_archive_file',
    'scan_and_import',
    'format_scan_summary',
]
