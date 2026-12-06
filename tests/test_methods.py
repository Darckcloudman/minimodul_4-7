# -*- coding: utf-8 -*-
"""Тесты спектральных методов analysis/methods.py (только numpy)."""

import numpy as np
import pytest

from analysis.methods import (
    bandpass_fft,
    envelope_spectrum,
    cepstrum,
    band_rms,
    crest_factor,
    kurtosis,
)


def _sine(freq, fs, n, amp=1.0):
    t = np.arange(n) / fs
    return amp * np.sin(2 * np.pi * freq * t)


def test_bandpass_fft_keeps_in_band():
    """Полоса пропускает свою частоту и давит соседнюю."""
    fs, n = 2560.0, 2560
    x = _sine(100.0, fs, n)

    rms_in = np.sqrt(np.mean(bandpass_fft(x, fs, (50.0, 500.0)) ** 2))
    rms_out = np.sqrt(np.mean(bandpass_fft(x, fs, (200.0, 400.0)) ** 2))

    assert rms_in == pytest.approx(0.7071, abs=0.01)
    assert rms_out < 0.01


def test_bandpass_fft_empty():
    assert len(bandpass_fft([], 2560.0, (10.0, 100.0))) == 0


def test_envelope_spectrum_finds_am_modulation():
    """AM: несущая 2 кГц, модуляция 25 Гц -> пик огибающей на 25 Гц."""
    fs, n = 10000.0, 10000
    t = np.arange(n) / fs
    x = (1.0 + 0.6 * np.sin(2 * np.pi * 25.0 * t)) * np.sin(2 * np.pi * 2000.0 * t)

    freq, amp = envelope_spectrum(x, fs, (500.0, 5000.0))
    peak = float(freq[int(np.argmax(amp))])

    assert peak == pytest.approx(25.0, abs=1.0)


def test_cepstrum_finds_impulse_period():
    """Импульсы каждые 0.01 с -> пик кепстра на квефренси 0.01 с."""
    fs, n = 10000.0, 10000
    x = np.zeros(n)
    x[::100] = 1.0

    q, cep = cepstrum(x, fs)
    mask = (q > 0.005) & (q < 0.02)
    q_peak = float(q[mask][int(np.argmax(cep[mask]))])

    assert q_peak == pytest.approx(0.01, abs=5e-4)


def test_band_rms_in_and_out_of_band():
    fs, n = 2560.0, 2560
    x = _sine(100.0, fs, n)

    assert band_rms(x, fs, (50.0, 500.0)) == pytest.approx(0.7071, abs=0.01)
    assert band_rms(x, fs, (300.0, 400.0)) < 0.01


def test_crest_factor_sine_and_impulse():
    fs, n = 2560.0, 2560
    sine = _sine(50.0, fs, n)
    assert crest_factor(sine) == pytest.approx(np.sqrt(2.0), abs=0.02)

    impulse = np.zeros(n)
    impulse[500] = 5.0
    assert crest_factor(impulse) > 4.0


def test_kurtosis_sine_and_impulse():
    fs, n = 2560.0, 2560
    sine = _sine(50.0, fs, n)
    assert kurtosis(sine) == pytest.approx(1.5, abs=0.05)

    impulse = np.zeros(n)
    impulse[500] = 5.0
    assert kurtosis(impulse) > 5.0


def test_empty_inputs_are_safe():
    assert crest_factor([]) == 0.0
    assert kurtosis([]) == 0.0
    assert band_rms([], 2560.0, (10.0, 100.0)) == 0.0
