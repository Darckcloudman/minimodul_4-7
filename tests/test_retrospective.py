# -*- coding: utf-8 -*-
"""M6: окно Retrospective — выбор ВЭУ, цвета датчиков, автообновление.

Тесты создают два Tk-корня: первый изображает TkAgg-корень главного окна
KUBATRON, второй — окно Retrospective. Именно в таком режиме проявлялся
баг: переменные без ``master`` привязывались к чужому интерпретатору,
и выбор другой ВЭУ не срабатывал.
"""

import tkinter as tk

import pytest

from kubatron.store import SensorLevel, Store
from retrospective_window import (
    SENSOR_COLORS,
    SENSOR_TEXT_COLORS,
    RetrospectiveWindow,
)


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


@pytest.fixture
def tk_roots():
    """Два Tk-корня: «главное окно» и окно Retrospective."""
    try:
        main_root = tk.Tk()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    main_root.withdraw()
    retro_root = tk.Tk()
    retro_root.withdraw()
    try:
        yield main_root, retro_root
    finally:
        for root in (retro_root, main_root):
            try:
                root.destroy()
            except tk.TclError:
                pass


@pytest.fixture
def window(tk_roots, db_path):
    _main_root, retro_root = tk_roots
    return RetrospectiveWindow(retro_root, db_path=db_path)


class TestVariables:
    def test_variables_bound_to_own_root(self, tk_roots, window):
        main_root, retro_root = tk_roots
        assert tk._default_root is main_root
        assert window._wtg_var._root is retro_root
        assert window._hover_var._root is retro_root
        for sid in range(1, 9):
            assert window._sensor_vars[sid]._root is retro_root

    def test_initial_state(self, window):
        assert window._wtg == 'WTG1'
        assert window.wtg_combo.get() == 'WTG1 (3)'
        assert len(window.tree.get_children()) == 3
        assert len(window._chart_points) == 3 * 8
        assert 'WTG1 (записей: 3)' in window.ax.get_title()


class TestWtgSelection:
    def test_selecting_other_wtg_updates_chart_and_table(self, tk_roots, window):
        _main_root, retro_root = tk_roots
        window.wtg_combo.current(1)
        window.wtg_combo.event_generate('<<ComboboxSelected>>')
        retro_root.update_idletasks()

        assert window._wtg == 'WTG2'
        assert window._wtg_var.get() == 'WTG2 (2)'
        assert len(window._records) == 2
        assert len(window.tree.get_children()) == 2
        first_row = window.tree.item(window.tree.get_children()[0])['values']
        assert str(first_row[0]) == '200'
        assert len(window._chart_points) == 2 * 8
        assert 'WTG2 (записей: 2)' in window.ax.get_title()

    def test_selection_via_variable_value(self, tk_roots, window):
        """Смена значения переменной (как при выборе мышью) тоже грузит ВЭУ."""
        _main_root, retro_root = tk_roots
        window._wtg_var.set('WTG2 (2)')
        retro_root.update_idletasks()
        assert window._wtg == 'WTG2'
        assert len(window.tree.get_children()) == 2
        assert 'WTG2 (записей: 2)' in window.ax.get_title()

    def test_switch_back_to_first_wtg(self, tk_roots, window):
        _main_root, retro_root = tk_roots
        window._wtg_var.set('WTG2 (2)')
        retro_root.update_idletasks()
        window._wtg_var.set('WTG1 (3)')
        retro_root.update_idletasks()
        assert window._wtg == 'WTG1'
        assert len(window._chart_points) == 3 * 8
        assert 'WTG1 (записей: 3)' in window.ax.get_title()

    def test_refresh_keeps_selected_wtg_and_reloads_records(self, tk_roots, window):
        _main_root, retro_root = tk_roots
        window._wtg_var.set('WTG2 (2)')
        retro_root.update_idletasks()

        store = Store(window.store.path)
        store.upsert_record(
            wtg_id='WTG2', record_number='202',
            recorded_at='2026-12-02 22:00:00', rpm=1120, power_kw=3200,
            levels=_levels(3.1, zone='B'),
        )
        window.refresh()
        retro_root.update_idletasks()

        assert window._wtg == 'WTG2'
        assert window._wtg_var.get() == 'WTG2 (3)'
        assert len(window.tree.get_children()) == 3
        assert len(window._chart_points) == 3 * 8


class TestSensorColors:
    def test_color_bars_under_checkboxes(self, window):
        assert set(window.sensor_color_bars) == set(range(1, 9))
        for sid in range(1, 9):
            bar = window.sensor_color_bars[sid]
            assert bar.winfo_exists()
            assert bar.cget('bg') == SENSOR_COLORS[sid]
            check = window._sensor_checks[sid]
            assert check.cget('fg') == SENSOR_TEXT_COLORS[sid]

    def test_color_bar_stays_when_unchecked(self, tk_roots, window):
        _main_root, retro_root = tk_roots
        bar = window.sensor_color_bars[1]
        color_before = bar.cget('bg')

        window._sensor_vars[1].set(False)
        window._redraw_chart()
        retro_root.update_idletasks()

        assert bar.winfo_exists()
        assert bar.cget('bg') == color_before == SENSOR_COLORS[1]
        assert len(window._chart_points) == 3 * 7

        window._sensor_vars[1].set(True)
        window._redraw_chart()
        retro_root.update_idletasks()
        assert len(window._chart_points) == 3 * 8

    def test_no_legend_inside_chart(self, window):
        assert window.ax.get_legend() is None
