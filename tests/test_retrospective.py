# -*- coding: utf-8 -*-
"""M6: окно Retrospective — выбор ВЭУ, цвета датчиков, автообновление.

Тесты создают два Tk-корня: первый изображает TkAgg-корень главного окна
KUBATRON, второй — окно Retrospective. Именно в таком режиме проявлялся
баг: переменные без ``master`` привязывались к чужому интерпретатору,
и выбор другой ВЭУ не срабатывал.
"""

import json
import tkinter as tk
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import matplotlib.colors as mcolors
import matplotlib.dates as mdates
import numpy as np
import pytest

from kubatron.store import SensorLevel, Store, zone_thresholds
from retrospective_window import (
    SENSOR_COLORS,
    SENSOR_TEXT_COLORS,
    ZONE_COLORS,
    RetrospectiveWindow,
    format_zone_tooltip,
    load_retro_settings,
    markevery_for,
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
def settings_path(db_path):
    """Отдельный файл настроек в tmp — не трогаем ~/.kubatron_settings.json."""
    return Path(db_path).parent / 'retro_settings.json'


@pytest.fixture
def window(tk_roots, db_path, settings_path):
    _main_root, retro_root = tk_roots
    return RetrospectiveWindow(retro_root, db_path=db_path,
                               settings_path=settings_path)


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


class TestOptions:
    def test_default_checkboxes(self, window):
        assert window._order_var.get() is False
        assert window._window_var.get() is False
        assert window._highlight_var.get() is True
        assert window._zones_var.get() is True
        assert str(window._option_checks['window'].cget('state')) == 'disabled'
        assert window._hist_visible is True
        assert str(window.hist_frame) in tuple(
            str(p) for p in window.paned.panes())

    def test_uniform_scale(self, window):
        window._order_var.set(True)
        window._on_option_changed()
        assert window._window_var.get() is False
        assert str(window._option_checks['window'].cget('state')) == 'normal'
        line = [l for l in window.ax.lines if l.get_label() == '01'][0]
        assert list(line.get_xdata()) == [0.0, 1.0, 2.0]
        formatter = window.ax.xaxis.get_major_formatter()
        assert formatter(0, 0) == '№100\n02.12 10:00'
        assert formatter(2, 0) == '№102\n02.12 12:00'
        assert formatter(99, 0) == ''
        assert 'Порядок записей' in window.ax.get_xlabel()

    def test_date_scale_uses_matplotlib_dates(self, window):
        line = [l for l in window.ax.lines if l.get_label() == '01'][0]
        expected = mdates.date2num(datetime(2026, 12, 2, 10, 0, 0))
        assert list(line.get_xdata())[0] == pytest.approx(expected)
        assert 'Дата и время' in window.ax.get_xlabel()

    def test_date_scale_not_stretched_to_1970(self, window):
        """Регрессия: после равномерной шкалы даты не растягиваются до 1970."""
        window._order_var.set(True)
        window._on_option_changed()
        window._window_var.set(True)
        window._on_option_changed()
        window._order_var.set(False)
        window._on_option_changed()

        x0, x1 = window.ax.get_xlim()
        expected = mdates.date2num(datetime(2026, 12, 2, 10, 0, 0))
        assert x0 == pytest.approx(expected, abs=1.0)
        assert x1 - x0 < 2.0

    def test_scrollbar_only_in_uniform_window_mode(self, window):
        assert window._scrollbar_visible is False
        window._order_var.set(True)
        window._on_option_changed()
        assert window._scrollbar_visible is False
        window._window_var.set(True)
        window._on_option_changed()
        assert window._scrollbar_visible is True
        window._window_var.set(False)
        window._on_option_changed()
        assert window._scrollbar_visible is False

    def test_window_scroll_mode_with_many_records(self, window, tk_roots):
        _main_root, retro_root = tk_roots
        store = Store(window.store.path)
        for i in range(40):
            store.upsert_record(
                wtg_id='WTG9', record_number=str(1000 + i),
                recorded_at=f'2026-11-{i % 28 + 1:02d} {i % 24:02d}:00:00',
                rpm=1120, power_kw=3000, levels=_levels(1.0),
            )
        window.refresh()
        window._wtg_var.set('WTG9 (40)')
        retro_root.update_idletasks()
        assert window._wtg == 'WTG9'
        assert len(window._records) == 40

        window._order_var.set(True)
        window._window_var.set(True)
        window._on_option_changed()
        assert window._scrollbar_visible is True
        assert window.ax.get_xlim() == (0.0, 30.0)

        window._on_x_scroll('scroll', 5, 'units')
        assert window._scroll_start == 5
        assert window.ax.get_xlim() == (5.0, 35.0)
        first, last = window._x_scrollbar.get()
        assert first == pytest.approx(5 / 40)
        assert last == pytest.approx(35 / 40)

        window._on_scroll(SimpleNamespace(
            inaxes=window.ax, button='down', x=0, y=0))
        assert window._scroll_start == 8

        window._on_x_scroll('moveto', 1.0)
        assert window._scroll_start == 10
        assert window.ax.get_xlim() == (10.0, 40.0)

        # Выключение «По порядку записей» сбрасывает окно и скрывает скроллбар
        window._order_var.set(False)
        window._on_option_changed()
        assert window._window_var.get() is False
        assert window._scrollbar_visible is False
        assert window._scroll_start == 0


class TestHighlight:
    def test_select_row_sets_highlight_and_vline(self, window):
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()

        assert window._selected_record_id == int(iid)
        assert window._highlight is not None
        xs, ys = window._highlight.get_data()
        assert len(xs) == 8
        assert len(ys) == 8
        assert window._vline.get_visible() is True
        assert window._blink_job is not None
        assert window._highlight.get_visible() is True

        window._blink_tick()
        assert window._highlight.get_visible() is False
        assert window._blink_job is not None
        window._blink_tick()
        assert window._highlight.get_visible() is True

        window._clear_highlight(reset_selection=True)
        assert window._selected_record_id is None
        assert window._blink_job is None
        assert window._vline.get_visible() is False
        assert window.tree.selection() == ()

    def test_highlight_respects_enabled_sensors(self, window):
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        window._sensor_vars[1].set(False)
        window._redraw_chart()

        xs, _ys = window._highlight.get_data()
        assert len(xs) == 7
        assert window._vline.get_visible() is True
        assert window._blink_job is not None

    def test_highlight_checkbox_off_hides(self, window):
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        window._highlight_var.set(False)
        window._on_option_changed()

        assert window._blink_job is None
        assert window._highlight.get_visible() is False
        assert window._vline.get_visible() is False
        # выделение в таблице сохраняется
        assert window.tree.selection() == (iid,)

    def test_chart_click_selects_table_row(self, window):
        window.canvas.draw()
        point = window._chart_points[0]
        px, py = window.ax.transData.transform((point['x'], point['y']))
        event = SimpleNamespace(inaxes=window.ax, x=px, y=py,
                                dblclick=False, button=1)
        window._on_chart_click(event)

        rec = point['record']
        assert window.tree.selection() == (str(rec.id),)
        assert window._selected_record_id == rec.id
        assert window._highlight.get_visible() is True

    def test_double_click_resets(self, window):
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        event = SimpleNamespace(inaxes=window.ax, x=0, y=0,
                                dblclick=True, button=1)
        window._on_chart_click(event)

        assert window._selected_record_id is None
        assert window.tree.selection() == ()
        assert window._vline.get_visible() is False


class TestZoneHistogram:
    def test_zone_stats_counts(self, window):
        assert window._zone_total == 3
        for sid in range(1, 9):
            assert window._zone_stats[sid]['A'] == 3
            assert window._zone_stats[sid]['B'] == 0
            assert window._zone_stats[sid]['NOT_COMPUTED'] == 0
        assert window._hist_visible is True
        texts = [t.get_text() for t in window.hist_ax.texts]
        assert '3' in texts
        assert window.hist_ax.get_title().endswith('(записей: 3)')

    def test_histogram_has_bars_and_colors(self, window):
        assert len(window._hist_bars) == 8 * 4
        bar = window._hist_bars[(1, 'A')]
        assert bar.get_facecolor()[:3] == mcolors.to_rgb(ZONE_COLORS['A'])
        labels = [t.get_text() for t in window.hist_ax.get_xticklabels()]
        assert labels == [f'{sid:02d}' for sid in range(1, 9)]

    def test_zones_checkbox_hides_panel(self, window):
        window._zones_var.set(False)
        window._on_option_changed()
        assert window._hist_visible is False
        assert str(window.hist_frame) not in tuple(
            str(p) for p in window.paned.panes())

        window._zones_var.set(True)
        window._on_option_changed()
        assert window._hist_visible is True
        assert str(window.hist_frame) in tuple(
            str(p) for p in window.paned.panes())

    def test_zone_tooltip_format(self):
        assert format_zone_tooltip(6, 'B', 12, 51) == (
            'Датчик 06 | Зона B: 12 из 51 (23.5 %)')
        assert 'нет данных' in format_zone_tooltip(1, 'NOT_COMPUTED', 5, 51)

    def test_histogram_hover_tooltip(self, window):
        window.hist_canvas.draw()
        rect = window._hist_bars[(1, 'A')]
        x = rect.get_x() + rect.get_width() / 2
        y = rect.get_height() / 2
        px, py = window.hist_ax.transData.transform((x, y))
        event = SimpleNamespace(inaxes=window.hist_ax, x=px, y=py)
        window._on_hist_motion(event)
        assert window._hist_hover_var.get() == (
            'Датчик 01 | Зона A: 3 из 3 (100.0 %)')


class TestNotComputed:
    def _add_missing_record(self, window):
        store = Store(window.store.path)
        levels = [SensorLevel(sensor_id=1, zone='NOT_COMPUTED',
                              velocity_mm_s=None, source_channel=None,
                              status='NOT_COMPUTED')]
        levels += [SensorLevel(sensor_id=sid, zone='A', velocity_mm_s=1.0,
                               source_channel='HIGH', status='OK')
                   for sid in range(2, 9)]
        store.upsert_record(
            wtg_id='WTG1', record_number='103',
            recorded_at='2026-12-03 10:00:00', rpm=1120, power_kw=3000,
            levels=levels,
        )
        window.refresh()

    def test_not_computed_in_table_hist_and_chart(self, window):
        self._add_missing_record(window)
        assert len(window._records) == 4
        last_iid = window.tree.get_children()[-1]
        row = window.tree.item(last_iid)['values']
        assert str(row[0]) == '103'
        zones_text = str(row[4])
        assert 'NOT_COMPUTED' not in zones_text
        assert zones_text.split()[0] == '—'

        assert window._zone_stats[1]['NOT_COMPUTED'] == 1
        assert window._zone_stats[1]['A'] == 3
        texts = [t.get_text() for t in window.hist_ax.texts]
        assert 'н/д 1' in texts

        # серые маркеры × на уровне 0 и разрыв линии датчика 01
        assert any(line.get_marker() == 'x' for line in window.ax.lines)
        line = [l for l in window.ax.lines if l.get_label() == '01'][0]
        assert any(np.isnan(v) for v in line.get_ydata())
        assert len(window._gap_points) == 1


class TestLabelsAndTitle:
    def test_y_top_label(self, window):
        labels = [t.get_text() for t in window.ax.get_yticklabels()]
        a, b, c = zone_thresholds()
        assert labels[-1] == f'>{c:g} (D)'
        assert labels[-2] == f'{c:g} (C/D)'

    def test_title_has_period(self, window):
        title = window.ax.get_title()
        assert 'WTG1' in title
        assert '02.12.2026 – 02.12.2026' in title
        assert 'записей: 3' in title


class TestFilterExportSettings:
    def test_date_filter(self, window):
        window._date_from_var.set('02.12.2026')
        window._date_to_var.set('02.12.2026')
        window._apply_date_filter()
        assert len(window._records) == 3

        window._date_from_var.set('03.12.2026')
        window._date_to_var.set('03.12.2026')
        window._apply_date_filter()
        assert len(window._records) == 0
        assert len(window.tree.get_children()) == 0

        window._date_from_var.set('')
        window._date_to_var.set('')
        window._apply_date_filter()
        assert len(window._records) == 3

    def test_date_filter_invalid(self, window):
        window._date_from_var.set('32.13.2026')
        window._apply_date_filter()
        assert len(window._records) == 3
        assert 'формат' in window._hover_var.get()

    def test_export_csv(self, window, tmp_path):
        out = tmp_path / 'export.csv'
        result = window._export_csv(str(out))
        assert result == str(out)
        content = out.read_text(encoding='utf-8-sig')
        assert '№ записи' in content
        assert 'Статистика зон' in content
        assert 'WTG1' in content
        assert '100' in content
        assert '3 (100.0 %)' in content
        assert 'Датчик;Зона A;Зона B;Зона C;Зона D;Нет данных' in content

    def test_options_persist_in_settings(self, window):
        window._order_var.set(True)
        window._window_var.set(True)
        window._highlight_var.set(False)
        window._zones_var.set(False)
        window._on_option_changed()

        data = json.loads(window.settings_path.read_text(encoding='utf-8'))
        assert data['retro_order'] is True
        assert data['retro_window'] is True
        assert data['retro_highlight'] is False
        assert data['retro_zones'] is False
        loaded = load_retro_settings(window.settings_path)
        assert loaded == {'order': True, 'window': True,
                          'highlight': False, 'zones': False}

        # общий JSON: чужие ключи (last_dir) не затираются
        window.settings_path.write_text(json.dumps({
            'last_dir': 'D:/x', 'retro_order': True, 'retro_zones': False,
        }), encoding='utf-8')
        loaded = load_retro_settings(window.settings_path)
        assert loaded['order'] is True
        assert loaded['window'] is False
        assert loaded['highlight'] is True
        assert loaded['zones'] is False

    def test_markevery_thins_large_series(self):
        assert markevery_for(100) == 1
        assert markevery_for(500) == 1
        assert markevery_for(501) == 2
        assert markevery_for(1000) == 5
