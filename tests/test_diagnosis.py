# -*- coding: utf-8 -*-
"""Тесты диагностики: характерные частоты, сигнатуры, прогноз, отчёт."""

import numpy as np
import pytest

from analysis.diagnosis import (
    RATIO,
    characteristic_freqs,
    bearing_freqs,
    classify_peaks,
    detect_signatures,
    linear_prognosis,
    channel_limitations,
)
from analysis.report import build_conclusion, conclusion_to_markdown
from analysis.sensor_map import sensor_frequencies, hss_bearing_freqs


RPM = 1120.0
FS_HSS = RPM / 60.0          # 18.67 Гц
GMF3 = 29 * FS_HSS           # 541.33 Гц


def _spectrum(peaks, f_max=2000.0, df=0.5):
    """Синтетический амплитудный спектр: [(freq, amp), ...]."""
    freq = np.arange(0.0, f_max, df)
    amp = np.zeros_like(freq)
    for f0, a in peaks:
        idx = int(round(f0 / df))
        amp[idx] = a
    return freq, amp


def _sine(freq, fs, n, amp=1.0):
    t = np.arange(n) / fs
    return amp * np.sin(2 * np.pi * freq * t)


def test_characteristic_freqs_from_rpm():
    table = characteristic_freqs(RPM)
    assert table['1X HSS'] == pytest.approx(FS_HSS, rel=1e-6)
    assert table['GMF3'] == pytest.approx(GMF3, rel=1e-6)
    assert table['2xGMF3'] == pytest.approx(2 * GMF3, rel=1e-6)
    assert table['3P LSS'] == pytest.approx(3 * FS_HSS / RATIO, rel=1e-6)


def test_bearing_freqs_geometry():
    freqs = bearing_freqs('32038', FS_HSS)
    assert freqs is not None
    assert 0 < freqs['BPFO'] < freqs['BPFI']
    assert 0 < freqs['FTF'] < FS_HSS / 2
    assert bearing_freqs('unknown', FS_HSS) is None


def test_classify_peaks_finds_gmf3():
    freq, amp = _spectrum([(GMF3, 1.0), (FS_HSS, 0.5)])
    peaks = classify_peaks(freq, amp, RPM, top_n=5, df=0.5)

    labels = [p['label'] for p in peaks]
    assert labels[0] == 'GMF3'
    assert peaks[0]['freq'] == pytest.approx(GMF3, abs=0.5)
    assert '1X HSS' in labels


def test_classify_peaks_unknown_frequency():
    freq, amp = _spectrum([(333.0, 1.0)])
    peaks = classify_peaks(freq, amp, RPM, top_n=3, df=0.5)
    assert peaks[0]['label'] == 'не идентифицирован'


def test_signature_impact():
    fs, n = 2560.0, 2560
    values = _sine(50.0, fs, n, amp=0.1)
    values[500] = 5.0
    freq, amp = _spectrum([(50.0, 0.1)])

    codes = [s['code'] for s in detect_signatures(freq, amp, values, fs, RPM)]
    assert 'IMPACT' in codes


def test_signature_hf_rise():
    fs, n = 25600.0, 25600
    values = _sine(7000.0, fs, n) + 0.01 * _sine(1500.0, fs, n)
    freq, amp = _spectrum([(7000.0, 1.0)], f_max=12000.0, df=1.0)

    codes = [s['code'] for s in detect_signatures(freq, amp, values, fs, RPM)]
    assert 'HF_RISE' in codes


def test_signature_bearing_hf_hint_for_sensor_4():
    """Датчик 4: рост ВЧ 5-10 кГц даёт подсказку по BPFO/BPFI подшипника HSS."""
    fs, n = 25600.0, 25600
    values = _sine(7000.0, fs, n) + 0.01 * _sine(1500.0, fs, n)
    freq, amp = _spectrum([(7000.0, 1.0)], f_max=12000.0, df=1.0)

    sigs = detect_signatures(freq, amp, values, fs, RPM, sensor_id=4)
    bearing = [s for s in sigs if s['code'] == 'BEARING_HF']
    assert bearing
    b = hss_bearing_freqs(RPM)
    hint = bearing[0]['hint']
    assert f'{b["BPFO"]:.1f} Гц' in hint
    assert f'{b["BPFI"]:.1f} Гц' in hint

    # Для датчика 2 (главный вал) такой подсказки нет
    codes = [s['code'] for s in detect_signatures(freq, amp, values, fs, RPM, sensor_id=2)]
    assert 'BEARING_HF' not in codes


def test_sensor_frequencies_scale_with_rpm():
    base = {e['label']: e['freq'] for e in sensor_frequencies(4, 1125.0)}
    assert base['GMF3'] == pytest.approx(543.75, rel=1e-6)
    assert base['BPFO HSS'] == pytest.approx(130.6, abs=0.1)

    scaled = {e['label']: e['freq'] for e in sensor_frequencies(4, 2250.0)}
    assert scaled['GMF3'] == pytest.approx(2 * base['GMF3'], rel=1e-6)


def test_sensor_frequencies_per_sensor():
    s2 = {e['label'] for e in sensor_frequencies(2, 1125.0)}
    s4 = {e['label'] for e in sensor_frequencies(4, 1125.0)}
    assert 'GMF1' in s2 and 'GMF3' not in s2
    assert 'GMF3' in s4 and 'GMF1' not in s4
    assert sensor_frequencies(99, 1125.0) == []


def test_sensor_frequencies_families():
    """Семейства частот для чекбоксов: GMF3, BPFO, боковые GMF3."""
    fams = {e['label']: e['family'] for e in sensor_frequencies(4, 1125.0)}
    assert fams['GMF3'] == 'GMF3'
    assert fams['BPFO HSS'] == 'BPFO'
    assert fams['BPFI HSS'] == 'BPFI'
    assert fams['-1X'] == 'SIDEBANDS'
    assert fams['+1X'] == 'SIDEBANDS'
    assert fams['Водило 2'] == 'CARRIER'


def test_hss_bearing_freqs_sg3x():
    freqs = hss_bearing_freqs(1125.0)
    assert freqs['BPFO'] == pytest.approx(130.6, abs=0.1)
    assert freqs['BPFI'] == pytest.approx(206.9, abs=0.1)


def test_signature_edm_only_when_nyquist_allows():
    n = 25600
    values = _sine(11000.0, 25600.0, n) + 0.01 * _sine(1500.0, 25600.0, n)
    freq, amp = _spectrum([(11000.0, 1.0)], f_max=12800.0, df=1.0)

    codes_hf = [s['code'] for s in detect_signatures(freq, amp, values, 25600.0, RPM)]
    assert 'EDM_SUSPECT' in codes_hf

    # Nyquist 10000 Гц: полоса 10-12.5 кГц не наблюдаема
    codes_mid = [s['code'] for s in detect_signatures(freq, amp, values, 20000.0, RPM)]
    assert 'EDM_SUSPECT' not in codes_mid


def test_signature_gmf3_sidebands():
    freq, amp = _spectrum([
        (GMF3, 1.0),
        (GMF3 - FS_HSS, 0.3),
        (GMF3 + FS_HSS, 0.2),
    ])
    values = np.zeros(2560)

    codes = [s['code'] for s in detect_signatures(freq, amp, values, 2560.0, RPM)]
    assert 'GMF3_SIDEBANDS' in codes


def test_signature_electrical_100hz():
    freq, amp = _spectrum([(100.0, 1.0)])
    values = np.zeros(2560)

    codes = [s['code'] for s in detect_signatures(freq, amp, values, 2560.0, RPM)]
    assert 'ELECTRICAL_100HZ' in codes


def test_prognosis_significant_trend():
    result = linear_prognosis([0, 7, 14], [1.0, 2.0, 3.0])
    assert result['significant'] is True
    assert result['r2'] == pytest.approx(1.0, abs=1e-9)
    assert result['slope_per_week'] == pytest.approx(1.0, abs=1e-9)
    assert result['weeks_to_threshold'] == pytest.approx(4.8, abs=1e-6)


def test_prognosis_flat_and_short():
    flat = linear_prognosis([0, 7, 14], [2.0, 2.0, 2.0])
    assert flat['significant'] is False
    assert flat['weeks_to_threshold'] is None

    assert linear_prognosis([0, 7], [1.0, 2.0]) is None


def test_prognosis_decreasing_is_not_significant():
    result = linear_prognosis([0, 7, 14], [3.0, 2.0, 1.0])
    assert result['significant'] is False
    assert result['slope_per_week'] < 0


def test_channel_limitations_per_mode():
    high = ' '.join(channel_limitations('HIGH', sensor_id=2))
    assert 'Nyquist 2560' in high
    assert 'FILTER' in high

    filt = ' '.join(channel_limitations('FILTER', sensor_id=2))
    assert 'HIGH' in filt
    assert '0.48' in filt

    both = ' '.join(channel_limitations('BOTH', sensor_id=2))
    assert 'HIGH' in both


def test_build_conclusion_sections():
    records = [{
        'label': '03.10.2025 (WTG35) 1120rpm/3416kW #36106',
        'rpm': RPM, 'power': 3416.0, 'iso_level': 5.2, 'zone': 'C',
        'peaks': [{'freq': GMF3, 'amp': 1.0, 'label': 'GMF3',
                   'expected': GMF3, 'dev_pct': 0.0}],
        'crest_factor': 3.1, 'kurtosis': 3.4,
        'band_stats': {'10-50': 0.1},
        'signatures': [{'code': 'GMF3_SIDEBANDS', 'severity': 'warning',
                        'text': 'боковые GMF3', 'hint': 'износ зуба'}],
    }]
    prognosis = {'significant': True, 'r2': 0.9, 'slope_per_week': 0.5,
                 'weeks_to_threshold': 5.2, 'n_points': 3}
    text = build_conclusion(records, 2, 'HIGH', ['FFT', 'STATS'],
                            prognosis, channel_limitations('HIGH', 2))

    for block in ('СОСТОЯНИЕ', 'ПРИЗНАКИ В ЗАПИСИ', 'ПРЕДПОЛАГАЕМЫЕ НЕИСПРАВНОСТИ',
                  'ПРОГНОЗ РАЗВИТИЯ', 'ОГРАНИЧЕНИЯ'):
        assert block in text
    assert 'зона C' in text
    assert '5.2 нед' in text
    assert 'боковые GMF3' in text


def test_build_conclusion_empty_records():
    text = build_conclusion([], 2, 'HIGH', [])
    assert 'Нет данных для заключения' in text


def test_conclusion_markdown_wraps_text():
    md = conclusion_to_markdown('ТЕКСТ ЗАКЛЮЧЕНИЯ')
    assert md.startswith('# KUBATRON')
    assert '```text' in md
    assert 'ТЕКСТ ЗАКЛЮЧЕНИЯ' in md
