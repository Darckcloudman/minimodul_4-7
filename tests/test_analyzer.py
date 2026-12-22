# -*- coding: utf-8 -*-
"""Тесты VibrationAnalyzer: FFT, RMS, зоны, пики."""

import numpy as np
import pytest

from conftest import FREQ, FS, SAMPLES
from parsers.rd2_parser import VibrationAnalyzer


@pytest.fixture
def analyzer():
    return VibrationAnalyzer()


def test_spectrum_peak_frequency(analyzer):
    t = np.arange(SAMPLES) / FS
    values = np.sin(2 * np.pi * FREQ * t)

    freq, amp = analyzer.calculate_spectrum(values, FS)

    assert len(freq) == len(amp) == SAMPLES // 2
    peak_idx = int(np.argmax(amp))
    # Разрешение по частоте: FS / SAMPLES = 5 Гц
    assert freq[peak_idx] == pytest.approx(FREQ, abs=FS / SAMPLES)


def test_spectrum_removes_dc(analyzer):
    values = np.ones(256) * 5.0
    freq, amp = analyzer.calculate_spectrum(values, 1000.0)
    assert freq[0] > 0
    assert np.max(amp) < 1e-6


def test_rms_sine(analyzer):
    t = np.arange(SAMPLES) / FS
    amplitude = 2.0
    values = amplitude * np.sin(2 * np.pi * FREQ * t)

    result = analyzer.calculate_rms(values)

    assert result['total_rms'] == pytest.approx(amplitude / np.sqrt(2), rel=0.02)
    assert result['peak'] == pytest.approx(amplitude, rel=0.02)


def test_rms_windows(analyzer):
    values = np.random.default_rng(0).normal(size=4096)
    result = analyzer.calculate_rms(values, window_size=1024)
    assert len(result['rms_values']) > 0
    assert result['rms_values'][0]['index'] == 0


@pytest.mark.parametrize('value,zone', [
    (2.0, 'A'),
    (2.3, 'A'),   # граница зоны A включительно (как zone_for_velocity)
    (4.0, 'B'),
    (4.5, 'B'),   # граница зоны B включительно
    (7.0, 'C'),
    (7.8, 'C'),   # граница зоны C включительно
    (7.81, 'D'),
])
def test_determine_zone(analyzer, value, zone):
    assert analyzer.determine_zone(value) == zone


def test_find_spectrum_peaks(analyzer):
    freq = np.array([10.0, 20.0, 30.0, 40.0])
    amp = np.array([0.1, 0.9, 0.3, 0.5])

    peaks = analyzer.find_spectrum_peaks(freq, amp, top_n=2)

    assert len(peaks) == 2
    assert peaks[0]['frequency'] == 20.0
    assert peaks[1]['frequency'] == 40.0


# ─── Виброскорость и ISO 10816-21 ───

def test_input_units(analyzer):
    """Сырые данные SMP12C — в м/с², не в g (измерено на парке)."""
    assert analyzer.INPUT_UNITS == 'm/s2'


def test_accel_spectrum_to_velocity(analyzer):
    """1 м/с² на 50 Гц -> 3.18 мм/с (v = a / 2*pi*f)."""
    freq = np.array([50.0])
    amp = np.array([1.0])

    velocity = analyzer.accel_spectrum_to_velocity(freq, amp)

    expected = 1.0 / (2 * np.pi * 50.0) * 1000.0
    assert velocity[0] == pytest.approx(expected, rel=1e-9)
    assert velocity[0] == pytest.approx(3.183, abs=0.001)


def test_accel_spectrum_to_velocity_zero_freq(analyzer):
    """Нулевая частота не даёт деления на ноль."""
    velocity = analyzer.accel_spectrum_to_velocity(np.array([0.0]), np.array([5.0]))
    assert velocity[0] == 0.0


def test_to_g(analyzer):
    """1 м/с² -> 0.102 g."""
    assert analyzer.to_g(np.array([9.80665]))[0] == pytest.approx(1.0, rel=1e-9)
    assert analyzer.to_g(np.array([1.0]))[0] == pytest.approx(0.10197, abs=1e-5)


def test_iso_velocity_rms_sine(analyzer):
    """Синус 3 м/с² @ 50 Гц -> СКЗ 6.75 мм/с (зона C)."""
    t = np.arange(SAMPLES) / FS
    values = 3.0 * np.sin(2 * np.pi * FREQ * t)
    freq, amp = analyzer.calculate_spectrum(values, FS)

    level = analyzer.iso_velocity_rms(freq, amp)

    assert level == pytest.approx(3.183 * 3 / np.sqrt(2), rel=0.02)
    assert analyzer.determine_zone(level) == 'C'


def test_iso_velocity_rms_band(analyzer):
    """Сигнал вне полосы 10-1000 Гц не попадает в ISO-уровень."""
    freq = np.array([5.0, 2000.0])
    amp = np.array([1.0, 1.0])

    assert analyzer.iso_velocity_rms(freq, amp) == 0.0
