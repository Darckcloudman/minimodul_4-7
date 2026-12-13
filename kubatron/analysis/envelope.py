# -*- coding: utf-8 -*-
"""
M5. Спектр огибающей (демодуляция) на модели частот M2.

Модуль отвечает за три вещи:

1. **Выбор полосы демодуляции** — по частоте дискретизации и датчику.
   Для датчиков 4/7/8 (HF_SENSORS) используется полоса 5–10 кГц, для
   остальных — середина записи (1–5 кГц). Если полоса не помещается под
   Найквист, огибающая честно помечается невидимой.
2. **Расчёт спектра огибающей** — полосовая фильтрация, аналитический
   сигнал (Гильберт через FFT), модуль, вычитание среднего, `rfft`.
3. **Привязка к модели частот** — линии подшипников (BPFO/BPFI/BSF/FTF
   и гармоники) берутся из `FrequencyModel`, а не из констант.

Все числа — в `config/kubatron_frequencies.json` (секция `envelope`,
геометрии подшипников). Формулы повторяют `analysis/methods.py`, но модуль
самостоятелен: M5 не зависит от UI и от `analysis`-пакета верхнего уровня.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np

from .frequency_model import Feature, FeatureKind, FrequencyModel

# Полосы по умолчанию — совпадают с секцией envelope конфига.
DEFAULT_ENVELOPE = {
    'hf_band_hz': [5000.0, 10000.0],
    'mid_band_hz': [1000.0, 5000.0],
    'hf_sensors': [4, 7, 8],
    'max_freq_hz': 500.0,
    'max_df_hz': 1.0,
}


@dataclass(frozen=True)
class EnvelopeBand:
    """Решение о полосе демодуляции для конкретного канала."""

    band_hz: Optional[Tuple[float, float]]
    observable: bool
    reason: str
    sensor_id: Optional[int] = None
    nyquist_hz: float = 0.0
    df_hz: float = 0.0


@dataclass(frozen=True)
class EnvelopeResult:
    """Спектр огибающей: частоты (Гц) и амплитуды (единицы входа)."""

    freq: np.ndarray
    amp: np.ndarray
    band_hz: Tuple[float, float]
    fs: float
    n: int
    df_hz: float
    nyquist_hz: float

    @property
    def max_freq_hz(self) -> float:
        """Верхняя частота спектра (Найквист огибающей)."""
        return float(self.freq[-1]) if self.freq.size else 0.0


def _envelope_config(config: Optional[dict]) -> dict:
    """Секция envelope конфига с подстановкой значений по умолчанию."""
    section = dict(DEFAULT_ENVELOPE)
    if isinstance(config, dict):
        section.update(config.get('envelope', {}) or {})
    return section


def _as_pair(value, fallback: Tuple[float, float]) -> Tuple[float, float]:
    try:
        low, high = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError):
        return fallback
    if not np.isfinite(low) or not np.isfinite(high) or low >= high or low <= 0:
        return fallback
    return low, high


def select_envelope_band(
    fs: float,
    sensor_id: Optional[int] = None,
    n: Optional[int] = None,
    config: Optional[dict] = None,
) -> EnvelopeBand:
    """
    Выбрать полосу демодуляции под частоту дискретизации канала.

    Правила:
    - датчик из `hf_sensors` и Найквист выше 10 кГц → полоса 5–10 кГц;
    - Найквист выше 5 кГц → полоса 1–5 кГц;
    - Найквист выше 2 кГц → 0.5 кГц … 0.9·Найквиста (частичная полоса);
    - иначе огибающая не видна: нет несущей выше 500 Гц.

    Если передано `n`, дополнительно проверяется разрешение по частоте
    (`fs / n ≤ max_df_hz`), иначе пик подшипника «плывёт» по бинам.
    """
    cfg = _envelope_config(config)
    fs = float(fs or 0.0)
    nyq = fs / 2.0
    hf_band = _as_pair(cfg.get('hf_band_hz'), (5000.0, 10000.0))
    mid_band = _as_pair(cfg.get('mid_band_hz'), (1000.0, 5000.0))
    hf_sensors = tuple(int(s) for s in (cfg.get('hf_sensors') or (4, 7, 8)))
    max_df = float(cfg.get('max_df_hz', 1.0))
    df = fs / float(n) if n else 0.0

    def _reject(reason: str) -> EnvelopeBand:
        return EnvelopeBand(None, False, reason, sensor_id, nyq, df)

    if not np.isfinite(fs) or nyq <= mid_band[0]:
        return _reject(f'Fs={fs:g} Гц: Найквист {nyq:g} Гц ниже полосы демодуляции')

    if sensor_id in hf_sensors and nyq > hf_band[1]:
        band = hf_band
    elif nyq > mid_band[1]:
        band = mid_band
    elif nyq > 2000.0:
        band = (500.0, float(min(mid_band[1], nyq * 0.9)))
        if band[1] <= band[0]:
            return _reject(f'Fs={fs:g} Гц: полоса демодуляции не помещается под Найквист')
    else:
        return _reject(f'Fs={fs:g} Гц: Найквист {nyq:g} Гц — несущая 5–10 кГц не видна')

    if n and df > max_df:
        return _reject(f'Fs={fs:g} Гц / N={n}: df={df:.3g} Гц > {max_df:g} Гц')

    source = 'HF 5–10 кГц' if band == hf_band else f'{band[0]:g}–{band[1]:g} Гц'
    return EnvelopeBand(band, True, f'полоса демодуляции {source}', sensor_id, nyq, df)


def _bandpass_fft(values: np.ndarray, fs: float, band: Tuple[float, float]) -> np.ndarray:
    """Полосовая фильтрация маской спектра (без scipy)."""
    x = np.asarray(values, dtype=float)
    n = x.size
    if n < 4:
        raise ValueError('для огибающей нужно минимум 4 отсчёта')
    low, high = float(band[0]), float(band[1])
    if not (0.0 < low < high):
        raise ValueError(f'некорректная полоса демодуляции: {band}')
    spectrum = np.fft.rfft(x - x.mean())
    freqs = np.fft.rfftfreq(n, d=1.0 / float(fs))
    mask = (freqs >= low) & (freqs <= high)
    if not np.any(mask):
        raise ValueError(f'полоса {low:g}–{high:g} Гц вне спектра канала')
    spectrum = np.where(mask, spectrum, 0.0)
    return np.fft.irfft(spectrum, n=n)


def _analytic_signal(x: np.ndarray) -> np.ndarray:
    """Аналитический сигнал через FFT (аналог scipy.signal.hilbert)."""
    n = x.size
    spectrum = np.fft.fft(x)
    h = np.zeros(n)
    if n % 2 == 0:
        h[0] = 1.0
        h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[0] = 1.0
        h[1:(n + 1) // 2] = 2.0
    return np.fft.ifft(spectrum * h)


def compute_envelope(
    values: Sequence[float],
    fs: float,
    band_hz: Tuple[float, float],
) -> EnvelopeResult:
    """
    Спектр огибающей: полоса → Гильберт → модуль → rfft.

    Возвращает частоты начиная с первого бина (постоянная составляющая
    огибающей вычтена). Амплитуды — в единицах входного сигнала.
    """
    x = np.asarray(values, dtype=float)
    if x.size < 4:
        raise ValueError('для огибающей нужно минимум 4 отсчёта')
    if not np.all(np.isfinite(x)):
        raise ValueError('сигнал содержит NaN/Inf — огибающая не считается')
    fs = float(fs)
    band = (float(band_hz[0]), float(band_hz[1]))
    if band[1] >= fs / 2.0:
        raise ValueError(
            f'полоса {band[0]:g}–{band[1]:g} Гц выше Найквиста {fs / 2.0:g} Гц'
        )

    filtered = _bandpass_fft(x, fs, band)
    envelope = np.abs(_analytic_signal(filtered))
    envelope = envelope - envelope.mean()
    spectrum = np.fft.rfft(envelope)
    freqs = np.fft.rfftfreq(envelope.size, d=1.0 / fs)
    amp = np.abs(spectrum) * 2.0 / envelope.size
    return EnvelopeResult(
        freq=freqs[1:],
        amp=amp[1:],
        band_hz=band,
        fs=fs,
        n=int(envelope.size),
        df_hz=fs / envelope.size,
        nyquist_hz=fs / 2.0,
    )


def envelope_features(
    model: FrequencyModel,
    rpm: float,
    sensor_id: int,
    config: Optional[dict] = None,
    include_unverified: bool = False,
) -> List[Feature]:
    """
    Линии подшипников, которые имеет смысл искать в спектре огибающей.

    Берутся признаки `FeatureKind.BEARING` из модели M2 для датчика:
    BPFO/BPFI и их вторые гармоники, частота не выше
    `envelope.max_freq_hz` (по умолчанию 500 Гц). Неподтверждённые
    геометрии по умолчанию пропускаются — по ним нельзя делать вывод
    (правило M2), но их можно вернуть флагом `include_unverified`.
    """
    cfg = _envelope_config(config if config is not None else model.config)
    max_hz = float(cfg.get('max_freq_hz', 500.0))
    wanted = ('_BPFO', '_BPFI', '_2xBPFO', '_2xBPFI')
    return [
        item for item in model.features(rpm, sensor_id)
        if item.kind == FeatureKind.BEARING
        and 0.0 < item.frequency_hz <= max_hz
        and item.key.endswith(wanted)
        and (include_unverified or item.verified)
    ]


def match_envelope_peaks(
    result: EnvelopeResult,
    features: Sequence[Feature],
    max_freq_hz: Optional[float] = None,
) -> List[dict]:
    """
    Сопоставить линии модели с фактическими пиками огибающей.

    Для каждой линии ищется максимум в окне ±max(2·df, uncertainty).
    Возвращает список словарей `{feature, peak_hz, peak_amp, deviation_pct,
    snr}` — только по линиям, у которых окно попало в диапазон спектра.
    """
    freq = np.asarray(result.freq, dtype=float)
    amp = np.asarray(result.amp, dtype=float)
    if freq.size == 0:
        return []
    limit = float(max_freq_hz) if max_freq_hz else float(freq[-1])
    keep = freq <= limit
    freq, amp = freq[keep], amp[keep]
    if freq.size == 0:
        return []
    floor = float(np.median(amp)) or 1e-12
    rows = []
    for feature in features:
        expected = float(feature.frequency_hz)
        if expected > limit:
            continue
        window = max(2.0 * result.df_hz, float(feature.uncertainty_hz))
        mask = np.abs(freq - expected) <= window
        if not np.any(mask):
            continue
        idx = int(np.argmax(np.where(mask, amp, -np.inf)))
        peak_hz = float(freq[idx])
        peak_amp = float(amp[idx])
        rows.append({
            'feature': feature,
            'peak_hz': peak_hz,
            'peak_amp': peak_amp,
            'deviation_pct': (peak_hz - expected) / expected * 100.0 if expected else 0.0,
            'snr': peak_amp / floor,
        })
    rows.sort(key=lambda row: row['peak_amp'], reverse=True)
    return rows


__all__ = [
    'DEFAULT_ENVELOPE',
    'EnvelopeBand',
    'EnvelopeResult',
    'compute_envelope',
    'envelope_features',
    'match_envelope_peaks',
    'select_envelope_band',
]
