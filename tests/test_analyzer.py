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
    (2.3, 'B'),
    (4.0, 'B'),
    (4.5, 'C'),
    (7.0, 'C'),
    (7.8, 'D'),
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
