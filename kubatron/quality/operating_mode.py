# -*- coding: utf-8 -*-
"""
M4. Режим работы ВЭУ: TEST / WORKING / STANDSTILL / UNKNOWN.

Режим — это не догадка, а явный статус записи. Пока режим не определён,
тренды, сравнение с парком и базовой линией запрещены: смешивать
тестовые и рабочие записи нельзя.

Границы берутся из ``config/quality_gates.json`` (``rpm.test_mode``,
``rpm.working``, ``rpm.stationary_max``) — те же числа, что использует M1,
поэтому режим и гейт ``SPEED_TEST_MODE`` не расходятся.

Правила:
- RPM отсутствует/не число → ``UNKNOWN`` (не подставляем номинал);
- RPM ≤ ``stationary_max`` → ``STANDSTILL``;
- ``test_mode[0] < RPM < test_mode[1]`` → ``TEST``;
- ``working[0] ≤ RPM ≤ working[1]`` → ``WORKING``;
- всё остальное → ``UNKNOWN`` (запись вне известных диапазонов).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional

from .config import load_quality_config


class OperatingMode(str, Enum):
    """Режим работы записи."""

    TEST = 'TEST'
    WORKING = 'WORKING'
    STANDSTILL = 'STANDSTILL'
    UNKNOWN = 'UNKNOWN'


@dataclass(frozen=True)
class OperatingModeResult:
    """Результат классификации режима с обоснованием."""

    mode: OperatingMode
    reason: str
    rpm: Optional[float] = None
    power_kw: Optional[float] = None
    wind_speed_ms: Optional[float] = None

    @property
    def known(self) -> bool:
        """Режим определён (не UNKNOWN)."""
        return self.mode is not OperatingMode.UNKNOWN

    def as_dict(self) -> Dict[str, Any]:
        """Представление для JSON/логов."""
        return {
            'mode': self.mode.value,
            'reason': self.reason,
            'rpm': self.rpm,
            'power_kw': self.power_kw,
            'wind_speed_ms': self.wind_speed_ms,
        }


def _as_float(value: Any) -> Optional[float]:
    """Привести значение к конечному float или вернуть None."""
    if value is None or value == '':
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def classify_operating_mode(
    rpm: Any,
    power_kw: Any = None,
    wind_speed: Any = None,
    config: Optional[Dict[str, Any]] = None,
) -> OperatingModeResult:
    """
    Определить режим работы по RPM записи.

    Args:
        rpm: Generator Speed из заголовка (об/мин).
        power_kw: активная мощность (для отчёта; на режим не влияет).
        wind_speed: скорость ветра (для отчёта; на режим не влияет).
        config: конфиг M1; по умолчанию ``quality_gates.json``.
    """
    cfg = config if config is not None else load_quality_config()
    rpm_value = _as_float(rpm)
    power_value = _as_float(power_kw)
    wind_value = _as_float(wind_speed)

    def _result(mode: OperatingMode, reason: str) -> OperatingModeResult:
        return OperatingModeResult(mode, reason, rpm_value, power_value, wind_value)

    if rpm_value is None:
        return _result(OperatingMode.UNKNOWN, 'Generator Speed отсутствует — режим не определить')

    rpm_cfg = cfg.get('rpm', {})
    stationary_max = float(rpm_cfg.get('stationary_max', 30.0))
    test_low, test_high = (float(value) for value in rpm_cfg.get('test_mode', (400.0, 600.0)))
    work_low, work_high = (float(value) for value in rpm_cfg.get('working', (600.0, 1400.0)))

    if rpm_value <= stationary_max:
        return _result(
            OperatingMode.STANDSTILL,
            f'RPM={rpm_value:g} ≤ {stationary_max:g} — установка неподвижна',
        )
    if test_low < rpm_value < test_high:
        return _result(
            OperatingMode.TEST,
            f'RPM={rpm_value:g} в тестовом диапазоне {test_low:g}–{test_high:g}',
        )
    if work_low <= rpm_value <= work_high:
        return _result(
            OperatingMode.WORKING,
            f'RPM={rpm_value:g} в рабочем диапазоне {work_low:g}–{work_high:g}',
        )
    return _result(
        OperatingMode.UNKNOWN,
        f'RPM={rpm_value:g} вне тестового ({test_low:g}–{test_high:g}) '
        f'и рабочего ({work_low:g}–{work_high:g}) диапазонов',
    )


__all__ = [
    'OperatingMode',
    'OperatingModeResult',
    'classify_operating_mode',
]
