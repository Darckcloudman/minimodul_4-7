# -*- coding: utf-8 -*-
"""M6: локальное хранилище SQLite, зоны/шкала и запись архивов."""

import math
from datetime import datetime

import numpy as np
import pytest

from kubatron.store import (
    SCHEMA_VERSION,
    RecordRow,
    SensorLevel,
    Store,
    default_db_path,
    extract_levels,
    format_db_stats,
    format_size,
    import_archive,
    import_paths,
    record_metadata,
    velocity_to_level,
    wtg_sort_key,
    zone_for_velocity,
    zone_thresholds,
)
from retrospective_window import parse_recorded_at, slope_per_week


# ─── Зоны и кусочно-линейная шкала ───

class TestScales:
    def test_thresholds_from_config(self):
        assert zone_thresholds() == (2.3, 4.5, 7.8)

    def test_zone_for_velocity(self):
        assert zone_for_velocity(None) == 'NOT_COMPUTED'
        assert zone_for_velocity(float('nan')) == 'NOT_COMPUTED'
        assert zone_for_velocity(-0.1) == 'NOT_COMPUTED'
        assert zone_for_velocity(0.0) == 'A'
        assert zone_for_velocity(2.3) == 'A'
        assert zone_for_velocity(2.31) == 'B'
        assert zone_for_velocity(4.5) == 'B'
        assert zone_for_velocity(4.51) == 'C'
        assert zone_for_velocity(7.8) == 'C'
        assert zone_for_velocity(7.81) == 'D'

    def test_velocity_to_level_piecewise(self):
        assert velocity_to_level(0.0) == 0.0
        assert velocity_to_level(2.3) == pytest.approx(1.0)
        assert velocity_to_level(4.5) == pytest.approx(2.0)
        assert velocity_to_level(7.8) == pytest.approx(3.0)
        assert velocity_to_level(15.6) == pytest.approx(3.5)
        assert velocity_to_level(1000.0) < 4.0
        assert velocity_to_level(None) is None
        assert velocity_to_level(float('nan')) is None
        assert velocity_to_level(-1.0) is None

    def test_velocity_to_level_monotonic(self):
        levels = [velocity_to_level(v) for v in
                  (0, 0.5, 2.3, 3.0, 4.5, 6.0, 7.8, 10.0, 50.0)]
        assert all(a <= b for a, b in zip(levels, levels[1:]))

    def test_wtg_sort_key(self):
        ids = ['WTG10', 'WTG2', 'WTG1', 'WTG37']
        assert sorted(ids, key=wtg_sort_key) == ['WTG1', 'WTG2', 'WTG10', 'WTG37']

    def test_format_size(self):
        assert format_size(512) == '512 Б'
        assert format_size(2048) == '2.0 КБ'
        assert format_size(5 * 1024 * 1024) == '5.0 МБ'

    def test_format_db_stats_disconnected(self):
        text = format_db_stats({'connected': False, 'db_path': 'x.db',
                                'error': 'disk I/O'})
        assert 'НЕТ ПОДКЛЮЧЕНИЯ' in text
        assert 'disk I/O' in text


# ─── Store ───

def _levels(zones=(('A', 1.0),) * 8):
    return [SensorLevel(sensor_id=sid, zone=zone, velocity_mm_s=velocity,
                        source_channel='HIGH', status='OK')
            for sid, (zone, velocity) in enumerate(zones, 1)]


class TestStore:
    def test_default_db_path_env(self, tmp_path, monkeypatch):
        target = tmp_path / 'custom.sqlite3'
        monkeypatch.setenv('KUBATRON_SQLITE_DB', str(target))
        assert default_db_path() == target

    def test_open_and_check_connection(self, tmp_path):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        check = store.check_connection()
        assert check['connected'] is True
        assert check['integrity'] == 'ok'
        with store.connection() as conn:
            assert conn.execute('PRAGMA user_version').fetchone()[0] == SCHEMA_VERSION

    def test_empty_stats(self, tmp_path):
        store = Store.open(tmp_path / 'empty.sqlite3')
        stats = store.stats()
        assert stats['connected'] is True
        assert stats['records_total'] == 0
        assert stats['turbines_total'] == 0
        assert stats['by_wtg'] == []

    def test_upsert_and_read(self, tmp_path):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        zones = [('A', 0.2), ('A', 0.3), ('A', 0.6), ('A', 0.8),
                 ('A', 0.8), ('B', 3.1), ('A', 1.0), ('A', 0.9)]
        inserted, record_id = store.upsert_record(
            wtg_id='WTG1', record_number='56748',
            recorded_at='2026-12-02 19:59:55', rpm=1123.0, power_kw=3456.0,
            levels=_levels(zones), source_path='WTG1.zip', file_hash='abc',
        )
        assert inserted is True and record_id == 1

        rows = store.records_for_wtg('WTG1')
        assert len(rows) == 1
        row = rows[0]
        assert isinstance(row, RecordRow)
        assert row.record_number == '56748'
        assert row.recorded_at == '2026-12-02 19:59:55'
        assert row.rpm == 1123.0 and row.power_kw == 3456.0
        assert row.zones() == ['A', 'A', 'A', 'A', 'A', 'B', 'A', 'A']
        assert row.velocities() == [0.2, 0.3, 0.6, 0.8, 0.8, 3.1, 1.0, 0.9]
        assert row.level(6).zone == 'B'
        assert row.level(6).velocity_mm_s == 3.1

    def test_dedup_by_key_and_hash(self, tmp_path):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        first = store.upsert_record(
            wtg_id='WTG1', record_number='56748',
            recorded_at='2026-12-02 19:59:55', levels=_levels(), file_hash='h1',
        )
        again = store.upsert_record(
            wtg_id='WTG1', record_number='56748',
            recorded_at='2026-12-02 19:59:55', levels=_levels(), file_hash='h1',
        )
        assert first[0] is True and again == (False, first[1])

        same_hash = store.upsert_record(
            wtg_id='WTG2', record_number='99999',
            recorded_at='2026-12-03 10:00:00', levels=_levels(), file_hash='h1',
        )
        assert same_hash == (False, first[1])

    def test_duplicate_merges_missing_sensors(self, tmp_path):
        """Повтор с тем же ключом дозаполняет датчики, которых не было."""
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        partial = [SensorLevel(sensor_id=1, zone='NOT_COMPUTED', status='NOT_COMPUTED')]
        first = store.upsert_record(
            wtg_id='WTG1', record_number='1', recorded_at='2026-12-02 19:59:55',
            levels=partial,
        )
        second = store.upsert_record(
            wtg_id='WTG1', record_number='1', recorded_at='2026-12-02 19:59:55',
            levels=_levels(),
        )
        assert first[0] is True and second == (False, first[1])
        row = store.records_for_wtg('WTG1')[0]
        assert row.zones() == ['A'] * 8
        assert row.velocities() == [1.0] * 8

    def test_requires_key_fields(self, tmp_path):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        with pytest.raises(ValueError):
            store.upsert_record(wtg_id='', record_number='1',
                                recorded_at='2026-12-02 19:59:55')

    def test_list_turbines_sorted_and_stats(self, tmp_path):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        store.upsert_record(wtg_id='WTG10', record_number='1',
                            recorded_at='2026-12-01 10:00:00', levels=_levels())
        store.upsert_record(wtg_id='WTG2', record_number='2',
                            recorded_at='2026-12-01 11:00:00', levels=_levels())
        store.upsert_record(wtg_id='WTG2', record_number='3',
                            recorded_at='2026-12-02 11:00:00', levels=_levels())

        turbines = store.list_turbines()
        assert [item['wtg_id'] for item in turbines] == ['WTG2', 'WTG10']
        assert [item['count'] for item in turbines] == [2, 1]

        stats = store.stats()
        assert stats['records_total'] == 3
        assert stats['turbines_total'] == 2
        assert [item['wtg_id'] for item in stats['by_wtg']] == ['WTG2', 'WTG10']
        assert stats['size_bytes'] > 0

    def test_period_filter_and_series(self, tmp_path):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        for number, date in (('1', '2026-11-01 10:00:00'),
                             ('2', '2026-12-01 10:00:00'),
                             ('3', '2026-12-15 10:00:00')):
            store.upsert_record(wtg_id='WTG7', record_number=number,
                                recorded_at=date, levels=_levels())
        rows = store.records_for_wtg('WTG7', date_from='2026-12-01 00:00:00',
                                     date_to='2026-12-31 23:59:59')
        assert [row.record_number for row in rows] == ['2', '3']
        series = store.series_for_wtg('WTG7')
        assert len(series) == 3
        assert len(series[0]['levels']) == 8


# ─── Запись архивов ───

class _FakeParser:
    turbine_metadata = {
        'record_number': '56748',
        'record_datetime': '02/12/2026 19:59:55',
        'wtg_id': 'WTG1',
    }

    def get_turbine_metrics(self):
        return {
            'wtg_id': 'WTG1',
            'record_datetime': '02/12/2026 19:59:55',
            'generator_speed_rpm': 1123.0,
            'power_kw': 3456.0,
        }

    def get_sensor_data(self, sensor_id):
        fs = 2560.0
        n = 512
        t = np.arange(n) / fs
        sine = np.sin(2 * np.pi * 50.0 * t)
        if sensor_id == 1:
            return {'high_freq': sine * 1.0, 'high_freq_fs': fs,
                    'acceleration': sine * 2.0, 'acceleration_fs': fs}
        if sensor_id == 2:
            return {'velocity': sine, 'velocity_fs': fs}  # LOW запрещён
        if sensor_id == 3:
            return {'high_freq': sine * 1.0, 'high_freq_fs': fs}
        return None


class TestExtractLevels:
    def test_record_metadata(self):
        meta = record_metadata(_FakeParser())
        assert meta == {
            'wtg_id': 'WTG1',
            'record_number': '56748',
            'recorded_at': '2026-12-02 19:59:55',
            'rpm': 1123.0,
            'power_kw': 3456.0,
        }

    def test_levels_max_high_filter_and_low_forbidden(self):
        levels = extract_levels(_FakeParser())
        assert len(levels) == 8
        assert [lvl.sensor_id for lvl in levels] == list(range(1, 9))

        # Датчик 1: максимум из HIGH и FILTER → FILTER, ≈4.50 мм/с (чуть выше
        # границы 4.5 → зона C)
        assert levels[0].source_channel == 'FILTER'
        assert levels[0].velocity_mm_s == pytest.approx(4.5022, rel=1e-3)
        assert levels[0].zone == 'C'

        # Датчик 2: только LOW → не считается
        assert levels[1].zone == 'NOT_COMPUTED'
        assert levels[1].velocity_mm_s is None
        assert levels[1].status == 'NOT_COMPUTED'

        # Датчик 3: HIGH, синус 1 m/s² → 2.25 мм/с, зона A
        assert levels[2].source_channel == 'HIGH'
        assert levels[2].velocity_mm_s == pytest.approx(2.2513, rel=1e-3)
        assert levels[2].zone == 'A'

        # Датчики 4–8: нет данных
        assert all(lvl.zone == 'NOT_COMPUTED' for lvl in levels[3:])


class TestImportArchive:
    def test_import_sample_zip_and_dedup(self, tmp_path, sample_zip):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        report = import_archive(store, sample_zip)
        assert report['error'] is None
        assert report['inserted'] is True
        assert report['wtg_id'] == 'WTG35'
        assert report['record_number'] == '36106'
        assert report['recorded_at'] == '2025-10-03 00:43:39'
        assert len(report['levels']) == 8
        assert all(level['zone'] != 'NOT_COMPUTED' for level in report['levels'])

        again = import_archive(store, sample_zip)
        assert again['inserted'] is False
        assert again['record_id'] == report['record_id']
        assert store.stats()['records_total'] == 1

    def test_partial_zip_marks_missing_sensors(self, tmp_path, partial_zip):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        report = import_archive(store, partial_zip)
        assert report['inserted'] is True
        zones = [level['zone'] for level in report['levels']]
        assert zones[:2] != ['NOT_COMPUTED', 'NOT_COMPUTED']
        assert zones[2:] == ['NOT_COMPUTED'] * 6

    def test_import_paths_missing_file(self, tmp_path, sample_zip):
        store = Store.open(tmp_path / 'kubatron.sqlite3')
        summary = import_paths(store, [sample_zip, tmp_path / 'missing.zip'])
        assert summary['added'] == 1
        assert summary['errors'] == 1
        assert len(summary['sources']) == 2


# ─── RWD-контейнеры (вложенный ZIP) ───

class TestRwdAdapter:
    def test_rwd_archive_read_and_import(self, tmp_path, sample_zip):
        import zipfile
        from parsers.archive_adapter import adapt_archive_result
        from kubatron.parsers.archive_reader import ArchiveReader

        rwd = tmp_path / 'W1436 WTG35 SMP_RWD_20251003.zip'
        with zipfile.ZipFile(rwd, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(sample_zip, sample_zip.name)

        result = ArchiveReader().read(rwd)
        assert result.ok is True
        adapters = adapt_archive_result(result)
        assert len(adapters) == 1

        adapter = adapters[0]
        meta = record_metadata(adapter)
        assert meta['wtg_id'] == 'WTG35'
        assert meta['record_number'] == '36106'
        assert meta['recorded_at'] == '2025-10-03 00:43:39'
        assert meta['rpm'] == 1120.0
        assert meta['power_kw'] == 3416.0

        data = adapter.get_sensor_data(1)
        assert data['high_freq'] is not None and data['high_freq_fs'] > 0
        assert data['acceleration'] is not None
        assert data['velocity'] is not None
        assert data['low_freq'] is not None

        store = Store.open(tmp_path / 'rwd.sqlite3')
        report = import_archive(store, rwd, parser=adapter)
        assert report['error'] is None
        assert report['inserted'] is True
        assert store.stats()['records_total'] == 1

    def test_main_build_archive_without_filename_date(self, tmp_path, sample_zip):
        import zipfile
        import main
        from parsers.archive_adapter import adapt_archive_result
        from kubatron.parsers.archive_reader import ArchiveReader

        rwd = tmp_path / 'W1436 WTG35 SMP_RWD_20251003.zip'
        with zipfile.ZipFile(rwd, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(sample_zip, sample_zip.name)

        result = ArchiveReader().read(rwd)
        adapter = adapt_archive_result(result)[0]
        viewer = main.CascadeSpectrumViewer()
        archive = viewer._build_archive(str(rwd), adapter)
        assert archive['wtg'] == 'WTG35'
        assert archive['record_num'] == '36106'
        assert archive['date'] == '03.10.2025'
        assert archive['time'] == '00:43:39'


# ─── Помощники Retrospective ───

class TestRetrospectiveHelpers:
    def test_parse_recorded_at(self):
        assert parse_recorded_at('2026-12-02 19:59:55') == datetime(2026, 12, 2, 19, 59, 55)
        assert parse_recorded_at('02.12.2026 19:59:55') == datetime(2026, 12, 2, 19, 59, 55)
        assert parse_recorded_at('not a date') is None

    def test_slope_per_week(self):
        base = datetime(2026, 12, 1)
        points = [(base, 1.0), (datetime(2026, 12, 8), 2.0),
                  (datetime(2026, 12, 15), 3.0)]
        assert slope_per_week(points) == pytest.approx(1.0)
        assert slope_per_week([(base, 1.0)]) is None
        assert slope_per_week([]) is None
