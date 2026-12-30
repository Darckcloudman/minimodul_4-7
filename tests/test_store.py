# -*- coding: utf-8 -*-
"""M6: локальное хранилище SQLite, зоны/шкала и запись архивов."""

import math
import queue
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from kubatron.store import (
    SCHEMA_VERSION,
    RecordRow,
    SensorLevel,
    Store,
    db_size_bytes,
    default_db_path,
    extract_levels,
    format_db_stats,
    format_size,
    import_archive,
    import_paths,
    local_day_bounds_utc,
    local_to_utc_str,
    probe_db_file,
    record_metadata,
    sqlite_library_version,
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

    def test_stats_does_not_run_quick_check(self, tmp_path):
        store = Store.open(tmp_path / 'stats.sqlite3')
        store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2026-12-01 00:00:00', levels=_levels())
        trace = []
        real_connect = store.connect

        def traced():
            conn = real_connect()
            conn.set_trace_callback(trace.append)
            return conn

        store.connect = traced
        stats = store.stats()
        sql = ' '.join(trace).upper()
        assert stats['connected'] is True
        assert stats['records_total'] == 1
        assert 'QUICK_CHECK' not in sql

    def test_check_connection_runs_quick_check(self, tmp_path):
        store = Store.open(tmp_path / 'check.sqlite3')
        trace = []
        real_connect = store.connect

        def traced():
            conn = real_connect()
            conn.set_trace_callback(trace.append)
            return conn

        store.connect = traced
        check = store.check_connection()
        assert check['integrity'] == 'ok'
        assert any('QUICK_CHECK' in item.upper() for item in trace)

    def test_change_token_detects_db_changes(self, tmp_path):
        store = Store.open(tmp_path / 'token.sqlite3')
        first = store.change_token()
        assert first is not None
        assert store.change_token() == first      # без изменений — тот же
        store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2026-12-01 00:00:00', levels=_levels())
        second = store.change_token()
        assert second is not None
        assert second != first
        assert store.change_token() == second
        store.close()

    def test_change_token_returns_none_when_db_unavailable(self, tmp_path):
        blocker = tmp_path / 'blocker'
        blocker.write_text('x', encoding='utf-8')
        store = Store(blocker / 'kubatron.sqlite3')
        assert store.change_token() is None

    def test_migrate_skips_ddl_for_current_schema(self, tmp_path):
        path = tmp_path / 'schema_reopen.sqlite3'
        Store.open(path)
        store = Store(path)
        trace = []
        real_connect = store.connect

        def traced():
            conn = real_connect()
            conn.set_trace_callback(trace.append)
            return conn

        store.connect = traced
        store.migrate()
        sql = ' '.join(trace).upper()
        assert 'CREATE TABLE' not in sql
        assert 'USER_VERSION' in sql

    def test_upsert_commit_false_waits_for_batch_commit(self, tmp_path):
        store = Store.open(tmp_path / 'batch.sqlite3')
        conn = store.connect()
        try:
            inserted, _ = store.upsert_record(
                wtg_id='WTG1', record_number='1',
                recorded_at='2026-12-01 00:00:00', levels=_levels(),
                conn=conn, commit=False)
            assert inserted is True
            assert store.stats()['records_total'] == 0   # другое соединение
            conn.commit()
            assert store.stats()['records_total'] == 1
        finally:
            conn.close()

    def test_failed_upsert_in_batch_keeps_previous_records(self, tmp_path):
        store = Store.open(tmp_path / 'savepoint.sqlite3')
        conn = store.connect()
        try:
            store.upsert_record(
                wtg_id='WTG1', record_number='1',
                recorded_at='2026-12-01 00:00:00', levels=_levels(),
                conn=conn, commit=False)
            bad = [SensorLevel(sensor_id=1, zone='X', velocity_mm_s=1.0,
                               source_channel='HIGH', status='OK')]
            with pytest.raises(sqlite3.Error):
                store.upsert_record(
                    wtg_id='WTG2', record_number='2',
                    recorded_at='2026-12-01 00:00:00', levels=bad,
                    conn=conn, commit=False)
            conn.commit()
            assert store.stats()['records_total'] == 1
        finally:
            conn.close()

    def test_schema_is_applied_once_per_store(self, tmp_path):
        store = Store.open(tmp_path / 'schema.sqlite3')
        assert store._schema_ready is True
        conn = store.connect()
        try:
            trace = []
            conn.set_trace_callback(trace.append)
            for i in range(3):
                inserted, _ = store.upsert_record(
                    wtg_id='WTG1', record_number=str(i),
                    recorded_at=f'2026-12-0{i + 1} 00:00:00',
                    levels=_levels(), conn=conn,
                )
                assert inserted is True
        finally:
            conn.close()
        sql = ' '.join(trace).upper()
        assert 'CREATE TABLE' not in sql
        assert sql.count('INSERT INTO RECORDS') == 3

    def test_upsert_record_uses_executemany_for_levels(self, tmp_path):
        store = Store.open(tmp_path / 'many_levels.sqlite3')

        class SpyConnection:
            def __init__(self, inner):
                self.inner = inner
                self.executemany_calls = []

            def execute(self, *args, **kwargs):
                return self.inner.execute(*args, **kwargs)

            def executemany(self, sql, rows):
                rows = list(rows)
                self.executemany_calls.append((sql, rows))
                return self.inner.executemany(sql, rows)

            def commit(self):
                return self.inner.commit()

            def rollback(self):
                return self.inner.rollback()

        with store.connection() as conn:
            spy = SpyConnection(conn)
            inserted, record_id = store.upsert_record(
                wtg_id='WTG1', record_number='1',
                recorded_at='2026-12-01 00:00:00',
                levels=_levels(), conn=spy,
            )
            assert inserted is True
            assert len(spy.executemany_calls) == 1
            sql, rows = spy.executemany_calls[0]
            assert 'sensor_levels' in sql.lower()
            assert len(rows) == 8
            assert [row[1] for row in rows] == list(range(1, 9))
            saved = conn.execute(
                'SELECT sensor_id, zone, velocity_mm_s FROM sensor_levels '
                'WHERE record_id = ? ORDER BY sensor_id', (record_id,)
            ).fetchall()
            assert [int(row['sensor_id']) for row in saved] == list(range(1, 9))

    def test_direct_store_applies_schema_lazily(self, tmp_path):
        store = Store(tmp_path / 'lazy.sqlite3')
        assert store._schema_ready is False
        conn = store.connect()
        try:
            inserted, _ = store.upsert_record(
                wtg_id='WTG2', record_number='1',
                recorded_at='2026-12-01 00:00:00',
                levels=_levels(), conn=conn,
            )
            assert inserted is True
            assert store._schema_ready is True
        finally:
            conn.close()

    def test_import_parsed_archive_uses_given_connection(self, tmp_path, sample_zip):
        from parsers.rd2_parser import MultiSensorRD2Parser
        from kubatron.store import import_parsed_archive

        parser = MultiSensorRD2Parser(str(sample_zip))
        assert parser.parse() is True
        store = Store.open(tmp_path / 'conn.sqlite3')
        closed = store.connect()
        closed.close()

        failed = import_parsed_archive(store, sample_zip, parser, conn=closed)
        assert failed['inserted'] is False
        assert failed['error']
        assert store.stats()['records_total'] == 0

        report = import_parsed_archive(store, sample_zip, parser)
        assert report['inserted'] is True
        assert store.stats()['records_total'] == 1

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
            'operating_mode': 'WORKING',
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

    def test_import_skips_levels_for_complete_duplicate(
            self, tmp_path, sample_zip, monkeypatch):
        import kubatron.store.ingest as ingest_mod
        from parsers.rd2_parser import MultiSensorRD2Parser
        from kubatron.store import import_parsed_archive

        parser = MultiSensorRD2Parser(str(sample_zip))
        assert parser.parse() is True
        store = Store.open(tmp_path / 'dup.sqlite3')
        first = import_parsed_archive(store, sample_zip, parser)
        calls = []
        real = ingest_mod.extract_levels
        monkeypatch.setattr(ingest_mod, 'extract_levels',
                            lambda *a, **k: calls.append(1) or real(*a, **k))
        second = import_parsed_archive(store, sample_zip, parser)
        assert second['inserted'] is False
        assert second['record_id'] == first['record_id']
        assert second['levels'] == []
        assert calls == []

    def test_import_partial_duplicate_still_merges_sensors(self, tmp_path):
        from kubatron.store import import_parsed_archive

        class FullParser(_FakeParser):
            def get_sensor_data(self, sensor_id):
                fs, n = 2560.0, 512
                t = np.arange(n) / fs
                return {'high_freq': np.sin(2 * np.pi * 50.0 * t),
                        'high_freq_fs': fs}

        store = Store.open(tmp_path / 'merge.sqlite3')
        first = import_parsed_archive(store, 'x.zip', _FakeParser())
        assert first['levels'][3]['zone'] == 'NOT_COMPUTED'
        second = import_parsed_archive(store, 'x.zip', FullParser())
        assert second['inserted'] is False
        zones = store.records_for_wtg('WTG1')[0].zones()
        assert all(zone != 'NOT_COMPUTED' for zone in zones)


# ─── Виброскорость: потоки FFT ───

class TestExtractLevelsParallel:
    @staticmethod
    def _parser(n=20000):
        class FakeParser:
            def __init__(self):
                t = np.arange(n) / 2560.0
                self.signal = (np.sin(2 * np.pi * 50 * t)
                               + 0.1 * np.sin(2 * np.pi * 120 * t))
                self.calls = []

            def get_sensor_data(self, sensor_id):
                self.calls.append(sensor_id)
                if sensor_id in (2, 7):
                    return None
                return {
                    'high_freq': self.signal,
                    'high_freq_fs': 2560.0,
                    'acceleration': self.signal * 0.5,
                    'acceleration_fs': 2560.0,
                }

        return FakeParser()

    def test_parallel_matches_sequential(self, monkeypatch):
        import kubatron.store.ingest as ingest_mod

        parser_parallel = self._parser()
        parallel = extract_levels(parser_parallel)
        assert parser_parallel.calls == list(range(1, 9))

        monkeypatch.setattr(ingest_mod, '_PARALLEL_MIN_SAMPLES', 10 ** 12)
        parser_seq = self._parser()
        sequential = extract_levels(parser_seq)
        assert parser_seq.calls == list(range(1, 9))

        def key(level):
            return (level.sensor_id, level.zone, level.velocity_mm_s,
                    level.source_channel, level.status)

        assert [key(item) for item in parallel] == \
            [key(item) for item in sequential]
        assert [item.sensor_id for item in parallel] == list(range(1, 9))
        assert parallel[1].status == 'NOT_COMPUTED'
        assert parallel[1].zone == 'NOT_COMPUTED'
        assert parallel[0].status == 'OK'
        assert parallel[0].velocity_mm_s > 0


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

    def test_parse_worker_reuses_store_and_hash_per_file(
            self, tmp_path, monkeypatch):
        import zipfile
        import main
        import kubatron.store as store_mod
        from conftest import build_zip

        record_a = build_zip(tmp_path / 'a.zip', sensors=(1,),
                             filters=('HIGH',), record='36106')
        record_b = build_zip(tmp_path / 'b.zip', sensors=(1,),
                             filters=('HIGH',), record='36199')
        rwd = tmp_path / 'W1436 WTG35 SMP_RWD_20251003.zip'
        with zipfile.ZipFile(rwd, 'w') as zf:
            zf.write(record_a, record_a.name)
            zf.write(record_b, record_b.name)

        db_path = tmp_path / 'worker.sqlite3'
        monkeypatch.setenv('KUBATRON_SQLITE_DB', str(db_path))

        open_calls = []
        real_open = store_mod.Store.open.__func__

        def counting_open(cls, path=None):
            open_calls.append(path)
            return real_open(cls, path)

        monkeypatch.setattr(store_mod.Store, 'open', classmethod(counting_open))

        hash_calls = []
        real_sha = store_mod.file_sha256

        def counting_sha(path):
            hash_calls.append(str(path))
            return real_sha(path)

        monkeypatch.setattr(store_mod, 'file_sha256', counting_sha)

        viewer = main.CascadeSpectrumViewer()
        viewer._parse_cancel = False
        viewer._parse_done = 0
        viewer._parse_total = 1
        viewer._parse_results = []
        viewer._progress_queue = queue.Queue()
        viewer._parse_worker([str(rwd)])

        assert viewer._parse_finished is True
        assert len(viewer._parse_results) == 2
        assert len(open_calls) == 1
        assert len(hash_calls) == 1
        assert hash_calls[0] == str(rwd)
        store = Store.open(db_path)
        assert store.stats()['records_total'] == 2

    def test_parse_worker_skips_hash_for_known_key(
            self, tmp_path, monkeypatch, sample_zip):
        import main
        import kubatron.store as store_mod

        db_path = tmp_path / 'worker_dup.sqlite3'
        monkeypatch.setenv('KUBATRON_SQLITE_DB', str(db_path))
        Store.open(db_path).upsert_record(
            wtg_id='WTG35', record_number='36106',
            recorded_at='2025-10-03 00:43:39', levels=_levels())

        hash_calls = []
        real_sha = store_mod.file_sha256

        def counting_sha(path):
            hash_calls.append(str(path))
            return real_sha(path)

        monkeypatch.setattr(store_mod, 'file_sha256', counting_sha)

        viewer = main.CascadeSpectrumViewer()
        viewer._parse_cancel = False
        viewer._parse_done = 0
        viewer._parse_total = 1
        viewer._parse_results = []
        viewer._progress_queue = queue.Queue()
        viewer._parse_worker([str(sample_zip)])

        assert viewer._parse_finished is True
        assert len(viewer._parse_results) == 1     # архив виден в UI
        assert hash_calls == []                    # sha256 не считался
        assert Store.open(db_path).stats()['records_total'] == 1
        events = []
        while not viewer._progress_queue.empty():
            events.append(viewer._progress_queue.get_nowait())
        assert any('дубль' in str(item) for item in events)

    def test_parse_worker_commits_batch(self, tmp_path, monkeypatch):
        import main
        from conftest import build_zip

        db_path = tmp_path / 'worker_batch.sqlite3'
        monkeypatch.setenv('KUBATRON_SQLITE_DB', str(db_path))
        monkeypatch.setattr(main, '_PARSE_COMMIT_BATCH', 2)
        zips = [build_zip(tmp_path / f'b{i}.zip', sensors=(1,),
                          filters=('HIGH',), record=str(36200 + i))
                for i in range(3)]

        connections = []
        real_connect = Store.connect

        class CountingConn:
            def __init__(self, inner):
                self._inner = inner
                self.commits = 0

            def commit(self):
                self.commits += 1
                return self._inner.commit()

            def __getattr__(self, name):
                return getattr(self._inner, name)

        def counting_connect(self):
            conn = CountingConn(real_connect(self))
            connections.append(conn)
            return conn

        monkeypatch.setattr(Store, 'connect', counting_connect)

        viewer = main.CascadeSpectrumViewer()
        viewer._parse_cancel = False
        viewer._parse_done = 0
        viewer._parse_total = len(zips)
        viewer._parse_results = []
        viewer._progress_queue = queue.Queue()
        viewer._parse_worker([str(p) for p in zips])

        assert viewer._parse_finished is True
        assert len(viewer._parse_results) == 3
        # connections[0] — migrate в Store.open, connections[1] — импорт
        assert connections[1].commits == 2
        assert Store.open(db_path).stats()['records_total'] == 3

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


# ─── Журнал (сутки 00:00–00:00), история сканов, read-only проба БД ───

class TestJournalAndProbe:
    @staticmethod
    def _seed(store, wtg='WTG1', number='1',
              recorded_at='2026-12-26 10:00:00', created_local=None):
        """Вставить запись и выставить локальное время занесения created_at."""
        store.upsert_record(
            wtg_id=wtg, record_number=number, recorded_at=recorded_at,
            rpm=1000, power_kw=2000,
            levels=[SensorLevel(1, 'A', 1.0)])
        if created_local is not None:
            with store.connection() as conn:
                conn.execute(
                    'UPDATE records SET created_at = ? '
                    'WHERE wtg_id = ? AND record_number = ?',
                    (local_to_utc_str(created_local), wtg, number))
                conn.commit()

    def test_probe_db_file_ok(self, tmp_path):
        store = Store.open(tmp_path / 'probe.sqlite3')
        self._seed(store)
        result = probe_db_file(store.path)
        assert result['exists'] is True
        assert result['connected'] is True
        assert result['records_total'] == 1
        assert result['turbines_total'] == 1
        assert result['schema_version'] == SCHEMA_VERSION
        assert result['size_bytes'] > 0
        assert result['error'] is None
        assert result['sqlite_version'] == sqlite3.sqlite_version
        assert db_size_bytes(store.path) > 0

    def test_sqlite_library_version_matches_stdlib(self):
        """Версия SQLite — из встроенной библиотеки, а не хардкод."""
        assert sqlite_library_version() == sqlite3.sqlite_version
        assert sqlite_library_version()

    def test_probe_db_file_missing_does_not_create(self, tmp_path):
        target = tmp_path / 'missing.sqlite3'
        result = probe_db_file(target)
        assert result['exists'] is False
        assert result['connected'] is False
        assert 'не найден' in result['error']
        assert not target.exists()

    def test_probe_db_file_directory(self, tmp_path):
        result = probe_db_file(tmp_path)
        assert result['connected'] is False
        assert 'папку' in result['error']

    def test_probe_db_file_corrupt(self, tmp_path):
        target = tmp_path / 'bad.sqlite3'
        target.write_bytes(b'not a sqlite database' * 10)
        result = probe_db_file(target)
        assert result['exists'] is True
        assert result['connected'] is False
        assert result['error']

    def test_probe_db_file_is_read_only_and_reports_schema(self, tmp_path):
        """Старая БД v2: проба показывает schema_version=2 и не мигрирует её."""
        path = tmp_path / 'v2.sqlite3'
        Store.open(path)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute('DROP TABLE scan_runs')
            conn.execute('PRAGMA user_version = 2')
            conn.commit()
        finally:
            conn.close()
        result = probe_db_file(path)
        assert result['connected'] is True
        assert result['schema_version'] == 2
        conn = sqlite3.connect(str(path))
        try:
            assert conn.execute('PRAGMA user_version').fetchone()[0] == 2
        finally:
            conn.close()

    def test_local_day_bounds_utc_roundtrip(self):
        start, end = local_day_bounds_utc(datetime(2026, 12, 26, 15, 0))
        fmt = '%Y-%m-%d %H:%M:%S'
        local_start = datetime.strptime(start, fmt).replace(
            tzinfo=timezone.utc).astimezone()
        local_end = datetime.strptime(end, fmt).replace(
            tzinfo=timezone.utc).astimezone()
        assert local_start.strftime(fmt) == '2026-12-26 00:00:00'
        assert local_end.strftime(fmt) == '2026-12-27 00:00:00'

    def test_journal_stats_day_boundaries(self, tmp_path):
        store = Store.open(tmp_path / 'journal.sqlite3')
        now = datetime(2026, 12, 26, 12, 0)
        moments = {
            '1': datetime(2026, 12, 26, 0, 0, 0),      # начало суток — внутри
            '2': datetime(2026, 12, 26, 11, 59, 59),   # внутри today
            '3': datetime(2026, 12, 25, 23, 59, 59),   # вчера
            '4': datetime(2026, 12, 24, 12, 0),        # в 7-дневном окне
            '5': datetime(2026, 11, 27, 0, 0, 0),      # 30-й день — внутри
            '6': datetime(2026, 11, 26, 23, 59, 59),   # за 30 днями — вне
        }
        for number, moment in moments.items():
            self._seed(store, number=number,
                       recorded_at=f'2026-12-0{1} {number}:00:00',
                       created_local=moment)
        stats = store.journal_stats(now=now)
        assert stats['today'] == 2
        assert stats['week'] == 4
        assert stats['month'] == 5
        assert stats['total'] == 6
        assert len(stats['by_day']) == 30
        assert stats['by_day'][0] == {'date': '2026-11-27', 'count': 1}
        assert stats['by_day'][-1] == {'date': '2026-12-26', 'count': 2}
        assert stats['by_day'][-2] == {'date': '2026-12-25', 'count': 1}
        assert sum(item['count'] for item in stats['by_day']) == 5
        assert stats['range_30d'] == '27.11.2026 — 26.12.2026'
        assert stats['range_7d'] == '20.12.2026 — 26.12.2026'
        assert stats['today_span'] == '00:00–00:00'
        assert stats['today_date'] == '2026-12-26'

    def test_journal_stats_wtg_filter(self, tmp_path):
        store = Store.open(tmp_path / 'journal_wtg.sqlite3')
        now = datetime(2026, 12, 26, 12, 0)
        self._seed(store, wtg='WTG1', number='1', created_local=now)
        self._seed(store, wtg='WTG2', number='2', created_local=now)
        stats = store.journal_stats(now=now, wtg_id='WTG1')
        assert stats['today'] == 1
        assert stats['total'] == 1
        assert stats['scan_added_30d'] == 0
        assert stats['wtg_id'] == 'WTG1'

    def test_journal_stats_scan_runs_30d(self, tmp_path):
        store = Store.open(tmp_path / 'journal_scan.sqlite3')
        now = datetime(2026, 12, 26, 12, 0)
        with store.connection() as conn:
            conn.executemany(
                'INSERT INTO scan_runs (started_at, finished_at, day, added, '
                'duplicates, errors_count) VALUES (?, ?, ?, ?, ?, ?)',
                [('2026-11-27 10:00:00', '2026-11-27 10:00:05', '2026-11-27',
                  10, 2, 1),
                 ('2026-11-26 10:00:00', '2026-11-26 10:00:05', '2026-11-26',
                  100, 50, 7)])
            conn.commit()
        stats = store.journal_stats(now=now)
        assert stats['scan_added_30d'] == 10
        assert stats['scan_duplicates_30d'] == 2
        assert stats['scan_errors_30d'] == 1

    def test_journal_stats_scan_runs_periods(self, tmp_path):
        """Итоги сканов за сутки / 7 / 30 дней считаются по своим срезам."""
        store = Store.open(tmp_path / 'journal_scan_periods.sqlite3')
        now = datetime(2026, 12, 26, 12, 0)
        with store.connection() as conn:
            conn.executemany(
                'INSERT INTO scan_runs (started_at, finished_at, day, added, '
                'duplicates, errors_count) VALUES (?, ?, ?, ?, ?, ?)',
                [('2026-12-26 10:00:00', '2026-12-26 10:00:05', '2026-12-26',
                  3, 1, 0),
                 ('2026-12-23 10:00:00', '2026-12-23 10:00:05', '2026-12-23',
                  5, 2, 1),
                 ('2026-12-10 10:00:00', '2026-12-10 10:00:05', '2026-12-10',
                  7, 0, 2),
                 ('2026-11-01 10:00:00', '2026-11-01 10:00:05', '2026-11-01',
                  100, 50, 7)])
            conn.commit()
        stats = store.journal_stats(now=now)
        assert (stats['scan_added_1d'], stats['scan_duplicates_1d'],
                stats['scan_errors_1d']) == (3, 1, 0)
        assert (stats['scan_added_7d'], stats['scan_duplicates_7d'],
                stats['scan_errors_7d']) == (8, 3, 1)
        assert (stats['scan_added_30d'], stats['scan_duplicates_30d'],
                stats['scan_errors_30d']) == (15, 3, 3)

    def test_records_added_on_details(self, tmp_path):
        store = Store.open(tmp_path / 'details.sqlite3')
        self._seed(store, number='1', recorded_at='2026-12-26 10:00:00',
                   created_local=datetime(2026, 12, 26, 0, 0, 0))
        self._seed(store, wtg='WTG2', number='2',
                   recorded_at='2026-12-26 11:00:00',
                   created_local=datetime(2026, 12, 26, 11, 59, 59))
        self._seed(store, number='3', recorded_at='2026-12-25 10:00:00',
                   created_local=datetime(2026, 12, 25, 23, 59, 59))
        items = store.records_added_on('2026-12-26')
        assert [item['record_number'] for item in items] == ['1', '2']
        assert items[0]['wtg_id'] == 'WTG1'
        assert items[0]['added_at'] == '00:00:00'
        assert items[1]['added_at'] == '11:59:59'
        assert items[1]['recorded_at'] == '2026-12-26 11:00:00'
        assert 'created_at' in items[0] and 'source_path' in items[0]
        assert len(store.records_added_on('2026-12-26', wtg_id='WTG2')) == 1
        assert len(store.records_added_on('2026-12-26', limit=1)) == 1

    def test_record_scan_run_and_scan_runs_on(self, tmp_path):
        store = Store.open(tmp_path / 'runs.sqlite3')
        result = SimpleNamespace(
            started_at=datetime(2026, 12, 25, 23, 59, 50),
            finished_at=datetime(2026, 12, 26, 0, 0, 5),
            root='D:\\RAW_DATA', files_seen=10, candidates=5, new_files=2,
            added_count=2, duplicates=1, errors=['bad.zip'],
            elapsed_seconds=1.5,
        )
        store.record_scan_run(result)
        assert store.scan_runs_on('2026-12-25')['runs'] == 0
        day = store.scan_runs_on('2026-12-26')
        assert day == {'runs': 1, 'added': 2, 'duplicates': 1, 'errors': 1}
        with store.connection() as conn:
            row = conn.execute(
                'SELECT started_at, finished_at, files_seen, errors_text '
                'FROM scan_runs').fetchone()
        assert row['started_at'] == '2026-12-25 23:59:50'
        assert row['finished_at'] == '2026-12-26 00:00:05'
        assert row['files_seen'] == 10
        assert row['errors_text'] == 'bad.zip'

    def test_count_added_last_hours_sliding_window(self, tmp_path):
        store = Store.open(tmp_path / 'hours.sqlite3')
        now = datetime(2026, 12, 26, 12, 0)
        self._seed(store, number='1',
                   created_local=datetime(2026, 12, 26, 1, 0))
        self._seed(store, number='2',
                   created_local=datetime(2026, 12, 26, 0, 30))
        self._seed(store, number='3',
                   created_local=datetime(2026, 12, 25, 23, 0))  # 13 ч назад
        assert store.count_added_last_hours(12, now=now) == 2
        assert store.count_added_last_hours(24, now=now) == 3

    def test_is_connected(self, tmp_path):
        store = Store.open(tmp_path / 'conn.sqlite3')
        assert store.is_connected() is True
        blocker = tmp_path / 'blocker'
        blocker.write_text('x', encoding='utf-8')
        broken = Store(blocker / 'kubatron.sqlite3')
        assert broken.is_connected() is False
