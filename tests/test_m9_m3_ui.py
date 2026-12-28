# -*- coding: utf-8 -*-
"""M9 (остаток): VibrationAnalyzer как фасад над M3, UI считает через M3.

Проверяется:
- старый ``VibrationAnalyzer`` даёт те же спектр, виброскорость, зону и
  переводы единиц, что и ядро M3 (``compute_spectrum``, ``velocity_rms``,
  ``zone_for_velocity``), с точностью до Nyquist-бина;
- ``main.py`` больше не использует ``VibrationAnalyzer``: спектр, ISO-уровень,
  зоны, пороги и полоса виброскорости берутся из M3 и ``config/*.json``;
- граница зоны D в индикаторе строгая (``>``), как в ``zone_for_velocity``.
"""

from pathlib import Path

import numpy as np
import pytest

import main
from kubatron.analysis import (
    accel_spectrum_to_velocity,
    compute_spectrum,
    to_g,
    velocity_band,
    velocity_rms,
)
from kubatron.store.scales import zone_for_velocity, zone_thresholds

ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = ROOT / 'test_data' / 'm2_record'

# Golden-значения датчика 4 HIGH_W из test_data/m2_record (до перехода на M3)
GOLDEN_SENSOR4_ISO = 5.093562397020037
GOLDEN_SENSOR4_AMPLITUDE = 2.628279706199707


@pytest.fixture(scope='module')
def real_record():
    """Запись из test_data/m2_record через M0 ArchiveReader."""
    if not TEST_DATA.exists():
        pytest.skip(f'Нет тестовых данных: {TEST_DATA}')
    from kubatron.parsers.archive_reader import ArchiveReader
    return ArchiveReader().read(TEST_DATA).records[0]


@pytest.fixture(scope='module')
def real_high_channel(real_record):
    from kubatron.parsers.channel_data import Channel
    channel = real_record.channel(4, Channel.HIGH_W)
    assert channel is not None
    return channel


def _plot_2d(viewer, sample_zip):
    """Подготовить 2D-график по одной записи (как в test_ui_smoke)."""
    from parsers.rd2_parser import MultiSensorRD2Parser
    parser = MultiSensorRD2Parser(str(sample_zip))
    assert parser.parse() is True
    archive = viewer._build_archive(str(sample_zip), parser)
    viewer.archives = [archive]
    viewer.selected_indices = {0}
    viewer.use_archives = True
    viewer._update_checkboxes()
    viewer._mode_click(None)
    assert viewer.analysis_mode == '2D'
    assert viewer.load_spectra(2, 'HIGH') is True
    viewer._has_data = True
    viewer.plot_cascade('2D test')


# ─── Часть 1: VibrationAnalyzer — фасад над M3 ───

class TestAnalyzerFacade:
    def test_legacy_spectrum_matches_m3_except_nyquist(self, real_high_channel):
        from parsers.rd2_parser import VibrationAnalyzer

        values = np.asarray(real_high_channel.values, dtype=float)
        fs = real_high_channel.fs
        freq, amp = VibrationAnalyzer.calculate_spectrum(values, fs)
        spectrum = compute_spectrum(values, fs, window='none', detrend=False)
        m3_freq = spectrum.frequencies[1:]
        m3_amp = spectrum.amplitudes[1:]

        assert np.array_equal(freq, m3_freq)
        assert amp.shape == m3_amp.shape == (8192,)
        # Все бины, кроме последнего (Nyquist), совпадают с прежним расчётом
        assert np.max(np.abs(amp[:-1] - m3_amp[:-1])) == 0.0
        # M3 не удваивает Nyquist-бин: амплитуда = |X[N/2]| / N, а не ×2/N
        nyquist_expected = abs(np.fft.rfft(values)[-1]) / values.size
        assert amp[-1] == pytest.approx(nyquist_expected, rel=1e-9)
        assert 2.0 * amp[-1] == pytest.approx(0.013758, abs=1e-5)
        assert amp.max() == pytest.approx(GOLDEN_SENSOR4_AMPLITUDE, rel=1e-9)

    def test_legacy_iso_matches_m3_velocity_rms(self, real_high_channel):
        from parsers.rd2_parser import VibrationAnalyzer

        values = np.asarray(real_high_channel.values, dtype=float)
        fs = real_high_channel.fs
        freq, amp = VibrationAnalyzer.calculate_spectrum(values, fs)
        level = VibrationAnalyzer.iso_velocity_rms(freq, amp)
        expected = velocity_rms(freq, amp, unit_scale=1.0, enbw=1.0).rms_mm_s

        assert level == pytest.approx(GOLDEN_SENSOR4_ISO, rel=1e-9)
        assert level == pytest.approx(expected, rel=1e-12)
        assert VibrationAnalyzer.determine_zone(level) == 'C'

    def test_determine_zone_matches_core_on_boundaries(self):
        from parsers.rd2_parser import VibrationAnalyzer

        for value in (0.0, 2.0, 2.3, 2.31, 4.5, 4.51, 7.8, 7.81, 20.0):
            assert VibrationAnalyzer.determine_zone(value) == zone_for_velocity(value), value

    def test_facade_sine_iso_zone_c(self):
        """Синтетика: синус 3 м/с² @ 50 Гц -> 6.75 мм/с, зона C."""
        from parsers.rd2_parser import VibrationAnalyzer

        fs, n = 2560.0, 512
        t = np.arange(n) / fs
        values = 3.0 * np.sin(2.0 * np.pi * 50.0 * t)
        freq, amp = VibrationAnalyzer.calculate_spectrum(values, fs)
        level = VibrationAnalyzer.iso_velocity_rms(freq, amp)

        assert level == pytest.approx(3.183 * 3 / np.sqrt(2), rel=0.02)
        assert VibrationAnalyzer.determine_zone(level) == 'C'

    def test_facade_units_match_m3(self):
        from parsers.rd2_parser import VibrationAnalyzer

        freq = np.array([0.0, 50.0])
        amp = np.array([5.0, 1.0])
        assert np.array_equal(
            VibrationAnalyzer.accel_spectrum_to_velocity(freq, amp),
            accel_spectrum_to_velocity(freq, amp, unit_scale=1.0),
        )
        values = np.array([1.0, VibrationAnalyzer.G])
        assert np.array_equal(VibrationAnalyzer.to_g(values), to_g(values))


# ─── Часть 2: UI считает через M3 и конфиг ───

class TestUiOnM3:
    def test_spectrum_points_matches_m3(self):
        values = np.linspace(-1.0, 1.0, 1024)
        fs = 1024.0
        points = main.CascadeSpectrumViewer._spectrum_points(values, fs)
        spectrum = compute_spectrum(values, fs, window='none', detrend=False)
        assert len(points) == spectrum.frequencies.size - 1
        assert np.allclose([p[0] for p in points], spectrum.frequencies[1:])
        assert np.allclose([p[1] for p in points], spectrum.amplitudes[1:])
        assert main.CascadeSpectrumViewer._spectrum_points([], fs) is None

    def test_spectrum_for_real_record_matches_m3(self, viewer, real_record):
        from kubatron.parsers.channel_data import Channel

        records, _legacy, _result = main.CascadeSpectrumViewer._read_records(
            str(TEST_DATA))
        archive = viewer._build_archive(str(TEST_DATA), records[0])
        points = viewer._spectrum_for(archive, 4, 'HIGH')
        channel = real_record.channel(4, Channel.HIGH_W)
        spectrum = compute_spectrum(channel.values, channel.fs,
                                    window='none', detrend=False)
        assert points is not None
        assert len(points) == spectrum.frequencies.size - 1
        assert max(p[1] for p in points) == pytest.approx(GOLDEN_SENSOR4_AMPLITUDE, rel=1e-9)

    def test_iso_for_matches_m3_velocity(self, viewer, sample_zip):
        _plot_2d(viewer, sample_zip)
        label = next(iter(viewer.spectra_data))
        points = viewer.spectra_high[label]
        freq = np.array([p[0] for p in points], dtype=float)
        amp = np.array([p[1] for p in points], dtype=float)
        expected = velocity_rms(freq, amp, unit_scale=1.0, enbw=1.0).rms_mm_s

        level, zone = viewer._iso_for(label)

        assert level == pytest.approx(expected, rel=1e-12)
        assert zone == zone_for_velocity(level)
        # Синтетика: 1 м/с² @ 50 Гц -> ~2.25 мм/с -> зона A
        assert 0.1 < level < 2.3 and zone == 'A'

    def test_sensor_zone_real_record_matches_core(self, viewer, real_record):
        records, _legacy, _result = main.CascadeSpectrumViewer._read_records(
            str(TEST_DATA))
        archive = viewer._build_archive(str(TEST_DATA), records[0])
        viewer.archives = [archive]

        zone = viewer._sensor_zone(archive, 4)

        level, cached_zone = viewer.archive_iso[(archive['label'], 4)]
        assert zone == cached_zone == zone_for_velocity(level) == 'C'
        assert level == pytest.approx(GOLDEN_SENSOR4_ISO, rel=1e-9)

    def test_iso_from_points_empty_returns_none(self):
        assert main.CascadeSpectrumViewer._iso_from_points(None) is None
        assert main.CascadeSpectrumViewer._iso_from_points([]) is None

    def test_iso_zones_use_config_thresholds(self, viewer, sample_zip, monkeypatch):
        _plot_2d(viewer, sample_zip)
        monkeypatch.setattr(main, 'zone_thresholds', lambda: (1.0, 2.0, 3.0))
        viewer.y_mode = 'velocity'
        viewer.show_envelope = False
        viewer.show_cepstrum = False
        viewer.threshold_lines = []
        viewer.zone_spans = []
        # Как при полной перерисовке (_draw_lines): убираем прежние подписи
        for text in list(viewer.ax.texts):
            text.remove()
        viewer.ax.set_ylim(0, 10)
        viewer._draw_iso_zones()

        assert len(viewer.threshold_lines) == 3
        assert len(viewer.zone_spans) == 4
        labels = [t.get_text().strip() for t in viewer.ax.texts]
        assert any(text.startswith('1 ') for text in labels)
        assert any(text.startswith('2 ') for text in labels)
        assert any(text.startswith('3 ') for text in labels)
        assert not any(text.startswith('2.3 ') for text in labels)

    def test_gauge_boundary_zone_d_is_strict(self, viewer):
        viewer.iso_levels = {'x': 7.8}
        viewer.spectra_data = {'x': [(10.0, 1.0)]}
        viewer._draw_iso_gauge()
        title = viewer.gauge_ax.get_title()
        assert 'зона C' in title
        assert 'критично' not in title

        viewer.iso_levels = {'x': 7.81}
        viewer._draw_iso_gauge()
        assert 'зона D (критично)' in viewer.gauge_ax.get_title()

    def test_gauge_threshold_labels_from_config(self, viewer, monkeypatch):
        monkeypatch.setattr(main, 'zone_thresholds', lambda: (1.0, 2.0, 3.0))
        viewer.iso_levels = {}
        viewer.spectra_data = {}
        viewer._draw_iso_gauge()
        labels = [t.get_text() for t in viewer.gauge_ax.texts]
        assert labels[:3] == ['1', '2', '3']

    def test_velocity_band_and_thresholds_are_config_values(self):
        assert zone_thresholds() == (2.3, 4.5, 7.8)
        assert velocity_band() == (10.0, 1000.0)
        assert main.zone_thresholds() == zone_thresholds()
        assert main.velocity_band() == velocity_band()
