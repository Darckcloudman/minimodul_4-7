# -*- coding: utf-8 -*-
"""KUBATRON – Monitor: сканер папки, рейтинг 57 ВЭУ, служба и окно."""

import json
import os
import threading
import time
import tkinter as tk
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import build_zip, rd2_content
from kubatron.monitor import (
    MonitorConfigError,
    MonitorService,
    ScanResult,
    build_ranking,
    build_zone_statistics,
    collect_candidates,
    extract_metadata,
    file_freshness_ts,
    find_monitor_config_path,
    format_scan_summary,
    format_trend,
    format_velocity,
    gradient_color,
    load_monitor_config,
    load_monitor_path,
    load_monitor_poll_interval,
    lookback_seconds,
    normalize_wtg_id,
    parse_recorded_at,
    poll_interval_bounds,
    poll_interval_seconds,
    reload_monitor_config,
    save_monitor_path,
    save_monitor_poll_interval,
    scale_fraction,
    scan_and_import,
    settle_seconds,
    validate_poll_interval,
    wtg_label,
    wtg_number,
)
from kubatron.store import SensorLevel, Store


def _levels(velocities):
    """8 датчиков: словарь {sid: мм/с} или число для всех."""
    levels = []
    for sid in range(1, 9):
        if isinstance(velocities, dict):
            value = velocities.get(sid)
        else:
            value = velocities
        levels.append(SensorLevel(
            sensor_id=sid, zone='A', velocity_mm_s=value,
            source_channel='HIGH', status='OK'))
    return levels


def _ranking_store(tmp_path):
    """БД для тестов рейтинга: WTG10, WTG35, WTG20 и пустые ВЭУ."""
    store = Store.open(tmp_path / 'ranking.sqlite3')
    # WTG5: ухудшение 4.0 → 4.5 (худший датчик 5)
    store.upsert_record(
        wtg_id='WTG5', record_number='500', recorded_at='2025-10-02 10:00:00',
        rpm=1100, power_kw=3000,
        levels=_levels({3: 4.0, 1: 1.0, 2: 1.5, 4: 1.2, 5: 2.0,
                        6: 1.1, 7: 1.3, 8: 1.4}))
    _, id5 = store.upsert_record(
        wtg_id='WTG5', record_number='501', recorded_at='2025-10-03 10:00:00',
        rpm=1120, power_kw=3100,
        levels=_levels({5: 4.5, 1: 1.0, 2: 1.5, 3: 2.0, 4: 1.2,
                        6: 1.1, 7: 1.3, 8: 1.4}))
    # WTG10: одна запись, критическая зона D (8.0 мм/с, датчик 1)
    _, id10 = store.upsert_record(
        wtg_id='WTG10', record_number='1000', recorded_at='2025-10-03 11:00:00',
        rpm=1130, power_kw=3200,
        levels=_levels({1: 8.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0,
                        6: 1.0, 7: 1.0, 8: 1.0}))
    # WTG20: улучшение 3.0 → 2.0
    store.upsert_record(
        wtg_id='WTG20', record_number='2000', recorded_at='2025-10-02 09:00:00',
        levels=_levels(3.0))
    _, id20 = store.upsert_record(
        wtg_id='WTG20', record_number='2001', recorded_at='2025-10-03 09:00:00',
        levels=_levels(2.0))
    # WTG30: ровно на границе зоны A (2.3 мм/с), без предыдущей записи
    _, id30 = store.upsert_record(
        wtg_id='WTG30', record_number='3000', recorded_at='2025-10-03 08:00:00',
        levels=_levels(2.3))
    # Все записи считаем старыми (не NEW) — свежесть проверяется отдельно
    with store.connection() as conn:
        conn.execute(
            "UPDATE records SET created_at = '2025-10-04 10:00:00'")
        conn.commit()
    return store, {'WTG5': id5, 'WTG10': id10, 'WTG20': id20, 'WTG30': id30}


# ----------------------------------------------------------------------
# Конфигурация
# ----------------------------------------------------------------------
class TestMonitorConfig:
    def test_default_config_values(self):
        config = load_monitor_config()
        assert config['poll_interval_minutes'] == 30
        assert config['turbine_count'] == 57
        assert config['scale_max_mm_s'] == 10.0
        assert config['delta_epsilon'] == 0.01
        assert len(config['folders']) == 4
        assert set(config['folders']) == {
            'PERIODIC RAWDATA', 'PERIODIC SPECTRA',
            'WARNING RAWDATA', 'WARNING SPECTRA'}
        assert set(config['warning_folders']) == {
            'WARNING RAWDATA', 'WARNING SPECTRA'}
        assert '.zip' in config['archive_suffixes']
        assert '.rd2' in config['archive_suffixes']
        assert find_monitor_config_path().name == 'monitor.json'

    def test_poll_interval_is_30_minutes(self):
        assert poll_interval_seconds() == 1800.0
        assert poll_interval_seconds({'poll_interval_minutes': 5}) == 300.0

    def test_missing_required_key_raises(self, tmp_path):
        path = tmp_path / 'bad_monitor.json'
        path.write_text(json.dumps({'poll_interval_minutes': 30}),
                        encoding='utf-8')
        with pytest.raises(MonitorConfigError) as exc:
            load_monitor_config(path)
        assert 'folders' in str(exc.value)

    def test_reload_clears_cache(self, tmp_path):
        path = tmp_path / 'monitor_ok.json'
        data = load_monitor_config()
        data = dict(data)
        data['poll_interval_minutes'] = 7
        path.write_text(json.dumps(data), encoding='utf-8')
        assert load_monitor_config(path)['poll_interval_minutes'] == 7
        data['poll_interval_minutes'] = 9
        path.write_text(json.dumps(data), encoding='utf-8')
        assert load_monitor_config(path)['poll_interval_minutes'] == 7
        reload_monitor_config()
        assert load_monitor_config(path)['poll_interval_minutes'] == 9


# ----------------------------------------------------------------------
# Метаданные и сбор кандидатов
# ----------------------------------------------------------------------
class TestMetadata:
    def test_rd2_name_parsed(self, tmp_path):
        path = (tmp_path / 'PERIODIC RAWDATA' / '202510' / '03' /
                'W1436 WTG37 SMP_20250901_38408_SENSOR_01_FILTER_W.rd2')
        meta = extract_metadata(path, fallback_mtime=False)
        assert meta['wtg_id'] == 'WTG37'
        assert meta['record_number'] == '38408'
        assert meta['record_date'] == date(2025, 9, 1)
        assert meta['folder'] == 'PERIODIC RAWDATA'
        assert meta['warning'] is False

    def test_warning_folder_marks_record(self, tmp_path):
        path = (tmp_path / 'WARNING RAWDATA' / '202510' / '03' /
                'W1436 WTG35 SMP_20251003_36107_W.zip')
        meta = extract_metadata(path, fallback_mtime=False)
        assert meta['warning'] is True
        assert meta['folder'] == 'WARNING RAWDATA'
        assert meta['record_date'] == date(2025, 10, 3)

    def test_warning_underscore_folder_normalized(self, tmp_path):
        path = (tmp_path / 'WARNING_SPECTRA' / '202510' / '03' /
                'W1436 WTG35 SMP_20251003_36107_W.zip')
        meta = extract_metadata(path, fallback_mtime=False)
        assert meta['warning'] is True
        assert meta['folder'] == 'WARNING SPECTRA'

    def test_date_from_path_and_wtg_from_path(self, tmp_path):
        path = (tmp_path / 'PERIODIC SPECTRA' / '202510' / '03' / 'WTG42' /
                'record.zip')
        meta = extract_metadata(path, fallback_mtime=False)
        assert meta['wtg_id'] == 'WTG42'
        assert meta['record_date'] == date(2025, 10, 3)
        assert meta['folder'] == 'PERIODIC SPECTRA'
        assert meta['warning'] is False

    def test_rwd_container_date(self, tmp_path):
        path = (tmp_path / 'PERIODIC RAWDATA' / '202510' / '03' /
                'W1436 WTG35 SMP_RWD_20251003.zip')
        meta = extract_metadata(path, fallback_mtime=False)
        assert meta['record_date'] == date(2025, 10, 3)
        assert meta['wtg_id'] == 'WTG35'


class TestCollectCandidates:
    def test_filters_by_start_date_and_folder(self, tmp_path):
        root = tmp_path / 'smp12c'
        day = root / 'PERIODIC RAWDATA' / '202510' / '03'
        day.mkdir(parents=True)
        build_zip(day / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        # Файл за дату раньше запуска в свежей ветке — отбрасывается
        build_zip(day / 'W1436 WTG35 SMP_20250930_36100_W.zip')
        # Файл за будущую дату — отбрасывается
        build_zip(day / 'W1436 WTG35 SMP_20251004_36109_W.zip')
        # Папка не из 4 маркерных — игнорируется
        other = root / 'OTHER' / '202510' / '03'
        other.mkdir(parents=True)
        build_zip(other / 'W1436 WTG35 SMP_20251003_36108_W.zip')
        # Неподдерживаемое расширение — игнорируется
        (day / 'notes.txt').write_text('x', encoding='utf-8')

        result = ScanResult(root=str(root), started_at=datetime.now(),
                            finished_at=datetime.now(),
                            startup_date=date(2025, 10, 3))
        candidates = collect_candidates(
            root, start_date=date(2025, 10, 3), today=date(2025, 10, 3),
            result=result)
        assert len(candidates) == 1
        assert candidates[0].record_number == '36106'
        assert candidates[0].warning is False
        assert result.skipped_old == 1

    def test_old_branch_pruned(self, tmp_path):
        root = tmp_path / 'smp12c'
        old = root / 'PERIODIC RAWDATA' / '202509' / '30'
        old.mkdir(parents=True)
        build_zip(old / 'W1436 WTG35 SMP_20250930_30001_W.zip')
        new = root / 'PERIODIC RAWDATA' / '202510' / '03'
        new.mkdir(parents=True)
        build_zip(new / 'W1436 WTG35 SMP_20251003_36106_W.zip')

        result = ScanResult(root=str(root), started_at=datetime.now(),
                            finished_at=datetime.now(),
                            startup_date=date(2025, 10, 3))
        candidates = collect_candidates(
            root, start_date=date(2025, 10, 3), today=date(2025, 10, 3),
            result=result)
        assert [c.record_number for c in candidates] == ['36106']
        # Старая ветка не обходилась вовсе
        assert result.files_seen == 1
        assert result.skipped_old == 0

    def test_warning_folder_sets_flag(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'WARNING RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36107_W.zip',
                  record='36107')
        candidates = collect_candidates(
            root, start_date=date(2025, 10, 3), today=date(2025, 10, 3))
        assert len(candidates) == 1
        assert candidates[0].warning is True
        assert candidates[0].folder == 'WARNING RAWDATA'

    def test_rd2_files_grouped_into_one_candidate(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = (root / 'PERIODIC RAWDATA' / '202510' / '03' / 'WTG35')
        folder.mkdir(parents=True)
        for sid in range(1, 9):
            for flt in ('FILTER', 'LOW', 'HIGH'):
                name = (f'W1436 WTG35 SMP_20251003_36200_SENSOR_{sid:02d}'
                        f'_{flt}_W.rd2')
                (folder / name).write_text(
                    rd2_content(sensor_id=sid, record='36200'),
                    encoding='utf-8')
        result = ScanResult(root=str(root), started_at=datetime.now(),
                            finished_at=datetime.now(),
                            startup_date=date(2025, 10, 3))
        candidates = collect_candidates(
            root, start_date=date(2025, 10, 3), today=date(2025, 10, 3),
            result=result)
        assert len(candidates) == 1
        assert candidates[0].kind == 'rd2'
        assert candidates[0].group_size == 24
        assert result.files_seen == 24


# ----------------------------------------------------------------------
# Скан и импорт новых записей
# ----------------------------------------------------------------------
class TestScanAndImport:
    def test_import_zip_then_duplicate(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')

        first = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert first.errors == []
        assert first.new_files == 1
        assert first.added_count == 1
        assert first.warning_count == 0
        item = first.new_records[0]
        assert item['wtg_id'] == 'WTG35'
        assert item['record_number'] == '36106'
        assert item['warning'] is False
        stats = store.stats()
        assert stats['records_total'] == 1
        # Виброскорость 10–1000 Гц рассчитана по всем 8 датчикам
        with store.connection() as conn:
            rows = conn.execute(
                'SELECT sensor_id, velocity_mm_s, zone FROM sensor_levels '
                'WHERE record_id = ? ORDER BY sensor_id',
                (item['record_id'],)).fetchall()
        assert [row['sensor_id'] for row in rows] == list(range(1, 9))
        assert all(row['velocity_mm_s'] is not None for row in rows)
        assert all(row['zone'] in ('A', 'B', 'C', 'D') for row in rows)

        second = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert second.added_count == 0
        assert second.duplicates >= 1
        assert second.new_files == 0
        assert store.stats()['records_total'] == 1

    def test_warning_folder_record_marked(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'WARNING RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36107_W.zip',
                  record='36107')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert result.added_count == 1
        assert result.warning_count == 1
        assert result.new_records[0]['warning'] is True
        assert any('⚠' in line for line in result.log)

    def test_old_record_inside_fresh_file_skipped(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '04'
        folder.mkdir(parents=True)
        # Имя с датой запуска, но шапка .rd2 — 03.10.2025
        build_zip(folder / 'W1436 WTG35 SMP_20251004_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 4),
            today=date(2025, 10, 4))
        assert result.added_count == 0
        assert result.skipped_old >= 1
        assert store.stats()['records_total'] == 0

    def test_rd2_directory_imported_as_one_record(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03' / 'WTG35'
        folder.mkdir(parents=True)
        for sid in range(1, 9):
            for flt in ('FILTER', 'LOW', 'HIGH'):
                name = (f'W1436 WTG35 SMP_20251003_36200_SENSOR_{sid:02d}'
                        f'_{flt}_W.rd2')
                (folder / name).write_text(
                    rd2_content(sensor_id=sid, record='36200'),
                    encoding='utf-8')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert result.errors == []
        assert result.candidates == 1
        assert result.added_count == 1
        assert result.new_files == 1
        assert result.new_records[0]['record_number'] == '36200'
        assert store.stats()['records_total'] == 1

    def test_missing_root_and_empty_root(self, tmp_path):
        store = Store.open(tmp_path / 'monitor.sqlite3')
        missing = scan_and_import(
            tmp_path / 'no_such_folder', store,
            start_date=date(2025, 10, 3), today=date(2025, 10, 3))
        assert missing.added_count == 0
        assert missing.errors
        assert 'недоступна' in missing.errors[0].lower()

        empty = scan_and_import(
            '', store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert empty.errors
        assert 'Путь' in empty.errors[0]

    def test_broken_zip_reports_error_and_continues(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        (folder / 'W1436 WTG35 SMP_20251003_36105_W.zip').write_bytes(
            b'not a zip')
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert result.added_count == 1
        assert result.errors
        assert '36106' == result.new_records[0]['record_number']
        summary = format_scan_summary(result)
        assert 'новых' in summary
        assert 'записей +1' in summary

    def test_scan_emits_log_lines(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        lines = []
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3), on_log=lines.append)
        assert lines == result.log
        assert any(line.startswith('+ WTG35 #36106') for line in lines)

    def test_rwd_hashed_once_and_batch_connection(self, tmp_path, monkeypatch):
        import zipfile
        import kubatron.monitor.scanner as scanner_mod

        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        record_a = build_zip(tmp_path / 'a.zip', sensors=(1,),
                             filters=('HIGH',), record='36106')
        record_b = build_zip(tmp_path / 'b.zip', sensors=(1,),
                             filters=('HIGH',), record='36199')
        rwd = folder / 'W1436 WTG35 SMP_RWD_20251003.zip'
        with zipfile.ZipFile(rwd, 'w') as zf:
            zf.write(record_a, record_a.name)
            zf.write(record_b, record_b.name)

        store = Store.open(tmp_path / 'monitor.sqlite3')
        hash_calls = []
        real_sha = scanner_mod.file_sha256

        def counting_sha(path):
            hash_calls.append(str(path))
            return real_sha(path)

        monkeypatch.setattr(scanner_mod, 'file_sha256', counting_sha)

        connect_calls = []
        real_connect = store.connect

        def counting_connect():
            connect_calls.append(1)
            return real_connect()

        monkeypatch.setattr(store, 'connect', counting_connect)

        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert result.errors == []
        assert result.added_count == 2
        # RWD-контейнер с двумя записями: sha256 считается один раз
        assert len(hash_calls) == 1
        # 1 соединение в existing_record_keys (схема + чтение ключей)
        # и 1 общее соединение на весь импорт записей
        assert len(connect_calls) == 2
        assert store.stats()['records_total'] == 2

    def test_scan_commits_import_in_one_batch(self, tmp_path, monkeypatch):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        for number in ('36106', '36199', '36200'):
            build_zip(folder / f'W1436 WTG35 SMP_20251003_{number}_W.zip',
                      sensors=(1,), filters=('HIGH',), record=number)
        store = Store.open(tmp_path / 'monitor.sqlite3')
        connections = []
        real_connect = store.connect

        class CountingConn:
            def __init__(self, inner):
                self._inner = inner
                self.commits = 0

            def commit(self):
                self.commits += 1
                return self._inner.commit()

            def __getattr__(self, name):
                return getattr(self._inner, name)

        def counting_connect():
            conn = CountingConn(real_connect())
            connections.append(conn)
            return conn

        monkeypatch.setattr(store, 'connect', counting_connect)
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert result.errors == []
        assert result.added_count == 3
        assert len(connections) == 2          # ключи + импорт
        assert connections[-1].commits == 1   # один батч-коммит


# ----------------------------------------------------------------------
# Рейтинг 57 ВЭУ
# ----------------------------------------------------------------------
class TestRanking:
    def test_sorted_by_severity_and_all_57(self, tmp_path):
        store, ids = _ranking_store(tmp_path)
        ranks = build_ranking(store)
        assert len(ranks) == 57
        # Сортировка по общему вибросостоянию (среднему замеров):
        # WTG20 2.5, WTG30 2.3, WTG10 1.875, WTG5 1.71875
        assert [r.wtg_label for r in ranks[:4]] == [
            'WTG20', 'WTG30', 'WTG10', 'WTG05']
        assert ranks[0].overall_velocity == pytest.approx(2.5)
        assert ranks[0].worst_zone == 'B'
        assert ranks[1].overall_velocity == pytest.approx(2.3)
        assert ranks[1].worst_zone == 'A'
        assert ranks[1].trend == 'none'
        assert ranks[2].overall_velocity == pytest.approx(1.875)
        assert ranks[2].worst_sensor == 1
        assert ranks[2].worst_zone == 'A'
        assert ranks[3].overall_velocity == pytest.approx(1.71875)
        assert ranks[3].worst_sensor == 5
        assert ranks[3].worst_zone == 'A'
        assert ranks[3].record_count == 2
        # ВЭУ без записей — в конце по возрастанию номера
        empty = [r for r in ranks if not r.has_record]
        assert len(empty) == 53
        assert ranks[-1].wtg_number == 57
        assert ranks[-1].overall_velocity is None
        assert ranks[-1].max_velocity is None
        assert all(not r.has_record for r in ranks[4:])
        numbers = [r.wtg_number for r in ranks[4:]]
        assert numbers == sorted(numbers)

    def test_delta_and_trend(self, tmp_path):
        store, ids = _ranking_store(tmp_path)
        ranks = {r.wtg_number: r for r in build_ranking(store)}
        # WTG5: средний уровень записей 1.6875 → 1.75 (рост +0.0625)
        up = ranks[5]
        assert up.delta == pytest.approx(0.0625)
        assert up.trend == 'up'
        assert up.prev_velocity == pytest.approx(1.6875)
        assert up.last_record_id == ids['WTG5']
        assert up.rpm == 1120
        assert up.power_kw == 3100
        down = ranks[20]
        assert down.delta == pytest.approx(-1.0)
        assert down.trend == 'down'
        assert down.prev_velocity == pytest.approx(3.0)
        assert ranks[10].trend == 'none'
        assert ranks[10].delta is None

    def test_overall_uses_all_records_and_shares(self, tmp_path):
        store = Store.open(tmp_path / 'avg.sqlite3')
        # Две записи: датчик 1 — 2.0 и 4.0 (среднее 3.0),
        # остальные датчики — 1.0 и 1.0 (среднее 1.0)
        store.upsert_record(
            wtg_id='WTG7', record_number='1',
            recorded_at='2025-10-02 10:00:00',
            levels=_levels({1: 2.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0,
                            6: 1.0, 7: 1.0, 8: 1.0}))
        store.upsert_record(
            wtg_id='WTG7', record_number='2',
            recorded_at='2025-10-03 10:00:00',
            levels=_levels({1: 4.0, 2: 1.0, 3: 1.0, 4: 1.0, 5: 1.0,
                            6: 1.0, 7: 1.0, 8: 1.0}))
        rank = build_ranking(store, turbine_count=7)[0]
        assert rank.record_count == 2
        assert rank.velocities[0] == pytest.approx(3.0)
        assert rank.velocities[1] == pytest.approx(1.0)
        # Общее состояние = среднее средних по 8 датчикам
        expected_overall = (3.0 + 7 * 1.0) / 8.0
        assert rank.overall_velocity == pytest.approx(expected_overall)
        assert rank.worst_sensor == 1
        # Доли датчиков: сумма 100 %, датчик 1 — 3/10 = 30 %
        assert rank.shares[0] == pytest.approx(30.0)
        assert rank.shares[1] == pytest.approx(10.0)
        assert sum(rank.shares) == pytest.approx(100.0)
        assert rank.first_recorded_at == '2025-10-02 10:00:00'
        assert rank.last_recorded_at == '2025-10-03 10:00:00'

    def test_flat_trend_within_epsilon(self, tmp_path):
        store = Store.open(tmp_path / 'flat.sqlite3')
        store.upsert_record(wtg_id='WTG1', record_number='1',
                            recorded_at='2025-10-02 10:00:00',
                            levels=_levels(2.0))
        store.upsert_record(wtg_id='WTG1', record_number='2',
                            recorded_at='2025-10-03 10:00:00',
                            levels=_levels(2.005))
        rank = build_ranking(store, turbine_count=1)[0]
        assert rank.trend == 'flat'
        assert rank.delta == pytest.approx(0.005)

    def test_fresh_and_warning_flags(self, tmp_path):
        store, ids = _ranking_store(tmp_path)
        ranks = build_ranking(store, fresh_ids=[ids['WTG5']],
                              warning_ids=[ids['WTG5']])
        by_number = {r.wtg_number: r for r in ranks}
        assert by_number[5].is_new is True
        assert by_number[5].is_warning is True
        assert by_number[10].is_new is False
        assert by_number[10].is_warning is False

    def test_fresh_and_warning_detected_from_db(self, tmp_path):
        store, ids = _ranking_store(tmp_path)
        # Старые записи: не NEW, не WARNING
        by_number = {r.wtg_number: r for r in build_ranking(store)}
        assert by_number[5].is_new is False
        assert by_number[5].is_warning is False
        # Новая запись с created_at=now и путём WARNING
        store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2025-10-04 10:00:00', levels=_levels(1.0),
            source_path=r'D:\RAW_DATA\WARNING RAWDATA\202510\04\W.zip')
        by_number = {r.wtg_number: r for r in build_ranking(store)}
        assert by_number[1].is_new is True
        assert by_number[1].is_warning is True
        # Пустые наборы явно отключают автоопределение
        by_number = {r.wtg_number: r for r in build_ranking(
            store, fresh_ids=[], warning_ids=[])}
        assert by_number[1].is_new is False
        assert by_number[1].is_warning is False

    def test_velocities_and_zones_per_sensor(self, tmp_path):
        store, ids = _ranking_store(tmp_path)
        ranks = {r.wtg_number: r for r in build_ranking(store)}
        wtg5 = ranks[5]
        assert len(wtg5.velocities) == 8
        assert len(wtg5.zones) == 8
        assert len(wtg5.shares) == 8
        # Средние по двум записям: датчик 5 — (2.0 + 4.5) / 2 = 3.25
        assert wtg5.velocities[4] == pytest.approx(3.25)
        assert wtg5.zones[4] == 'B'
        assert wtg5.velocities[2] == pytest.approx(3.0)
        assert wtg5.zones[2] == 'B'
        assert wtg5.velocities[0] == pytest.approx(1.0)
        assert wtg5.zones[0] == 'A'
        assert sum(wtg5.shares) == pytest.approx(100.0)
        assert wtg5.shares[4] == pytest.approx(3.25 / 13.75 * 100.0)

    def test_turbine_count_expands_for_high_numbers(self, tmp_path):
        store = Store.open(tmp_path / 'high.sqlite3')
        store.upsert_record(wtg_id='WTG70', record_number='1',
                            recorded_at='2025-10-03 10:00:00',
                            levels=_levels(1.0))
        ranks = build_ranking(store, turbine_count=57)
        assert len(ranks) == 70
        assert ranks[0].wtg_number == 70

    def test_ranking_baseline_fields(self, tmp_path):
        store = Store.open(tmp_path / 'baseline_rank.sqlite3')
        start = datetime(2026, 11, 1, 12, 0, 0)

        def values(i):
            var = 0.1 * ((i % 3) - 1)
            return {1: 1.0 + var, 2: 1.0 + var}

        for i in range(10):
            store.upsert_record(
                wtg_id='WTG1', record_number=str(i),
                recorded_at=(start + timedelta(days=2 * i)).strftime(
                    '%Y-%m-%d %H:%M:%S'),
                rpm=1123.0, power_kw=3400.0, levels=_levels(values(i)))
            store.upsert_record(
                wtg_id='WTG2', record_number=str(i),
                recorded_at=(start + timedelta(days=2 * i)).strftime(
                    '%Y-%m-%d %H:%M:%S'),
                rpm=1123.0, power_kw=3400.0, levels=_levels(values(i)))
        store.upsert_record(
            wtg_id='WTG1', record_number='99',
            recorded_at=(start + timedelta(days=20)).strftime(
                '%Y-%m-%d %H:%M:%S'),
            rpm=1123.0, power_kw=3400.0,
            levels=_levels({1: 3.0, 2: 3.0}))

        ranks = {r.wtg_number: r for r in build_ranking(store, turbine_count=2)}
        assert ranks[1].fleet_outlier is True
        assert ranks[1].outlier_sensors == [1, 2]
        assert ranks[1].baseline_z is not None and ranks[1].baseline_z > 3.0
        assert len(ranks[1].baseline_z_sensors) == 8
        assert ranks[1].baseline_z_sensors[0] > 3.0
        assert ranks[2].fleet_outlier is False
        assert ranks[2].outlier_sensors == []
        assert ranks[2].baseline_z is not None
        assert abs(ranks[2].baseline_z) < 3.0

    def test_gradient_and_scale_helpers(self):
        assert gradient_color(0.0) == '#1ABC9C'
        assert gradient_color(1.0) == '#AB47BC'
        assert gradient_color(-5) == '#1ABC9C'
        assert gradient_color(5) == '#AB47BC'
        assert gradient_color(None) == '#1ABC9C'
        mid = gradient_color(0.5)
        assert mid.startswith('#') and len(mid) == 7
        assert gradient_color(0.3) != gradient_color(0.9)

        assert scale_fraction(5.0, 10.0) == pytest.approx(0.5)
        assert scale_fraction(20.0, 10.0) == 1.0
        assert scale_fraction(None, 10.0) == 0.0
        assert scale_fraction(-1.0, 10.0) == 0.0
        assert scale_fraction(1.0, 0.0) == 0.0

    def test_format_helpers(self):
        assert format_trend('up', 0.42) == '↑ +0.42'
        assert format_trend('down', -0.15) == '↓ −0.15'
        assert format_trend('flat', 0.001) == '= 0.00'
        assert format_trend('none', None) == '—'
        assert format_velocity(5.424) == '5.42'
        assert format_velocity(None) == '—'

    def test_zone_statistics_counts_by_sensor(self, tmp_path):
        store, _ids = _ranking_store(tmp_path)
        stats = build_zone_statistics(store)
        assert stats.total_records == 6
        for sid in range(1, 9):
            assert stats.by_sensor[sid]['A'] == 6
            assert stats.by_sensor[sid]['B'] == 0
            assert stats.by_sensor[sid]['C'] == 0
            assert stats.by_sensor[sid]['D'] == 0
            assert stats.by_sensor[sid]['NOT_COMPUTED'] == 0

        # Датчик 1 — зона B, датчик 2 — NOT_COMPUTED в новой записи
        levels = _levels(3.0)
        levels[0] = SensorLevel(
            sensor_id=1, zone='B', velocity_mm_s=3.0,
            source_channel='HIGH', status='OK')
        levels[1] = SensorLevel(
            sensor_id=2, zone='NOT_COMPUTED', velocity_mm_s=None,
            source_channel='HIGH', status='NOT_COMPUTED')
        store.upsert_record(
            wtg_id='WTG40', record_number='4000',
            recorded_at='2025-10-03 12:00:00', levels=levels)

        stats = build_zone_statistics(store)
        assert stats.total_records == 7
        assert stats.by_sensor[1]['A'] == 6
        assert stats.by_sensor[1]['B'] == 1
        assert stats.by_sensor[1]['NOT_COMPUTED'] == 0
        assert stats.by_sensor[2]['A'] == 6
        assert stats.by_sensor[2]['NOT_COMPUTED'] == 1
        for sid in range(3, 9):
            assert stats.by_sensor[sid]['A'] == 7
            assert stats.by_sensor[sid]['NOT_COMPUTED'] == 0

    def test_zone_statistics_empty_db(self, tmp_path):
        store = Store.open(tmp_path / 'empty.sqlite3')
        stats = build_zone_statistics(store)
        assert stats.total_records == 0
        for sid in range(1, 9):
            assert stats.by_sensor[sid] == {
                'A': 0, 'B': 0, 'C': 0, 'D': 0, 'NOT_COMPUTED': 0}

    def test_id_helpers(self):
        assert wtg_number('WTG37') == 37
        assert wtg_number('WTG01') == 1
        assert wtg_number('abc') is None
        assert wtg_label(1) == 'WTG01'
        assert wtg_label(57) == 'WTG57'
        assert normalize_wtg_id('WTG01') == 'WTG1'
        assert normalize_wtg_id('WTG37') == 'WTG37'
        assert parse_recorded_at('2025-10-03 00:43:39') == datetime(
            2025, 10, 3, 0, 43, 39)
        assert parse_recorded_at('03.10.2025 00:43:39') == datetime(
            2025, 10, 3, 0, 43, 39)
        assert parse_recorded_at('') is None


# ----------------------------------------------------------------------
# Настройка пути и фоновая служба
# ----------------------------------------------------------------------
class TestMonitorSettings:
    def test_save_and_load_path_preserves_other_keys(self, tmp_path):
        settings = tmp_path / 'settings.json'
        settings.write_text(json.dumps({'last_dir': 'D:/zips',
                                        'retro_mode': '3D'}),
                            encoding='utf-8')
        assert save_monitor_path('D:/RAW_DATA/smp12c', settings) is True
        data = json.loads(settings.read_text(encoding='utf-8'))
        assert data['monitor_path'] == 'D:/RAW_DATA/smp12c'
        assert data['last_dir'] == 'D:/zips'
        assert data['retro_mode'] == '3D'
        assert load_monitor_path(settings) == 'D:/RAW_DATA/smp12c'

        assert save_monitor_path(None, settings) is True
        data = json.loads(settings.read_text(encoding='utf-8'))
        assert 'monitor_path' not in data
        assert data['last_dir'] == 'D:/zips'
        assert load_monitor_path(settings) is None

    def test_missing_file_returns_none(self, tmp_path):
        assert load_monitor_path(tmp_path / 'absent.json') is None
        assert load_monitor_path(tmp_path) is None


class TestMonitorService:
    def test_set_root_saves_path_and_scans_in_background(
            self, tmp_path, monkeypatch):
        import kubatron.monitor.service as service_mod

        class _FakeDate(date):
            @classmethod
            def today(cls):
                return cls(2025, 10, 3)

        monkeypatch.setattr(service_mod, 'date', _FakeDate)

        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        db = tmp_path / 'service.sqlite3'
        settings = tmp_path / 'settings.json'

        events = []
        finished = threading.Event()

        def on_event(kind, payload):
            events.append((kind, payload))
            if kind == 'scan_finished':
                finished.set()

        service = MonitorService(
            db_path=db, settings_path=settings, interval_seconds=60.0,
            on_event=on_event)
        assert service.interval_seconds == 60.0
        assert service.root_path is None
        service.set_root(root)
        try:
            assert finished.wait(10.0), 'фоновая служба не завершила скан'
            deadline = time.time() + 5.0
            while service.next_check_at is None and time.time() < deadline:
                time.sleep(0.01)
            assert service.startup_date == date(2025, 10, 3)
            assert service.last_check_at is not None
            assert service.next_check_at is not None
            assert service.next_check_at > datetime.now() + timedelta(
                seconds=30)
            kinds = [kind for kind, _ in events]
            assert 'scan_started' in kinds
            assert 'scan_finished' in kinds
            assert 'log' in kinds
            result = service.last_result
            assert result is not None
            assert result.added_count == 1
            assert load_monitor_path(settings) == str(root)
            assert service.store.stats()['records_total'] == 1
            # История сканов для журнала: запись с итогом скана сохранена
            runs = service.store.scan_runs_on(
                result.finished_at.date().isoformat())
            assert runs['runs'] == 1
            assert runs['added'] == 1
        finally:
            service.stop()
        assert service._thread is None

    def test_set_root_resets_last_status(self, tmp_path, monkeypatch):
        """Смена папки сбрасывает статус прошлого скана (шестерёнка не красная)."""
        folder = tmp_path / 'archive'
        folder.mkdir()
        service = MonitorService(
            db_path=tmp_path / 'service.sqlite3',
            settings_path=tmp_path / 'settings.json',
            interval_seconds=60.0)
        service.last_check_at = datetime.now()
        service.last_result = ScanResult(
            root='', started_at=datetime.now(), finished_at=datetime.now(),
            startup_date=date.today())
        monkeypatch.setattr(service, 'start', lambda: None)
        try:
            service.set_root(folder)
            assert service.last_check_at is None
            assert service.last_result is None
            assert service.next_check_at is None
        finally:
            service.stop()

    def test_check_now_without_root(self, tmp_path):
        events = []
        service = MonitorService(
            db_path=tmp_path / 'service.sqlite3',
            settings_path=tmp_path / 'settings.json',
            interval_seconds=60.0,
            on_event=lambda kind, payload: events.append((kind, payload)))
        try:
            assert service.check_now() is False
            assert any(kind == 'log' for kind, _ in events)
            assert service.root_path is None
        finally:
            service.stop()

    def test_check_now_sets_force_and_starts(self, tmp_path):
        folder = tmp_path / 'archive'
        folder.mkdir()
        settings = tmp_path / 'settings.json'
        save_monitor_path(folder, settings)
        service = MonitorService(
            db_path=tmp_path / 'service.sqlite3', settings_path=settings,
            interval_seconds=60.0)
        assert service.root_path == folder
        try:
            assert service.check_now() is True
            assert service._thread is not None
            assert service._thread.is_alive()
        finally:
            service.stop()


# ----------------------------------------------------------------------
# Окно Monitor (Tk)
# ----------------------------------------------------------------------
@pytest.fixture(scope='module')
def tk_root():
    """Один Tk-корень на модуль: MonitorWindow не вешает bind на root."""
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    root.withdraw()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def _destroy_children(root):
    """Убрать виджеты прошлого окна с общего Tk-корня."""
    for child in list(root.winfo_children()):
        try:
            child.destroy()
        except tk.TclError:
            pass


@pytest.fixture(scope='module')
def _ranking_template(tmp_path_factory):
    """Эталонная БД рейтинга: создаётся один раз, тесты получают копию."""
    store, ids = _ranking_store(tmp_path_factory.mktemp('ranking_template'))
    path = store.path
    store.close()
    return path, ids


def _copy_db(src, dst):
    """Копия SQLite-БД через backup API (учитывает WAL, в отличие от copy)."""
    import sqlite3

    src_conn = sqlite3.connect(str(src))
    dst_conn = sqlite3.connect(str(dst))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


@pytest.fixture
def monitor_window(tk_root, tmp_path, _ranking_template):
    from monitor_window import MonitorWindow

    src_path, ids = _ranking_template
    db_path = tmp_path / 'ranking.sqlite3'
    _copy_db(src_path, db_path)
    window = MonitorWindow(tk_root, db_path=str(db_path))
    tk_root.update_idletasks()
    window._ids = ids
    try:
        yield window
    finally:
        window.close()
        _destroy_children(tk_root)


def _canvas_texts(window):
    canvas = window.canvas
    return [canvas.itemcget(item, 'text')
            for item in canvas.find_all() if canvas.type(item) == 'text']


def _header_texts(window):
    header = window.header_canvas
    return [header.itemcget(item, 'text')
            for item in header.find_all() if header.type(item) == 'text']


def _zone_texts(window):
    canvas = window.zone_canvas
    return [canvas.itemcget(item, 'text')
            for item in canvas.find_all() if canvas.type(item) == 'text']


class TestMonitorWindow:
    def test_rows_sorted_and_all_57(self, monitor_window):
        window = monitor_window
        assert len(window._ranking) == 57
        assert len(window._row_hits) == 57
        # Сортировка по общему вибросостоянию (среднее замеров)
        assert window._row_hits[0][2] == 20
        assert window._row_hits[1][2] == 30
        assert window._row_hits[2][2] == 10
        assert window._row_hits[3][2] == 5
        scrollregion = window.canvas.cget('scrollregion').split()
        assert int(float(scrollregion[3])) == 57 * 34

    def test_row_content_value_trend_and_thresholds(self, monitor_window):
        from monitor_window import ROW_HEIGHT

        window = monitor_window
        texts = _canvas_texts(window)
        assert 'WTG10' in texts
        assert 'WTG05' in texts
        assert any(t.startswith('2.50 мм/с') and 'Д01' in t for t in texts)
        assert any(t.startswith('2.30 мм/с') and 'Д01' in t for t in texts)
        assert any(t.startswith('1.72 мм/с') and 'Д05' in t for t in texts)
        assert '↑ +0.06' in texts
        assert '↓ −1.00' in texts
        # Колонка «Записей»: 2 записи у WTG20/WTG05, 1 — у WTG30/WTG10
        assert texts.count('2') >= 2
        assert texts.count('1') >= 2
        # Вертикальные пунктирные линии порогов A/B/C в каждой строке
        lines = [item for item in window.canvas.find_all()
                 if window.canvas.type(item) == 'line']
        assert len(lines) >= 57 * 3
        assert window.canvas.itemcget(lines[0], 'dash') != ''
        # Пустые ВЭУ показывают прочерк
        assert texts.count('—') >= 50
        # Строки идут строго по убыванию общего вибросостояния
        assert (window._ranking[0].overall_velocity
                >= window._ranking[1].overall_velocity)
        assert window._ranking[3].overall_velocity is not None
        assert window._ranking[4].overall_velocity is None
        assert ROW_HEIGHT == 34

    def test_header_columns_and_info(self, monitor_window):
        window = monitor_window
        header = window.header_canvas
        texts = [header.itemcget(item, 'text')
                 for item in header.find_all() if header.type(item) == 'text']
        assert any('Общее вибросостояние ВЭУ' in t for t in texts)
        assert 'Среднее, мм/с · датчик' in texts
        assert 'Записей' in texts
        assert 'Тренд' in texts
        info = window.info_label.cget('text')
        assert 'среднее замеров по датчикам 01–08' in info

    def test_monitor_has_no_archive_scanner_controls(self, monitor_window):
        window = monitor_window
        assert not hasattr(window, 'service')
        assert not hasattr(window, 'path_btn')
        assert not hasattr(window, 'path_label')
        assert not hasattr(window, 'check_btn')
        assert not hasattr(window, 'log_text')
        assert window.refresh_btn.cget('text') == 'Обновить'

    def test_fresh_and_warning_badges(self, monitor_window):
        from monitor_window import ROW_FRESH

        window = monitor_window
        window.store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2025-10-04 10:00:00', levels=_levels(3.0),
            source_path=r'D:\RAW_DATA\WARNING RAWDATA\202510\04\W.zip')
        window.refresh_ranking()
        ranks = {r.wtg_number: r for r in window._ranking}
        assert ranks[1].is_new is True
        assert ranks[1].is_warning is True
        texts = _canvas_texts(window)
        assert '⚠ NEW' in texts
        fills = [window.canvas.itemcget(item, 'fill')
                 for item in window.canvas.find_all()
                 if window.canvas.type(item) == 'rectangle']
        assert ROW_FRESH in fills

    def test_auto_refresh_rebuilds_on_db_change(self, monitor_window):
        window = monitor_window
        assert all(r.wtg_number != 1 for r in window._ranking[:4])
        window.store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2025-10-04 10:00:00', levels=_levels(9.0))
        window._auto_refresh()
        try:
            assert window._ranking[0].wtg_number == 1
            assert window._ranking[0].overall_velocity == pytest.approx(9.0)
        finally:
            window.close()

    def test_fleet_outlier_badge(self, tk_root, tmp_path):
        from monitor_window import MonitorWindow

        store = Store.open(tmp_path / 'fleet.sqlite3')
        start = datetime(2026, 11, 1, 12, 0, 0)

        def values(i):
            var = 0.1 * ((i % 3) - 1)
            return {1: 1.0 + var, 2: 1.0 + var}

        for i in range(10):
            store.upsert_record(
                wtg_id='WTG1', record_number=str(i),
                recorded_at=(start + timedelta(days=2 * i)).strftime(
                    '%Y-%m-%d %H:%M:%S'),
                rpm=1123.0, power_kw=3400.0, levels=_levels(values(i)))
        store.upsert_record(
            wtg_id='WTG1', record_number='99',
            recorded_at=(start + timedelta(days=20)).strftime(
                '%Y-%m-%d %H:%M:%S'),
            rpm=1123.0, power_kw=3400.0,
            levels=_levels({1: 3.0, 2: 3.0}))
        window = MonitorWindow(tk_root, db_path=str(store.path))
        try:
            tk_root.update_idletasks()
            # свежая запись + выброс парка → бейдж ⚠Z
            assert '⚠Z' in _canvas_texts(window)
            with store.connection() as conn:
                conn.execute(
                    "UPDATE records SET created_at = '2026-01-01 00:00:00'")
                conn.commit()
            window.refresh_ranking()
            assert 'FLEET' in _canvas_texts(window)
            window._select_wtg(1)
            title = window.detail_title.cget('text')
            assert 'выброс парка' in title
            assert 'Д01' in title and 'Д02' in title
        finally:
            window.close()
            _destroy_children(tk_root)

    def test_auto_refresh_uses_change_token(self, monitor_window, monkeypatch):
        window = monitor_window
        calls = []
        monkeypatch.setattr(window.store, 'stats',
                            lambda: calls.append('stats'))
        monkeypatch.setattr(window, 'refresh_ranking',
                            lambda: calls.append('refresh'))
        window._auto_refresh()                  # БД не менялась — ничего
        assert calls == []
        window.store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2025-10-04 10:00:00', levels=_levels(9.0))
        window._auto_refresh()                  # появилась запись
        assert calls == ['refresh']

    def test_select_wtg_shows_sensor_details(self, monitor_window):
        window = monitor_window
        window._select_wtg(5)
        assert window._selected_wtg == 5
        title = window.detail_title.cget('text')
        assert 'WTG05' in title
        assert 'записей в БД: 2' in title
        assert 'общее среднее: 1.72 мм/с' in title
        assert '02.10.2025 – 03.10.2025' in title
        assert window.retro_btn.cget('state') == 'normal'
        for sid in range(1, 9):
            cell = window._detail_cells[sid]
            assert cell['zone'].cget('text') in ('A', 'B', 'C', 'D')
            assert cell['velocity'].cget('text').endswith('мм/с')
            assert cell['share'].cget('text').endswith(' %')
        assert window._detail_cells[5]['zone'].cget('text') == 'B'
        assert window._detail_cells[5]['velocity'].cget('text') == '3.25 мм/с'
        assert window._detail_cells[5]['share'].cget('text') == '24 %'
        assert window._detail_cells[3]['zone'].cget('text') == 'B'
        assert window._detail_cells[3]['velocity'].cget('text') == '3.00 мм/с'
        assert window._detail_cells[3]['share'].cget('text') == '22 %'
        hint = window.detail_hint.cget('text')
        assert 'Среднее значение замеров' in hint
        assert '%' in hint and 'общем вибрационном состоянии' in hint

    def test_select_empty_wtg_disables_retrospective(self, monitor_window):
        window = monitor_window
        window._select_wtg(1)
        title = window.detail_title.cget('text')
        assert 'WTG01' in title
        assert 'записей в БД нет' in title
        assert window.retro_btn.cget('state') == 'disabled'
        for sid in range(1, 9):
            cell = window._detail_cells[sid]
            assert cell['zone'].cget('text') == 'н/д'
            assert cell['velocity'].cget('text') == '—'
            assert cell['share'].cget('text') == '—'

    def test_canvas_click_selects_row(self, monitor_window):
        window = monitor_window
        window.root.update_idletasks()
        window._on_canvas_click(SimpleNamespace(y=10))
        assert window._selected_wtg == 20
        assert 'WTG20' in window.detail_title.cget('text')

    def test_columns_moved_left_and_bar_on_right(self, monitor_window):
        from monitor_window import (
            BAR_X, COUNT_X, TREND_X, VALUE_X, WTG_X,
        )

        assert WTG_X < VALUE_X < COUNT_X < TREND_X < BAR_X
        texts = _canvas_texts(monitor_window)
        assert any(t.startswith('2.50 мм/с') and 'Д01' in t for t in texts)

    def test_header_click_sorts_wtg_ascending_then_descending(
            self, monitor_window):
        window = monitor_window
        window._on_header_click(SimpleNamespace(x=20))
        numbers = [row[2] for row in window._row_hits]
        assert numbers == list(range(1, 58))
        assert '▲' in _header_texts(window)

        window._on_header_click(SimpleNamespace(x=20))
        numbers = [row[2] for row in window._row_hits]
        assert numbers == list(range(57, 0, -1))
        assert '▼' in _header_texts(window)

    def test_header_click_sorts_by_value_empty_last(self, monitor_window):
        window = monitor_window
        window._on_header_click(SimpleNamespace(x=200))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:4] == [5, 10, 30, 20]
        assert window._row_hits[-1][2] == 57
        assert '▲' in _header_texts(window)

        window._on_header_click(SimpleNamespace(x=200))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:4] == [20, 30, 10, 5]
        assert window._row_hits[-1][2] == 57
        assert '▼' in _header_texts(window)

    def test_header_click_sorts_by_count(self, monitor_window):
        window = monitor_window
        window._on_header_click(SimpleNamespace(x=380))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:4] == [1, 2, 3, 4]
        assert numbers[-4:] == [10, 30, 5, 20]

        window._on_header_click(SimpleNamespace(x=380))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:4] == [5, 20, 10, 30]

    def test_header_click_sorts_by_trend(self, monitor_window):
        window = monitor_window
        window._on_header_click(SimpleNamespace(x=460))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:2] == [20, 5]
        assert numbers[2] == 1

        window._on_header_click(SimpleNamespace(x=460))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:2] == [5, 20]

    def test_header_click_on_bar_sorts_by_overall(self, monitor_window):
        window = monitor_window
        window._on_header_click(SimpleNamespace(x=700))
        numbers = [row[2] for row in window._row_hits]
        assert numbers[:4] == [5, 10, 30, 20]
        assert window._row_hits[-1][2] == 57

    def test_zone_statistics_in_lower_right_panel(self, monitor_window):
        window = monitor_window
        assert window._zone_stats is not None
        assert window._zone_stats.total_records == 6
        texts = _zone_texts(window)
        assert any('Статистика зон вибрации A / B / C / D по датчикам' in t
                   and 'всего записей: 6' in t for t in texts)
        for sid in range(1, 9):
            assert f'Датчик {sid:02d}' in texts
        assert 'A: 6' in texts
        assert '6 (100.0%)' in texts
        assert '0%' in texts and '100%' in texts
        for label in ('Зона A (норма)', 'Зона B (допустимо)',
                      'Зона C (предупреждение)', 'Зона D (опасно)',
                      'Нет данных (н/д)'):
            assert label in texts

    def test_zone_statistics_update_after_refresh(self, monitor_window):
        window = monitor_window
        window.store.upsert_record(
            wtg_id='WTG1', record_number='1',
            recorded_at='2025-10-04 10:00:00', levels=_levels(9.0))
        window.refresh_ranking()
        assert window._zone_stats.total_records == 7
        texts = _zone_texts(window)
        assert any('всего записей: 7' in t for t in texts)
        assert 'A: 7' in texts

    def test_open_retrospective_passes_wtg_id(self, monitor_window,
                                              monkeypatch):
        import retrospective_window as rw

        window = monitor_window
        calls = []
        monkeypatch.setattr(
            rw, 'open_retrospective_window',
            lambda **kwargs: calls.append(kwargs))
        window._select_wtg(5)
        window._open_retrospective()
        assert len(calls) == 1
        assert calls[0]['wtg_id'] == 'WTG5'
        assert calls[0]['master'] is window.root

        # Для пустой ВЭУ переход не выполняется
        window._select_wtg(1)
        window._open_retrospective()
        assert len(calls) == 1


class TestMonitorSingleton:
    def test_open_twice_returns_same_window(self, tk_root, tmp_path,
                                            monkeypatch):
        from monitor_window import (
            close_monitor_window,
            open_monitor_window,
        )

        db = tmp_path / 'singleton.sqlite3'
        Store.open(db)
        monkeypatch.setenv('KUBATRON_SQLITE_DB', str(db))
        try:
            first = open_monitor_window(db_path=str(db), master=tk_root)
            assert first is not None
            tk_root.update_idletasks()
            second = open_monitor_window(db_path=str(db), master=tk_root)
            assert second is first
            children = [w for w in tk_root.winfo_children()
                        if isinstance(w, tk.Toplevel)]
            assert len(children) == 1
        finally:
            close_monitor_window()
        assert open_monitor_window(
            db_path=str(db), master=tk_root) is not None
        close_monitor_window()


# ----------------------------------------------------------------------
# Мониторинг по свежести файла, интервал опроса, полный скан
# ----------------------------------------------------------------------
class TestMonitorConfigBounds:
    def test_optional_keys_and_defaults(self):
        config = load_monitor_config()
        assert poll_interval_bounds(config) == (1, 1440)
        assert lookback_seconds(config) == 1440 * 60.0
        assert settle_seconds(config) == 5.0
        # Старый конфиг без новых ключей — значения по умолчанию
        legacy = {'poll_interval_minutes': 30}
        assert poll_interval_bounds(legacy) == (1, 1440)
        assert lookback_seconds(legacy) == 1440 * 60.0
        assert settle_seconds(legacy) == 5.0

    def test_validate_poll_interval(self):
        config = load_monitor_config()
        assert validate_poll_interval('1', config) == 1
        assert validate_poll_interval(' 30 ', config) == 30
        assert validate_poll_interval(1440, config) == 1440
        assert validate_poll_interval(5.0, config) == 5
        for bad in ('0', '1441', '-5', 'abc', '', '2.5', 0, 1441, 2.5,
                    True, None, '10 мин'):
            assert validate_poll_interval(bad, config) is None, bad

    def test_freshness_uses_newer_of_mtime_and_ctime(self, tmp_path):
        path = tmp_path / 'old.zip'
        path.write_bytes(b'x')
        old = time.time() - 86400 * 30
        os.utime(path, (old, old))
        freshness = file_freshness_ts(path)
        assert freshness is not None
        # Копирование в Windows сохраняет mtime, но создаёт файл заново:
        # свежесть берётся по максимуму (mtime, время создания)
        assert freshness > old + 86400
        assert file_freshness_ts(tmp_path / 'missing.zip') is None


class TestFreshnessScan:
    """Мониторинг по свежести: скопированная старая запись импортируется."""

    def _tree(self, tmp_path):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        return root, folder

    def test_fresh_file_in_old_branch_is_candidate(self, tmp_path):
        root, folder = self._tree(tmp_path)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        result = ScanResult(
            root=str(root), started_at=datetime.now(),
            finished_at=datetime.now(), startup_date=date(2026, 12, 31))
        candidates = collect_candidates(
            root, start_date=date(2026, 12, 31), today=date(2026, 12, 31),
            result=result, newer_than=datetime.now() - timedelta(minutes=10))
        assert len(candidates) == 1
        assert candidates[0].fresh_by_mtime is True
        assert result.files_seen == 1

    def test_not_fresh_file_filtered_by_date(self, tmp_path):
        root, folder = self._tree(tmp_path)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        result = ScanResult(
            root=str(root), started_at=datetime.now(),
            finished_at=datetime.now(), startup_date=date(2026, 12, 31))
        candidates = collect_candidates(
            root, start_date=date(2026, 12, 31), today=date(2026, 12, 31),
            result=result, newer_than=datetime.now() + timedelta(hours=1))
        assert candidates == []
        assert result.skipped_old == 1

    def test_fresh_old_record_imported(self, tmp_path):
        root, folder = self._tree(tmp_path)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2026, 12, 31),
            today=date(2026, 12, 31),
            newer_than=datetime.now() - timedelta(minutes=10))
        assert result.added_count == 1
        assert result.errors == []
        assert result.new_records[0]['wtg_id'] == 'WTG35'

    def test_full_scan_imports_old_branches(self, tmp_path):
        root, folder = self._tree(tmp_path)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2026, 12, 31),
            today=date(2026, 12, 31), include_old=True)
        assert result.added_count == 1
        assert result.errors == []

    def test_unfinished_zip_deferred_when_settle(self, tmp_path):
        root, folder = self._tree(tmp_path)
        (folder / 'W1436 WTG35 SMP_20251003_36106_W.zip').write_bytes(
            b'not a zip yet')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2026, 12, 31),
            today=date(2026, 12, 31),
            newer_than=datetime.now() - timedelta(minutes=10),
            settle_seconds=3600.0)
        assert result.deferred == 1
        assert result.errors == []
        assert result.added_count == 0
        assert any('⏳' in line for line in result.log)
        # Без паузы тот же файл — обычная ошибка формата
        strict = scan_and_import(
            root, store, start_date=date(2026, 12, 31),
            today=date(2026, 12, 31),
            newer_than=datetime.now() - timedelta(minutes=10),
            settle_seconds=0.0)
        assert strict.deferred == 0
        assert strict.errors

    def test_archive_outside_marker_folders_reported(self, tmp_path):
        root = tmp_path / 'smp12c'
        root.mkdir()
        build_zip(root / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        other = root / 'OTHER'
        other.mkdir()
        (other / 'copy.zip').write_bytes(b'PK')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        result = scan_and_import(
            root, store, start_date=date(2025, 10, 3),
            today=date(2025, 10, 3))
        assert result.added_count == 0
        assert result.ignored_outside == 2
        assert any('⚠ Вне папок PERIODIC/WARNING' in line
                   for line in result.log)

    def test_second_scan_counts_already_in_db(self, tmp_path):
        root, folder = self._tree(tmp_path)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        store = Store.open(tmp_path / 'monitor.sqlite3')
        scan_and_import(root, store, start_date=date(2025, 10, 3),
                        today=date(2025, 10, 3))
        second = scan_and_import(root, store, start_date=date(2025, 10, 3),
                                 today=date(2025, 10, 3))
        assert second.added_count == 0
        assert second.already_in_db == 1
        assert second.duplicates >= 1
        summary = format_scan_summary(second)
        assert 'в БД уже 1' in summary
        assert 'отложено 0' in summary


class TestPollIntervalService:
    def test_set_interval_validates_saves_and_recounts(self, tmp_path,
                                                       monkeypatch):
        settings = tmp_path / 'settings.json'
        service = MonitorService(
            db_path=tmp_path / 'service.sqlite3', settings_path=settings)
        monkeypatch.setattr(service, 'start', lambda: None)
        try:
            assert service.interval_seconds == 1800.0
            assert service.interval_minutes == 30
            service.root_path = tmp_path
            service.next_check_at = datetime.now() + timedelta(seconds=1700)
            assert service.set_interval('5') is True
            assert service.interval_seconds == 300.0
            assert service.interval_minutes == 5
            assert load_monitor_poll_interval(settings) == 5
            # Отсчёт пересчитан от текущего момента
            assert service.next_check_at > datetime.now() + timedelta(
                seconds=250)
            assert service.next_check_at <= datetime.now() + timedelta(
                seconds=301)
            # Неверные значения отклоняются, интервал не меняется
            for bad in ('0', '1441', 'abc', '', 2.5, -1, None):
                assert service.set_interval(bad) is False
            assert service.interval_seconds == 300.0
            assert load_monitor_poll_interval(settings) == 5
        finally:
            service.stop()

    def test_saved_interval_used_on_start_and_explicit_wins(self, tmp_path):
        settings = tmp_path / 'settings.json'
        save_monitor_poll_interval(10, settings)
        service = MonitorService(
            db_path=tmp_path / 'a.sqlite3', settings_path=settings)
        try:
            assert service.interval_seconds == 600.0
            assert service.interval_minutes == 10
        finally:
            service.stop()
        explicit = MonitorService(
            db_path=tmp_path / 'a.sqlite3', settings_path=settings,
            interval_seconds=60.0)
        try:
            assert explicit.interval_seconds == 60.0
        finally:
            explicit.stop()

    def test_invalid_saved_interval_falls_back_to_config(self, tmp_path):
        settings = tmp_path / 'settings.json'
        settings.write_text(
            json.dumps({'monitor_poll_interval_minutes': 99999}),
            encoding='utf-8')
        service = MonitorService(
            db_path=tmp_path / 'a.sqlite3', settings_path=settings)
        try:
            assert service.interval_seconds == 1800.0
        finally:
            service.stop()

    def test_check_now_full_sets_flag(self, tmp_path, monkeypatch):
        folder = tmp_path / 'archive'
        folder.mkdir()
        settings = tmp_path / 'settings.json'
        save_monitor_path(folder, settings)
        service = MonitorService(
            db_path=tmp_path / 'service.sqlite3', settings_path=settings,
            interval_seconds=60.0)
        monkeypatch.setattr(service, 'start', lambda: None)
        try:
            assert service.check_now(full=True) is True
            assert service._force is True
            assert service._force_full is True
        finally:
            service.stop()

    def test_scan_once_modes_and_log_lines(self, tmp_path, monkeypatch):
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        events = []
        service = MonitorService(
            db_path=tmp_path / 'service.sqlite3',
            settings_path=tmp_path / 'settings.json', interval_seconds=60.0,
            on_event=lambda kind, payload: events.append((kind, payload)))
        monkeypatch.setattr(service, 'start', lambda: None)
        try:
            service.root_path = root
            service.startup_date = date(2026, 12, 31)
            # Обычный цикл: свежий файл со старой датой импортируется
            service._scan_once()
            assert service.last_result.added_count == 1
            logs = [payload for kind, payload in events if kind == 'log']
            assert any(text.startswith('Проверка папки:') for text in logs)
            # Полный скан: обход без фильтра дат
            service._scan_once(full=True)
            logs = [payload for kind, payload in events if kind == 'log']
            assert any(text.startswith('Полный скан папки:')
                       for text in logs)
        finally:
            service.stop()

    def test_operator_scenario_new_file_appears_automatically(self, tmp_path):
        """Скопированная запись подхватывается фоном, Monitor видит NEW."""
        root = tmp_path / 'smp12c'
        folder = root / 'PERIODIC RAWDATA' / '202510' / '03'
        folder.mkdir(parents=True)
        build_zip(folder / 'W1436 WTG35 SMP_20251003_36106_W.zip')
        db = tmp_path / 'operator.sqlite3'
        store = Store.open(db)
        service = MonitorService(
            db_path=db, settings_path=tmp_path / 'settings.json',
            interval_seconds=0.3)
        try:
            service.root_path = root
            service.startup_date = date(2026, 12, 31)
            service._scan_once()
            assert service.last_result.added_count == 1
            token = store.change_token()
            # Пользователь копирует новую запись (старая дата — свежая
            # по времени создания файла)
            build_zip(folder / 'W1436 WTG35 SMP_20251003_36107_W.zip',
                      record='36107')
            service._scan_once()
            assert service.last_result.added_count == 1
            assert service.last_result.errors == []
            # Первый файл уже в БД (не парсится), второй импортирован
            assert service.last_result.already_in_db == 1
            assert store.stats()['records_total'] == 2
            # Токен изменился → Monitor обновится за ≤ 2 с и покажет NEW
            assert store.change_token() != token
            ranking = build_ranking(store)
            fresh = [item for item in ranking if item.wtg_id == 'WTG35']
            assert fresh and fresh[0].is_new is True
            # Повторный скан: запись уже в БД — дубль без роста
            service._scan_once()
            assert service.last_result.added_count == 0
            assert service.last_result.already_in_db >= 1
            assert store.stats()['records_total'] == 2
        finally:
            service.stop()
            store.close()


class TestMonitorDbSync:
    """Monitor и Retrospective смотрят в одну БД (путь из настроек)."""

    def test_set_db_path_switches_and_shows_new(self, monitor_window,
                                                tmp_path):
        other_path = tmp_path / 'other.sqlite3'
        other = Store.open(other_path)
        other.upsert_record(
            wtg_id='WTG12', record_number='1200',
            recorded_at='2026-12-03 10:00:00', rpm=1000, power_kw=2000,
            levels=_levels(1.5))
        other.close()
        assert monitor_window.set_db_path(str(other_path)) is True
        assert monitor_window.store.path == other_path
        assert any(item.wtg_id == 'WTG12' and item.is_new
                   for item in monitor_window._ranking)
        assert monitor_window._last_change_token is not None

    def test_open_monitor_window_switches_db_for_existing(
            self, tk_root, tmp_path, monkeypatch):
        from monitor_window import close_monitor_window, open_monitor_window

        db1 = tmp_path / 'first.sqlite3'
        db2 = tmp_path / 'second.sqlite3'
        Store.open(db1).close()
        Store.open(db2).close()
        monkeypatch.setenv('KUBATRON_SQLITE_DB', str(db1))
        try:
            first = open_monitor_window(db_path=str(db1), master=tk_root)
            tk_root.update_idletasks()
            second = open_monitor_window(db_path=str(db2), master=tk_root)
            assert second is first
            assert first.store.path == db2
        finally:
            close_monitor_window()
