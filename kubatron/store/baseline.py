# -*- coding: utf-8 -*-
"""
M6. Baseline по парку: робастная норма ВЭУ и z-score (окно 8 недель).

Метрика v1 — виброскорость датчика 01–08 (``sensor_levels.velocity_mm_s``,
10–1000 Гц, мм/с). Референсные записи: только ``WORKING`` (M4), окно
``window_weeks`` недель до опорной записи включительно, RPM ±
``rpm_tolerance_pct`` %, мощность ± ``power_tolerance_pct`` % (если у
опорной записи мощность есть). Оцениваемая запись в референс не входит
(leave-one-out).

z = (x − median) / (mad_scale · MAD); MAD == 0 → z = 0 при x == median,
иначе ``None`` (честный отказ). При n < ``min_records`` — ``None``.
Выброс парка (``FLEET_OUTLIER``): |z| ≥ ``z_threshold`` по ≥ ``min_metrics``
датчикам.

Все числа — в ``config/baseline.json`` (путь переопределяется
``KUBATRON_BASELINE_CONFIG``); в коде констант нет.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np

from .store import Store

SENSOR_IDS = tuple(range(1, 9))

_RECORDED_AT_FORMATS = (
    '%Y-%m-%d %H:%M:%S',
    '%Y-%m-%d %H:%M',
    '%Y-%m-%dT%H:%M:%S',
    '%d.%m.%Y %H:%M:%S',
    '%d.%m.%Y %H:%M',
    '%Y-%m-%d',
)


class BaselineConfigError(RuntimeError):
    """Конфигурация baseline отсутствует или неполная."""


@dataclass(frozen=True)
class BaselineConfig:
    """Параметры baseline из ``config/baseline.json``."""

    window_weeks: float
    rpm_tolerance_pct: float
    power_tolerance_pct: float
    min_records: int
    z_threshold: float
    min_metrics: int
    mad_scale: float
    p_low: float
    p_high: float
    metric: str = 'velocity_mm_s'
    channel: str = 'ANY'
    operating_mode: str = 'WORKING'

    @property
    def window_days(self) -> float:
        """Окно в сутках."""
        return float(self.window_weeks) * 7.0


def find_baseline_config_path(explicit: Optional[Path] = None) -> Path:
    """
    Найти ``baseline.json``.

    Порядок поиска:
    1. явный путь;
    2. переменная окружения ``KUBATRON_BASELINE_CONFIG``;
    3. ``<repo>/config/baseline.json``;
    4. ``<package>/config/baseline.json`` (упакованная сборка).
    """
    if explicit is not None:
        return Path(explicit)

    env_path = os.environ.get('KUBATRON_BASELINE_CONFIG')
    if env_path:
        return Path(env_path)

    repo_candidate = Path(__file__).resolve().parents[2] / 'config' / 'baseline.json'
    if repo_candidate.exists():
        return repo_candidate

    package_candidate = Path(__file__).resolve().parents[1] / 'config' / 'baseline.json'
    if package_candidate.exists():
        return package_candidate

    raise BaselineConfigError(
        'Не найден config/baseline.json. '
        'Задайте путь через KUBATRON_BASELINE_CONFIG.'
    )


_REQUIRED_KEYS = (
    'window_weeks', 'rpm_tolerance_pct', 'power_tolerance_pct',
    'min_records', 'z_threshold', 'min_metrics', 'mad_scale',
    'p_low', 'p_high',
)


@lru_cache(maxsize=8)
def _load_cached(path_str: str) -> BaselineConfig:
    path = Path(path_str)
    try:
        with path.open('r', encoding='utf-8') as handle:
            data = json.load(handle)
    except OSError as exc:
        raise BaselineConfigError(f'{path}: не удалось прочитать файл: {exc}') from exc
    if not isinstance(data, dict):
        raise BaselineConfigError(f'{path}: ожидался JSON-объект')

    missing = [key for key in _REQUIRED_KEYS if key not in data]
    if missing:
        raise BaselineConfigError(
            f'{path}: отсутствуют обязательные ключи: {", ".join(missing)}'
        )

    try:
        config = BaselineConfig(
            window_weeks=float(data['window_weeks']),
            rpm_tolerance_pct=float(data['rpm_tolerance_pct']),
            power_tolerance_pct=float(data['power_tolerance_pct']),
            min_records=int(data['min_records']),
            z_threshold=float(data['z_threshold']),
            min_metrics=int(data['min_metrics']),
            mad_scale=float(data['mad_scale']),
            p_low=float(data['p_low']),
            p_high=float(data['p_high']),
            metric=str(data.get('metric', 'velocity_mm_s')),
            channel=str(data.get('channel', 'ANY')),
            operating_mode=str(data.get('operating_mode', 'WORKING')).upper(),
        )
    except (TypeError, ValueError) as exc:
        raise BaselineConfigError(f'{path}: некорректное значение: {exc}') from exc

    if config.window_weeks <= 0:
        raise BaselineConfigError(f'{path}: window_weeks должно быть > 0')
    if config.rpm_tolerance_pct < 0 or config.power_tolerance_pct < 0:
        raise BaselineConfigError(f'{path}: допуски не могут быть отрицательными')
    if config.min_records < 1 or config.min_metrics < 1:
        raise BaselineConfigError(f'{path}: min_records и min_metrics должны быть >= 1')
    if config.mad_scale <= 0:
        raise BaselineConfigError(f'{path}: mad_scale должно быть > 0')
    if not (0.0 <= config.p_low < config.p_high <= 100.0):
        raise BaselineConfigError(f'{path}: нужно 0 <= p_low < p_high <= 100')
    if config.z_threshold <= 0:
        raise BaselineConfigError(f'{path}: z_threshold должно быть > 0')
    return config


def load_baseline_config(path: Optional[Path] = None) -> BaselineConfig:
    """Загрузить и провалидировать конфиг baseline (кэшируется по пути)."""
    return _load_cached(str(find_baseline_config_path(path)))


def reload_baseline_config() -> None:
    """Сбросить кэш — полезно в тестах при подмене конфига."""
    _load_cached.cache_clear()


# ----------------------------------------------------------------------
# Робастная статистика и z-score
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class RobustStats:
    """Робастная сводка ряда: медиана, MAD, перцентили, число значений."""

    median: Optional[float] = None
    mad: Optional[float] = None
    p05: Optional[float] = None
    p95: Optional[float] = None
    n: int = 0


def _as_float(value: Any) -> Optional[float]:
    if value is None or value == '':
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _parse_recorded_at(value: Any) -> Optional[datetime]:
    """Разобрать дату/время записи (ISO или ДД.ММ.ГГГГ)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for fmt in _RECORDED_AT_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def robust_stats(values: Sequence[Any],
                 config: Optional[BaselineConfig] = None) -> RobustStats:
    """Медиана, MAD, p05/p95 и число конечных значений ряда."""
    cfg = config if config is not None else load_baseline_config()
    clean = [float(value) for value in values
             if _as_float(value) is not None]
    if not clean:
        return RobustStats()
    arr = np.asarray(clean, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    p05, p95 = np.percentile(arr, [cfg.p_low, cfg.p_high])
    return RobustStats(
        median=median,
        mad=mad,
        p05=float(p05),
        p95=float(p95),
        n=int(arr.size),
    )


def z_score(value: Any, stats: RobustStats,
            config: Optional[BaselineConfig] = None) -> Optional[float]:
    """Робастный z-score: ``(x − median) / (mad_scale · MAD)``.

    Возвращает ``None``, если значения нет, записей меньше ``min_records``
    или разброс нулевой, а значение отличается от медианы (честный отказ,
    без деления на ноль и без «бесконечных» z).
    """
    cfg = config if config is not None else load_baseline_config()
    x = _as_float(value)
    if x is None or stats.n < cfg.min_records or stats.median is None:
        return None
    if stats.mad is None:
        return None
    scale = float(cfg.mad_scale) * float(stats.mad)
    if scale <= 0.0:
        return 0.0 if x == stats.median else None
    return (x - float(stats.median)) / scale


# ----------------------------------------------------------------------
# Отбор референсных записей
# ----------------------------------------------------------------------

def _velocity_from_level(level: Any) -> Optional[float]:
    """Виброскорость из значения уровня: число, ``(velocity, zone)`` или dict."""
    if level is None:
        return None
    if isinstance(level, (tuple, list)):
        level = level[0] if level else None
    elif isinstance(level, Mapping):
        level = level.get('velocity_mm_s')
    return _as_float(level)


def filter_reference_records(
    records: Sequence[Mapping[str, Any]],
    reference: Mapping[str, Any],
    config: Optional[BaselineConfig] = None,
) -> List[Mapping[str, Any]]:
    """
    Отобрать референсные записи для опорной записи ``reference``.

    Условия: та же ВЭУ, режим ``operating_mode`` (WORKING), окно
    ``window_weeks`` недель до опорной записи включительно, RPM в пределах
    ``rpm_tolerance_pct`` %, мощность в пределах ``power_tolerance_pct`` %
    (если у опорной записи мощность есть; записи без мощности при этом не
    проходят). Сама опорная запись исключается (leave-one-out).

    Если у опорной записи нет RPM или даты — референс пуст (честный отказ).
    """
    cfg = config if config is not None else load_baseline_config()
    ref_dt = _parse_recorded_at(reference.get('recorded_at'))
    if ref_dt is None:
        return []
    ref_rpm = _as_float(reference.get('rpm'))
    if ref_rpm is None:
        return []
    ref_power = _as_float(reference.get('power_kw'))
    ref_id = reference.get('id')
    ref_wtg = reference.get('wtg_id')
    window_start = ref_dt - timedelta(days=cfg.window_days)
    rpm_tol = abs(ref_rpm) * float(cfg.rpm_tolerance_pct) / 100.0
    power_tol = (abs(ref_power) * float(cfg.power_tolerance_pct) / 100.0
                 if ref_power is not None else None)

    selected: List[Mapping[str, Any]] = []
    for item in records:
        if ref_id is not None and item.get('id') == ref_id:
            continue
        if ref_wtg is not None and str(item.get('wtg_id') or ref_wtg) != str(ref_wtg):
            continue
        if str(item.get('operating_mode') or '').upper() != cfg.operating_mode:
            continue
        dt = _parse_recorded_at(item.get('recorded_at'))
        if dt is None or dt < window_start or dt > ref_dt:
            continue
        rpm = _as_float(item.get('rpm'))
        if rpm is None or abs(rpm - ref_rpm) > rpm_tol + 1e-9:
            continue
        if power_tol is not None:
            power = _as_float(item.get('power_kw'))
            if power is None or abs(power - ref_power) > power_tol + 1e-9:
                continue
        selected.append(item)
    return selected


# ----------------------------------------------------------------------
# Чтение БД
# ----------------------------------------------------------------------

def _load_records(conn: sqlite3.Connection,
                  wtg_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Записи (все или одной ВЭУ) в хронологическом порядке."""
    sql = ('SELECT id, wtg_id, recorded_at, rpm, power_kw, operating_mode '
           'FROM records')
    params: tuple = ()
    if wtg_id is None:
        sql += ' ORDER BY wtg_id, recorded_at, id'
    else:
        sql += ' WHERE wtg_id = ? ORDER BY recorded_at, id'
        params = (str(wtg_id),)
    rows = conn.execute(sql, params).fetchall()
    return [
        {
            'id': int(row['id']),
            'wtg_id': str(row['wtg_id']),
            'recorded_at': str(row['recorded_at']),
            'rpm': _as_float(row['rpm']),
            'power_kw': _as_float(row['power_kw']),
            'operating_mode': str(row['operating_mode'] or 'UNKNOWN'),
        }
        for row in rows
    ]


def _load_levels(conn: sqlite3.Connection,
                 wtg_id: Optional[str] = None
                 ) -> Dict[int, Dict[int, Optional[float]]]:
    """Виброскорости: ``record_id → {sensor_id: velocity_mm_s}``."""
    if wtg_id is None:
        rows = conn.execute(
            'SELECT record_id, sensor_id, velocity_mm_s FROM sensor_levels'
        ).fetchall()
    else:
        rows = conn.execute(
            'SELECT sl.record_id, sl.sensor_id, sl.velocity_mm_s '
            'FROM sensor_levels sl JOIN records r ON r.id = sl.record_id '
            'WHERE r.wtg_id = ?', (str(wtg_id),)
        ).fetchall()
    grouped: Dict[int, Dict[int, Optional[float]]] = {}
    for row in rows:
        grouped.setdefault(int(row['record_id']), {})[int(row['sensor_id'])] = (
            _as_float(row['velocity_mm_s'])
        )
    return grouped


def _last_reference(records: Sequence[Mapping[str, Any]],
                    config: BaselineConfig) -> Optional[Mapping[str, Any]]:
    """Последняя запись ВЭУ в режиме ``operating_mode`` (по дате и id)."""
    candidates = [
        item for item in records
        if str(item.get('operating_mode') or '').upper() == config.operating_mode
        and _parse_recorded_at(item.get('recorded_at')) is not None
        and _as_float(item.get('rpm')) is not None
    ]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (_parse_recorded_at(item.get('recorded_at')),
                          int(item.get('id') or 0)),
    )


# ----------------------------------------------------------------------
# Расчёт baseline (одна строка кэша / оценка записи)
# ----------------------------------------------------------------------

@dataclass(frozen=True)
class BaselineRow:
    """Строка кэша ``baselines`` для одного датчика ВЭУ."""

    wtg_id: str
    sensor_id: int
    channel: str
    metric: str
    window_weeks: float
    median: float
    mad: float
    p05: float
    p95: float
    n_records: int


@dataclass(frozen=True)
class SensorEvaluation:
    """Оценка одного датчика: значение, z-score и причина отказа."""

    sensor_id: int
    velocity_mm_s: Optional[float] = None
    z: Optional[float] = None
    median: Optional[float] = None
    mad: Optional[float] = None
    n_records: int = 0
    reason: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'sensor_id': int(self.sensor_id),
            'velocity_mm_s': self.velocity_mm_s,
            'z': self.z,
            'median': self.median,
            'mad': self.mad,
            'n_records': int(self.n_records),
            'reason': self.reason,
        }


@dataclass
class RecordEvaluation:
    """Результат оценки записи относительно baseline своей ВЭУ."""

    record_id: int
    wtg_id: str
    recorded_at: Optional[str]
    operating_mode: str
    sensors: List[SensorEvaluation] = field(default_factory=list)
    fleet_outlier: bool = False
    outlier_sensors: List[int] = field(default_factory=list)
    reason: Optional[str] = None

    @property
    def max_abs_z(self) -> Optional[float]:
        """Максимальный |z| по датчикам (``None``, если z нет)."""
        values = [abs(item.z) for item in self.sensors if item.z is not None]
        return max(values) if values else None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'record_id': int(self.record_id),
            'wtg_id': self.wtg_id,
            'recorded_at': self.recorded_at,
            'operating_mode': self.operating_mode,
            'fleet_outlier': bool(self.fleet_outlier),
            'outlier_sensors': list(self.outlier_sensors),
            'max_abs_z': self.max_abs_z,
            'reason': self.reason,
            'sensors': [item.to_dict() for item in self.sensors],
        }


def evaluate_record_rows(
    records: Sequence[Mapping[str, Any]],
    levels_by_record: Mapping[int, Any],
    record: Mapping[str, Any],
    config: Optional[BaselineConfig] = None,
) -> RecordEvaluation:
    """
    Оценить запись по уже загруженным данным ВЭУ (без обращения к БД).

    Args:
        records: все записи ВЭУ (dict с ``id``, ``wtg_id``, ``recorded_at``,
            ``rpm``, ``power_kw``, ``operating_mode``).
        levels_by_record: ``record_id → {sensor_id: velocity | (velocity, zone)}``.
        record: оцениваемая запись (из ``records``).
        config: параметры baseline; по умолчанию ``config/baseline.json``.
    """
    cfg = config if config is not None else load_baseline_config()
    record_id = int(record.get('id') or 0)
    wtg_id = str(record.get('wtg_id') or '')
    recorded_at = (str(record['recorded_at'])
                   if record.get('recorded_at') is not None else None)
    mode = str(record.get('operating_mode') or 'UNKNOWN').upper()
    levels = levels_by_record.get(record_id, {}) or {}

    def _sensor_value(sid: int) -> Optional[float]:
        return _velocity_from_level(levels.get(sid))

    evaluation = RecordEvaluation(
        record_id=record_id,
        wtg_id=wtg_id,
        recorded_at=recorded_at,
        operating_mode=mode,
    )

    if mode != cfg.operating_mode:
        reason = f'режим {mode} — baseline не применяется'
        evaluation.reason = reason
        evaluation.sensors = [
            SensorEvaluation(sensor_id=sid, velocity_mm_s=_sensor_value(sid),
                             reason=reason)
            for sid in SENSOR_IDS
        ]
        return evaluation

    if _as_float(record.get('rpm')) is None:
        reason = 'RPM отсутствует — baseline не применяется'
        evaluation.reason = reason
        evaluation.sensors = [
            SensorEvaluation(sensor_id=sid, velocity_mm_s=_sensor_value(sid),
                             reason=reason)
            for sid in SENSOR_IDS
        ]
        return evaluation

    reference_records = filter_reference_records(records, record, cfg)
    sensors: List[SensorEvaluation] = []
    reasons: List[str] = []
    for sid in SENSOR_IDS:
        value = _sensor_value(sid)
        if value is None:
            reason = 'нет виброскорости датчика'
            reasons.append(reason)
            sensors.append(SensorEvaluation(sensor_id=sid, reason=reason))
            continue
        values = [
            _velocity_from_level(
                (levels_by_record.get(int(item['id']), {}) or {}).get(sid))
            for item in reference_records
        ]
        stats = robust_stats([v for v in values if v is not None], cfg)
        if stats.n < cfg.min_records:
            reason = f'мало записей в окне: {stats.n} < {cfg.min_records}'
            reasons.append(reason)
            sensors.append(SensorEvaluation(
                sensor_id=sid, velocity_mm_s=value,
                median=stats.median, mad=stats.mad,
                n_records=stats.n, reason=reason,
            ))
            continue
        z = z_score(value, stats, cfg)
        if z is None:
            reason = 'MAD=0 — z не определён'
            reasons.append(reason)
        sensors.append(SensorEvaluation(
            sensor_id=sid, velocity_mm_s=value, z=z,
            median=stats.median, mad=stats.mad,
            n_records=stats.n, reason=None if z is not None else reason,
        ))

    evaluation.sensors = sensors
    evaluation.outlier_sensors = [
        item.sensor_id for item in sensors
        if item.z is not None and abs(item.z) >= cfg.z_threshold
    ]
    evaluation.fleet_outlier = len(evaluation.outlier_sensors) >= cfg.min_metrics
    if not any(item.z is not None for item in sensors):
        evaluation.reason = reasons[0] if reasons else 'baseline не посчитан'
    return evaluation


def compute_baseline(
    store: Store,
    wtg_id: str,
    sensor_id: int,
    reference: Optional[Mapping[str, Any]] = None,
    *,
    config: Optional[BaselineConfig] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[BaselineRow]:
    """
    Посчитать baseline одного датчика ВЭУ.

    ``reference`` — опорная запись (dict с ``id``, ``recorded_at``, ``rpm``,
    ``power_kw``, ``operating_mode``); ``None`` — последняя ``WORKING``
    запись ВЭУ. Возвращает ``None``, если опоры нет, режим не рабочий, нет
    RPM или в окне меньше ``min_records`` записей.
    """
    cfg = config if config is not None else load_baseline_config()
    own = conn is None
    if own:
        conn = store.connect()
    try:
        store.ensure_schema(conn)
        records = _load_records(conn, wtg_id)
        levels = _load_levels(conn, wtg_id)
    finally:
        if own:
            conn.close()

    if reference is None:
        reference = _last_reference(records, cfg)
    if reference is None:
        return None
    if str(reference.get('operating_mode') or '').upper() != cfg.operating_mode:
        return None
    if _as_float(reference.get('rpm')) is None:
        return None

    ref_records = filter_reference_records(records, reference, cfg)
    values = [
        _velocity_from_level(
            (levels.get(int(item['id']), {}) or {}).get(int(sensor_id)))
        for item in ref_records
    ]
    stats = robust_stats([v for v in values if v is not None], cfg)
    if stats.n < cfg.min_records or stats.median is None or stats.mad is None:
        return None
    return BaselineRow(
        wtg_id=str(wtg_id),
        sensor_id=int(sensor_id),
        channel=cfg.channel,
        metric=cfg.metric,
        window_weeks=cfg.window_weeks,
        median=float(stats.median),
        mad=float(stats.mad),
        p05=float(stats.p05 if stats.p05 is not None else stats.median),
        p95=float(stats.p95 if stats.p95 is not None else stats.median),
        n_records=int(stats.n),
    )


def update_baselines(
    store: Store,
    wtg_id: Optional[str] = None,
    *,
    config: Optional[BaselineConfig] = None,
    conn: Optional[sqlite3.Connection] = None,
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Пересчитать и сохранить кэш ``baselines`` (идемпотентно).

    Опорная запись для кэша — последняя ``WORKING`` запись ВЭУ; при
    отсутствии опоры или ``min_records`` записей в окне строка датчика
    удаляется (кэш не должен врать). ``conn``/``commit`` — для пакетной
    записи: при ``commit=False`` изменения идут в текущую транзакцию через
    ``SAVEPOINT`` и не коммитятся.
    """
    cfg = config if config is not None else load_baseline_config()
    own = conn is None
    if own:
        conn = store.connect()
    savepoint = None if commit else 'kubatron_baseline'
    summary: Dict[str, Any] = {
        'turbines': 0, 'rows': 0, 'skipped': 0, 'removed': 0,
    }
    try:
        store.ensure_schema(conn)
        if savepoint:
            if not conn.in_transaction:
                conn.execute('BEGIN')
            conn.execute(f'SAVEPOINT {savepoint}')
        try:
            if wtg_id is None:
                wtg_rows = conn.execute(
                    'SELECT wtg_id FROM turbines ORDER BY wtg_id'
                ).fetchall()
                wtg_ids = [str(row['wtg_id']) for row in wtg_rows]
            else:
                wtg_ids = [str(wtg_id)]

            all_records = _load_records(conn, wtg_id)
            all_levels = _load_levels(conn, wtg_id)
            by_wtg: Dict[str, List[Dict[str, Any]]] = {}
            for item in all_records:
                by_wtg.setdefault(item['wtg_id'], []).append(item)

            now_text = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            for current in wtg_ids:
                records = by_wtg.get(current, [])
                reference = _last_reference(records, cfg)
                if reference is None:
                    summary['skipped'] += 1
                    continue
                summary['turbines'] += 1
                ref_records = filter_reference_records(records, reference, cfg)
                for sid in SENSOR_IDS:
                    values = [
                        _velocity_from_level(
                            (all_levels.get(int(item['id']), {}) or {}).get(sid))
                        for item in ref_records
                    ]
                    stats = robust_stats([v for v in values if v is not None], cfg)
                    key = (current, sid, cfg.channel, cfg.metric,
                           float(cfg.window_weeks))
                    if stats.n < cfg.min_records or stats.median is None \
                            or stats.mad is None:
                        cursor = conn.execute(
                            'DELETE FROM baselines WHERE wtg_id = ? '
                            'AND sensor_id = ? AND channel = ? AND metric = ? '
                            'AND window_weeks = ?', key)
                        if cursor.rowcount:
                            summary['removed'] += 1
                        continue
                    conn.execute(
                        'INSERT INTO baselines (wtg_id, sensor_id, channel, '
                        'metric, window_weeks, median, mad, p05, p95, '
                        'n_records, updated_at) '
                        'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) '
                        'ON CONFLICT(wtg_id, sensor_id, channel, metric, '
                        'window_weeks) DO UPDATE SET '
                        'median = excluded.median, mad = excluded.mad, '
                        'p05 = excluded.p05, p95 = excluded.p95, '
                        'n_records = excluded.n_records, '
                        'updated_at = excluded.updated_at',
                        (current, sid, cfg.channel, cfg.metric,
                         float(cfg.window_weeks), float(stats.median),
                         float(stats.mad),
                         float(stats.p05 if stats.p05 is not None else stats.median),
                         float(stats.p95 if stats.p95 is not None else stats.median),
                         int(stats.n), now_text),
                    )
                    summary['rows'] += 1
            if commit:
                conn.commit()
            elif savepoint:
                conn.execute(f'RELEASE SAVEPOINT {savepoint}')
        except sqlite3.Error:
            try:
                if commit:
                    conn.rollback()
                elif savepoint:
                    conn.execute(f'ROLLBACK TO SAVEPOINT {savepoint}')
                    conn.execute(f'RELEASE SAVEPOINT {savepoint}')
            except sqlite3.Error:
                pass
            raise
    finally:
        if own:
            conn.close()
    return summary


def evaluate_record(
    store: Store,
    record_id: int,
    *,
    config: Optional[BaselineConfig] = None,
) -> RecordEvaluation:
    """Оценить запись по baseline её ВЭУ (leave-one-out)."""
    cfg = config if config is not None else load_baseline_config()
    with store.connection() as conn:
        store.ensure_schema(conn)
        row = conn.execute(
            'SELECT id, wtg_id, recorded_at, rpm, power_kw, operating_mode '
            'FROM records WHERE id = ?', (int(record_id),)
        ).fetchone()
        if row is None:
            raise ValueError(f'Запись {record_id} не найдена')
        record = {
            'id': int(row['id']),
            'wtg_id': str(row['wtg_id']),
            'recorded_at': str(row['recorded_at']),
            'rpm': _as_float(row['rpm']),
            'power_kw': _as_float(row['power_kw']),
            'operating_mode': str(row['operating_mode'] or 'UNKNOWN'),
        }
        records = _load_records(conn, record['wtg_id'])
        levels = _load_levels(conn, record['wtg_id'])
    return evaluate_record_rows(records, levels, record, cfg)


def fleet_outliers(
    store: Store,
    *,
    latest_only: bool = True,
    wtg_id: Optional[str] = None,
    config: Optional[BaselineConfig] = None,
) -> List[RecordEvaluation]:
    """
    Найти записи-выбросы парка (``FLEET_OUTLIER``).

    ``latest_only=True`` — только последняя ``WORKING`` запись каждой ВЭУ
    (дёшево, для монитора); ``False`` — все ``WORKING`` записи (дорого на
    большой БД). ``wtg_id`` — ограничить одной ВЭУ.
    """
    cfg = config if config is not None else load_baseline_config()
    with store.connection() as conn:
        store.ensure_schema(conn)
        records = _load_records(conn, wtg_id)
        levels = _load_levels(conn, wtg_id)

    by_wtg: Dict[str, List[Dict[str, Any]]] = {}
    for item in records:
        by_wtg.setdefault(item['wtg_id'], []).append(item)

    found: List[RecordEvaluation] = []
    for current in sorted(by_wtg):
        items = by_wtg[current]
        if latest_only:
            reference = _last_reference(items, cfg)
            candidates = [reference] if reference is not None else []
        else:
            candidates = [
                item for item in items
                if str(item.get('operating_mode') or '').upper() == cfg.operating_mode
            ]
        for candidate in candidates:
            evaluation = evaluate_record_rows(items, levels, candidate, cfg)
            if evaluation.fleet_outlier:
                found.append(evaluation)
    found.sort(key=lambda item: (item.wtg_id, item.recorded_at or '',
                                 item.record_id))
    return found


__all__ = [
    'BaselineConfig',
    'BaselineConfigError',
    'BaselineRow',
    'RecordEvaluation',
    'RobustStats',
    'SensorEvaluation',
    'SENSOR_IDS',
    'compute_baseline',
    'evaluate_record',
    'evaluate_record_rows',
    'filter_reference_records',
    'find_baseline_config_path',
    'fleet_outliers',
    'load_baseline_config',
    'reload_baseline_config',
    'robust_stats',
    'update_baselines',
    'z_score',
]
