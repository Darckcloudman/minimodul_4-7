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
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np

from ..analysis.analysis_stat_spectrum import velocity_rms
from ..parsers.header_parser import parse_datetime
from .scales import zone_for_velocity
from .store import SensorLevel, Store

# Каналы, по которым считается виброскорость: (имя, ключ значений, ключ Fs).
# LOW сюда не входит: его полоса ниже 10 Гц.
VELOCITY_CHANNELS = (
    ('HIGH', 'high_freq', 'high_freq_fs'),
    ('FILTER', 'acceleration', 'acceleration_fs'),
)

SENSOR_IDS = tuple(range(1, 9))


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


def extract_levels(parser: Any, config: Optional[Dict[str, Any]] = None) -> List[SensorLevel]:
    """
    Извлечь виброскорость и зону по датчикам 01–08 из разобранного архива.

    ``parser`` — объект с ``get_sensor_data(sensor_id)`` (MultiSensorRD2Parser).
    """
    levels: List[SensorLevel] = []
    for sensor_id in SENSOR_IDS:
        data = None
        if parser is not None and hasattr(parser, 'get_sensor_data'):
            try:
                data = parser.get_sensor_data(sensor_id) or {}
            except Exception:
                data = {}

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
            levels.append(SensorLevel(
                sensor_id=sensor_id,
                zone='NOT_COMPUTED',
                velocity_mm_s=None,
                source_channel=None,
                status='NOT_COMPUTED',
            ))
        else:
            levels.append(SensorLevel(
                sensor_id=sensor_id,
                zone=zone_for_velocity(best_value, config=config),
                velocity_mm_s=best_value,
                source_channel=best_channel,
                status='OK',
            ))
    return levels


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

    return {
        'wtg_id': wtg_id or None,
        'record_number': number or None,
        'recorded_at': recorded_at,
        'rpm': _as_float(metrics.get('generator_speed_rpm')),
        'power_kw': _as_float(metrics.get('power_kw')),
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


def import_parsed_archive(
    store: Store,
    path: Optional[Union[str, Path]],
    parser: Any,
    archive: Optional[Dict[str, Any]] = None,
    *,
    config: Optional[Dict[str, Any]] = None,
    file_hash: Optional[str] = None,
) -> Dict[str, Any]:
    """Записать уже разобранный архив в БД (без повторного чтения ZIP)."""
    meta = record_metadata(parser, archive)
    if not meta['wtg_id'] or not meta['record_number'] or not meta['recorded_at']:
        return {
            'inserted': False,
            'record_id': None,
            **meta,
            'levels': [],
            'error': 'Не хватает ключевых полей записи (WTG, № записи или дата/время)',
        }

    levels = extract_levels(parser, config=config)
    source_path = str(path) if path else None
    if file_hash is None:
        file_hash = file_sha256(source_path)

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
        )
    except Exception as exc:  # noqa: BLE001 - ошибка БД не должна ронять разбор
        return {
            'inserted': False,
            'record_id': None,
            **meta,
            'levels': [],
            'error': str(exc),
        }

    return {
        'inserted': inserted,
        'record_id': record_id,
        **meta,
        'levels': [item.to_dict() for item in levels],
        'error': None,
    }


def import_archive(
    store: Store,
    path: Union[str, Path],
    *,
    parser: Any = None,
    config: Optional[Dict[str, Any]] = None,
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
        file_hash=file_sha256(file_path),
    )


def import_paths(
    store: Store,
    paths: Sequence[Union[str, Path]],
    *,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Пакетный импорт путей: ``added``, ``skipped``, ``errors``, ``records``."""
    summary: Dict[str, Any] = {
        'added': 0, 'skipped': 0, 'errors': 0, 'records': [], 'sources': [],
    }
    for path in paths:
        result = import_archive(store, path, config=config)
        summary['sources'].append({'path': str(path), 'result': result})
        if result.get('error'):
            summary['errors'] += 1
        elif result.get('inserted'):
            summary['added'] += 1
        else:
            summary['skipped'] += 1
        if result.get('record_id') is not None or result.get('error'):
            summary['records'].append(result)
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
