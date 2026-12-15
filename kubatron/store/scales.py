# -*- coding: utf-8 -*-
"""
Шкала зон ISO 10816-21 для ретроспективы (M6).

Пороги берутся только из ``config/quality_gates.json`` (``zones.velocity_mm_s``):
A ≤ 2.3, B ≤ 4.5, C ≤ 7.8, D > 7.8 мм/с. В коде чисел нет.

Кусочно-линейная шкала графика: зоны A/B/C/D занимают равную высоту
0…1…2…3…4, в зоне D — плавное насыщение к 4.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

from ..quality.config import load_quality_config

ZONE_ORDER = ('A', 'B', 'C', 'D')


def zone_thresholds(config: Optional[Dict[str, Any]] = None) -> Tuple[float, float, float]:
    """Пороги A/B/C из конфига: ``(2.3, 4.5, 7.8)`` мм/с."""
    data = config if config is not None else load_quality_config()
    zones = data['zones']['velocity_mm_s']
    return float(zones['A']), float(zones['B']), float(zones['C'])


def zone_for_velocity(velocity_mm_s: Optional[float],
                      config: Optional[Dict[str, Any]] = None) -> str:
    """Зона ISO по виброскорости; ``NOT_COMPUTED``, если числа нет."""
    if velocity_mm_s is None:
        return 'NOT_COMPUTED'
    try:
        value = float(velocity_mm_s)
    except (TypeError, ValueError):
        return 'NOT_COMPUTED'
    if not math.isfinite(value) or value < 0:
        return 'NOT_COMPUTED'
    a, b, c = zone_thresholds(config)
    if value <= a:
        return 'A'
    if value <= b:
        return 'B'
    if value <= c:
        return 'C'
    return 'D'


def velocity_to_level(velocity_mm_s: Optional[float],
                      thresholds: Optional[Tuple[float, float, float]] = None,
                      config: Optional[Dict[str, Any]] = None) -> Optional[float]:
    """
    Перевести виброскорость (мм/с) в уровень кусочно-линейной шкалы 0…4.

    A: 0…1, B: 1…2, C: 2…3, D: 3…4 (плавное насыщение).
    ``None`` — если число невалидно.
    """
    if velocity_mm_s is None:
        return None
    try:
        value = float(velocity_mm_s)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value < 0:
        return None

    a, b, c = thresholds if thresholds is not None else zone_thresholds(config)
    if value <= a:
        return value / a if a > 0 else 0.0
    if value <= b:
        return 1.0 + (value - a) / (b - a)
    if value <= c:
        return 2.0 + (value - b) / (c - b)
    return 3.0 + (1.0 - 1.0 / (1.0 + (value - c) / c))


__all__ = [
    'ZONE_ORDER',
    'zone_thresholds',
    'zone_for_velocity',
    'velocity_to_level',
]
