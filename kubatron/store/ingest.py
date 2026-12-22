# -*- coding: utf-8 -*-
"""
Запись открытых архивов в локальную БД SQLite (M6).

Правила
-------
- В БД попадает одна строка на запись SMP12C: ВЭУ, № записи, дата/время,
  RPM, кВт, путь к архиву и sha256.
- По каждому датчику 01–08 сохраняется максимальная виброскорость
  (10–1000 Гц, мм/с) из каналов HIGH и FILTER. Канал LOW запрещён:
  его полоса ниже 10 Гц (см. ``quality_gates.json``).
- Виброскорость считается той же формулой, что и зоны ISO в UI:
  прямоугольное окно, ``v = a / (2πf)``, СКЗ в полосе 10–1000 Гц.
- Если датчика/канала нет — ``zone='NOT_COMPUTED'``, ``status='NOT_COMPUTED'``.
- Повторное открытие того же архива не создаёт дублей (ключ записи
  или sha256 файла).
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np

from ..analysis.analysis_stat_spectrum import velocity_rms
from ..parsers.header_parser import parse_datetime
from ..quality.operating_mode import classify_operating_mode
from .baseline import update_baselines
from .scales import zone_for_velocity
from .store import SensorLevel, Store

# Каналы, по которым считается виброскорость: (имя, ключ значений, ключ Fs).
# LOW сюда не входит: его полоса ниже 10 Гц.
VELOCITY_CHANNELS = (
    ('HIGH', 'high_freq', 'high_freq_fs'),
    ('FILTER', 'acceleration', 'acceleration_fs'),
)

SENSOR_IDS = tuple(range(1, 9))

#: Порог включения потоков FFT: меньше отсчётов — считаем последовательно.
_PARALLEL_MIN_SAMPLES = 100_000
#: Максимум потоков на расчёт виброскорости (np.fft отпускает GIL).
_MAX_FFT_WORKERS = 4


def _velocity_from_signal(values: Any, fs: Any) -> Optional[float]:
    """СКЗ виброскорости 10–1000 Гц (мм/с) по временному сигналу m/s²."""
    if values is None or fs is None:
        return None
    try:
        sample_rate = float(fs)
    except (TypeError, ValueError):
        return None
    if sample_rate <= 0:
        return None

    arr = np.asarray(values, dtype=float)
    n = int(arr.size)
    if n < 8:
        return None

    frequencies = np.fft.rfftfreq(n, d=1.0 / sample_rate)[1:]
    amplitudes = np.abs(np.fft.rfft(arr)) * 2.0 / n
    amplitudes = amplitudes[1:]
    try:
        result = velocity_rms(
            frequencies, amplitudes,
            unit_scale=1.0,   # вход уже в m/s² (SMP12C)
            enbw=1.0,         # прямоугольное окно, как в VibrationAnalyzer
        )
    except (ValueError, TypeError):
        return None
    return float(result.rms_mm_s)


def _sensor_samples(data: Dict[str, Any]) -> int:
    """Суммарное число отсчётов каналов датчика (для порога потоков)."""
    total = 0
    for _, values_key, _ in VELOCITY_CHANNELS:
        values = data.get(values_key)
        if values is None:
            continue
        try:
            total += int(np.asarray(values).size)
        except Exception:
            continue
    return total


def _sensor_level(
    sensor_id: int,
    data: Dict[str, Any],
    config: Optional[Dict[str, Any]],
) -> SensorLevel:
    """Виброскорость и зона одного датчика (без общих изменяемых данных)."""
    best_value: Optional[float] = None
    best_channel: Optional[str] = None
    for channel_name, values_key, fs_key in VELOCITY_CHANNELS:
        value = _velocity_from_signal(data.get(values_key), data.get(fs_key))
        if value is None:
            continue
        if best_value is None or value > best_value:
            best_value = value
            best_channel = channel_name

    if best_value is None:
        return SensorLevel(
            sensor_id=sensor_id,
            zone='NOT_COMPUTED',
            velocity_mm_s=None,
            source_channel=None,
            status='NOT_COMPUTED',
        )
    return SensorLevel(
        sensor_id=sensor_id,
        zone=zone_for_velocity(best_value, config=config),
        velocity_mm_s=best_value,
        source_channel=best_channel,
        status='OK',
    )


def extract_levels(parser: Any, config: Optional[Dict[str, Any]] = None) -> List[SensorLevel]:
    """
    Извлечь виброскорость и зону по датчикам 01–08 из разобранного архива.

    ``parser`` — объект с ``get_sensor_data(sensor_id)`` (MultiSensorRD2Parser).
    Для крупных записей расчёт по 8 датчикам идёт в потоках (FFT отпускает
    GIL); порядок результатов всегда 01…08, как при последовательном расчёте.
    """
    datas: List[Dict[str, Any]] = []
    for sensor_id in SENSOR_IDS:
        data: Dict[str, Any] = {}
        if parser is not None and hasattr(parser, 'get_sensor_data'):
            try:
                data = parser.get_sensor_data(sensor_id) or {}
            except Exception:
                data = {}
        datas.append(data)

    total_samples = sum(_sensor_samples(data) for data in datas)
    workers = min(_MAX_FFT_WORKERS, len(SENSOR_IDS))
    if (total_samples >= _PARALLEL_MIN_SAMPLES
            and workers > 1 and (os.cpu_count() or 1) > 1):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_sensor_level, sensor_id, data, config)
                for sensor_id, data in zip(SENSOR_IDS, datas)
            ]
            return [future.result() for future in futures]

    return [
        _sensor_level(sensor_id, data, config)
        for sensor_id, data in zip(SENSOR_IDS, datas)
    ]


def record_metadata(parser: Any, archive: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Метаданные записи: ВЭУ, номер, дата/время ISO, RPM, кВт."""
    metrics: Dict[str, Any] = {}
    if parser is not None and hasattr(parser, 'get_turbine_metrics'):
        try:
            metrics = parser.get_turbine_metrics() or {}
        except Exception:
            metrics = {}
    raw_meta = getattr(parser, 'turbine_metadata', {}) or {}
    archive = archive or {}

    wtg_id = str(metrics.get('wtg_id') or raw_meta.get('wtg_id') or '').strip()

    number = str(raw_meta.get('record_number') or '').strip()
    if not number or number == '------':
        number = str(archive.get('record_num') or '').strip()
    number = number.lstrip('#').strip()
    if number == '------':
        number = ''

    dt = parse_datetime(metrics.get('record_datetime') or raw_meta.get('record_datetime'))
    if dt is None:
        date_text = str(archive.get('date') or '').strip()
        time_text = str(archive.get('time') or '').strip()
        if date_text and time_text:
            try:
                dt = datetime.strptime(f'{date_text} {time_text}', '%d.%m.%Y %H:%M:%S')
            except ValueError:
                dt = None
    recorded_at = dt.strftime('%Y-%m-%d %H:%M:%S') if dt is not None else None

    def _as_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    rpm = _as_float(metrics.get('generator_speed_rpm'))
    power_kw = _as_float(metrics.get('power_kw'))
    return {
        'wtg_id': wtg_id or None,
        'record_number': number or None,
        'recorded_at': recorded_at,
        'rpm': rpm,
        'power_kw': power_kw,
        'operating_mode': classify_operating_mode(rpm, power_kw).mode.value,
    }


def file_sha256(path: Optional[Union[str, Path]]) -> Optional[str]:
    """sha256 файла архива (ленивый хэш для дедупликации)."""
    if not path:
        return None
    file_path = Path(path)
    if not file_path.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with file_path.open('rb') as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b''):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _find_complete_duplicate(
    store: Store,
    conn: Optional[sqlite3.Connection],
    meta: Dict[str, Any],
    file_hash: Optional[str],
) -> Optional[int]:
    """``record_id`` полного дубля (все 8 датчиков посчитаны) или ``None``.

    Полный дубль не нужно пересчитывать (FFT по 8 датчикам): запись уже
    есть в БД с теми же ключом/хэшем и заполненными уровнями. Частичный
    дубль возвращает ``None`` — он пойдёт обычным путём и дозаполнит
    недостающие датчики через ``_merge_missing_levels``.
    """
    own = conn is None
    if own:
        conn = store.connect()
    try:
        store.ensure_schema(conn)
        row = None
        if meta.get('wtg_id') and meta.get('record_number') and meta.get('recorded_at'):
            row = conn.execute(
                'SELECT id FROM records WHERE wtg_id = ? AND record_number = ? '
                'AND recorded_at = ?',
                (meta['wtg_id'], meta['record_number'], meta['recorded_at']),
            ).fetchone()
        if row is None and file_hash:
            row = conn.execute(
                'SELECT id FROM records WHERE file_hash = ?', (file_hash,)
            ).fetchone()
        if row is None:
            return None
        record_id = int(row['id'])
        computed = int(conn.execute(
            "SELECT COUNT(*) FROM sensor_levels WHERE record_id = ? "
            "AND zone != 'NOT_COMPUTED' AND velocity_mm_s IS NOT NULL",
            (record_id,),
        ).fetchone()[0])
        return record_id if computed >= 8 else None
    except sqlite3.Error:
        return None
    finally:
        if own:
            conn.close()


def import_parsed_archive(
    store: Store,
    path: Optional[Union[str, Path]],
    parser: Any,
    archive: Optional[Dict[str, Any]] = None,
    *,
    config: Optional[Dict[str, Any]] = None,
    file_hash: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
    commit: bool = True,
    update_baseline: bool = True,
) -> Dict[str, Any]:
    """Записать уже разобранный архив в БД (без повторного чтения ZIP).

    ``conn`` — готовое соединение для пакетной записи (не открывается и не
    закрывается); ``commit=False`` — не коммитить сразу (пакетный коммит
    вызывает вызывающий код); ``file_hash`` — уже посчитанный sha256 файла
    (иначе считается здесь).

    После записи уровней обновляется кэш baseline ВЭУ (``update_baselines``)
    в том же соединении и с тем же ``commit``; ошибка baseline не откатывает
    запись и возвращается в ``baseline_error``. ``update_baseline=False`` —
    отложить пересчёт (пакетный импорт вызывает его один раз на ВЭУ).
    """
    meta = record_metadata(parser, archive)
    if not meta['wtg_id'] or not meta['record_number'] or not meta['recorded_at']:
        return {
            'inserted': False,
            'record_id': None,
            **meta,
            'levels': [],
            'error': 'Не хватает ключевых полей записи (WTG, № записи или дата/время)',
        }

    source_path = str(path) if path else None
    if file_hash is None:
        file_hash = file_sha256(source_path)

    duplicate_id = _find_complete_duplicate(store, conn, meta, file_hash)
    if duplicate_id is not None:
        return {
            'inserted': False,
            'record_id': duplicate_id,
            **meta,
            'levels': [],
            'error': None,
            'baseline_error': None,
        }

    levels = extract_levels(parser, config=config)

    try:
        inserted, record_id = store.upsert_record(
            wtg_id=meta['wtg_id'],
            record_number=meta['record_number'],
            recorded_at=meta['recorded_at'],
            rpm=meta['rpm'],
            power_kw=meta['power_kw'],
            levels=levels,
            source_path=source_path,
            file_hash=file_hash,
            operating_mode=meta.get('operating_mode'),
            conn=conn,
            commit=commit,
        )
    except Exception as exc:  # noqa: BLE001 - ошибка БД не должна ронять разбор
        return {
            'inserted': False,
            'record_id': None,
            **meta,
            'levels': [],
            'error': str(exc),
        }

    baseline_error: Optional[str] = None
    if update_baseline:
        try:
            update_baselines(store, meta['wtg_id'], conn=conn, commit=commit)
        except Exception as exc:  # noqa: BLE001 - baseline не должен ронять импорт
            baseline_error = str(exc)

    return {
        'inserted': inserted,
        'record_id': record_id,
        **meta,
        'levels': [item.to_dict() for item in levels],
        'error': None,
        'baseline_error': baseline_error,
    }


def import_archive(
    store: Store,
    path: Union[str, Path],
    *,
    parser: Any = None,
    config: Optional[Dict[str, Any]] = None,
    update_baseline: bool = True,
) -> Dict[str, Any]:
    """Разобрать архив (если нужно) и записать запись в БД."""
    file_path = Path(path)
    if not file_path.exists():
        return {
            'inserted': False,
            'record_id': None,
            'wtg_id': None,
            'record_number': None,
            'recorded_at': None,
            'levels': [],
            'error': f'Файл не найден: {file_path}',
        }

    if parser is None:
        from parsers.rd2_parser import MultiSensorRD2Parser

        parser = MultiSensorRD2Parser(str(file_path))
        if not parser.parse():
            return {
                'inserted': False,
                'record_id': None,
                'wtg_id': None,
                'record_number': None,
                'recorded_at': None,
                'levels': [],
                'error': f'Не удалось разобрать архив: {file_path.name}',
            }

    return import_parsed_archive(
        store, file_path, parser, archive=None, config=config,
        file_hash=file_sha256(file_path), update_baseline=update_baseline,
    )


def import_paths(
    store: Store,
    paths: Sequence[Union[str, Path]],
    *,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Пакетный импорт путей: ``added``, ``skipped``, ``errors``, ``records``.

    Baseline пересчитывается один раз на затронутую ВЭУ после пакета
    (а не на каждую запись).
    """
    summary: Dict[str, Any] = {
        'added': 0, 'skipped': 0, 'errors': 0, 'records': [], 'sources': [],
        'baseline_error': None,
    }
    touched_wtg: List[str] = []
    for path in paths:
        result = import_archive(store, path, config=config, update_baseline=False)
        summary['sources'].append({'path': str(path), 'result': result})
        if result.get('error'):
            summary['errors'] += 1
        elif result.get('inserted'):
            summary['added'] += 1
        else:
            summary['skipped'] += 1
        if result.get('record_id') is not None or result.get('error'):
            summary['records'].append(result)
        wtg = result.get('wtg_id')
        if wtg and not result.get('error') and wtg not in touched_wtg:
            touched_wtg.append(str(wtg))
    for wtg in touched_wtg:
        try:
            update_baselines(store, wtg)
        except Exception as exc:  # noqa: BLE001 - baseline не должен ронять импорт
            summary['baseline_error'] = str(exc)
    return summary


__all__ = [
    'VELOCITY_CHANNELS',
    'SENSOR_IDS',
    'extract_levels',
    'record_metadata',
    'file_sha256',
    'import_parsed_archive',
    'import_archive',
    'import_paths',
]
