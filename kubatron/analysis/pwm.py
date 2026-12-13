# -*- coding: utf-8 -*-
"""
M5. Наблюдаемость ШИМ генератора по частоте дискретизации канала.

ШИМ-составляющие (2–4 кГц) видны только в каналах с достаточным
Найквистом. Модуль отвечает на вопрос «видна ли полоса целиком» и
насколько она перекрывается, не дублируя пороги M1: числа берутся из
секции `pwm` конфига частот.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

DEFAULT_PWM_BAND = (2000.0, 4000.0)


@dataclass(frozen=True)
class PwmObservability:
    """Перекрытие полосы ШИМ с полосой канала."""

    band_hz: Tuple[float, float]
    nyquist_hz: float
    overlap_fraction: float
    observable: bool
    reason: str

    @property
    def overlap_hz(self) -> Tuple[float, float]:
        """Видимая часть полосы ШИМ."""
        low, high = self.band_hz
        return low, min(high, self.nyquist_hz)


def pwm_band(config: Optional[dict] = None) -> Tuple[float, float]:
    """Полоса ШИМ из конфига частот (по умолчанию 2–4 кГц)."""
    if isinstance(config, dict):
        value = (config.get('pwm') or {}).get('f_pwm_hz')
        try:
            low, high = float(value[0]), float(value[1])
        except (TypeError, ValueError, IndexError):
            low, high = DEFAULT_PWM_BAND
        if np.isfinite(low) and np.isfinite(high) and 0 < low < high:
            return low, high
    return DEFAULT_PWM_BAND


def pwm_observability(fs: float, config: Optional[dict] = None) -> PwmObservability:
    """Оценить, какая часть полосы ШИМ видна при частоте дискретизации `fs`."""
    band = pwm_band(config)
    fs = float(fs or 0.0)
    nyq = fs / 2.0
    if not np.isfinite(nyq) or nyq <= 0:
        return PwmObservability(band, 0.0, 0.0, False, 'Fs не задана')
    visible = max(0.0, min(band[1], nyq) - band[0])
    fraction = visible / (band[1] - band[0])
    if fraction >= 1.0:
        return PwmObservability(
            band, nyq, 1.0, True,
            f'полоса {band[0]:g}–{band[1]:g} Гц видна целиком (Найквист {nyq:g} Гц)',
        )
    if fraction <= 0.0:
        return PwmObservability(
            band, nyq, 0.0, False,
            f'полоса {band[0]:g}–{band[1]:g} Гц выше Найквиста {nyq:g} Гц',
        )
    return PwmObservability(
        band, nyq, fraction, False,
        f'видна только часть полосы {band[0]:g}–{band[1]:g} Гц '
        f'({fraction * 100:.0f} %, Найквист {nyq:g} Гц)',
    )


__all__ = [
    'DEFAULT_PWM_BAND',
    'PwmObservability',
    'pwm_band',
    'pwm_observability',
]
