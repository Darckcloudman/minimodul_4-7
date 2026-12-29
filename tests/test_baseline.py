# -*- coding: utf-8 -*-
"""M6: baseline по парку — конфиг, статистика, фильтры, кэш, оценка записи."""

import dataclasses
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from kubatron.store import (
    SCHEMA_VERSION,
    BaselineConfigError,
    RecordEvaluation,
    RobustStats,
    SensorLevel,
    Store,
    compute_baseline,
    evaluate_record,
    evaluate_record_rows,
    filter_reference_records,
    fleet_outliers,
    import_archive,
    import_parsed_archive,
    import_paths,
    load_baseline_config,
    reload_baseline_config,
    robust_stats,
    update_baselines,
    z_score,
)

TEST_DATA = Path(__file__).resolve().parents[1] / 'test_data' / 'm2_record'

V1_SCHEMA = """
CREATE TABLE IF NOT EXISTS turbines (
    wtg_id TEXT PRIMARY KEY,
    name   TEXT
);
CREATE TABLE IF NOT EXISTS records (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    wtg_id         TEXT NOT NULL REFERENCES turbines(wtg_id),
    record_number  TEXT NOT NULL,
    recorded_at    TEXT NOT NULL,
    rpm            REAL,
    power_kw       REAL,
    source_path    TEXT,
    file_hash      TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (wtg_id, record_number, recorded_at)
);
CREATE TABLE IF NOT EXISTS sensor_levels (
    record_id      INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    sensor_id      INTEGER NOT NULL CHECK (sensor_id BETWEEN 1 AND 8),
    zone           TEXT NOT NULL CHECK (zone IN ('A', 'B', 'C', 'D', 'NOT_COMPUTED')),
    velocity_mm_s  REAL,
    source_channel TEXT,
    status         TEXT NOT NULL DEFAULT 'OK'
                   CHECK (status IN ('OK', 'PRELIMINARY', 'NOT_COMPUTED')),
    PRIMARY KEY (record_id, sensor_id)
);
CREATE INDEX IF NOT EXISTS idx_records_wtg_date ON records (wtg_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_records_date     ON records (recorded_at);
CREATE INDEX IF NOT EXISTS idx_records_hash     ON records (file_hash);
"""


def _levels(values, zone='A', channel='HIGH'):
    """8 уровней: число, список из 8 или dict ``sensor_id → value``."""
    if isinstance(values, dict):
        vals = [values.get(sid) for sid in range(1, 9)]
    elif isinstance(values, (list, tuple)):
        vals = list(values)
    else:
        vals = [values] * 8
    out = []
    for sid, value in enumerate(vals, 1):
        if value is None:
            out.append(SensorLevel(sensor_id=sid, zone='NOT_COMPUTED',
                                   velocity_mm_s=None, source_channel=None,
                                   status='NOT_COMPUTED'))
        else:
            out.append(SensorLevel(sensor_id=sid, zone=zone,
                                   velocity_mm_s=float(value),
                                   source_channel=channel, status='OK'))
    return out


def _seed(store, wtg='WTG1', count=10, start=datetime(2026, 11, 1, 12, 0, 0),
          step_days=2, rpm=1123.0, power_kw=3400.0, values=1.0,
          number_base=1000):
    """Записать ``count`` записей ВЭУ; ``values(i)`` → число/список из 8."""
    ids = []
    for i in range(count):
        dt = start + timedelta(days=i * step_days)
        value = values(i) if callable(values) else values
        _, record_id = store.upsert_record(
            wtg_id=wtg, record_number=str(number_base + i),
            recorded_at=dt.strftime('%Y-%m-%d %H:%M:%S'),
            rpm=rpm, power_kw=power_kw, levels=_levels(value),
        )
        ids.append(record_id)
    return ids


def _cfg(**overrides):
    return dataclasses.replace(load_baseline_config(), **overrides)


# ─── Конфиг ───

class TestConfig:
    def test_defaults_from_config(self):
        cfg = load_baseline_config()
        assert cfg.window_weeks == 8.0
        assert cfg.window_days == 56.0
        assert cfg.rpm_tolerance_pct == 1.0
        assert cfg.power_tolerance_pct == 10.0
        assert cfg.min_records == 8
        assert cfg.z_threshold == 3.0
        assert cfg.min_metrics == 2
        assert cfg.mad_scale == pytest.approx(1.4826)
        assert cfg.p_low == 5.0 and cfg.p_high == 95.0
        assert cfg.metric == 'velocity_mm_s'
        assert cfg.channel == 'ANY'
        assert cfg.operating_mode == 'WORKING'

    def test_env_override(self, tmp_path, monkeypatch):
        path = tmp_path / 'baseline.json'
        path.write_text(json.dumps({
            'window_weeks': 4, 'rpm_tolerance_pct': 2.0,
            'power_tolerance_pct': 15.0, 'min_records': 3,
            'z_threshold': 2.5, 'min_metrics': 1, 'mad_scale': 1.4826,
            'p_low': 10.0, 'p_high': 90.0,
        }), encoding='utf-8')
        monkeypatch.setenv('KUBATRON_BASELINE_CONFIG', str(path))
        reload_baseline_config()
        try:
            cfg = load_baseline_config()
            assert cfg.window_weeks == 4.0
            assert cfg.min_records == 3
            assert cfg.z_threshold == 2.5
        finally:
            monkeypatch.delenv('KUBATRON_BASELINE_CONFIG', raising=False)
            reload_baseline_config()

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(BaselineConfigError):
            load_baseline_config(tmp_path / 'missing.json')

    def test_missing_key_raises(self, tmp_path):
        path = tmp_path / 'bad.json'
        path.write_text('{"window_weeks": 8}', encoding='utf-8')
        with pytest.raises(BaselineConfigError):
            load_baseline_config(path)

    def test_invalid_values_raise(self, tmp_path):
        data = {
            'window_weeks': 8, 'rpm_tolerance_pct': 1.0,
            'power_tolerance_pct': 10.0, 'min_records': 8,
            'z_threshold': 3.0, 'min_metrics': 2, 'mad_scale': 1.4826,
            'p_low': 5.0, 'p_high': 95.0,
        }
        for key, bad in (('window_weeks', 0), ('min_records', 0),
                         ('mad_scale', 0), ('p_low', 96), ('z_threshold', 0)):
            path = tmp_path / f'bad_{key}.json'
            path.write_text(json.dumps({**data, key: bad}), encoding='utf-8')
            with pytest.raises(BaselineConfigError):
                load_baseline_config(path)


# ─── Робастная статистика и z-score ───

class TestRobustStats:
    def test_known_series(self):
        cfg = load_baseline_config()
        stats = robust_stats([1, 2, 3, 4, 5], cfg)
        assert stats.median == 3.0
        assert stats.mad == 1.0
        assert stats.p05 == pytest.approx(1.2)
        assert stats.p95 == pytest.approx(4.8)
        assert stats.n == 5

    def test_empty_and_non_finite(self):
        cfg = load_baseline_config()
        assert robust_stats([], cfg).n == 0
        assert robust_stats([None, float('nan'), 'x'], cfg).n == 0
        stats = robust_stats([1.0, None, 3.0, float('inf')], cfg)
        assert stats.n == 2
        assert stats.median == 2.0

    def test_z_score_formula(self):
        cfg = load_baseline_config()
        stats = RobustStats(median=1.0, mad=0.1, n=10)
        assert z_score(1.3, stats, cfg) == pytest.approx(0.3 / (1.4826 * 0.1))
        assert z_score(1.0, stats, cfg) == 0.0
        assert z_score(0.7, stats, cfg) == pytest.approx(-0.3 / (1.4826 * 0.1))

    def test_z_score_refusals(self):
        cfg = load_baseline_config()
        assert z_score(None, RobustStats(1.0, 0.1, n=10), cfg) is None
        assert z_score(1.0, RobustStats(1.0, 0.1, n=7), cfg) is None
        assert z_score(1.0, RobustStats(1.0, 0.0, n=10), cfg) == 0.0
        assert z_score(1.1, RobustStats(1.0, 0.0, n=10), cfg) is None
        assert z_score(1.0, RobustStats(), cfg) is None


# ─── Фильтр референсных записей ───

class TestReferenceFilter:
    BASE = datetime(2026, 12, 1, 12, 0, 0)

    def _ref(self, **overrides):
        data = {
            'id': 100, 'wtg_id': 'WTG1',
            'recorded_at': self.BASE.strftime('%Y-%m-%d %H:%M:%S'),
            'rpm': 1123.0, 'power_kw': 3400.0, 'operating_mode': 'WORKING',
        }
        data.update(overrides)
        return data

    def _rec(self, rid, **overrides):
        data = {
            'id': rid, 'wtg_id': 'WTG1',
            'recorded_at': self.BASE.strftime('%Y-%m-%d %H:%M:%S'),
            'rpm': 1123.0, 'power_kw': 3400.0, 'operating_mode': 'WORKING',
        }
        data.update(overrides)
        return data

    def test_window_boundaries_inclusive(self):
        ref = self._ref()
        exactly = self._rec(1, recorded_at=(self.BASE - timedelta(days=56))
                            .strftime('%Y-%m-%d %H:%M:%S'))
        older = self._rec(2, recorded_at=(self.BASE - timedelta(days=56, seconds=1))
                          .strftime('%Y-%m-%d %H:%M:%S'))
        future = self._rec(3, recorded_at=(self.BASE + timedelta(seconds=1))
                           .strftime('%Y-%m-%d %H:%M:%S'))
        selected = filter_reference_records([ref, exactly, older, future], ref)
        assert [item['id'] for item in selected] == [1]

    def test_rpm_tolerance_boundaries(self):
        ref = self._ref()
        high_ok = self._rec(1, rpm=1123.0 * 1.01)
        high_bad = self._rec(2, rpm=1123.0 * 1.0101)
        low_ok = self._rec(3, rpm=1123.0 * 0.99)
        low_bad = self._rec(4, rpm=1123.0 * 0.9899)
        selected = filter_reference_records(
            [ref, high_ok, high_bad, low_ok, low_bad], ref)
        assert sorted(item['id'] for item in selected) == [1, 3]

    def test_power_tolerance_boundaries(self):
        ref = self._ref()
        high_ok = self._rec(1, power_kw=3400.0 * 1.10)
        high_bad = self._rec(2, power_kw=3400.0 * 1.1001)
        low_ok = self._rec(3, power_kw=3400.0 * 0.90)
        low_bad = self._rec(4, power_kw=3400.0 * 0.8999)
        selected = filter_reference_records(
            [ref, high_ok, high_bad, low_ok, low_bad], ref)
        assert sorted(item['id'] for item in selected) == [1, 3]

    def test_only_working_mode_and_same_turbine(self):
        ref = self._ref()
        test = self._rec(1, operating_mode='TEST')
        standstill = self._rec(2, operating_mode='STANDSTILL')
        unknown = self._rec(3, operating_mode='UNKNOWN')
        other_wtg = self._rec(4, wtg_id='WTG2')
        working = self._rec(5)
        selected = filter_reference_records(
            [ref, test, standstill, unknown, other_wtg, working], ref)
        assert [item['id'] for item in selected] == [5]

    def test_leave_one_out(self):
        ref = self._ref()
        selected = filter_reference_records([ref, self._rec(1)], ref)
        assert [item['id'] for item in selected] == [1]

    def test_power_filter_skipped_when_reference_has_no_power(self):
        ref = self._ref(power_kw=None)
        without_power = self._rec(1, power_kw=None)
        far_power = self._rec(2, power_kw=100.0)
        selected = filter_reference_records([ref, without_power, far_power], ref)
        assert sorted(item['id'] for item in selected) == [1, 2]

    def test_record_without_power_excluded_when_reference_has_power(self):
        ref = self._ref()
        without_power = self._rec(1, power_kw=None)
        selected = filter_reference_records([ref, without_power], ref)
        assert selected == []

    def test_reference_without_rpm_or_date_gives_empty(self):
        ref = self._ref(rpm=None)
        assert filter_reference_records([ref, self._rec(1)], ref) == []
        ref = self._ref(recorded_at='not a date')
        assert filter_reference_records([ref, self._rec(1)], ref) == []


# ─── Миграция схемы v1 → v2 ───

class TestMigrationV1ToV2:
    @staticmethod
    def _make_v1(path):
        conn = sqlite3.connect(str(path))
        try:
            conn.executescript(V1_SCHEMA)
            conn.execute('PRAGMA user_version = 1')
            conn.execute("INSERT INTO turbines (wtg_id) VALUES ('WTG1')")
            rows = [
                ('1', '2026-12-01 10:00:00', 1123.0, 3400.0),
                ('2', '2026-12-01 11:00:00', 500.0, 100.0),
                ('3', '2026-12-01 12:00:00', 0.0, 0.0),
                ('4', '2026-12-01 13:00:00', None, None),
            ]
            conn.executemany(
                'INSERT INTO records (wtg_id, record_number, recorded_at, '
                'rpm, power_kw) VALUES (?, ?, ?, ?, ?)',
                [('WTG1', number, at, rpm, power) for number, at, rpm, power in rows],
            )
            conn.execute(
                "INSERT INTO sensor_levels (record_id, sensor_id, zone, "
                "velocity_mm_s, source_channel, status) "
                "VALUES (1, 1, 'A', 1.0, 'HIGH', 'OK')")
            conn.commit()
        finally:
            conn.close()

    def test_migrates_v1_to_v2_and_backfills_modes(self, tmp_path):
        path = tmp_path / 'v1.sqlite3'
        self._make_v1(path)
        assert SCHEMA_VERSION == 3
        store = Store.open(path)
        with store.connection() as conn:
            assert conn.execute('PRAGMA user_version').fetchone()[0] == 3
            modes = {
                str(row['record_number']): row['operating_mode']
                for row in conn.execute('SELECT record_number, operating_mode FROM records')
            }
            assert modes == {
                '1': 'WORKING', '2': 'TEST', '3': 'STANDSTILL', '4': 'UNKNOWN',
            }
            tables = {
                str(row[0]) for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            assert 'baselines' in tables
            assert 'scan_runs' in tables
            assert conn.execute('SELECT COUNT(*) FROM sensor_levels').fetchone()[0] == 1
        assert store.check_connection()['integrity'] == 'ok'
        assert store.stats()['records_total'] == 4

    def test_migrates_v2_to_v3_keeps_data(self, tmp_path):
        """БД v2 (без scan_runs): после открытия таблица есть, записи целы."""
        path = tmp_path / 'v2.sqlite3'
        Store.open(path)
        conn = sqlite3.connect(str(path))
        try:
            conn.execute('DROP TABLE scan_runs')
            conn.execute('PRAGMA user_version = 2')
            conn.commit()
        finally:
            conn.close()
        store = Store.open(path)
        with store.connection() as conn:
            assert conn.execute('PRAGMA user_version').fetchone()[0] == 3
            assert conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' "
                "AND name = 'scan_runs'").fetchone() is not None
        assert store.stats()['connected'] is True

    def test_second_open_does_not_run_ddl(self, tmp_path):
        path = tmp_path / 'v1.sqlite3'
        self._make_v1(path)
        Store.open(path)
        store = Store(path)          # без migrate — ensure_schema при запросе
        conn = store.connect()
        try:
            trace = []
            conn.set_trace_callback(trace.append)
            store.ensure_schema(conn)
            count = conn.execute('SELECT COUNT(*) FROM records').fetchone()[0]
        finally:
            conn.close()
        sql = ' '.join(trace).upper()
        assert count == 4
        assert 'CREATE TABLE' not in sql
        assert 'ALTER TABLE' not in sql


# ─── Кэш baselines ───

class TestUpdateBaselines:
    def test_update_and_idempotent(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        _seed(store, count=10, step_days=2,
              values=lambda i: 1.0 + 0.1 * ((i % 3) - 1))
        first = update_baselines(store)
        assert first['turbines'] == 1
        assert first['rows'] == 8
        assert first['skipped'] == 0
        with store.connection() as conn:
            rows = conn.execute(
                'SELECT * FROM baselines ORDER BY sensor_id').fetchall()
        assert len(rows) == 8
        assert [int(row['sensor_id']) for row in rows] == list(range(1, 9))
        for row in rows:
            assert row['wtg_id'] == 'WTG1'
            assert row['channel'] == 'ANY'
            assert row['metric'] == 'velocity_mm_s'
            assert row['window_weeks'] == 8.0
            assert int(row['n_records']) == 9          # leave-one-out
            assert row['median'] == pytest.approx(1.0)
            assert row['mad'] == pytest.approx(0.1)
            assert row['p05'] is not None and row['p95'] is not None
            assert row['updated_at']

        second = update_baselines(store)
        assert second['rows'] == 8
        with store.connection() as conn:
            count = conn.execute('SELECT COUNT(*) FROM baselines').fetchone()[0]
            n = conn.execute(
                'SELECT n_records FROM baselines WHERE sensor_id = 1').fetchone()[0]
        assert count == 8
        assert int(n) == 9

    def test_test_and_standstill_excluded(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        _seed(store, count=10, step_days=2,
              values=lambda i: 1.0 + 0.1 * ((i % 3) - 1))
        _seed(store, wtg='WTG1', count=3, step_days=1, rpm=500.0,
              start=datetime(2026, 11, 20, 12, 0, 0), values=50.0,
              number_base=2000)
        update_baselines(store)
        with store.connection() as conn:
            row = conn.execute(
                'SELECT median, n_records FROM baselines WHERE sensor_id = 1'
            ).fetchone()
        assert int(row['n_records']) == 9
        assert row['median'] == pytest.approx(1.0)

    def test_cache_uses_last_working_record(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        _seed(store, count=10, step_days=2,
              values=lambda i: 1.0 + 0.1 * ((i % 3) - 1))
        update_baselines(store)
        # после последней WORKING добавили TEST — кэш от последней WORKING
        _seed(store, count=1, start=datetime(2026, 11, 20, 12, 0, 0),
              rpm=500.0, values=50.0, number_base=3000)
        summary = update_baselines(store)
        assert summary['rows'] == 8
        with store.connection() as conn:
            row = conn.execute(
                'SELECT median, n_records FROM baselines WHERE sensor_id = 1'
            ).fetchone()
        assert int(row['n_records']) == 9
        assert row['median'] == pytest.approx(1.0)

    def test_insufficient_records_writes_nothing_and_removes_stale(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        _seed(store, wtg='WTG2', count=3, values=1.0)
        summary = update_baselines(store)
        assert summary['rows'] == 0
        with store.connection() as conn:
            assert conn.execute('SELECT COUNT(*) FROM baselines').fetchone()[0] == 0

        store2 = Store.open(tmp_path / 'b2.sqlite3')
        _seed(store2, count=10, step_days=2,
              values=lambda i: 1.0 + 0.1 * ((i % 3) - 1))
        assert update_baselines(store2)['rows'] == 8
        removed = update_baselines(store2, config=_cfg(min_records=100))
        assert removed['rows'] == 0
        assert removed['removed'] == 8
        with store2.connection() as conn:
            assert conn.execute('SELECT COUNT(*) FROM baselines').fetchone()[0] == 0

    def test_no_working_records_is_skipped(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        _seed(store, count=5, rpm=500.0, values=1.0)      # только TEST
        summary = update_baselines(store)
        assert summary['turbines'] == 0
        assert summary['skipped'] == 1
        assert summary['rows'] == 0

    def test_commit_false_does_not_commit(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        _seed(store, count=10, step_days=2, values=1.0)
        conn = store.connect()
        try:
            update_baselines(store, conn=conn, commit=False)
            inside = conn.execute('SELECT COUNT(*) FROM baselines').fetchone()[0]
            conn.rollback()
        finally:
            conn.close()
        assert int(inside) == 8
        with store.connection() as conn:
            outside = conn.execute('SELECT COUNT(*) FROM baselines').fetchone()[0]
        assert int(outside) == 0

    def test_compute_baseline_reference(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        ids = _seed(store, count=10, step_days=2,
                    values=lambda i: 1.0 + 0.1 * ((i % 3) - 1))
        row = compute_baseline(store, 'WTG1', 1)
        assert row is not None
        assert row.n_records == 9
        assert row.median == pytest.approx(1.0)
        assert row.mad == pytest.approx(0.1)

        with store.connection() as conn:
            records = conn.execute(
                'SELECT id, wtg_id, recorded_at, rpm, power_kw, operating_mode '
                'FROM records ORDER BY id').fetchall()
        first = {k: records[0][k] for k in records[0].keys()}
        first['id'] = int(first['id'])
        assert compute_baseline(store, 'WTG1', 1, reference=first) is None
        assert compute_baseline(store, 'NOPE', 1) is None
        assert compute_baseline(store, 'WTG1', 1, reference={**first,
                                  'operating_mode': 'TEST'}) is None


# ─── Оценка записи и выбросы парка ───

def _evaluation_fixture():
    """9 референсных записей + оцениваемая: датчики 1–2 с разбросом."""
    start = datetime(2026, 11, 1, 12, 0, 0)
    records = []
    levels = {}
    for i in range(9):
        rid = i + 1
        records.append({
            'id': rid, 'wtg_id': 'WTG1',
            'recorded_at': (start + timedelta(days=2 * i)).strftime('%Y-%m-%d %H:%M:%S'),
            'rpm': 1123.0, 'power_kw': 3400.0, 'operating_mode': 'WORKING',
        })
        var = 0.1 * ((i % 3) - 1)
        levels[rid] = {sid: (1.0 + var if sid in (1, 2) else 1.0)
                       for sid in range(1, 9)}
    record = {
        'id': 10, 'wtg_id': 'WTG1',
        'recorded_at': (start + timedelta(days=18)).strftime('%Y-%m-%d %H:%M:%S'),
        'rpm': 1123.0, 'power_kw': 3400.0, 'operating_mode': 'WORKING',
    }
    records.append(record)
    levels[10] = {sid: (3.0 if sid in (1, 2) else 1.0) for sid in range(1, 9)}
    return records, levels, record


class TestEvaluateRecord:
    def test_fleet_outlier_two_sensors(self):
        records, levels, record = _evaluation_fixture()
        evaluation = evaluate_record_rows(records, levels, record)
        assert isinstance(evaluation, RecordEvaluation)
        assert evaluation.fleet_outlier is True
        assert evaluation.outlier_sensors == [1, 2]
        assert evaluation.max_abs_z > 3.0
        assert evaluation.sensors[0].n_records == 9      # leave-one-out
        assert evaluation.sensors[0].z > 3.0
        # датчики 3–8: в референсе константа 1.0 (MAD=0), значение равно медиане
        assert evaluation.sensors[2].z == 0.0
        assert evaluation.reason is None

    def test_single_sensor_is_not_fleet_outlier(self):
        records, levels, record = _evaluation_fixture()
        levels[10][2] = 1.0
        evaluation = evaluate_record_rows(records, levels, record)
        assert evaluation.outlier_sensors == [1]
        assert evaluation.fleet_outlier is False

    def test_threshold_boundary_inclusive(self):
        records, levels, record = _evaluation_fixture()
        # точные median=1.0, MAD=0.025 → scale=1.4826·0.025=0.037065
        base = 1.0
        scale = 1.4826 * 0.025
        for i, rid in enumerate(range(1, 9)):
            records[i]['id'] = rid
            values = [0.9, 0.95, 1.0, 1.0, 1.0, 1.0, 1.05, 1.1]
            levels[rid] = {sid: (values[i] if sid in (1, 2) else 1.0)
                           for sid in range(1, 9)}
        records = records[:8] + [record]
        levels[10] = {sid: (base + 3.0 * scale if sid in (1, 2) else 1.0)
                      for sid in range(1, 9)}
        evaluation = evaluate_record_rows(records, levels, record, _cfg(min_records=8))
        assert evaluation.sensors[0].z == pytest.approx(3.0, abs=1e-9)

        # |z| ≥ 3 — выброс (допуск на float: чуть выше порога)
        levels[10] = {sid: (base + 3.0001 * scale if sid in (1, 2) else 1.0)
                      for sid in range(1, 9)}
        evaluation = evaluate_record_rows(records, levels, record, _cfg(min_records=8))
        assert evaluation.sensors[0].z > 3.0
        assert evaluation.fleet_outlier is True

        levels[10] = {sid: (base + 2.9999 * scale if sid in (1, 2) else 1.0)
                      for sid in range(1, 9)}
        evaluation = evaluate_record_rows(records, levels, record, _cfg(min_records=8))
        assert evaluation.sensors[0].z < 3.0
        assert evaluation.fleet_outlier is False

    def test_non_working_mode_refused(self):
        records, levels, record = _evaluation_fixture()
        record['operating_mode'] = 'TEST'
        evaluation = evaluate_record_rows(records, levels, record)
        assert evaluation.fleet_outlier is False
        assert 'режим TEST' in evaluation.reason
        assert all(item.z is None for item in evaluation.sensors)

    def test_missing_rpm_refused(self):
        records, levels, record = _evaluation_fixture()
        record['rpm'] = None
        evaluation = evaluate_record_rows(records, levels, record)
        assert evaluation.fleet_outlier is False
        assert 'RPM' in evaluation.reason

    def test_missing_sensor_velocity(self):
        records, levels, record = _evaluation_fixture()
        levels[10][3] = None
        evaluation = evaluate_record_rows(records, levels, record)
        assert evaluation.sensors[2].z is None
        assert 'нет виброскорости' in evaluation.sensors[2].reason

    def test_insufficient_window(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        ids = _seed(store, count=3, values=1.0)
        evaluation = evaluate_record(store, ids[-1])
        assert evaluation.fleet_outlier is False
        assert 'мало записей' in evaluation.reason
        assert evaluation.max_abs_z is None

    def test_evaluate_record_from_db(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        start = datetime(2026, 11, 1, 12, 0, 0)

        def values(i):
            var = 0.1 * ((i % 3) - 1)
            return [1.0 + var, 1.0 + var] + [1.0] * 6

        ids = _seed(store, count=9, step_days=2, values=values)
        _, last_id = store.upsert_record(
            wtg_id='WTG1', record_number='2000',
            recorded_at=(start + timedelta(days=18)).strftime('%Y-%m-%d %H:%M:%S'),
            rpm=1123.0, power_kw=3400.0,
            levels=_levels([3.0, 3.0] + [1.0] * 6),
        )
        evaluation = evaluate_record(store, last_id)
        assert evaluation.record_id == last_id
        assert evaluation.wtg_id == 'WTG1'
        assert evaluation.fleet_outlier is True
        assert evaluation.outlier_sensors == [1, 2]
        assert len(evaluation.sensors) == 8
        assert evaluation.to_dict()['fleet_outlier'] is True

        with pytest.raises(ValueError):
            evaluate_record(store, 999999)


class TestFleetOutliers:
    def test_latest_only_and_all(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        start = datetime(2026, 11, 1, 12, 0, 0)

        def normal(i):
            var = 0.1 * ((i % 3) - 1)
            return [1.0 + var, 1.0 + var] + [1.0] * 6

        # WTG1: последняя запись — выброс по двум датчикам
        _seed(store, wtg='WTG1', count=10, step_days=2, values=normal)
        _, last = store.upsert_record(
            wtg_id='WTG1', record_number='9000',
            recorded_at=(start + timedelta(days=20)).strftime('%Y-%m-%d %H:%M:%S'),
            rpm=1123.0, power_kw=3400.0,
            levels=_levels([3.0, 3.0] + [1.0] * 6),
        )
        # WTG2: все записи в норме
        _seed(store, wtg='WTG2', count=10, step_days=2, values=normal,
              number_base=100)
        # WTG3: выброс в середине (10-я запись), последняя — норма
        def with_mid_outlier(i):
            if i == 10:
                return [3.0, 3.0] + [1.0] * 6
            return normal(i)

        _seed(store, wtg='WTG3', count=20, step_days=1, values=with_mid_outlier,
              number_base=200)

        latest = fleet_outliers(store)
        assert [item.wtg_id for item in latest] == ['WTG1']
        assert latest[0].record_id == last

        all_outliers = fleet_outliers(store, latest_only=False)
        by_wtg = {}
        for item in all_outliers:
            by_wtg.setdefault(item.wtg_id, []).append(item.record_id)
        assert 'WTG1' in by_wtg
        assert 'WTG3' in by_wtg and len(by_wtg['WTG3']) == 1
        assert 'WTG2' not in by_wtg

        single = fleet_outliers(store, wtg_id='WTG2')
        assert single == []


# ─── Интеграция с импортом ───

class TestImportIntegration:
    def test_operating_mode_computed_in_upsert(self, tmp_path):
        store = Store.open(tmp_path / 'b.sqlite3')
        store.upsert_record(wtg_id='WTG1', record_number='1',
                            recorded_at='2026-12-01 10:00:00',
                            rpm=1123.0, power_kw=3400.0, levels=_levels(1.0))
        store.upsert_record(wtg_id='WTG1', record_number='2',
                            recorded_at='2026-12-01 11:00:00',
                            rpm=500.0, power_kw=100.0, levels=_levels(1.0))
        store.upsert_record(wtg_id='WTG1', record_number='3',
                            recorded_at='2026-12-01 12:00:00',
                            rpm=None, power_kw=None, levels=_levels(1.0))
        rows = store.records_for_wtg('WTG1')
        assert [row.operating_mode for row in rows] == [
            'WORKING', 'TEST', 'UNKNOWN']
        assert rows[0].to_dict()['operating_mode'] == 'WORKING'

    def test_import_updates_baseline(self, tmp_path, sample_zip):
        from parsers.rd2_parser import MultiSensorRD2Parser

        parser = MultiSensorRD2Parser(str(sample_zip))
        assert parser.parse() is True
        store = Store.open(tmp_path / 'b.sqlite3')
        report = import_parsed_archive(store, sample_zip, parser)
        assert report['error'] is None
        assert report['inserted'] is True
        assert report['operating_mode'] == 'WORKING'
        assert report['baseline_error'] is None
        rows = store.records_for_wtg('WTG35')
        assert rows[0].operating_mode == 'WORKING'
        # одной записи мало для baseline — строк нет, но ошибки нет
        with store.connection() as conn:
            assert conn.execute('SELECT COUNT(*) FROM baselines').fetchone()[0] == 0

    def test_baseline_error_does_not_break_import(self, tmp_path, monkeypatch):
        from conftest import build_zip
        import kubatron.store.ingest as ingest_mod

        zip_path = build_zip(tmp_path / 'err.zip', sensors=(1,),
                             filters=('HIGH',), record='36250')
        store = Store.open(tmp_path / 'b.sqlite3')

        def broken(*args, **kwargs):
            raise RuntimeError('baseline упал')

        monkeypatch.setattr(ingest_mod, 'update_baselines', broken)
        report = import_archive(store, zip_path)
        assert report['error'] is None
        assert report['inserted'] is True
        assert report['baseline_error'] == 'baseline упал'
        assert store.stats()['records_total'] == 1

    def test_import_paths_updates_baseline_once_per_wtg(self, tmp_path, monkeypatch):
        from conftest import build_zip
        import kubatron.store.ingest as ingest_mod

        zip_a = build_zip(tmp_path / 'a.zip', sensors=(1,),
                          filters=('HIGH',), record='36260')
        zip_b = build_zip(tmp_path / 'b.zip', sensors=(1,),
                          filters=('HIGH',), record='36261')
        store = Store.open(tmp_path / 'b.sqlite3')
        calls = []
        real = ingest_mod.update_baselines

        def spy(store_arg, wtg_id=None, **kwargs):
            calls.append(wtg_id)
            return real(store_arg, wtg_id, **kwargs)

        monkeypatch.setattr(ingest_mod, 'update_baselines', spy)
        summary = import_paths(store, [zip_a, zip_b])
        assert summary['added'] == 2
        assert summary['baseline_error'] is None
        assert calls == ['WTG35']

    def test_real_record_import(self, tmp_path):
        if not TEST_DATA.exists():
            pytest.skip('нет test_data/m2_record')
        from kubatron.parsers.archive_reader import ArchiveReader
        from parsers.archive_adapter import adapt_archive_result

        result = ArchiveReader().read(TEST_DATA)
        assert result.ok is True
        adapter = adapt_archive_result(result)[0]
        store = Store.open(tmp_path / 'real.sqlite3')
        report = import_archive(store, TEST_DATA, parser=adapter)
        assert report['error'] is None
        assert report['operating_mode'] == 'WORKING'
        rows = store.records_for_wtg(report['wtg_id'])
        assert len(rows) == 1
        assert rows[0].operating_mode == 'WORKING'
        evaluation = evaluate_record(store, rows[0].id)
        assert evaluation.operating_mode == 'WORKING'
        assert evaluation.fleet_outlier is False
        assert evaluation.reason and 'мало записей' in evaluation.reason
