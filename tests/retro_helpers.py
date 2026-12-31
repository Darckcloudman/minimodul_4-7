# -*- coding: utf-8 -*-
"""Фикстуры и хелперы тестов окна Retrospective."""

import tkinter as tk
from pathlib import Path

import pytest

from kubatron.store import SensorLevel, Store
from retrospective_window import RetrospectiveWindow


def _levels(velocity: float, zone: str = 'A'):
    return [
        SensorLevel(sensor_id=sid, zone=zone, velocity_mm_s=velocity,
                    source_channel='HIGH', status='OK')
        for sid in range(1, 9)
    ]


@pytest.fixture
def db_path(tmp_path):
    """БД: WTG1 — 3 записи, WTG2 — 2 записи."""
    store = Store.open(tmp_path / 'kubatron.sqlite3')
    for i in range(3):
        store.upsert_record(
            wtg_id='WTG1', record_number=str(100 + i),
            recorded_at=f'2026-12-02 1{i}:00:00', rpm=1120, power_kw=3000,
            levels=_levels(1.0 + 0.1 * i),
        )
    for i in range(2):
        store.upsert_record(
            wtg_id='WTG2', record_number=str(200 + i),
            recorded_at=f'2026-12-02 2{i}:00:00', rpm=1120, power_kw=3200,
            levels=_levels(3.0, zone='B'),
        )
    return str(store.path)


def _new_root():
    """Создать скрытый Tk-корень; на Windows первый Tk иногда не находит tcl."""
    last_error = None
    for _ in range(3):
        try:
            root = tk.Tk()
        except tk.TclError as exc:  # pragma: no cover - зависит от окружения
            last_error = exc
            continue
        root.withdraw()
        return root
    pytest.skip(f'Tk недоступен: {last_error}')


@pytest.fixture(scope='module')
def main_root():
    """«Главное окно» (TkAgg-корень): один на модуль — его никто не меняет."""
    root = _new_root()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


@pytest.fixture
def retro_root(main_root):
    """Второй Tk-корень (окно Retrospective) — свежий на каждый тест."""
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        # На Windows второй Tcl-интерпретатор иногда не находит tcl-файлы
        pytest.skip(f'Tk недоступен для второго корня: {exc}')
    root.withdraw()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


@pytest.fixture
def tk_roots(main_root, retro_root):
    """Два Tk-корня: «главное окно» и окно Retrospective."""
    return main_root, retro_root


@pytest.fixture
def settings_path(db_path):
    """Отдельный файл настроек в tmp — не трогаем ~/.kubatron_settings.json."""
    return Path(db_path).parent / 'retro_settings.json'


@pytest.fixture
def window(tk_roots, db_path, settings_path):
    _main_root, retro_root = tk_roots
    win = RetrospectiveWindow(retro_root, db_path=db_path,
                              settings_path=settings_path)
    try:
        yield win
    finally:
        try:
            win.close()
        except Exception:
            pass

