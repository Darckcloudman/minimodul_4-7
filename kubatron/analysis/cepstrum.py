# -*- coding: utf-8 -*-
"""
M5. Кепстр: поиск периодичности спектра (гармонические семейства).

Кепстр полезен там, где спектр «частокол»: износ зубьев, модуляция,
ударные процессы. Пик кепстра на кефренции τ соответствует шагу
гармоник 1/τ Гц.

Формулы согласованы с `analysis/methods.py`: действительный кепстр
считается как `irfft(log|rfft(x)|)` — для действительного сигнала это
эквивалентно `Re(ifft(log|FFT|))`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence

import numpy as np


@dataclass(frozen=True)
class CepstrumResult:
    """Кепстр: кефренция (с) и амплитуда (безразмерная)."""

    quefrency_s: np.ndarray
    amplitude: np.ndarray
    fs: float
    n: int

    @property
    def df_hz(self) -> float:
        return self.fs / self.n if self.n else 0.0

    @property
    def max_quefrency_s(self) -> float:
        return float(self.quefrency_s[-1]) if self.quefrency_s.size else 0.0


@dataclass(frozen=True)
class CepstrumPeak:
    """Пик кепстра и соответствующая ему частота повторения."""

    quefrency_s: float
    frequency_hz: float
    amplitude: float


def compute_cepstrum(values: Sequence[float], fs: float) -> CepstrumResult:
    """Действительный кепстр сигнала (постоянная составляющая убрана)."""
    x = np.asarray(values, dtype=float)
    if x.size < 8:
        raise ValueError('для кепстра нужно минимум 8 отсчётов')
    if not np.all(np.isfinite(x)):
        raise ValueError('сигнал содержит NaN/Inf — кепстр не считается')
    fs = float(fs)
    if not np.isfinite(fs) or fs <= 0:
        raise ValueError('частота дискретизации должна быть положительной')

    spectrum = np.fft.rfft(x - x.mean())
    magnitude = np.abs(spectrum)
    magnitude[magnitude == 0.0] = 1e-12
    cep = np.fft.irfft(np.log(magnitude), n=x.size)
    quefrency = np.arange(cep.size, dtype=float) / fs
    return CepstrumResult(
        quefrency_s=quefrency[1:],
        amplitude=cep[1:],
        fs=fs,
        n=int(x.size),
    )


def cepstrum_peaks(
    result: CepstrumResult,
    top_n: int = 3,
    min_quefrency_s: float = 0.001,
    max_quefrency_s: float = 0.05,
) -> List[CepstrumPeak]:
    """
    Найти `top_n` самых сильных пиков кепстра в диапазоне кефренций.

    `frequency_hz = 1 / quefrency_s` — шаг гармоник спектра. Диапазон
    по умолчанию 1–50 мс соответствует 20–1000 Гц.
    """
    if top_n <= 0:
        return []
    quefrency = np.asarray(result.quefrency_s, dtype=float)
    amp = np.asarray(result.amplitude, dtype=float)
    mask = (quefrency >= min_quefrency_s) & (quefrency <= max_quefrency_s)
    if not np.any(mask):
        return []
    values = np.where(mask, amp, -np.inf)
    order = np.argsort(values)[::-1][:top_n]
    peaks = []
    for idx in order:
        if not np.isfinite(values[idx]):
            continue
        q = float(quefrency[idx])
        peaks.append(CepstrumPeak(q, 1.0 / q, float(amp[idx])))
    return peaks


__all__ = [
    'CepstrumPeak',
    'CepstrumResult',
    'cepstrum_peaks',
    'compute_cepstrum',
]
