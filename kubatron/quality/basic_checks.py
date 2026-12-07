# -*- coding: utf-8 -*-
"""
Базовые проверки §2.1: «форма документа» до любой физики.

Здесь проверяется сам файл: индексы, шаг времени, длина массива,
NaN/Inf, клиппинг, мёртвый канал, постоянство идентификаторов устройства
и наличие RPM. Эти проверки не ставят диагнозов — они только отделяют
пригодные данные от шума и повреждений.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional

import numpy as np

from .gates import (
    GateCode,
    GateResult,
    GateScope,
    Severity,
    fired,
    not_evaluated,
    passed,
)

if TYPE_CHECKING:  # pragma: no cover - только для типов
    from ..parsers.channel_data import ChannelData, RecordData


def _channel_label(channel: 'ChannelData') -> str:
    """Значение канала в виде строки (LOW_W/HIGH_W/FILTER_W)."""
    return channel.channel.value if channel.channel else ''


def _channel_scope(channel: 'ChannelData') -> GateScope:
    """Область действия проверки одного канала."""
    return GateScope.CHANNEL


def check_channel_basics(
    channel: 'ChannelData',
    config: Dict[str, Any],
) -> List[GateResult]:
    """Выполнить базовые проверки одного канала."""
    results: List[GateResult] = []

    sensor_id = channel.sensor_id
    channel_name = _channel_label(channel)
    label = channel.archive_member or channel.source

    values = np.asarray(channel.values, dtype=float)
    n = int(values.size)

    # --- NON_FINITE -----------------------------------------------------
    if n == 0:
        results.append(not_evaluated(
            GateCode.NON_FINITE,
            f'{label}: канал пуст, проверять нечего',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))
    else:
        finite = np.isfinite(values)
        if not bool(finite.all()):
            bad = int((~finite).sum())
            results.append(fired(
                GateCode.NON_FINITE,
                Severity.BLOCK,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
                reason=f'{label}: {bad} нечисловых отсчётов (NaN/Inf)',
                measured={'bad_samples': bad, 'n': n},
                expected={'bad_samples': 0},
                impact=('канал непригоден для любого анализа',),
            ))
        else:
            results.append(passed(
                GateCode.NON_FINITE,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
            ))

    # --- CLIPPING_ABSOLUTE ---------------------------------------------
    clipping_cfg = config.get('clipping_g', {})
    limit = clipping_cfg.get(channel_name)
    if n == 0 or limit is None:
        results.append(not_evaluated(
            GateCode.CLIPPING_ABSOLUTE,
            f'{label}: нет данных или порога для канала {channel_name or "?"}',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
            expected={'max_abs_g': limit} if limit is not None else {},
        ))
    else:
        max_abs = float(np.max(np.abs(values)))
        if max_abs > float(limit):
            results.append(fired(
                GateCode.CLIPPING_ABSOLUTE,
                Severity.BLOCK,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
                reason=f'{label}: клиппинг, |x|max={max_abs:.3f} g',
                measured={'max_abs_g': round(max_abs, 6), 'unit_assumed': 'g'},
                expected={'max_abs_g_lt': limit},
                impact=('амплитуды недостоверны, канал запрещён',),
            ))
        else:
            results.append(passed(
                GateCode.CLIPPING_ABSOLUTE,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
            ))

    # --- CLIPPING_PLATEAU ----------------------------------------------
    plateau_cfg = config.get('plateau', {})
    fraction_of_max = float(plateau_cfg.get('fraction_of_max', 0.99))
    max_fraction = float(plateau_cfg.get('max_fraction', 0.01))
    if n == 0:
        results.append(not_evaluated(
            GateCode.CLIPPING_PLATEAU,
            f'{label}: канал пуст',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))
    else:
        max_abs = float(np.max(np.abs(values)))
        if max_abs <= 0:
            plateau_fraction = 0.0
            repeat_fraction = 0.0
        else:
            plateau_fraction = float(np.mean(np.abs(values) >= fraction_of_max * max_abs))
            if n > 1:
                repeat_fraction = float(np.mean(np.diff(values) == 0))
            else:
                repeat_fraction = 0.0

        if plateau_fraction > max_fraction or repeat_fraction > max_fraction:
            results.append(fired(
                GateCode.CLIPPING_PLATEAU,
                Severity.WARNING,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
                reason=f'{label}: возможен клиппинг по «плато»',
                measured={
                    'plateau_fraction': round(plateau_fraction, 6),
                    'repeat_fraction': round(repeat_fraction, 6),
                },
                expected={'max_fraction': max_fraction},
                impact=('амплитуды могут быть занижены',),
            ))
        else:
            results.append(passed(
                GateCode.CLIPPING_PLATEAU,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
            ))

    # --- RMS_TOO_LOW ----------------------------------------------------
    rms_min = float(config.get('rms_min_g', 0.001))
    rms = channel.rms
    if n == 0 or rms <= rms_min:
        results.append(fired(
            GateCode.RMS_TOO_LOW,
            Severity.WARNING,
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
            reason=f'{label}: RMS={rms:.6f} g — канал, вероятно, мёртв',
            measured={'rms_g': round(rms, 6)},
            expected={'rms_g_gt': rms_min},
            impact=('канал не даёт полезного сигнала',),
        ))
    else:
        results.append(passed(
            GateCode.RMS_TOO_LOW,
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))

    # --- LENGTH_MISMATCH ------------------------------------------------
    length_tol = int(config.get('tolerances', {}).get('length_samples', 1))
    declared_n = channel.declared_n
    if declared_n is None:
        results.append(not_evaluated(
            GateCode.LENGTH_MISMATCH,
            f'{label}: в шапке нет числа отсчётов',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))
    elif abs(channel.n - declared_n) > length_tol:
        results.append(fired(
            GateCode.LENGTH_MISMATCH,
            Severity.WARNING,
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
            reason=f'{label}: прочитано {channel.n} из {declared_n} отсчётов',
            measured={'n': channel.n, 'declared_n': declared_n},
            expected={'delta_le': length_tol},
            impact=('файл обрезан или дописан; df пересчитан по факту',),
        ))
    else:
        results.append(passed(
            GateCode.LENGTH_MISMATCH,
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))

    # --- DURATION_MISMATCH ----------------------------------------------
    duration_tol = float(config.get('tolerances', {}).get('duration_s', 0.001))
    declared_duration = channel.header.get('record_length')
    if declared_n is None or channel.fs <= 0 or declared_duration in (None, ''):
        results.append(not_evaluated(
            GateCode.DURATION_MISMATCH,
            f'{label}: недостаточно полей шапки для сверки длительности',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))
    else:
        try:
            declared_duration = float(declared_duration)
        except (TypeError, ValueError):
            declared_duration = None

        if declared_duration is None:
            results.append(not_evaluated(
                GateCode.DURATION_MISMATCH,
                f'{label}: длительность в шапке не число',
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
            ))
        else:
            actual_duration = declared_n / channel.fs
            delta = abs(actual_duration - declared_duration)
            if delta >= duration_tol:
                results.append(fired(
                    GateCode.DURATION_MISMATCH,
                    Severity.WARNING,
                    scope=_channel_scope(channel),
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason=f'{label}: N/Fs={actual_duration:.6f} с, в шапке {declared_duration:.6f} с',
                    measured={'duration_calc_s': round(actual_duration, 6)},
                    expected={'duration_header_s': declared_duration, 'delta_lt_s': duration_tol},
                    impact=('шапка противоречит данным; доверять фактическому массиву',),
                ))
            else:
                results.append(passed(
                    GateCode.DURATION_MISMATCH,
                    scope=_channel_scope(channel),
                    sensor_id=sensor_id,
                    channel=channel_name,
                ))

    # --- IDX_GAP --------------------------------------------------------
    idx = np.asarray(channel.idx)
    if idx.size < 2:
        results.append(not_evaluated(
            GateCode.IDX_GAP,
            f'{label}: слишком мало строк для проверки idx',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))
    else:
        diffs = np.diff(idx)
        gaps = int(np.count_nonzero(diffs != 1))
        if gaps:
            results.append(fired(
                GateCode.IDX_GAP,
                Severity.WARNING,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
                reason=f'{label}: {gaps} разрыв(ов) в последовательности idx',
                measured={'gaps': gaps},
                expected={'gaps': 0},
                impact=('возможны ложные гармоники; в тренды не включать',),
            ))
        else:
            results.append(passed(
                GateCode.IDX_GAP,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
            ))

    # --- TIME_STEP_MISMATCH ---------------------------------------------
    timestamps = np.asarray(channel.timestamps, dtype=float)
    t_step_pct = float(config.get('tolerances', {}).get('t_step_pct', 0.1))
    if timestamps.size < 2 or channel.fs <= 0 or not np.isfinite(timestamps).all():
        results.append(not_evaluated(
            GateCode.TIME_STEP_MISMATCH,
            f'{label}: временная ось отсутствует или содержит NaN',
            scope=_channel_scope(channel),
            sensor_id=sensor_id,
            channel=channel_name,
        ))
    else:
        expected_dt = 1.0 / channel.fs
        diffs = np.diff(timestamps)
        max_error = float(np.max(np.abs(diffs - expected_dt))) / expected_dt * 100.0
        if max_error > t_step_pct:
            results.append(fired(
                GateCode.TIME_STEP_MISMATCH,
                Severity.WARNING,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
                reason=f'{label}: шаг t_s отклоняется на {max_error:.3f} %',
                measured={'max_error_pct': round(max_error, 6)},
                expected={'max_error_pct_le': t_step_pct},
                impact=('временная ось ненадёжна',),
            ))
        else:
            results.append(passed(
                GateCode.TIME_STEP_MISMATCH,
                scope=_channel_scope(channel),
                sensor_id=sensor_id,
                channel=channel_name,
            ))

    return results


def check_record_basics(
    record: 'RecordData',
    config: Dict[str, Any],
) -> List[GateResult]:
    """Выполнить базовые проверки уровня записи."""
    results: List[GateResult] = []

    # --- RPM_MISSING ----------------------------------------------------
    rpms = [channel.rpm for channel in record.channels if channel.rpm is not None]
    if not rpms:
        results.append(fired(
            GateCode.RPM_MISSING,
            Severity.WARNING,
            scope=GateScope.RECORD,
            reason='Generator Speed отсутствует во всех каналах записи',
            expected={'generator_speed_rpm_gt': 0},
            impact=('частотные выводы, зависящие от RPM, запрещены',),
        ))
    elif not any(rpm > 0 for rpm in rpms):
        results.append(fired(
            GateCode.RPM_MISSING,
            Severity.WARNING,
            scope=GateScope.RECORD,
            reason=f'Generator Speed = {rpms[0]:g} — вращения нет',
            measured={'generator_speed_rpm': rpms[0]},
            expected={'generator_speed_rpm_gt': 0},
            impact=('частотные выводы, зависящие от RPM, запрещены',),
        ))
    else:
        results.append(passed(GateCode.RPM_MISSING, scope=GateScope.RECORD))

    # --- DEVICE_ID_INCONSISTENT ----------------------------------------
    keys = {
        'device_serial': 'Serial Number',
        'mac_address': 'MAC',
        'layout_version': 'Layout Version',
        'config_number': 'Number of Configuration',
    }
    inconsistencies: Dict[str, Dict[str, Any]] = {}
    evaluated = False

    for key, title in keys.items():
        values = {
            channel.header.get(key)
            for channel in record.channels
            if channel.header.get(key) not in (None, '')
        }
        if len(values) > 1:
            inconsistencies[key] = sorted(str(value) for value in values)

    if len(record.channels) >= 2:
        evaluated = True

    if inconsistencies:
        results.append(fired(
            GateCode.DEVICE_ID_INCONSISTENT,
            Severity.WARNING,
            scope=GateScope.RECORD,
            reason='Идентификаторы устройства различаются внутри записи',
            measured=inconsistencies,
            expected={'device_id': 'одинаковый во всех файлах записи'},
            impact=('файлы могут быть от разных устройств/конфигураций',),
        ))
    elif evaluated:
        results.append(passed(GateCode.DEVICE_ID_INCONSISTENT, scope=GateScope.RECORD))
    else:
        results.append(not_evaluated(
            GateCode.DEVICE_ID_INCONSISTENT,
            'В записи меньше двух каналов — сверять нечего',
            scope=GateScope.RECORD,
        ))

    return results


def first_header_value(record: 'RecordData', key: str) -> Optional[Any]:
    """Взять значение поля шапки из первого канала, где оно есть."""
    for channel in record.channels:
        value = channel.header.get(key)
        if value not in (None, ''):
            return value
    return None
