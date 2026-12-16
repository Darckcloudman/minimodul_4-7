# -*- coding: utf-8 -*-
"""
Архивный слой M0: один надёжный вход для всех записей SMP12C.

Что происходит с архивом
------------------------
1. Определяем формат **по содержимому**, а не по имени файла:
   - ``rd2`` — ZIP, внутри сразу 24 файла ``.rd2`` (8 датчиков x 3 канала);
   - ``rwd`` — контейнер ``SMP_RWD_*.zip``, внутри вложенные ZIP-записи;
   - ``single`` — одиночный ``.rd2``/``.rw2``/``.txt``;
   - ``directory`` — каталог с файлами одной записи или нескольких записей.
2. Читаем каждый файл канала. ``zipfile`` сам проверяет CRC-32 при чтении;
   при ошибке возвращаем ``ArchiveStatus.ARCHIVE_CORRUPTED``, а не исключение.
3. Каждый файл превращаем в ``ChannelData`` (см. ``channel_data.py``),
   затем собираем каналы в ``RecordData``.
4. Никакие Fs/N/T/RPM/Power не переносятся между файлами: каждый канал
   хранит значения из собственной шапки.

Пример::

    from kubatron.parsers.archive_reader import ArchiveReader

    result = ArchiveReader().read(r'D:\\RAW_DATA\\202509\\17\\record.zip')
    if result.ok:
        record = result.records[0]
        channel = record.channel(4, 'FILTER_W')
        print(channel.fs, channel.n, channel.df, channel.rms)
    else:
        print(result.status, result.errors)
"""

from __future__ import annotations

import io
import os
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from .channel_data import (
    CHANNEL_ORDER,
    MAX_PARSE_WORKERS,
    PARALLEL_MIN_CHANNELS,
    ArchiveResult,
    ArchiveStatus,
    ChannelData,
    RecordData,
    RecordType,
    SUPPORTED_SUFFIXES,
    apply_record_metadata,
    classify_record_type,
    parse_channel_text,
)

PathLike = Union[str, Path]

ZipOpener = Callable[[], zipfile.ZipFile]


def _read_and_parse_member(
    opener: ZipOpener,
    member: str,
    source: str,
    record_type: RecordType,
) -> Dict[str, Any]:
    """Воркер потока: прочитать и разобрать один файл канала из ZIP.

    Не трогает ``ArchiveResult``/``RecordData`` — результат применяется в
    главном потоке в исходном порядке файлов (детерминизм).
    """
    try:
        with opener() as zf:
            raw = zf.read(member)
    except Exception as exc:
        return {'read_error': str(exc)}
    try:
        channel = parse_channel_text(
            decode_bytes(raw),
            source=source,
            archive_member=member,
            record_type=record_type,
        )
    except Exception as exc:
        return {'parse_error': str(exc)}
    return {'channel': channel}


def decode_bytes(raw: bytes) -> str:
    """
    Декодировать содержимое файла канала.

    Записи SMP12C — ASCII/UTF-8. На всякий случай поддерживаем cp1251,
    а последним вариантом latin-1 (он не бросает исключений).
    """
    for encoding in ('utf-8-sig', 'cp1251'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('latin-1', errors='replace')


def _channel_sort_key(channel: ChannelData):
    """Стабильный порядок: датчик 01..08, внутри LOW_W -> HIGH_W -> FILTER_W."""
    sensor = channel.sensor_id if channel.sensor_id is not None else 99
    try:
        order = CHANNEL_ORDER.index(channel.channel.value) if channel.channel else 99
    except ValueError:
        order = 99
    return sensor, order


def detect_archive_format(path: PathLike) -> str:
    """
    Определить раскладку архива по содержимому.

    Returns:
        ``rd2`` | ``rwd`` | ``mixed`` | ``single`` | ``directory`` |
        ``corrupted`` | ``unknown`` | ``missing``.
    """
    target = Path(path)
    if not target.exists():
        return 'missing'
    if target.is_dir():
        return 'directory'

    if zipfile.is_zipfile(target):
        try:
            with zipfile.ZipFile(target) as archive:
                names = [info.filename for info in archive.infolist() if not info.is_dir()]
        except zipfile.BadZipFile:
            return 'corrupted'

        has_channels = any(Path(name).suffix.lower() in SUPPORTED_SUFFIXES for name in names)
        has_nested = any(name.lower().endswith('.zip') for name in names)

        if has_channels and has_nested:
            return 'mixed'
        if has_channels:
            return 'rd2'
        if has_nested:
            return 'rwd'
        return 'unknown'

    if target.suffix.lower() in SUPPORTED_SUFFIXES:
        return 'single'
    return 'unknown'


class ArchiveReader:
    """Читает записи SMP12C из ZIP, RWD-контейнеров, файлов и каталогов."""

    def __init__(self, max_nested_depth: int = 3):
        """
        Args:
            max_nested_depth: максимальная глубина вложенных ZIP-контейнеров.
        """
        self.max_nested_depth = max_nested_depth

    def read(
        self,
        path: PathLike,
        record_type: Optional[Union[RecordType, str]] = None,
    ) -> ArchiveResult:
        """
        Прочитать архив, контейнер, файл или каталог.

        Args:
            path: путь к ZIP/RWD/файлу канала/каталогу.
            record_type: явная подсказка типа записи (например, из папки режима).

        Returns:
            ``ArchiveResult``. Ошибки не выбрасываются наружу: они попадают
            в ``errors``, а статус — в ``status``.
        """
        target = Path(path)

        if not target.exists():
            return ArchiveResult(
                source=str(target),
                status=ArchiveStatus.UNSUPPORTED,
                errors=[f'Путь не найден: {target}'],
            )

        if target.is_dir():
            return self.read_directory(target, record_type)

        if zipfile.is_zipfile(target):
            return self._read_zip_path(target, record_type)

        if target.suffix.lower() in SUPPORTED_SUFFIXES:
            return self._read_text_path(target, record_type)

        return ArchiveResult(
            source=str(target),
            status=ArchiveStatus.UNSUPPORTED,
            errors=[f'Неподдерживаемый формат: {target.suffix or "<без расширения>"}'],
        )

    def read_directory(
        self,
        path: PathLike,
        record_type: Optional[Union[RecordType, str]] = None,
    ) -> ArchiveResult:
        """
        Прочитать каталог.

        Если в каталоге лежат 24 файла одной записи — они объединяются в одну
        ``RecordData`` по ID замера/ВЭУ/времени. Если файлов много и это разные
        записи — получается несколько ``RecordData``.
        """
        target = Path(path)
        result = ArchiveResult(
            source=str(target),
            record_type=classify_record_type(target, record_type),
        )

        files = sorted(
            item
            for item in target.iterdir()
            if item.is_file()
            and (
                item.suffix.lower() in SUPPORTED_SUFFIXES
                or item.suffix.lower() == '.zip'
            )
        )
        result.files_total = 0

        if not files:
            result.status = ArchiveStatus.EMPTY
            result.errors.append(
                f'{target}: не найдено файлов .rd2/.rw2/.txt/.zip'
            )
            return result

        grouped: dict = {}
        order: List[tuple] = []

        for file_path in files:
            sub_result = self.read(file_path, record_type)
            result.errors.extend(sub_result.errors)
            result.files_total += sub_result.files_total
            result.files_read += sub_result.files_read
            result.dropped_rows_total += sub_result.dropped_rows_total

            if sub_result.status == ArchiveStatus.ARCHIVE_CORRUPTED:
                result.status = ArchiveStatus.ARCHIVE_CORRUPTED
            elif sub_result.status != ArchiveStatus.OK and result.status == ArchiveStatus.OK:
                result.status = sub_result.status

            for record in sub_result.records:
                key = self._record_key(record)
                if key in grouped:
                    self._merge_record(grouped[key], record)
                else:
                    grouped[key] = record
                    order.append(key)

        result.records = [grouped[key] for key in order]
        self._finalize_result(result)
        return result

    @staticmethod
    def _record_key(record: RecordData) -> tuple:
        """Ключ объединения файлов одной записи."""
        if record.record_id:
            return record.record_id, record.wtg, record.timestamp
        return (record.source,)

    @staticmethod
    def _merge_record(target: RecordData, source: RecordData) -> None:
        """Добавить каналы одной записи к уже собранной."""
        target.channels.extend(source.channels)
        target.channels.sort(key=_channel_sort_key)
        target.errors.extend(source.errors)
        apply_record_metadata(target)

    def _read_text_path(
        self,
        path: Path,
        record_type: Optional[Union[RecordType, str]],
    ) -> ArchiveResult:
        """Прочитать одиночный .rd2/.rw2/.txt."""
        result = ArchiveResult(
            source=str(path),
            record_type=classify_record_type(path, record_type),
            files_total=1,
        )

        try:
            raw = path.read_bytes()
        except OSError as exc:
            result.status = ArchiveStatus.UNSUPPORTED
            result.errors.append(f'{path}: {exc}')
            return result

        channel = self._parse_channel(
            result,
            decode_bytes(raw),
            source=str(path),
            member=path.name,
        )

        if channel is not None:
            record = RecordData(source=str(path), record_type=result.record_type)
            record.channels.append(channel)
            apply_record_metadata(record)
            result.records.append(record)

        self._finalize_result(result)
        return result

    def _read_zip_path(
        self,
        path: Path,
        record_type: Optional[Union[RecordType, str]],
    ) -> ArchiveResult:
        """Прочитать ZIP-архив записи или RWD-контейнер."""
        result = ArchiveResult(
            source=str(path),
            record_type=classify_record_type(path, record_type),
        )

        try:
            with zipfile.ZipFile(path) as archive:
                self._read_zip_handle(
                    archive,
                    result,
                    source=str(path),
                    depth=0,
                    record_type_hint=record_type,
                    opener=lambda p=path: zipfile.ZipFile(p),
                )
        except zipfile.BadZipFile as exc:
            result.status = ArchiveStatus.ARCHIVE_CORRUPTED
            result.errors.append(f'{path}: повреждённый ZIP ({exc})')
        except OSError as exc:
            result.status = ArchiveStatus.UNSUPPORTED
            result.errors.append(f'{path}: {exc}')
        except Exception as exc:  # не даём одному архиву обрушить прогон
            result.status = ArchiveStatus.ARCHIVE_CORRUPTED
            result.errors.append(f'{path}: ошибка чтения ZIP ({exc})')

        self._finalize_result(result)
        return result

    def _read_zip_handle(
        self,
        archive: zipfile.ZipFile,
        result: ArchiveResult,
        source: str,
        depth: int,
        record_type_hint: Optional[Union[RecordType, str]],
        opener: Optional[ZipOpener] = None,
    ) -> None:
        """Разобрать уже открытый ZIP: каналы и/или вложенные ZIP-записи."""
        infos = [info for info in archive.infolist() if not info.is_dir()]
        result.files_total += len(infos)

        channel_infos = [
            info for info in infos
            if Path(info.filename).suffix.lower() in SUPPORTED_SUFFIXES
        ]
        nested_infos = [
            info for info in infos
            if info.filename.lower().endswith('.zip')
        ]

        if channel_infos:
            record = RecordData(source=source, record_type=result.record_type)

            if (opener is not None
                    and len(channel_infos) >= PARALLEL_MIN_CHANNELS
                    and (os.cpu_count() or 1) > 1):
                workers = min(MAX_PARSE_WORKERS, len(channel_infos))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = [
                        pool.submit(
                            _read_and_parse_member, opener, info.filename,
                            source, result.record_type,
                        )
                        for info in channel_infos
                    ]
                    outcomes = [future.result() for future in futures]
                for info, outcome in zip(channel_infos, outcomes):
                    self._apply_member_outcome(
                        result, record, source, info.filename, outcome)
            else:
                for info in channel_infos:
                    try:
                        raw = archive.read(info)
                    except Exception as exc:
                        result.status = ArchiveStatus.ARCHIVE_CORRUPTED
                        result.errors.append(
                            f'{source}!{info.filename}: ошибка чтения/CRC ({exc})'
                        )
                        continue

                    channel = self._parse_channel(
                        result,
                        decode_bytes(raw),
                        source=source,
                        member=info.filename,
                    )
                    if channel is not None:
                        record.channels.append(channel)

            if record.channels:
                record.channels.sort(key=_channel_sort_key)
                apply_record_metadata(record)
                result.records.append(record)

        if nested_infos:
            if depth >= self.max_nested_depth:
                result.status = ArchiveStatus.ARCHIVE_CORRUPTED
                result.errors.append(
                    f'{source}: превышена глубина вложенности ZIP ({depth})'
                )
                return

            nested_hint = (
                record_type_hint
                if record_type_hint is not None
                else result.record_type
            )

            for info in nested_infos:
                try:
                    raw = archive.read(info)
                except Exception as exc:
                    result.status = ArchiveStatus.ARCHIVE_CORRUPTED
                    result.errors.append(
                        f'{source}!{info.filename}: ошибка чтения/CRC ({exc})'
                    )
                    continue

                nested_source = f'{source}!{info.filename}'
                nested_result = ArchiveResult(
                    source=nested_source,
                    record_type=classify_record_type(info.filename, nested_hint),
                )

                try:
                    with zipfile.ZipFile(io.BytesIO(raw)) as nested_archive:
                        self._read_zip_handle(
                            nested_archive,
                            nested_result,
                            source=nested_source,
                            depth=depth + 1,
                            record_type_hint=nested_hint,
                            opener=lambda data=raw: zipfile.ZipFile(io.BytesIO(data)),
                        )
                except Exception as exc:
                    nested_result.status = ArchiveStatus.ARCHIVE_CORRUPTED
                    nested_result.errors.append(
                        f'{nested_source}: повреждённый вложенный ZIP ({exc})'
                    )

                result.records.extend(nested_result.records)
                result.errors.extend(nested_result.errors)
                result.files_total += nested_result.files_total
                result.files_read += nested_result.files_read
                result.dropped_rows_total += nested_result.dropped_rows_total

                if (
                    nested_result.status != ArchiveStatus.OK
                    and result.status == ArchiveStatus.OK
                ):
                    result.status = nested_result.status

        if not channel_infos and not nested_infos:
            if result.status == ArchiveStatus.OK:
                result.status = ArchiveStatus.EMPTY
            result.errors.append(
                f'{source}: в ZIP нет ни .rd2/.rw2/.txt, ни вложенных ZIP'
            )

    @staticmethod
    def _apply_member_outcome(
        result: ArchiveResult,
        record: RecordData,
        source: str,
        member: str,
        outcome: Dict[str, Any],
    ) -> None:
        """Применить результат воркера к результату чтения (в порядке файлов)."""
        if 'read_error' in outcome:
            result.status = ArchiveStatus.ARCHIVE_CORRUPTED
            result.errors.append(
                f'{source}!{member}: ошибка чтения/CRC ({outcome["read_error"]})'
            )
            return
        if 'parse_error' in outcome:
            if result.status == ArchiveStatus.OK:
                result.status = ArchiveStatus.PARSE_ERROR
            result.errors.append(f'{source}!{member}: {outcome["parse_error"]}')
            return
        channel = outcome.get('channel')
        if channel is not None:
            result.files_read += 1
            result.dropped_rows_total += channel.dropped_rows
            record.channels.append(channel)

    def _parse_channel(
        self,
        result: ArchiveResult,
        text: str,
        *,
        source: str,
        member: str,
    ) -> Optional[ChannelData]:
        """Разобрать один канал и обновить счётчики результата."""
        try:
            channel = parse_channel_text(
                text,
                source=source,
                archive_member=member,
                record_type=result.record_type,
            )
        except Exception as exc:  # файл повреждён/не тот формат — это не падение прогона
            if result.status == ArchiveStatus.OK:
                result.status = ArchiveStatus.PARSE_ERROR
            result.errors.append(f'{source}!{member}: {exc}')
            return None

        result.files_read += 1
        result.dropped_rows_total += channel.dropped_rows
        return channel

    @staticmethod
    def _finalize_result(result: ArchiveResult) -> None:
        """Отсортировать каналы и выставить EMPTY, если ничего не прочитано."""
        if result.status == ArchiveStatus.OK and not result.records:
            result.status = ArchiveStatus.EMPTY

        for record in result.records:
            record.channels.sort(key=_channel_sort_key)
            apply_record_metadata(record)


def read_archive(
    path: PathLike,
    record_type: Optional[Union[RecordType, str]] = None,
) -> ArchiveResult:
    """Короткая функция-обёртка для ``ArchiveReader().read(...)``."""
    return ArchiveReader().read(path, record_type)
