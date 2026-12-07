# -*- coding: utf-8 -*-
"""
Аудит зон ISO 10816-21: единицы, «не рассчитано» и отображение.

Почему это отдельный модуль
---------------------------
До M1 в проекте зоны виброскорости (2.3/4.5/7.8 мм/с) применялись к RMS
виброускорения в g. Это разные физические величины, поэтому зона A/B/C/D
могла быть выставлена по несопоставимым числам.

Правило M1: если единицы не подтверждены, зона не считается. Вместо
A/B/C/D возвращается ``NOT_COMPUTED``, а интерфейс показывает «—».
Честное «нет расчёта» лучше красивой, но неверной зоны.
"""

from __future__ import annotations

from typing import Optional

#: Строковый маркер «зона не рассчитана».
NOT_COMPUTED = 'NOT_COMPUTED'

#: Допустимые зоны ГОСТ Р ИСО 10816-21.
VALID_ZONES = ('A', 'B', 'C', 'D')

#: Единицы, в которых разрешено считать зоны.
VELOCITY_UNITS = ('mm_s', 'mm/s', 'мм/с')
ACCELERATION_UNITS = ('m_s2', 'm/s2', 'м/с²', 'g')


def is_valid_zone(value: Optional[str]) -> bool:
    """Является ли значение полноценной зоной A/B/C/D."""
    return value in VALID_ZONES


def display_zone(value: Optional[str]) -> str:
    """
    Привести зону к виду для интерфейса/отчёта.

    A/B/C/D остаются как есть; всё остальное (None, NOT_COMPUTED, пусто)
    превращается в «—».
    """
    return value if is_valid_zone(value) else '—'


def normalize_velocity_units(units: Optional[str]) -> Optional[str]:
    """Привести единицы скорости к каноническому ``mm_s`` или вернуть None."""
    if units is None:
        return None
    text = str(units).strip().lower()
    return 'mm_s' if text in {u.lower() for u in VELOCITY_UNITS} else None


def normalize_acceleration_units(units: Optional[str]) -> Optional[str]:
    """
    Привести единицы ускорения к ``m_s2`` или ``g``.

    Возвращает None, если единицы не распознаны — тогда зона не считается.
    """
    if units is None:
        return None

    text = str(units).strip().lower()
    if text in {'g', 'g0'}:
        return 'g'
    if text in {'m_s2', 'm/s2', 'м/с²', 'м/с2', 'ms2'}:
        return 'm_s2'
    return None
