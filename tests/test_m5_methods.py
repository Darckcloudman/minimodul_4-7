# -*- coding: utf-8 -*-
"""Тесты M5: огибающая, кепстр и наблюдаемость ШИМ на модели M2."""

import numpy as np
import pytest

from kubatron.analysis import (
    FrequencyModel,
    compute_cepstrum,
    compute_envelope,
    cepstrum_peaks,
    envelope_features,
    load_frequency_config,
    match_envelope_peaks,
    pwm_observability,
    select_envelope_band,
)

RPM = 1125.0
FS = 25600.0


def _am_signal(fs=FS, n=65536, carrier=8000.0, modulation=130.6, depth=0.6):
    """Амплитудно-модулированный сигнал: несущая + боковые полосы."""
    t = np.arange(n, dtype=float) / fs
    return (1.0 + depth * np.sin(2 * np.pi * modulation * t)) * np.sin(
        2 * np.pi * carrier * t
    )


# --- полоса демодуляции -------------------------------------------------

def test_hf_sensor_uses_5_10_khz_band():
    band = select_envelope_band(FS, sensor_id=4, n=53248)
    assert band.observable is True
    assert band.band_hz == (5000.0, 10000.0)
    assert '5–10' in band.reason


def test_other_sensor_uses_mid_band():
    band = select_envelope_band(FS, sensor_id=2, n=53248)
    assert band.observable is True
    assert band.band_hz == (1000.0, 5000.0)


def test_low_fs_envelope_not_observable():
    band = select_envelope_band(2560.0, sensor_id=2, n=512)
    assert band.observable is False
    assert band.band_hz is None


def test_envelope_band_resolution_gate():
    band = select_envelope_band(FS, sensor_id=4, n=1024)
    assert band.observable is False
    assert 'df=' in band.reason


def test_band_from_config_override():
    import json
    config = json.loads(json.dumps(load_frequency_config()))
    config['envelope'] = {'hf_band_hz': [6000.0, 12000.0], 'hf_sensors': [7]}
    band = select_envelope_band(FS, sensor_id=7, n=53248, config=config)
    assert band.band_hz == (6000.0, 12000.0)


# --- расчёт спектра огибающей ------------------------------------------

def test_envelope_peak_at_modulation_frequency():
    signal = _am_signal()
    result = compute_envelope(signal, FS, (5000.0, 10000.0))
    assert result.freq.size > 0
    assert result.df_hz == pytest.approx(FS / 65536)
    peak = float(result.freq[int(np.argmax(result.amp))])
    assert peak == pytest.approx(130.6, abs=1.0)


def test_envelope_rejects_band_above_nyquist():
    with pytest.raises(ValueError):
        compute_envelope(_am_signal(n=1024), FS, (12000.0, 20000.0))


def test_envelope_rejects_non_finite():
    values = _am_signal(n=4096)
    values[10] = np.nan
    with pytest.raises(ValueError):
        compute_envelope(values, FS, (5000.0, 10000.0))


# --- привязка к модели M2 ------------------------------------------------

def test_envelope_features_sg3x_hss():
    model = FrequencyModel()
    features = {item.key: item for item in envelope_features(model, RPM, 4)}
    assert features['SG3X_HSS_BPFO'].frequency_hz == pytest.approx(130.6, abs=0.1)
    assert features['SG3X_HSS_BPFI'].frequency_hz == pytest.approx(206.9, abs=0.1)
    assert features['SG3X_HSS_2xBPFO'].frequency_hz == pytest.approx(261.2, abs=0.2)
    # Неподтверждённые геометрии 32038/32238 в огибающую не попадают
    assert all(not key.startswith('32038') for key in features)
    assert all(item.verified for item in features.values())


def test_envelope_features_sensor_without_verified_bearing():
    model = FrequencyModel()
    assert envelope_features(model, RPM, 2) == []


def test_match_envelope_peaks_finds_bpfo():
    model = FrequencyModel()
    signal = _am_signal(modulation=130.6)
    result = compute_envelope(signal, FS, (5000.0, 10000.0))
    features = envelope_features(model, RPM, 4)
    rows = match_envelope_peaks(result, features, max_freq_hz=500.0)
    assert rows
    best = next(row for row in rows if row['feature'].key == 'SG3X_HSS_BPFO')
    assert best['peak_hz'] == pytest.approx(130.6, abs=1.0)
    assert best['snr'] > 1.0
    assert abs(best['deviation_pct']) < 2.0


# --- кепстр --------------------------------------------------------------

def test_cepstrum_finds_repetition_period():
    fs, n = 25600.0, 65536
    period_samples = 196  # 25600 / 130.6 ≈ 196
    values = np.zeros(n)
    values[::period_samples] = 1.0
    result = compute_cepstrum(values, fs)
    peaks = cepstrum_peaks(result, top_n=1)
    assert peaks
    assert peaks[0].frequency_hz == pytest.approx(fs / period_samples, rel=1e-3)
    assert peaks[0].quefrency_s == pytest.approx(period_samples / fs, rel=1e-3)


def test_cepstrum_rejects_short_signal():
    with pytest.raises(ValueError):
        compute_cepstrum([1.0, 2.0, 3.0], 1000.0)


# --- ШИМ ----------------------------------------------------------------

def test_pwm_observable_in_filter_channel():
    result = pwm_observability(FS)
    assert result.observable is True
    assert result.overlap_fraction == pytest.approx(1.0)
    assert result.overlap_hz == (2000.0, 4000.0)


def test_pwm_partially_visible():
    result = pwm_observability(5120.0)
    assert result.observable is False
    assert result.overlap_fraction == pytest.approx(0.28)
    assert result.overlap_hz == (2000.0, 2560.0)


def test_pwm_not_visible():
    result = pwm_observability(128.0)
    assert result.observable is False
    assert result.overlap_fraction == 0.0
