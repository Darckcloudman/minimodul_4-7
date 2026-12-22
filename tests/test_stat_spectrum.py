# -*- coding: utf-8 -*-
"""
Тесты M3: статистики канала и спектральный анализ.

Критерии приёмки этапа:
- синус 1.0 → амплитуда 1.0 ± 1 %;
- kurtosis: синус 1.5, гауссов шум 3.0 (fisher=False);
- сумма band-RMS согласуется с общим RMS;
- виброскорость синуса совпадает с аналитикой;
- повторный расчёт даёт тот же результат.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kubatron.analysis import (
    FrequencyModel,
    accel_spectrum_to_velocity,
    analyze_channel,
    band_ratios,
    compute_band_statistics,
    compute_spectrum,
    compute_statistics,
    default_bands,
    find_peaks,
    to_g,
    velocity_band,
    velocity_rms,
)
from kubatron.analysis.analysis_stat_spectrum import G_TO_MS2
from kubatron.parsers.archive_reader import ArchiveReader
from kubatron.parsers.channel_data import Channel, ChannelData

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA_DIR = REPO_ROOT / 'test_data' / 'm2_record'

FS = 10240.0
N = 16384


def sine(freq: float = 100.0, amplitude: float = 1.0, fs: float = FS, n: int = N) -> np.ndarray:
    t = np.arange(n) / fs
    return amplitude * np.sin(2.0 * np.pi * freq * t)


@pytest.fixture(scope='module')
def real_channel():
    if not TEST_DATA_DIR.exists():
        pytest.skip(f'Нет тестовых данных: {TEST_DATA_DIR}')
    record = ArchiveReader().read(TEST_DATA_DIR).records[0]
    channel = record.channel(4, Channel.HIGH_W)
    assert channel is not None
    return channel


# --- конфиг -------------------------------------------------------------

def test_bands_come_from_config():
    bands = default_bands()
    assert bands['LF'] == (0.1, 30.0)
    assert bands['MF'] == (30.0, 500.0)
    assert bands['HF'] == (500.0, 2560.0)
    assert bands['VHF'] == (2000.0, 8000.0)
    assert velocity_band() == (10.0, 1000.0)


# --- общие статистики ---------------------------------------------------

def test_statistics_of_sine():
    stats = compute_statistics(sine(), FS)
    assert stats.rms == pytest.approx(1.0 / np.sqrt(2.0), rel=1e-3)
    assert stats.peak == pytest.approx(1.0, rel=1e-3)
    assert stats.crest == pytest.approx(np.sqrt(2.0), rel=1e-3)
    assert stats.kurtosis == pytest.approx(1.5, abs=0.02)
    assert stats.skewness == pytest.approx(0.0, abs=0.02)
    assert stats.peak_to_peak == pytest.approx(2.0, rel=1e-3)


def test_kurtosis_of_gaussian_noise():
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, 200_000)
    stats = compute_statistics(noise)
    assert stats.kurtosis == pytest.approx(3.0, abs=0.1)
    assert stats.skewness == pytest.approx(0.0, abs=0.05)


def test_outliers_and_zcr():
    stats = compute_statistics(sine(freq=100.0), FS)
    assert stats.outliers_4rms_per_1000 == pytest.approx(0.0, abs=1e-9)
    assert stats.zero_crossing_rate == pytest.approx(2.0 * 100.0 / FS, rel=1e-2)


def test_empty_array_rejected():
    with pytest.raises(ValueError):
        compute_statistics([])


# --- полосные статистики ------------------------------------------------

def test_band_statistics_of_sine():
    bands = {item.name: item for item in compute_band_statistics(sine(100.0), FS)}
    assert bands['MF'].rms == pytest.approx(1.0 / np.sqrt(2.0), rel=1e-2)
    assert bands['LF'].rms < 1e-6
    assert bands['HF'].rms < 1e-6
    assert bands['VHF'].rms < 1e-6


def test_band_rms_sums_to_full_rms():
    """Для синуса вся энергия в одной полосе — сумма совпадает с полным RMS."""
    values = sine(100.0)
    full = compute_statistics(values).rms
    bands = compute_band_statistics(values, FS)
    total = float(np.sqrt(sum(item.rms ** 2 for item in bands)))
    assert total == pytest.approx(full, rel=0.05)


def test_band_ratios():
    bands = compute_band_statistics(sine(100.0), FS)
    ratios = band_ratios(bands)
    assert ratios['hf_mf'] == pytest.approx(0.0, abs=1e-6)


# --- спектр и пики ------------------------------------------------------

def test_spectrum_amplitude_of_sine():
    spectrum = compute_spectrum(sine(100.0), FS)
    peak = spectrum.amplitude_at(100.0, tolerance_hz=2.0)
    assert peak == pytest.approx(1.0, rel=0.01)
    assert spectrum.df_hz == pytest.approx(FS / N)


def test_spectrum_window_none():
    spectrum = compute_spectrum(sine(100.0), FS, window='none')
    assert spectrum.amplitude_at(100.0, tolerance_hz=2.0) == pytest.approx(1.0, rel=1e-3)


def test_find_peaks_returns_main_line():
    spectrum = compute_spectrum(sine(100.0), FS)
    peaks = find_peaks(spectrum, count=5)
    assert peaks
    assert peaks[0].frequency_hz == pytest.approx(100.0, abs=2.0)
    assert peaks[0].amplitude == pytest.approx(1.0, rel=0.01)


def test_find_peaks_skips_dc_and_edge():
    values = sine(100.0) + 5.0
    spectrum = compute_spectrum(values, FS)
    peaks = find_peaks(spectrum, count=5)
    assert all(peak.frequency_hz > 2.0 * spectrum.df_hz for peak in peaks)
    assert all(peak.frequency_hz <= 0.45 * FS for peak in peaks)


# --- виброскорость ------------------------------------------------------

def test_velocity_of_sine_matches_analytic():
    """1 g на 100 Гц → v_ампл = 9.807/(2π·100) м/с = 15.61 мм/с, СКЗ = 11.04 мм/с."""
    spectrum = compute_spectrum(sine(100.0, amplitude=1.0), FS)
    result = velocity_rms(spectrum.frequencies, spectrum.amplitudes, enbw=spectrum.enbw)
    expected = 9.80665 / (2.0 * np.pi * 100.0) * 1000.0 / np.sqrt(2.0)
    assert result.rms_mm_s == pytest.approx(expected, rel=0.03)
    assert result.low_hz == 10.0 and result.high_hz == 1000.0


def test_velocity_outside_band_is_zero():
    spectrum = compute_spectrum(sine(5.0, amplitude=1.0), FS)
    result = velocity_rms(spectrum.frequencies, spectrum.amplitudes, enbw=spectrum.enbw)
    assert result.rms_mm_s == pytest.approx(0.0, abs=0.01)


def test_accel_spectrum_to_velocity():
    """1 м/с² @ 50 Гц -> 3.183 мм/с; нулевая частота -> 0; вход в g — через unit_scale."""
    velocity = accel_spectrum_to_velocity(np.array([50.0, 0.0]), np.array([1.0, 5.0]))
    assert velocity[0] == pytest.approx(1.0 / (2.0 * np.pi * 50.0) * 1000.0, rel=1e-9)
    assert velocity[0] == pytest.approx(3.183, abs=0.001)
    assert velocity[1] == 0.0
    # Для входа в g передаём G_TO_MS2 — результат тот же, что и для 1 м/с²
    as_g = accel_spectrum_to_velocity(np.array([50.0]), np.array([1.0 / G_TO_MS2]),
                                      unit_scale=G_TO_MS2)
    assert as_g[0] == pytest.approx(velocity[0], rel=1e-9)
    with pytest.raises(ValueError):
        accel_spectrum_to_velocity(np.array([1.0, 2.0]), np.array([1.0]))


def test_to_g_converts_ms2():
    assert to_g(np.array([G_TO_MS2]))[0] == pytest.approx(1.0, rel=1e-9)
    assert to_g(np.array([1.0]))[0] == pytest.approx(0.10197, abs=1e-5)


def test_analyze_channel_velocity_in_ms2_units(real_channel):
    """Сырые данные SMP12C в м/с²: velocity не завышается в 9.8 раза."""
    analysis = analyze_channel(real_channel, FrequencyModel(), peak_count=5)
    # Golden: датчик 4 HIGH_W из test_data/m2_record (Hann, полоса 10–1000 Гц)
    assert analysis.velocity.rms_mm_s == pytest.approx(4.7677, rel=0.01)
    assert analysis.velocity.rms_mm_s < 10.0


# --- канал целиком ------------------------------------------------------

def test_analyze_real_channel(real_channel):
    analysis = analyze_channel(real_channel, FrequencyModel(), peak_count=5)
    assert analysis.sensor_id == 4
    assert analysis.channel == 'HIGH_W'
    assert analysis.statistics.rms > 0
    assert analysis.bands
    assert analysis.peaks
    assert analysis.velocity is not None
    assert analysis.resolution is not None
    assert analysis.summary()['conclusions'] > 0


def test_analyze_low_window_has_no_velocity(real_channel):
    record = ArchiveReader().read(TEST_DATA_DIR).records[0]
    channel = record.channel(1, Channel.LOW_W)
    analysis = analyze_channel(channel)
    assert analysis.velocity is None
    assert 'LOW_W' in analysis.note


def test_analysis_is_deterministic(real_channel):
    first = analyze_channel(real_channel, FrequencyModel(), peak_count=5).summary()
    second = analyze_channel(real_channel, FrequencyModel(), peak_count=5).summary()
    assert first == second


def test_analyze_rejects_short_signal():
    channel = ChannelData(sensor_id=1, channel=Channel.HIGH_W, fs=1024.0, n=4,
                          values=np.zeros(4), rpm=1123.0)
    with pytest.raises(ValueError):
        analyze_channel(channel)
