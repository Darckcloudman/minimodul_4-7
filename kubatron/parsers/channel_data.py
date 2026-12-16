# -*- coding: utf-8 -*-
"""
Модель данных M0: один канал, одна запись и результат чтения архива.

Что происходит с данными в начале
---------------------------------
1. ``ArchiveReader`` (см. ``archive_reader.py``) получает ZIP-архив записи,
   RWD-контейнер, отдельный .rd2/.rw2/.txt или каталог с ними.
2. Внутри записи лежат 24 файла: 8 датчиков x 3 канала
   (``LOW_W``, ``HIGH_W``, ``FILTER_W``).
3. Каждый файл — это 5 строк шапки и строки отсчётов ``idx, t_s, accel_g``.
4. Шапка разбирается один раз в ``header_parser.py``.
5. Отсчёты превращаются в ``ChannelData``: значения, idx, реальная длина,
   df, число отброшенных строк и метаданные именно этого файла.
6. ``RecordData`` собирает каналы одной записи (обычно 24) и проверяет,
   что у них совпадает ID замера и ВЭУ.
7. ``ArchiveResult`` — итог чтения архива/каталога: статус, записи, ошибки,
   суммарное число прочитанных файлов и отброшенных строк.

Ключевое правило: Fs/N/T/RPM/Power никогда не переносятся между файлами.
Каждый ``ChannelData`` хранит только то, что прочитано из его собственной шапки.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

from .header_parser import parse_datetime, parse_header_lines

PathLike = Union[str, Path]

#: Расширения файлов, которые содержит одна запись SMP12C.
SUPPORTED_SUFFIXES = ('.rd2', '.rw2', '.txt')

#: Порядок каналов внутри одного датчика (для стабильной сортировки).
CHANNEL_ORDER = ('LOW_W', 'HIGH_W', 'FILTER_W')

#: Порог включения потоков: меньше каналов — разбираем последовательно.
PARALLEL_MIN_CHANNELS = 4
#: Максимум потоков на один архив (zlib/парсинг частично отпускают GIL).
MAX_PARSE_WORKERS = 4

_SENSOR_CHANNEL_RE = re.compile(
    r'SENSOR[_\s-]*(\d{1,2})[_\s-]*(LOW|HIGH|FILTER)(?:_?W)?',
    re.IGNORECASE,
)
_SENSOR_ONLY_RE = re.compile(r'SENSOR[_\s-]*(\d{1,2})', re.IGNORECASE)


class Channel(str, Enum):
    """Канал измерения внутри одного датчика."""

    LOW_W = 'LOW_W'
    HIGH_W = 'HIGH_W'
    FILTER_W = 'FILTER_W'

    @classmethod
    def from_name(cls, value: Optional[Union['Channel', str]]) -> Optional['Channel']:
        """Привести строку к каналу; понимает сокращения LOW/HIGH/FILTER."""
        if value is None:
            return None
        if isinstance(value, cls):
            return value

        text = re.sub(r'[\s-]+', '_', str(value).strip().upper())
        aliases = {
            'LOW': cls.LOW_W,
            'LOW_W': cls.LOW_W,
            'HIGH': cls.HIGH_W,
            'HIGH_W': cls.HIGH_W,
            'FILTER': cls.FILTER_W,
            'FILTER_W': cls.FILTER_W,
        }
        return aliases.get(text)


class RecordType(str, Enum):
    """Тип записи SMP12C (априорный признак, не диагноз)."""

    PERIODIC = 'Periodic'
    WARNING = 'Warning'
    EXTENDED = 'Extended'
    SECOND_WINDOW = 'SecondWindow'
    EXTENDED_SECOND_WINDOW = 'ExtendedSecondWindow'
    UNKNOWN = 'UNKNOWN'

    @classmethod
    def from_label(cls, value: Optional[Union['RecordType', str]]) -> 'RecordType':
        """Распознать тип записи по метке папки/маски CCLink."""
        if value is None:
            return cls.UNKNOWN
        if isinstance(value, cls):
            return value

        text = _normalize_label(str(value))
        for marker, record_type in _RECORD_TYPE_MARKERS:
            if marker in text:
                return record_type
        return cls.UNKNOWN


class ArchiveStatus(str, Enum):
    """Итог чтения архива/каталога."""

    OK = 'OK'
    ARCHIVE_CORRUPTED = 'ARCHIVE_CORRUPTED'
    PARSE_ERROR = 'PARSE_ERROR'
    EMPTY = 'EMPTY'
    UNSUPPORTED = 'UNSUPPORTED'


_RECORD_TYPE_MARKERS: Tuple[Tuple[str, RecordType], ...] = (
    ('EXTENDED SECOND WINDOW', RecordType.EXTENDED_SECOND_WINDOW),
    ('EXTENDEDSECONDWINDOW', RecordType.EXTENDED_SECOND_WINDOW),
    ('EXTENDED SW', RecordType.EXTENDED_SECOND_WINDOW),
    ('EXTENDEDSW', RecordType.EXTENDED_SECOND_WINDOW),
    ('EXT SECOND WINDOW', RecordType.EXTENDED_SECOND_WINDOW),
    ('EXT SECONDWINDOW', RecordType.EXTENDED_SECOND_WINDOW),
    ('EXT SW', RecordType.EXTENDED_SECOND_WINDOW),
    ('SECOND WINDOW', RecordType.SECOND_WINDOW),
    ('SECONDWINDOW', RecordType.SECOND_WINDOW),
    ('EXTENDED RW', RecordType.EXTENDED),
    ('EXTENDEDRW', RecordType.EXTENDED),
    ('EXTENDED RAW', RecordType.EXTENDED),
    ('EXT RAW', RecordType.EXTENDED),
    ('EXTENDED', RecordType.EXTENDED),
    ('WARNING', RecordType.WARNING),
    ('PERIODIC', RecordType.PERIODIC),
)


def _normalize_label(value: str) -> str:
    """Привести метку к виду ``UPPER WORDS`` для поиска маркеров."""
    return re.sub(r'[\s_-]+', ' ', value.strip().upper())


def classify_record_type(
    path: Optional[Union[str, 'PathLike']] = None,
    hint: Optional[Union[RecordType, str]] = None,
) -> RecordType:
    """
    Определить тип записи.

    Приоритет: явная подсказка -> имя/путь (папка режима в выгрузке smp12c).
    Суффикс ``_W`` в имени файла НЕ используется: его смысл не подтверждён
    (см. ``docs/KUBATRON_CORE.md``, раздел M0).

    Args:
        path: путь к файлу или архиву (может содержать ``PERIODIC RAWDATA``,
            ``WARNING RAWDATA`` и т.п.).
        hint: явная метка типа записи.

    Returns:
        ``RecordType``; ``UNKNOWN``, если тип нигде не закодирован.
    """
    if hint is not None:
        result = RecordType.from_label(hint)
        if result != RecordType.UNKNOWN:
            return result

    if path is not None:
        text = _normalize_label(str(path))
        for marker, record_type in _RECORD_TYPE_MARKERS:
            if marker in text:
                return record_type

    return RecordType.UNKNOWN


def parse_sensor_channel(name: Optional[str]) -> Tuple[Optional[int], Optional[Channel]]:
    """
    Извлечь номер датчика и канал из имени файла/архивного элемента.

    Примеры:
        ``SENSOR_04_FILTER_W.rd2`` -> ``(4, Channel.FILTER_W)``
        ``Sensor_01``             -> ``(1, None)``
    """
    if not name:
        return None, None

    match = _SENSOR_CHANNEL_RE.search(name)
    if match:
        return int(match.group(1)), Channel.from_name(match.group(2))

    sensor_match = _SENSOR_ONLY_RE.search(name)
    if sensor_match:
        return int(sensor_match.group(1)), None

    return None, None


def _to_optional_float(value: Any) -> Optional[float]:
    """Преобразовать значение в float или вернуть None."""
    if value is None or value == '':
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class ChannelParseError(ValueError):
    """Файл канала не удалось разобрать."""


@dataclass
class ChannelData:
    """
    Один канал одного датчика одной записи.

    ``n``, ``duration`` и ``df`` описывают фактически прочитанный массив,
    а не заявленные в шапке значения. Заявленное число отсчётов доступно
    через ``declared_n``; расхождение видно через ``is_truncated``.
    """

    sensor_id: Optional[int] = None
    channel: Optional[Channel] = None
    fs: float = 0.0
    n: int = 0
    duration: float = 0.0
    df: float = 0.0
    values: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=float))
    idx: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.int64))
    dropped_rows: int = 0
    header: Dict[str, Any] = field(default_factory=dict)
    source: str = ''
    archive_member: Optional[str] = None
    record_id: Optional[str] = None
    wtg: Optional[str] = None
    timestamp: Optional[datetime] = None
    rpm: Optional[float] = None
    power_kw: Optional[float] = None
    timestamps: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=float))
    invalid_rows: int = 0
    record_type: RecordType = RecordType.UNKNOWN

    def __post_init__(self) -> None:
        self.values = np.asarray(self.values, dtype=float)
        self.idx = np.asarray(self.idx, dtype=np.int64)
        self.timestamps = np.asarray(self.timestamps, dtype=float)

        if self.n <= 0:
            self.n = int(self.values.size)

        if self.fs <= 0 and self.header:
            self.fs = _to_optional_float(self.header.get('sampling_frequency')) or 0.0
            if self.fs <= 0:
                sampling_time = _to_optional_float(self.header.get('sampling_time'))
                if sampling_time and sampling_time > 0:
                    self.fs = 1.0 / sampling_time

        if self.df <= 0 and self.fs > 0 and self.n > 0:
            self.df = self.fs / self.n

        if self.duration <= 0 and self.fs > 0 and self.n > 0:
            self.duration = self.n / self.fs

    @property
    def declared_n(self) -> Optional[int]:
        """Число отсчётов, заявленное в шапке (может отличаться при обрыве)."""
        value = self.header.get('samples')
        if value is None:
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @property
    def is_truncated(self) -> bool:
        """Файл короче/длиннее заявленного более чем на 1 отсчёт."""
        declared = self.declared_n
        return declared is not None and abs(self.n - declared) > 1

    @property
    def nyquist(self) -> float:
        """Частота Найквиста канала."""
        return self.fs / 2.0 if self.fs > 0 else 0.0

    @property
    def rms(self) -> float:
        """СКЗ прочитанного массива (в единицах файла, обычно g)."""
        if self.values.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(self.values))))

    def summary(self) -> Dict[str, Any]:
        """Краткая сводка для отчёта/логов."""
        return {
            'sensor_id': self.sensor_id,
            'channel': self.channel.value if self.channel else None,
            'fs': self.fs,
            'n': self.n,
            'declared_n': self.declared_n,
            'duration': self.duration,
            'df': self.df,
            'rms': self.rms,
            'dropped_rows': self.dropped_rows,
            'invalid_rows': self.invalid_rows,
            'is_truncated': self.is_truncated,
            'record_id': self.record_id,
            'wtg': self.wtg,
            'record_type': self.record_type.value,
        }


@dataclass
class RecordData:
    """Одна запись SMP12C: обычно 24 канала (8 датчиков x 3 канала)."""

    source: str = ''
    record_id: Optional[str] = None
    wtg: Optional[str] = None
    timestamp: Optional[datetime] = None
    record_type: RecordType = RecordType.UNKNOWN
    channels: List[ChannelData] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def channel(self, sensor_id: int, channel: Union[Channel, str]) -> Optional[ChannelData]:
        """Найти канал по номеру датчика и типу канала."""
        target = Channel.from_name(channel)
        for item in self.channels:
            if item.sensor_id == int(sensor_id) and item.channel == target:
                return item
        return None

    def sensors(self) -> List[int]:
        """Отсортированный список датчиков, у которых есть хотя бы один канал."""
        return sorted({item.sensor_id for item in self.channels if item.sensor_id is not None})

    @property
    def channel_count(self) -> int:
        """Число прочитанных каналов."""
        return len(self.channels)

    def missing_channels(self) -> List[Tuple[int, Channel]]:
        """Каналы из ожидаемых 24, которых нет в записи."""
        present = {(item.sensor_id, item.channel) for item in self.channels}
        return [
            (sensor_id, channel)
            for sensor_id in range(1, 9)
            for channel in (Channel.LOW_W, Channel.HIGH_W, Channel.FILTER_W)
            if (sensor_id, channel) not in present
        ]


@dataclass
class ArchiveResult:
    """Результат чтения архива, контейнера или каталога."""

    source: str = ''
    status: ArchiveStatus = ArchiveStatus.OK
    record_type: RecordType = RecordType.UNKNOWN
    records: List[RecordData] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    files_total: int = 0
    files_read: int = 0
    dropped_rows_total: int = 0

    @property
    def ok(self) -> bool:
        """Чтение завершилось без ошибок."""
        return self.status == ArchiveStatus.OK

    @property
    def channels(self) -> List[ChannelData]:
        """Плоский список всех прочитанных каналов."""
        return [channel for record in self.records for channel in record.channels]

    def summary(self) -> Dict[str, Any]:
        """Краткая сводка для отчёта/логов."""
        return {
            'source': self.source,
            'status': self.status.value,
            'record_type': self.record_type.value,
            'records': len(self.records),
            'channels': len(self.channels),
            'files_total': self.files_total,
            'files_read': self.files_read,
            'dropped_rows_total': self.dropped_rows_total,
            'errors': list(self.errors),
        }


def apply_record_metadata(record: RecordData) -> None:
    """Заполнить метаданные записи по первому каналу и проверить согласованность."""
    if not record.channels:
        return

    first = record.channels[0]
    record.record_id = first.record_id
    record.wtg = first.wtg
    record.timestamp = first.timestamp
    record.record_type = first.record_type

    for channel in record.channels[1:]:
        if first.record_id and channel.record_id and channel.record_id != first.record_id:
            record.errors.append(
                f"ID замера не совпадает: {channel.archive_member or channel.source} "
                f"= {channel.record_id}, ожидалось {first.record_id}"
            )
        if first.wtg and channel.wtg and channel.wtg != first.wtg:
            record.errors.append(
                f"ВЭУ не совпадает: {channel.archive_member or channel.source} "
                f"= {channel.wtg}, ожидалось {first.wtg}"
            )


def parse_numeric_rows(
    data_lines: Sequence[str],
) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """
    Быстрый разбор строк данных ``idx, t_s, value`` через numpy (C-парсер).

    Возвращает ``(indices, timestamps, values)`` или ``None``, если строки
    не «чистые» (пустое/нечисловое поле, разное число столбцов, nan/inf и
    т.п.). Тогда вызывающий код использует построчный разбор с точными
    счётчиками ``dropped_rows``/``invalid_rows``.
    """
    if not data_lines:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            rows = np.loadtxt(
                data_lines,
                delimiter=',',
                usecols=(0, 1, 2),
                dtype=float,
                comments=None,
                ndmin=2,
            )
    except Exception:
        return None
    if rows.ndim != 2 or rows.shape[1] != 3 or rows.size == 0:
        return None
    if not np.isfinite(rows).all():
        return None
    if not np.all(np.abs(rows[:, 0]) < 2 ** 63 - 1):
        return None
    indices = rows[:, 0].astype(np.int64)
    return indices, rows[:, 1].copy(), rows[:, 2].copy()


def parse_channel_text(
    content: str,
    *,
    source: str = '<memory>',
    archive_member: Optional[str] = None,
    record_type: Optional[Union[RecordType, str]] = None,
) -> ChannelData:
    """
    Разобрать один файл канала (.rd2/.rw2/.txt) из текстового содержимого.

    Args:
        content: полный текст файла.
        source: архив/путь-источник (для отчёта).
        archive_member: имя файла внутри ZIP (для отчёта и разбора имени).
        record_type: тип записи; если None — ``UNKNOWN``.

    Returns:
        ``ChannelData`` с фактической длиной, idx, df и числом отброшенных строк.

    Raises:
        ChannelParseError: если шапка короче пяти строк или первая строка неполная.
    """
    record_type = RecordType.from_label(record_type)

    lines = content.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)

    if len(lines) < 5:
        raise ChannelParseError(
            f"Файл {archive_member or source}: ожидалось минимум 5 строк шапки, "
            f"получено {len(lines)}"
        )

    try:
        header = parse_header_lines(lines[:5])
    except ValueError as exc:
        raise ChannelParseError(f"Файл {archive_member or source}: {exc}") from exc

    fast = parse_numeric_rows(lines[5:])
    if fast is not None:
        idx_arr, timestamps_arr, values_arr = fast
        dropped_rows = 0
        invalid_rows = 0
    else:
        indices: List[int] = []
        timestamps: List[float] = []
        values: List[float] = []
        dropped_rows = 0
        invalid_rows = 0

        for raw_line in lines[5:]:
            line = raw_line.strip()
            if not line:
                continue

            parts = [part.strip() for part in line.rstrip(',').split(',')]
            if len(parts) < 3:
                dropped_rows += 1
                continue

            if parts[2] == '':
                # Пустое третье поле — штатный признак отброшенной строки.
                dropped_rows += 1
                continue

            try:
                index = int(float(parts[0]))
                timestamp = float(parts[1]) if parts[1] else float('nan')
                value = float(parts[2])
            except (ValueError, OverflowError):
                invalid_rows += 1
                continue

            indices.append(index)
            timestamps.append(timestamp)
            values.append(value)

        idx_arr = np.asarray(indices, dtype=np.int64)
        timestamps_arr = np.asarray(timestamps, dtype=float)
        values_arr = np.asarray(values, dtype=float)

    fs = _to_optional_float(header.get('sampling_frequency')) or 0.0
    if fs <= 0:
        sampling_time = _to_optional_float(header.get('sampling_time'))
        if sampling_time and sampling_time > 0:
            fs = 1.0 / sampling_time

    n = int(values_arr.size)
    df = fs / n if fs > 0 and n > 0 else 0.0
    duration = n / fs if fs > 0 and n > 0 else (
        _to_optional_float(header.get('record_length')) or 0.0
    )

    sensor_id, channel = parse_sensor_channel(archive_member or source)
    if sensor_id is None:
        sensor_id, header_channel = parse_sensor_channel(header.get('sensor_name'))
        if channel is None:
            channel = header_channel

    header = dict(header)
    header['record_type'] = record_type.value

    return ChannelData(
        sensor_id=sensor_id,
        channel=channel,
        fs=fs,
        n=n,
        duration=duration,
        df=df,
        values=values_arr,
        idx=idx_arr,
        dropped_rows=dropped_rows,
        header=header,
        source=source,
        archive_member=archive_member,
        record_id=header.get('record_number'),
        wtg=header.get('wtg_id') or header.get('turbine_id'),
        timestamp=parse_datetime(header.get('record_datetime')),
        rpm=_to_optional_float(header.get('generator_speed')),
        power_kw=_to_optional_float(header.get('active_power')),
        timestamps=timestamps_arr,
        invalid_rows=invalid_rows,
        record_type=record_type,
    )
