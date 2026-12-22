# -*- coding: utf-8 -*-
"""M3: статистики канала и спектральный анализ.

Что считается
-------------
1. Общие статистики §7.1: RMS, Peak, Crest, Kurtosis (``fisher=False``),
   Skewness, Peak-to-peak, выбросы > 4·RMS и > 6·RMS на 1000 отсчётов, ZCR.
2. Полосные статистики §7.2: LF/MF/HF/VHF — band-RMS, band-Crest,
   band-Kurtosis и отношения VHF/LF, HF/MF.
3. Спектр: окно Hann с коррекцией ×2/Σw, ``df = Fs / N``.
4. Пики: топ-N с порогом prominence; привязка к признакам M2
   и перенос статуса разрешимости.
5. Виброскорость 10–1000 Гц по амплитудному спектру (мм/с).

Зависимости — только numpy: продукт KUBATRON не тянет scipy.
Полосы частот живут в ``config/kubatron_frequencies.json``
(``analysis_bands_hz`` и ``velocity_band_hz``), а не в коде.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from .frequency_model import FrequencyConfigError, load_frequency_config
from .resolvability import ChannelResolution, resolve_channel

if TYPE_CHECKING:  # pragma: no cover - только для типов
    from ..parsers.channel_data import ChannelData

#: Ускорение свободного падения для пересчёта g → м/с².
G_TO_MS2 = 9.80665

#: Каналы, для которых виброскорость 10–1000 Гц физически недоступна.
VELOCITY_FORBIDDEN_CHANNELS = ('LOW_W',)


class AnalysisConfigError(RuntimeError):
    """В конфиге нет полос для статистик или виброскорости."""


# --- конфиг -------------------------------------------------------------

def default_bands() -> Dict[str, Tuple[float, float]]:
    """Полосы LF/MF/HF/VHF из конфига."""
    try:
        config = load_frequency_config()
    except FrequencyConfigError:
        raise
    bands = config.get('analysis_bands_hz')
    if not bands:
        raise AnalysisConfigError(
            'В конфиге нет analysis_bands_hz — полосные статистики не считаются'
        )
    return {
        str(name): (float(value[0]), float(value[1]))
        for name, value in bands.items()
    }


def velocity_band() -> Tuple[float, float]:
    """Полоса виброскорости (по умолчанию 10–1000 Гц) из конфига."""
    config = load_frequency_config()
    band = config.get('velocity_band_hz')
    if not band or len(band) != 2:
        raise AnalysisConfigError(
            'В конфиге нет velocity_band_hz — виброскорость не считается'
        )
    return float(band[0]), float(band[1])


# --- общие статистики ---------------------------------------------------

@dataclass(frozen=True)
class ChannelStatistics:
    """Общие статистики одного канала (§7.1)."""

    n: int
    fs: float
    duration_s: float
    rms: float
    peak: float
    crest: float
    kurtosis: float
    skewness: float
    peak_to_peak: float
    outliers_4rms_per_1000: float
    outliers_6rms_per_1000: float
    zero_crossing_rate: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            'n': self.n,
            'fs': self.fs,
            'duration_s': round(self.duration_s, 6),
            'rms': round(self.rms, 6),
            'peak': round(self.peak, 6),
            'crest': round(self.crest, 4),
            'kurtosis': round(self.kurtosis, 4),
            'skewness': round(self.skewness, 4),
            'peak_to_peak': round(self.peak_to_peak, 6),
            'outliers_4rms_per_1000': round(self.outliers_4rms_per_1000, 3),
            'outliers_6rms_per_1000': round(self.outliers_6rms_per_1000, 3),
            'zero_crossing_rate': round(self.zero_crossing_rate, 6),
        }


def _as_values(values: Sequence[float] | np.ndarray) -> np.ndarray:
    array = np.asarray(values, dtype=float)
    if array.size == 0:
        raise ValueError('Пустой массив отсчётов')
    return array


def compute_statistics(
    values: Sequence[float] | np.ndarray,
    fs: Optional[float] = None,
) -> ChannelStatistics:
    """
    Общие статистики канала.

    Kurtosis считается с ``fisher=False`` (нормальное распределение = 3.0).
    Выбросы — доля отсчётов с ``|x| > k·RMS``, пересчитанная на 1000.
    """
    array = _as_values(values)
    n = int(array.size)
    sample_rate = float(fs) if fs and fs > 0 else 0.0

    rms = float(np.sqrt(np.mean(np.square(array))))
    peak = float(np.max(np.abs(array)))
    crest = float(peak / rms) if rms > 0 else 0.0

    if n >= 4:
        mean = float(np.mean(array))
        centered = array - mean
        std = float(np.std(centered))
        if std > 0:
            kurt = float(np.mean((centered / std) ** 4))
            skew = float(np.mean((centered / std) ** 3))
        else:
            kurt = 0.0
            skew = 0.0
    else:
        kurt = 0.0
        skew = 0.0

    if rms > 0:
        outliers_4 = float(np.count_nonzero(np.abs(array) > 4.0 * rms) / n * 1000.0)
        outliers_6 = float(np.count_nonzero(np.abs(array) > 6.0 * rms) / n * 1000.0)
    else:
        outliers_4 = 0.0
        outliers_6 = 0.0

    crossings = int(np.count_nonzero(np.diff(np.signbit(array))))
    zcr = float(crossings / (n - 1)) if n > 1 else 0.0

    return ChannelStatistics(
        n=n,
        fs=sample_rate,
        duration_s=(n / sample_rate) if sample_rate > 0 else 0.0,
        rms=rms,
        peak=peak,
        crest=crest,
        kurtosis=kurt,
        skewness=skew,
        peak_to_peak=float(np.max(array) - np.min(array)),
        outliers_4rms_per_1000=outliers_4,
        outliers_6rms_per_1000=outliers_6,
        zero_crossing_rate=zcr,
    )


# --- полосные статистики ------------------------------------------------

@dataclass(frozen=True)
class BandStatistics:
    """Статистики одного частотного диапазона (§7.2)."""

    name: str
    low_hz: float
    high_hz: float
    rms: float
    crest: float
    kurtosis: float
    ratio_to_full_rms: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            'name': self.name,
            'low_hz': self.low_hz,
            'high_hz': self.high_hz,
            'rms': round(self.rms, 6),
            'crest': round(self.crest, 4),
            'kurtosis': round(self.kurtosis, 4),
            'ratio_to_full_rms': round(self.ratio_to_full_rms, 4),
        }


def bandpass_fft(
    values: Sequence[float] | np.ndarray,
    fs: float,
    band: Tuple[float, float],
) -> np.ndarray:
    """Полосовой сигнал через маску FFT (без scipy и без фильтров)."""
    array = _as_values(values)
    sample_rate = float(fs)
    if sample_rate <= 0:
        raise ValueError('fs должен быть > 0')
    spectrum = np.fft.rfft(array)
    frequencies = np.fft.rfftfreq(array.size, 1.0 / sample_rate)
    spectrum[(frequencies < band[0]) | (frequencies > band[1])] = 0.0
    return np.fft.irfft(spectrum, n=array.size)


def compute_band_statistics(
    values: Sequence[float] | np.ndarray,
    fs: float,
    bands: Optional[Mapping[str, Sequence[float]]] = None,
) -> List[BandStatistics]:
    """Полосные статистики LF/MF/HF/VHF."""
    array = _as_values(values)
    sample_rate = float(fs)
    if sample_rate <= 0:
        raise ValueError('fs должен быть > 0')

    full_rms = float(np.sqrt(np.mean(np.square(array))))
    result: List[BandStatistics] = []

    for name, limits in (bands or default_bands()).items():
        low, high = float(limits[0]), float(limits[1])
        high = min(high, sample_rate / 2.0)
        if low >= high:
            continue
        band_values = bandpass_fft(array, sample_rate, (low, high))
        stats = compute_statistics(band_values)
        result.append(BandStatistics(
            name=str(name),
            low_hz=low,
            high_hz=high,
            rms=stats.rms,
            crest=stats.crest,
            kurtosis=stats.kurtosis,
            ratio_to_full_rms=(stats.rms / full_rms) if full_rms > 0 else 0.0,
        ))
    return result


def band_ratios(bands: Sequence[BandStatistics]) -> Dict[str, float]:
    """Отношения VHF/LF и HF/MF (0, если знаменатель нулевой)."""
    by_name = {item.name: item for item in bands}
    ratios: Dict[str, float] = {}
    for numerator, denominator, key in (
        ('VHF', 'LF', 'vhf_lf'),
        ('HF', 'MF', 'hf_mf'),
    ):
        top = by_name.get(numerator)
        bottom = by_name.get(denominator)
        if top is None or bottom is None or bottom.rms <= 0:
            ratios[key] = 0.0
        else:
            ratios[key] = top.rms / bottom.rms
    return ratios


# --- спектр -------------------------------------------------------------

@dataclass
class SpectrumResult:
    """Односторонний амплитудный спектр канала."""

    frequencies: np.ndarray
    amplitudes: np.ndarray
    fs: float
    n: int
    df_hz: float
    window: str = 'hann'

    @property
    def nyquist_hz(self) -> float:
        return self.fs / 2.0

    @property
    def enbw(self) -> float:
        """Эквивалентная шумовая полоса окна в бинах (Hann = 1.5)."""
        return 1.5 if self.window == 'hann' else 1.0

    def valid_mask(self, min_bin: int = 2, max_fraction: float = 0.45) -> np.ndarray:
        """Бины для поиска пиков: без 0–2 и выше 0.45·Fs."""
        mask = np.zeros(self.frequencies.size, dtype=bool)
        if self.frequencies.size > min_bin:
            mask[min_bin:] = True
        mask &= self.frequencies <= max_fraction * self.fs
        return mask

    def amplitude_at(self, frequency_hz: float, tolerance_hz: Optional[float] = None) -> float:
        """Амплитуда ближайшего бина (0, если вне допуска)."""
        if self.frequencies.size == 0:
            return 0.0
        index = int(np.argmin(np.abs(self.frequencies - frequency_hz)))
        if tolerance_hz is not None:
            if abs(self.frequencies[index] - frequency_hz) > tolerance_hz:
                return 0.0
        return float(self.amplitudes[index])


def compute_spectrum(
    values: Sequence[float] | np.ndarray,
    fs: float,
    window: str = 'hann',
    detrend: bool = True,
) -> SpectrumResult:
    """
    Амплитудный спектр с коррекцией окна ×2/Σw.

    Для синуса амплитудой A пик спектра равен A (±1 % при Hann и
    достаточном числе периодов в окне).
    """
    array = _as_values(values)
    sample_rate = float(fs)
    if sample_rate <= 0:
        raise ValueError('fs должен быть > 0')

    n = int(array.size)
    data = array - float(np.mean(array)) if detrend else array

    if window == 'hann':
        weights = np.hanning(n)
    elif window in ('none', 'rect', 'rectangular'):
        weights = np.ones(n)
    else:
        raise ValueError(f'Неизвестное окно: {window}')

    total = float(np.sum(weights))
    if total <= 0:
        raise ValueError('Сумма весов окна равна нулю')

    spectrum = np.fft.rfft(data * weights)
    amplitudes = np.abs(spectrum) / total
    amplitudes[1:] *= 2.0
    if n % 2 == 0:
        amplitudes[-1] /= 2.0

    return SpectrumResult(
        frequencies=np.fft.rfftfreq(n, 1.0 / sample_rate),
        amplitudes=amplitudes,
        fs=sample_rate,
        n=n,
        df_hz=sample_rate / n,
        window=window,
    )


@dataclass(frozen=True)
class SpectrumPeak:
    """Пик спектра и его привязка к признаку M2."""

    frequency_hz: float
    amplitude: float
    prominence: float
    bin_index: int
    feature_key: str = ''
    feature_label: str = ''
    feature_status: str = ''
    conclusion_allowed: bool = False
    delta_hz: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'frequency_hz': round(self.frequency_hz, 4),
            'amplitude': round(self.amplitude, 6),
            'prominence': round(self.prominence, 6),
            'bin_index': self.bin_index,
            'feature_key': self.feature_key,
            'feature_label': self.feature_label,
            'feature_status': self.feature_status,
            'conclusion_allowed': self.conclusion_allowed,
            'delta_hz': round(self.delta_hz, 4) if self.delta_hz is not None else None,
        }


def _local_maxima(working: np.ndarray) -> np.ndarray:
    """Индексы локальных максимумов (без scipy)."""
    if working.size < 3:
        return np.empty(0, dtype=int)
    middle = working[1:-1]
    mask = (middle > working[:-2]) & (middle >= working[2:])
    return np.flatnonzero(mask) + 1


def _prominence(working: np.ndarray, index: int) -> float:
    """Оценка prominence: амплитуда минус минимум до следующего высокого пика."""
    value = float(working[index])
    left = index
    while left > 0 and working[left - 1] <= value:
        left -= 1
    right = index
    while right < working.size - 1 and working[right + 1] <= value:
        right += 1
    left_min = float(np.min(working[left:index + 1])) if left < index else value
    right_min = float(np.min(working[index:right + 1])) if right > index else value
    return float(value - max(left_min, right_min))


def find_peaks(
    spectrum: SpectrumResult,
    count: int = 10,
    prominence_ratio: float = 0.05,
    min_distance_hz: Optional[float] = None,
) -> List[SpectrumPeak]:
    """Топ-N пиков по амплитуде с порогом prominence."""
    valid = spectrum.valid_mask()
    if not np.any(valid):
        return []

    working = np.where(valid, spectrum.amplitudes, 0.0)
    max_amplitude = float(np.max(working))
    if max_amplitude <= 0:
        return []
    threshold = max_amplitude * float(prominence_ratio)

    min_distance_bins = 1
    if min_distance_hz is not None and spectrum.df_hz > 0:
        min_distance_bins = max(1, int(round(float(min_distance_hz) / spectrum.df_hz)))

    candidates: List[Tuple[int, float]] = []
    for index in _local_maxima(working):
        prominence = _prominence(working, int(index))
        if prominence >= threshold:
            candidates.append((int(index), prominence))

    candidates.sort(key=lambda item: working[item[0]], reverse=True)

    selected: List[Tuple[int, float]] = []
    for index, prominence in candidates:
        if all(abs(index - other) >= min_distance_bins for other, _ in selected):
            selected.append((index, prominence))
        if len(selected) >= max(1, int(count)):
            break

    return [
        SpectrumPeak(
            frequency_hz=float(spectrum.frequencies[index]),
            amplitude=float(spectrum.amplitudes[index]),
            prominence=float(prominence),
            bin_index=index,
        )
        for index, prominence in selected
    ]


def classify_peaks(
    peaks: Sequence[SpectrumPeak],
    resolution: ChannelResolution,
) -> List[SpectrumPeak]:
    """
    Привязать пики к признакам M2.

    Пик считается совпавшим с признаком, если он ближе
    ``max(3·df, uncertainty_hz)``. Статус разрешимости переносится
    без изменений.
    """
    classified: List[SpectrumPeak] = []
    for peak in peaks:
        best = None
        best_delta = None
        for item in resolution.features:
            tolerance = max(3.0 * resolution.df, item.feature.uncertainty_hz)
            delta = abs(item.feature.frequency_hz - peak.frequency_hz)
            if delta <= tolerance and (best_delta is None or delta < best_delta):
                best = item
                best_delta = delta

        if best is None:
            classified.append(peak)
            continue

        classified.append(replace(
            peak,
            feature_key=best.feature.key,
            feature_label=best.feature.label,
            feature_status=best.status.value,
            conclusion_allowed=best.conclusion_allowed,
            delta_hz=best_delta,
        ))
    return classified


# --- виброскорость ------------------------------------------------------

@dataclass(frozen=True)
class VelocityResult:
    """СКЗ виброскорости в полосе 10–1000 Гц."""

    rms_mm_s: float
    low_hz: float
    high_hz: float
    band_rms_mm_s: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            'rms_mm_s': round(self.rms_mm_s, 3),
            'band_hz': [self.low_hz, self.high_hz],
            'band_rms_mm_s': round(self.band_rms_mm_s, 3),
        }


def accel_spectrum_to_velocity(
    frequencies: Sequence[float] | np.ndarray,
    amplitudes: Sequence[float] | np.ndarray,
    unit_scale: float = 1.0,
) -> np.ndarray:
    """
    Спектр ускорения -> спектр виброскорости (мм/с, амплитуда).

    Интегрирование в частотной области: ``v = a / (2πf)``.
    ``unit_scale`` переводит вход в м/с² (по умолчанию 1.0 — сырые данные
    SMP12C уже в м/с²; для входа в g передать ``G_TO_MS2``).
    Нулевые и отрицательные частоты дают 0.
    """
    freq = np.asarray(frequencies, dtype=float)
    amp = np.asarray(amplitudes, dtype=float)
    if freq.size != amp.size:
        raise ValueError('Частоты и амплитуды должны быть одной длины')
    velocity = np.zeros_like(amp, dtype=float)
    mask = freq > 0
    velocity[mask] = amp[mask] * float(unit_scale) / (2.0 * np.pi * freq[mask]) * 1000.0
    return velocity


def to_g(values: Sequence[float] | np.ndarray) -> np.ndarray:
    """Пересчитать ускорение из м/с² в g (для отображения)."""
    return np.asarray(values, dtype=float) / G_TO_MS2


def velocity_rms(
    frequencies: Sequence[float] | np.ndarray,
    amplitudes: Sequence[float] | np.ndarray,
    unit_scale: float = G_TO_MS2,
    band: Optional[Tuple[float, float]] = None,
    enbw: float = 1.0,
) -> VelocityResult:
    """
    СКЗ виброскорости по амплитудному спектру ускорения.

    ``v = a / (2πf)``; для амплитудного спектра СКЗ бина = ``v / √2``.
    ``unit_scale`` переводит вход в м/с² (по умолчанию из g), результат — мм/с.
    ``enbw`` компенсирует расширение энергии окном (Hann = 1.5).
    """
    freq = np.asarray(frequencies, dtype=float)
    amp = np.asarray(amplitudes, dtype=float)
    if freq.size != amp.size:
        raise ValueError('Частоты и амплитуды должны быть одной длины')

    low, high = band or velocity_band()
    mask = (freq >= low) & (freq <= high) & (freq > 0)

    velocity = accel_spectrum_to_velocity(freq, amp, unit_scale=unit_scale)
    scale = 0.5 / max(float(enbw), 1e-9)
    band_rms = float(np.sqrt(scale * np.sum(velocity[mask] ** 2))) if np.any(mask) else 0.0

    return VelocityResult(
        rms_mm_s=band_rms,
        low_hz=low,
        high_hz=high,
        band_rms_mm_s=band_rms,
    )


# --- полный анализ канала -----------------------------------------------

@dataclass
class ChannelAnalysis:
    """Результат M3 по одному каналу: статистики, спектр, пики, скорость."""

    sensor_id: Optional[int]
    channel: str
    fs: float
    statistics: ChannelStatistics
    bands: List[BandStatistics]
    spectrum: SpectrumResult
    peaks: List[SpectrumPeak]
    velocity: Optional[VelocityResult] = None
    resolution: Optional[ChannelResolution] = None
    note: str = ''

    def summary(self) -> Dict[str, Any]:
        return {
            'sensor_id': self.sensor_id,
            'channel': self.channel,
            'fs': self.fs,
            'statistics': self.statistics.to_dict(),
            'bands': [item.to_dict() for item in self.bands],
            'band_ratios': band_ratios(self.bands),
            'peaks': [item.to_dict() for item in self.peaks],
            'velocity': self.velocity.to_dict() if self.velocity else None,
            'conclusions': (
                len(self.resolution.conclusions()) if self.resolution else 0
            ),
            'note': self.note,
        }


def analyze_channel(
    channel: 'ChannelData',
    model: Optional[Any] = None,
    rpm: Optional[float] = None,
    peak_count: int = 10,
    bands: Optional[Mapping[str, Sequence[float]]] = None,
    unit_scale: float = 1.0,
) -> ChannelAnalysis:
    """
    Полный анализ канала: статистики, полосы, спектр, пики, скорость.

    Если RPM известен, пики привязываются к признакам M2 и получают
    статус разрешимости. Для ``LOW_W`` виброскорость не считается:
    полоса 10–1000 Гц выше Найквиста.

    ``unit_scale`` переводит отсчёты канала в м/с²: сырые данные SMP12C
    уже в м/с² (по умолчанию 1.0); для канала в g передать ``G_TO_MS2``.
    """
    values = _as_values(channel.values)
    sample_rate = float(channel.fs)
    if sample_rate <= 0:
        raise ValueError(f'Канал {channel.sensor_id}: fs не определён')
    if values.size < 8:
        raise ValueError(f'Канал {channel.sensor_id}: слишком мало отсчётов')

    channel_name = channel.channel.value if channel.channel else ''
    statistics = compute_statistics(values, sample_rate)
    band_stats = compute_band_statistics(values, sample_rate, bands)
    spectrum = compute_spectrum(values, sample_rate)
    peaks = find_peaks(spectrum, count=peak_count)

    velocity: Optional[VelocityResult] = None
    note = ''
    if channel_name in VELOCITY_FORBIDDEN_CHANNELS:
        note = 'LOW_W: полоса 10–1000 Гц недоступна (Nyquist 32–128 Гц)'
    elif sample_rate / 2.0 <= velocity_band()[0]:
        note = f'Fs {sample_rate:g} Гц: полоса виброскорости выше Найквиста'
    else:
        velocity = velocity_rms(
            spectrum.frequencies,
            spectrum.amplitudes,
            unit_scale=unit_scale,
            enbw=spectrum.enbw,
        )

    resolution: Optional[ChannelResolution] = None
    rpm_value = rpm if rpm is not None else channel.rpm
    if rpm_value is not None and float(rpm_value) > 0:
        resolution = resolve_channel(channel, model, float(rpm_value))
        peaks = classify_peaks(peaks, resolution)

    return ChannelAnalysis(
        sensor_id=channel.sensor_id,
        channel=channel_name,
        fs=sample_rate,
        statistics=statistics,
        bands=band_stats,
        spectrum=spectrum,
        peaks=peaks,
        velocity=velocity,
        resolution=resolution,
        note=note,
    )


__all__ = [
    'AnalysisConfigError',
    'BandStatistics',
    'ChannelAnalysis',
    'ChannelStatistics',
    'G_TO_MS2',
    'SpectrumPeak',
    'SpectrumResult',
    'VelocityResult',
    'accel_spectrum_to_velocity',
    'analyze_channel',
    'band_ratios',
    'bandpass_fft',
    'classify_peaks',
    'compute_band_statistics',
    'compute_spectrum',
    'compute_statistics',
    'default_bands',
    'find_peaks',
    'to_g',
    'velocity_band',
    'velocity_rms',
]
