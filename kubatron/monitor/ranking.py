# -*- coding: utf-8 -*-
"""
Рейтинг состояния 57 ВЭУ для KUBATRON – Monitor.

Правила (ТЗ «KUBATRON – Monitor», раздел 2–3, уточнение v1.16.0):
- Monitor читает только БД. По каждой ВЭУ агрегируются ВСЕ её записи:
  для каждого датчика 01–08 считается среднее значение виброскорости
  по всем записям (мм/с) и зона ISO по этому среднему;
- общее вибросостояние ВЭУ = среднее арифметическое средних по датчикам
  01–08 (мм/с); именно оно задаёт длину/цвет шкалы и сортировку;
- худший датчик — датчик с максимальным средним значением;
- доля датчика (``shares``) = среднее датчика / сумма средних по 8 датчикам
  × 100 % — вклад датчика в общее вибрационное состояние ВЭУ;
- сортировка строго по убыванию общего вибросостояния: худшая ВЭУ сверху,
  лучшая — внизу, ВЭУ без записей — в конце;
- тренд общего состояния: хронологический ряд записей ВЭУ делится пополам,
  сравниваются средние уровни второй и первой половины: `up` (↑ ухудшение),
  `down` (↓ улучшение), `flat` (= без изменений), `none` (— меньше 2 записей);
- свежие записи (``created_at`` за последние ``fresh_hours`` часов или
  переданные ``fresh_ids``) помечаются ``is_new``; записи из папок WARNING
  (по ``source_path`` или переданные ``warning_ids``) — ``is_warning``;
- шкала и цвета — только телеметрия, без текстовых рекомендаций.

Пороги зон A/B/C/D берутся из ``config/quality_gates.json``
(``zones.velocity_mm_s``), параметры — из ``config/monitor.json``.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..store import Store, zone_for_velocity

_WTG_NUMBER_RE = re.compile(r'(\d+)')

# Многоцветная шкала виброскорости: бирюзовый/зелёный → жёлтый →
# оранжевый → красный → пурпурный (критическая зона D).
GRADIENT_STOPS: Tuple[Tuple[float, str], ...] = (
    (0.00, '#1ABC9C'),
    (0.22, '#66BB6A'),
    (0.45, '#FDD835'),
    (0.65, '#FB8C00'),
    (0.82, '#E53935'),
    (1.00, '#AB47BC'),
)

# Форматы recorded_at из БД (ISO и ДД.ММ.ГГГГ — как в Retrospective)
_RECORDED_AT_FORMATS = (
    '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S',
    '%Y-%m-%d %H:%M', '%Y-%m-%d',
    '%d.%m.%Y %H:%M:%S', '%d.%m.%Y %H:%M', '%d.%m.%Y',
    '%d/%m/%Y %H:%M:%S',
)


def parse_recorded_at(value: Any) -> Optional[datetime]:
    """Разобрать дату/время записи из БД (ISO или ДД.ММ.ГГГГ)."""
    text = str(value or '').strip()
    if not text:
        return None
    for fmt in _RECORDED_AT_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def wtg_number(wtg_id: Any) -> Optional[int]:
    """Номер ВЭУ из идентификатора: ``WTG37`` / ``WTG01`` → 37 / 1."""
    if wtg_id is None:
        return None
    match = _WTG_NUMBER_RE.search(str(wtg_id))
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def wtg_label(number: int) -> str:
    """Отображаемое имя ВЭУ: ``WTG01`` … ``WTG57``."""
    return f'WTG{int(number):02d}'


def normalize_wtg_id(wtg_id: Any) -> Optional[str]:
    """Канонический ключ ВЭУ: ``WTG`` + номер без ведущих нулей."""
    number = wtg_number(wtg_id)
    if number is None:
        text = str(wtg_id or '').strip()
        return text or None
    return f'WTG{number}'


@dataclass
class TurbineRank:
    """Строка рейтинга одной ВЭУ: общее вибросостояние и средние по датчикам."""

    wtg_number: int
    wtg_label: str
    wtg_id: Optional[str] = None
    record_count: int = 0
    last_record_id: Optional[int] = None
    record_number: Optional[str] = None
    recorded_at: Optional[str] = None
    recorded_dt: Optional[datetime] = None
    first_recorded_at: Optional[str] = None
    last_recorded_at: Optional[str] = None
    # Общее вибросостояние ВЭУ: среднее средних по датчикам 01–08 (мм/с)
    overall_velocity: Optional[float] = None
    worst_sensor: Optional[int] = None
    worst_zone: str = 'NOT_COMPUTED'
    # Средние значения замеров по каждому датчику 01–08 (мм/с)
    velocities: List[Optional[float]] = field(
        default_factory=lambda: [None] * 8)
    zones: List[str] = field(
        default_factory=lambda: ['NOT_COMPUTED'] * 8)
    # Доля датчика в общем вибрационном состоянии ВЭУ, % (сумма = 100)
    shares: List[Optional[float]] = field(
        default_factory=lambda: [None] * 8)
    prev_velocity: Optional[float] = None
    delta: Optional[float] = None
    trend: str = 'none'          # 'up' | 'down' | 'flat' | 'none'
    is_new: bool = False
    is_warning: bool = False
    rpm: Optional[float] = None
    power_kw: Optional[float] = None
    # Baseline по парку (M6): z последней записи относительно нормы ВЭУ
    baseline_z: Optional[float] = None
    baseline_z_sensors: List[Optional[float]] = field(
        default_factory=lambda: [None] * 8)
    fleet_outlier: bool = False
    outlier_sensors: List[int] = field(default_factory=list)

    @property
    def has_record(self) -> bool:
        return self.record_count > 0

    @property
    def max_velocity(self) -> Optional[float]:
        """Совместимость: общее вибросостояние ВЭУ (среднее замеров)."""
        return self.overall_velocity


def _chronological_key(row: Dict[str, Any]) -> Tuple[int, datetime, int]:
    dt = parse_recorded_at(row.get('recorded_at'))
    try:
        rec_id = int(row.get('id') or 0)
    except (TypeError, ValueError):
        rec_id = 0
    if dt is not None:
        return 0, dt, rec_id
    return 1, datetime.max, rec_id


def _read_levels(conn: Any, record_ids: Optional[Sequence[int]] = None
                 ) -> Dict[int, Dict[int, Tuple[Optional[float], str]]]:
    """Уровни датчиков: record_id → {sensor_id: (velocity, zone)}.

    ``record_ids=None`` — прочитать уровни всех записей БД одним запросом.
    """
    if record_ids is not None:
        if not record_ids:
            return {}
        placeholders = ','.join('?' for _ in record_ids)
        rows = conn.execute(
            f'SELECT record_id, sensor_id, zone, velocity_mm_s '
            f'FROM sensor_levels WHERE record_id IN ({placeholders})',
            tuple(int(item) for item in record_ids),
        ).fetchall()
    else:
        rows = conn.execute(
            'SELECT record_id, sensor_id, zone, velocity_mm_s '
            'FROM sensor_levels'
        ).fetchall()
    grouped: Dict[int, Dict[int, Tuple[Optional[float], str]]] = {}
    for row in rows:
        velocity = row['velocity_mm_s']
        grouped.setdefault(int(row['record_id']), {})[int(row['sensor_id'])] = (
            float(velocity) if velocity is not None else None,
            str(row['zone']),
        )
    return grouped


def _mean(values: Sequence[float]) -> Optional[float]:
    """Среднее конечных чисел или ``None`` для пустого списка.

    Округление до 1e-6 убирает шум плавающей арифметики на границах зон
    (например, среднее восьми значений 2.3 не должно становиться 2.3000001).
    """
    clean = [float(v) for v in values
             if v is not None and math.isfinite(float(v))]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 6)


def _record_level(levels: Dict[int, Tuple[Optional[float], str]]
                  ) -> Optional[float]:
    """Общий уровень одной записи: среднее по датчикам 01–08 (мм/с)."""
    values: List[float] = []
    for sensor_id in range(1, 9):
        velocity, _zone = levels.get(sensor_id, (None, 'NOT_COMPUTED'))
        if velocity is not None and math.isfinite(float(velocity)):
            values.append(float(velocity))
    return _mean(values)


def _trend_split_half(levels_seq: Sequence[Optional[float]],
                      epsilon: float) -> Tuple[Optional[float], Optional[float], str]:
    """Тренд общего состояния: вторая половина записей против первой."""
    clean = [value for value in levels_seq if value is not None]
    if len(clean) < 2:
        return None, None, 'none'
    mid = len(clean) // 2
    first = _mean(clean[:mid])
    second = _mean(clean[mid:])
    if first is None or second is None:
        return None, None, 'none'
    delta = second - first
    if delta > epsilon:
        trend = 'up'
    elif delta < -epsilon:
        trend = 'down'
    else:
        trend = 'flat'
    return first, delta, trend


def _is_fresh(created_at: Any, now_utc: datetime,
              fresh_hours: float) -> bool:
    """Запись добавлена в БД не раньше чем ``fresh_hours`` часов назад."""
    dt = parse_recorded_at(created_at)
    if dt is None:
        return False
    age = (now_utc - dt).total_seconds()
    return 0.0 <= age <= max(0.0, float(fresh_hours)) * 3600.0


def _is_warning_path(source_path: Any) -> bool:
    """Путь импорта относится к папке WARNING (WARNING RAWDATA / SPECTRA)."""
    return 'WARNING' in str(source_path or '').upper()


def build_ranking(
    store: Store,
    *,
    fresh_ids: Optional[Iterable[int]] = None,
    warning_ids: Optional[Iterable[int]] = None,
    turbine_count: int = 57,
    delta_epsilon: float = 0.01,
    fresh_hours: float = 24.0,
    now: Optional[datetime] = None,
) -> List[TurbineRank]:
    """
    Построить рейтинг ВЭУ по всем записям БД.

    По каждой ВЭУ считаются средние значения замеров по датчикам 01–08
    (мм/с), их зоны ISO и доли в общем вибрационном состоянии ВЭУ (%).
    Общее вибросостояние = среднее средних по датчикам; по нему строится
    шкала и сортировка (по убыванию).

    ``fresh_ids`` / ``warning_ids``: если переданы (в т.ч. пустые), свежесть
    и признак WARNING берутся только из них; если ``None`` — свежесть по
    ``created_at`` за ``fresh_hours`` часов, WARNING по ``source_path``.

    Returns:
        Список ``TurbineRank``, отсортированный по убыванию общего
        вибросостояния; ВЭУ без записей — в конце.
    """
    fresh: Optional[set] = (
        {int(item) for item in fresh_ids} if fresh_ids is not None else None)
    warning: Optional[set] = (
        {int(item) for item in warning_ids} if warning_ids is not None else None)
    epsilon = abs(float(delta_epsilon))
    now_utc = (now.replace(tzinfo=None) if now is not None
               else datetime.now(timezone.utc).replace(tzinfo=None))

    baseline_cfg = None
    try:
        from ..store.baseline import evaluate_record_rows, load_baseline_config

        baseline_cfg = load_baseline_config()
    except Exception:  # noqa: BLE001 - без конфига baseline просто не считаем
        evaluate_record_rows = None  # type: ignore[assignment]

    with store.connection() as conn:
        store.ensure_schema(conn)
        rows = conn.execute(
            'SELECT id, wtg_id, record_number, recorded_at, rpm, power_kw, '
            'source_path, created_at, operating_mode FROM records'
        ).fetchall()

        by_wtg: Dict[int, List[Dict[str, Any]]] = {}
        for row in rows:
            number = wtg_number(row['wtg_id'])
            if number is None:
                continue
            by_wtg.setdefault(number, []).append({
                'id': int(row['id']),
                'wtg_id': str(row['wtg_id']),
                'record_number': str(row['record_number']),
                'recorded_at': str(row['recorded_at']),
                'rpm': (float(row['rpm']) if row['rpm'] is not None else None),
                'power_kw': (float(row['power_kw'])
                             if row['power_kw'] is not None else None),
                'operating_mode': str(row['operating_mode'] or 'UNKNOWN'),
                'source_path': row['source_path'],
                'created_at': row['created_at'],
            })

        for items in by_wtg.values():
            items.sort(key=_chronological_key)

        levels_by_record = _read_levels(conn, None)

    total = max(int(turbine_count), max(by_wtg) if by_wtg else 0)
    ranks: List[TurbineRank] = []
    for number in range(1, total + 1):
        rank = TurbineRank(wtg_number=number, wtg_label=wtg_label(number))
        items = by_wtg.get(number, [])
        if items:
            last = items[-1]
            rank.wtg_id = last['wtg_id']
            rank.record_count = len(items)
            rank.last_record_id = last['id']
            rank.record_number = last['record_number']
            rank.recorded_at = last['recorded_at']
            rank.recorded_dt = parse_recorded_at(last['recorded_at'])
            rank.first_recorded_at = items[0]['recorded_at']
            rank.last_recorded_at = last['recorded_at']
            rank.rpm = last['rpm']
            rank.power_kw = last['power_kw']

            # Средние значения замеров по каждому датчику 01–08 за все записи
            sensor_values: Dict[int, List[float]] = {sid: [] for sid in range(1, 9)}
            record_levels: List[Optional[float]] = []
            for item in items:
                levels = levels_by_record.get(item['id'], {})
                for sid in range(1, 9):
                    velocity, _zone = levels.get(sid, (None, 'NOT_COMPUTED'))
                    if velocity is not None and math.isfinite(float(velocity)):
                        sensor_values[sid].append(float(velocity))
                record_levels.append(_record_level(levels))

            velocities = [_mean(sensor_values[sid]) for sid in range(1, 9)]
            rank.velocities = velocities
            rank.zones = [zone_for_velocity(velocity) for velocity in velocities]

            available = [v for v in velocities if v is not None]
            total_avg = sum(available) if available else 0.0
            rank.overall_velocity = _mean(available)
            if total_avg > 0:
                rank.shares = [
                    (v / total_avg * 100.0 if v is not None else None)
                    for v in velocities
                ]
            else:
                rank.shares = [None] * 8

            worst_value: Optional[float] = None
            worst_sid: Optional[int] = None
            for sid in range(1, 9):
                velocity = velocities[sid - 1]
                if velocity is None:
                    continue
                if worst_value is None or velocity > worst_value:
                    worst_value = float(velocity)
                    worst_sid = sid
            rank.worst_sensor = worst_sid
            rank.worst_zone = zone_for_velocity(rank.overall_velocity)

            prev_level, delta, trend = _trend_split_half(record_levels, epsilon)
            rank.prev_velocity = prev_level
            rank.delta = delta
            rank.trend = trend

            if fresh is not None:
                rank.is_new = last['id'] in fresh
            else:
                rank.is_new = _is_fresh(last['created_at'], now_utc, fresh_hours)
            if warning is not None:
                rank.is_warning = last['id'] in warning
            else:
                rank.is_warning = _is_warning_path(last['source_path'])

            # Baseline по парку (M6): z последней записи относительно
            # нормы ВЭУ (окно 8 недель, только WORKING, RPM/мощность ±).
            if baseline_cfg is not None and evaluate_record_rows is not None:
                try:
                    evaluation = evaluate_record_rows(
                        items, levels_by_record, last, baseline_cfg)
                    rank.baseline_z = evaluation.max_abs_z
                    rank.baseline_z_sensors = [
                        item.z for item in evaluation.sensors]
                    rank.fleet_outlier = evaluation.fleet_outlier
                    rank.outlier_sensors = list(evaluation.outlier_sensors)
                except Exception:  # noqa: BLE001 - baseline не должен ронять рейтинг
                    pass
        ranks.append(rank)

    ranks.sort(key=lambda item: (
        item.overall_velocity is None,
        -(item.overall_velocity if item.overall_velocity is not None else 0.0),
        item.wtg_number,
    ))
    return ranks


ZONE_ORDER = ('A', 'B', 'C', 'D')


@dataclass
class ZoneStatistics:
    """Статистика зон A/B/C/D по датчикам 01–08 за все записи БД."""

    total_records: int = 0
    by_sensor: Dict[int, Dict[str, int]] = field(default_factory=dict)


def build_zone_statistics(store: Store) -> ZoneStatistics:
    """Счётчики зон A/B/C/D/н-д по каждому датчику 01–08 за все записи БД.

    ``NOT_COMPUTED`` считается как «всего записей минус записи с посчитанной
    зоной A/B/C/D», поэтому отсутствующие строки уровней тоже попадают в
    «нет данных».
    """
    by_sensor: Dict[int, Dict[str, int]] = {
        sid: {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'NOT_COMPUTED': 0}
        for sid in range(1, 9)
    }
    with store.connection() as conn:
        store.ensure_schema(conn)
        total = int(
            conn.execute('SELECT COUNT(*) FROM records').fetchone()[0]
        )
        rows = conn.execute(
            'SELECT sensor_id, zone, COUNT(*) AS count '
            'FROM sensor_levels GROUP BY sensor_id, zone'
        ).fetchall()
    for row in rows:
        sid = int(row['sensor_id'])
        zone = str(row['zone'])
        if sid in by_sensor and zone in ZONE_ORDER:
            by_sensor[sid][zone] += int(row['count'])
    for sid in range(1, 9):
        computed = sum(by_sensor[sid][zone] for zone in ZONE_ORDER)
        by_sensor[sid]['NOT_COMPUTED'] = max(0, total - computed)
    return ZoneStatistics(total_records=total, by_sensor=by_sensor)


def gradient_color(fraction: float) -> str:
    """Цвет многоцветной шкалы (0…1) → ``#rrggbb``."""
    try:
        value = float(fraction)
    except (TypeError, ValueError):
        value = 0.0
    if not math.isfinite(value):
        value = 0.0
    value = min(1.0, max(0.0, value))
    stops = GRADIENT_STOPS
    if value <= stops[0][0]:
        return stops[0][1]
    for (left_pos, left_color), (right_pos, right_color) in zip(stops, stops[1:]):
        if value <= right_pos:
            span = right_pos - left_pos
            t = (value - left_pos) / span if span > 0 else 0.0
            left_rgb = _hex_to_rgb(left_color)
            right_rgb = _hex_to_rgb(right_color)
            mixed = tuple(
                int(round(a + (b - a) * t))
                for a, b in zip(left_rgb, right_rgb)
            )
            return '#{:02X}{:02X}{:02X}'.format(*mixed)
    return stops[-1][1]


def _hex_to_rgb(color: str) -> Tuple[int, int, int]:
    text = str(color).lstrip('#')
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def scale_fraction(velocity: Optional[float], scale_max: float) -> float:
    """Доля заполнения шкалы 0…1 для виброскорости (мм/с)."""
    if velocity is None or scale_max <= 0:
        return 0.0
    try:
        value = float(velocity)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(value) or value <= 0:
        return 0.0
    return min(1.0, value / float(scale_max))


def format_trend(trend: str, delta: Optional[float]) -> str:
    """Строка тренда: ``↑ +0.42``, ``↓ −0.15``, ``= 0.00``, ``—``."""
    if trend == 'up' and delta is not None:
        return f'↑ +{abs(delta):.2f}'
    if trend == 'down' and delta is not None:
        return f'↓ −{abs(delta):.2f}'
    if trend == 'flat' and delta is not None:
        return '= 0.00'
    return '—'


def format_velocity(value: Optional[float]) -> str:
    """Число виброскорости для строки рейтинга: ``5.42`` или ``—``."""
    if value is None:
        return '—'
    try:
        return f'{float(value):.2f}'
    except (TypeError, ValueError):
        return '—'


__all__ = [
    'GRADIENT_STOPS',
    'ZONE_ORDER',
    'ZoneStatistics',
    'TurbineRank',
    'parse_recorded_at',
    'wtg_number',
    'wtg_label',
    'normalize_wtg_id',
    'build_ranking',
    'build_zone_statistics',
    'gradient_color',
    'scale_fraction',
    'format_trend',
    'format_velocity',
]
