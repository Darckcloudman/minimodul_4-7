# -*- coding: utf-8 -*-
"""M9: единый парсер (M0 ArchiveReader) и качество данных (M1) в UI.

Проверяется:
- чтение архивов идёт через M0 ``ArchiveReader`` + адаптер, а старый
  ``MultiSensorRD2Parser`` остаётся fallback'ом (и включается принудительно
  переменной окружения ``KUBATRON_LEGACY_PARSER=1``);
- старый и новый путь дают одинаковые метаданные и отсчёты каналов;
- метаданные шапки записи приоритетнее имени файла;
- ``QualityReport`` считается в фоновом воркере, а UI показывает гейт:
  маркер ``⚠`` в строке списка и строку «Качество: …» для выбранной записи.
"""

import queue
import zipfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import main
from kubatron.parsers.archive_reader import ArchiveReader
from kubatron.parsers.channel_data import ArchiveResult, ArchiveStatus
from kubatron.quality.gates import (
    GateCode,
    GateScope,
    Method,
    Severity,
    fired,
)

ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = ROOT / 'test_data' / 'm2_record'


def _rwd(tmp_path, sample_zip, name='W1436 WTG35 SMP_RWD_20251003.zip'):
    """Собрать RWD-контейнер с вложенным ZIP записи."""
    rwd = tmp_path / name
    with zipfile.ZipFile(rwd, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(sample_zip, sample_zip.name)
    return rwd


def _corrupt_crc(path: Path) -> Path:
    """Испортить CRC первого члена ZIP: чтение даст ошибку CRC-32."""
    raw = bytearray(path.read_bytes())
    pos = raw.find(b'PK\x03\x04')
    if pos >= 0:
        for i in range(14, 18):
            raw[pos + i] ^= 0xFF
    pos = raw.find(b'PK\x01\x02')
    if pos >= 0:
        for i in range(16, 20):
            raw[pos + i] ^= 0xFF
    path.write_bytes(bytes(raw))
    return path


def _drain(viewer):
    """Забрать все события журнала из очереди прогресса."""
    events = []
    while not viewer._progress_queue.empty():
        events.append(viewer._progress_queue.get_nowait())
    return events


# ─── M9: единый парсер ───

class TestUnifiedReader:
    def test_read_records_prefers_m0_for_zip(self, sample_zip):
        records, legacy, result = main.CascadeSpectrumViewer._read_records(
            str(sample_zip))
        assert legacy is False
        assert result is not None and result.ok is True
        assert len(records) == 1
        # адаптер M0: API UI + отчёт качества
        assert hasattr(records[0], 'check_quality')
        assert records[0].get_sensor_data(1)['high_freq'] is not None

    def test_read_records_reads_rwd_container(self, tmp_path, sample_zip):
        rwd = _rwd(tmp_path, sample_zip)
        records, legacy, result = main.CascadeSpectrumViewer._read_records(
            str(rwd))
        assert legacy is False
        assert result.ok is True
        assert len(records) == 1

    def test_read_records_reads_directory(self):
        records, legacy, result = main.CascadeSpectrumViewer._read_records(
            str(TEST_DATA))
        assert legacy is False
        assert len(records) == 1
        assert len(records[0].record.channels) == 24

    def test_legacy_env_forces_old_parser(self, sample_zip, monkeypatch):
        monkeypatch.setenv('KUBATRON_LEGACY_PARSER', '1')
        records, legacy, result = main.CascadeSpectrumViewer._read_records(
            str(sample_zip))
        assert legacy is True
        assert result is None
        assert isinstance(records[0], main.MultiSensorRD2Parser)

    def test_falls_back_to_legacy_when_m0_empty(self, sample_zip, monkeypatch):
        def empty_read(self, path, record_type=None):
            return ArchiveResult(source=str(path), status=ArchiveStatus.EMPTY)

        monkeypatch.setattr(ArchiveReader, 'read', empty_read)
        records, legacy, result = main.CascadeSpectrumViewer._read_records(
            str(sample_zip))
        assert legacy is True
        assert isinstance(records[0], main.MultiSensorRD2Parser)
        assert result.status == ArchiveStatus.EMPTY

    def test_corrupted_archive_reports_status(self, tmp_path):
        bad = tmp_path / 'W1436 WTG35 SMP_20251003_36106_W.zip'
        with zipfile.ZipFile(bad, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('W1436 WTG35 SMP_20251003_36106_SENSOR_01_HIGH_W.rd2',
                        'not really data')
        _corrupt_crc(bad)
        records, legacy, result = main.CascadeSpectrumViewer._read_records(
            str(bad))
        assert records == []
        assert result is not None
        assert result.status == ArchiveStatus.ARCHIVE_CORRUPTED

    def test_m0_and_legacy_channels_equivalent(self, sample_zip):
        records, _legacy, _result = main.CascadeSpectrumViewer._read_records(
            str(sample_zip))
        old = main.MultiSensorRD2Parser(str(sample_zip))
        assert old.parse() is True
        new = records[0]
        for sid in range(1, 9):
            a, b = old.get_sensor_data(sid), new.get_sensor_data(sid)
            for key, fs_key in (('high_freq', 'high_freq_fs'),
                                ('velocity', 'velocity_fs'),
                                ('acceleration', 'acceleration_fs')):
                assert a[key] is not None and b[key] is not None
                assert np.allclose(a[key], b[key])
                assert a[fs_key] == b[fs_key]

    def test_m0_and_legacy_metadata_equivalent(self, viewer, sample_zip):
        records, _legacy, _result = main.CascadeSpectrumViewer._read_records(
            str(sample_zip))
        old = main.MultiSensorRD2Parser(str(sample_zip))
        assert old.parse() is True
        a = viewer._build_archive(str(sample_zip), old)
        b = viewer._build_archive(str(sample_zip), records[0])
        for key in ('label', 'wtg', 'date', 'time', 'record_num',
                    'generator_speed', 'active_power'):
            assert a[key] == b[key], key

    def test_build_archive_prefers_header_metadata(self, viewer, tmp_path):
        """Имя файла с другой датой/номером не перебивает шапку записи."""
        from conftest import build_zip

        path = build_zip(tmp_path / 'W1436 WTG35 SMP_20250101_99999_W.zip')
        records, _legacy, _result = main.CascadeSpectrumViewer._read_records(
            str(path))
        archive = viewer._build_archive(str(path), records[0])
        assert archive['record_num'] == '36106'
        assert archive['date'] == '03.10.2025'
        assert archive['wtg'] == 'WTG35'


# ─── M9: фоновый воркер и качество данных ───

class TestParseWorkerQuality:
    def _run_worker(self, viewer, paths):
        viewer._parse_cancel = False
        viewer._parse_done = 0
        viewer._parse_total = len(paths)
        viewer._parse_results = []
        viewer._progress_queue = queue.Queue()
        viewer._parse_worker([str(p) for p in paths])
        return _drain(viewer)

    def test_parse_worker_uses_m0_and_quality(self, viewer, sample_zip):
        events = self._run_worker(viewer, [sample_zip])
        assert viewer._parse_finished is True
        assert len(viewer._parse_results) == 1
        archive = viewer._parse_results[0]
        assert archive['quality'] is not None
        assert hasattr(archive['quality'], 'fired')
        assert archive['parsed'].get_quality_report() is archive['quality']
        assert any('✓' in str(e) for e in events)

    def test_parse_worker_corrupted_archive_logs_error(self, viewer, tmp_path):
        from conftest import build_zip

        bad = build_zip(tmp_path / 'W1436 WTG35 SMP_20251003_36106_W.zip',
                        sensors=(1,), filters=('HIGH',))
        _corrupt_crc(bad)
        events = self._run_worker(viewer, [bad])
        assert viewer._parse_results == []
        assert any('повреждён' in str(e) for e in events)

    def test_parse_worker_rwd_logs_rwd_marker(self, viewer, tmp_path, sample_zip):
        rwd = _rwd(tmp_path, sample_zip)
        events = self._run_worker(viewer, [rwd])
        assert len(viewer._parse_results) == 1
        assert any('RWD →' in str(e) for e in events)

    def test_legacy_worker_has_no_quality(self, viewer, sample_zip, monkeypatch):
        monkeypatch.setenv('KUBATRON_LEGACY_PARSER', '1')
        self._run_worker(viewer, [sample_zip])
        assert len(viewer._parse_results) == 1
        assert viewer._parse_results[0]['quality'] is None


# ─── M9: отображение качества в UI ───

class TestQualityUi:
    @staticmethod
    def _arch(severity=Severity.WARNING, mode='WORKING',
              blocked=(Method.TRENDS,)):
        gate = fired(
            GateCode.MODE_UNKNOWN, severity, scope=GateScope.RECORD,
            blocked_methods=tuple(blocked), reason='режим не определён',
        )
        report = SimpleNamespace(
            fired=lambda: [gate],
            blocked_methods={m: [GateCode.MODE_UNKNOWN] for m in blocked},
            operating_mode=mode,
            record_status=severity,
        )
        return {
            'label': '03.10.2025 (WTG35) 1120rpm/3416kW #36106',
            'record_num': '36106',
            'quality': report,
        }

    def test_quality_marker_and_note(self, viewer):
        arch = self._arch()
        assert viewer._quality_marker(arch) == '⚠'
        note = viewer._quality_note_text(arch)
        assert 'Качество: WARNING' in note
        assert 'режим WORKING' in note
        assert 'MODE_UNKNOWN' in note
        assert 'запрещено: TRENDS' in note

    def test_quality_ok_has_no_marker(self, viewer):
        arch = self._arch(severity=Severity.INFO, blocked=())
        assert viewer._quality_marker(arch) == ''
        note = viewer._quality_note_text(arch)
        assert note.startswith('Качество: INFO')

    def test_no_quality_report(self, viewer):
        arch = {'label': 'x', 'record_num': '1'}
        assert viewer._quality_marker(arch) == ''
        assert viewer._quality_note_text(arch) == ''

    def test_quality_marker_drawn_in_row(self, viewer):
        viewer.archives = [self._arch()]
        viewer._update_checkboxes()
        markers = [t for t in viewer.check_axes.texts if t.get_text() == '⚠']
        assert len(markers) == 1
        assert markers[0].get_color() == main.QUALITY_SEVERITY_COLORS['WARNING']

    def test_quality_note_shown_for_selected(self, viewer):
        viewer.archives = [self._arch()]
        viewer.selected_indices = {0}
        viewer._update_checkboxes()
        assert 'Качество: WARNING' in viewer.quality_note.get_text()

    def test_quality_note_cleared_without_selection(self, viewer):
        viewer.archives = [self._arch()]
        viewer.selected_indices = set()
        viewer._update_checkboxes()
        assert viewer.quality_note.get_text() == ''

    def test_quality_note_two_lines_and_truncated(self, viewer):
        """Длинный отчёт: две строки, гейты (2 + N) и запреты (3 + N)."""
        blocked = tuple(Method)
        gates = [
            fired(
                code, Severity.BLOCK, scope=GateScope.RECORD,
                blocked_methods=blocked, reason='гейт',
            )
            for code in (
                GateCode.CLIPPING_PLATEAU, GateCode.CLIPPING_ABSOLUTE,
                GateCode.WIND_SPEED_NOT_POPULATED, GateCode.PWM_BAND_NOT_OBSERVABLE,
            )
        ]
        report = SimpleNamespace(
            fired=lambda: gates,
            blocked_methods={m: [GateCode.CLIPPING_ABSOLUTE] for m in blocked},
            operating_mode='WORKING',
            record_status=Severity.BLOCK,
        )
        arch = {'label': 'x', 'record_num': '1', 'quality': report}
        note = viewer._quality_note_text(arch)
        lines = note.split('\n')
        assert len(lines) == 2
        assert lines[0].startswith('Качество: BLOCK · режим WORKING')
        assert lines[0].endswith('+2')
        assert lines[1].startswith('запрещено: ')
        assert lines[1].endswith(f'+{len(blocked) - 3}')

    def test_quality_note_at_bottom_of_panel(self, viewer):
        """Строка качества — внизу правой панели (под легендой), не над «Канал:»."""
        x, y = viewer.quality_note.get_position()
        assert x == pytest.approx(0.72)
        assert y <= 0.05
        assert viewer.quality_note.get_va() == 'top'
        # Не пересекает рамку легенды (легенда заканчивается на y=0.035)
        legend_y = viewer.legend_ax.get_position().y0
        assert y < legend_y

    def test_quality_marker_between_label_and_zones(self, viewer):
        """Маркер ⚠ не наезжает на длинную метку записи и на буквы зон."""
        viewer.archives = [self._arch()]
        viewer._sensor_zone = lambda arch, sid: 'A'
        viewer._update_checkboxes()
        viewer.fig.canvas.draw()
        renderer = viewer.fig.canvas.get_renderer()
        axes_box = viewer.check_axes.get_window_extent(renderer=renderer)
        marker = next(t for t in viewer.check_axes.texts if t.get_text() == '⚠')
        marker_x = marker.get_position()[0]
        # Раскладка колонок компактная (ширина списка = кнопке «Обработать»),
        # поэтому важны относительные проверки: маркер внутри поля, правее
        # метки и левее букв зон.
        assert 0.0 < marker_x < 1.0
        # Метка самой длинной записи заканчивается левее маркера
        label = viewer.check_buttons.labels[0]
        label_box = label.get_window_extent(renderer=renderer)
        label_right = (label_box.x1 - axes_box.x0) / axes_box.width
        assert label_right < marker_x
        # Буквы зон начинаются правее маркера
        zone_xs = [t.get_position()[0] for t in viewer.check_axes.texts
                   if t.get_text() in ('A', 'B', 'C', 'D')]
        assert zone_xs and min(zone_xs) > marker_x
