# -*- coding: utf-8 -*-
"""M6: окно Retrospective — ядро (ВЭУ, датчики, опции, подсветка, годы, тулбар)."""

import json
import tkinter as tk
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import matplotlib.colors as mcolors
import matplotlib.dates as mdates
import numpy as np
import pytest

from kubatron.monitor import ScanResult, load_monitor_path
from kubatron.store import (
    SensorLevel,
    Store,
    local_to_utc_str,
    zone_thresholds,
)
from retrospective_window import (
    JOURNAL_BAR_COLOR,
    JOURNAL_BAR_SELECTED,
    JOURNAL_BAR_TODAY,
    SENSOR_COLORS,
    SENSOR_TEXT_COLORS,
    YEAR_LINE_COLOR,
    ZONE_BADGE_BG,
    ZONE_BADGE_COLORS,
    ZONE_BADGE_NOT_COMPUTED,
    ZONE_BADGE_SELECTED_BG,
    ZONE_COLORS,
    ZONE_TAG_BG,
    RetrospectiveWindow,
    close_retrospective_window,
    format_zone_tooltip,
    load_retro_settings,
    markevery_for,
    open_retrospective_window,
    sort_records_chronologically,
)

from retro_helpers import (
    _levels,
    db_path,
    main_root,
    retro_root,
    settings_path,
    tk_roots,
    window,
)


pytestmark = pytest.mark.ui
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
        assert str(window._option_checks['window'].cget('state')) == 'disabled'
        # Чекбокса «Статистика зон» больше нет — статистика всегда включена;
        # чекбокса «Подсветка записи» тоже нет — подсветка всегда включена.
        assert set(window._option_checks) == {'order', 'window'}
        assert not hasattr(window, '_zones_var')
        assert not hasattr(window, '_highlight_var')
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

    def test_window_mode_keeps_chart_width(self, window, tk_roots):
        """Регрессия: «Фикс. шаг + прокрутка» не сжимает график."""
        _main_root, retro_root = tk_roots
        retro_root.update_idletasks()
        width_default = window.ax.get_position().width
        right_default = window.fig.subplotpars.right

        window._order_var.set(True)
        window._on_option_changed()
        retro_root.update_idletasks()
        assert window.ax.get_position().width == pytest.approx(width_default)

        window._window_var.set(True)
        window._on_option_changed()
        retro_root.update_idletasks()
        assert window.ax.get_position().width == pytest.approx(width_default)
        assert window.fig.subplotpars.right == pytest.approx(right_default)
        # Тики только внутри окна — крайняя подпись не вылезает за ось
        x0, x1 = window.ax.get_xlim()
        for tick in window.ax.get_xticks():
            assert x0 < tick < x1
        # Прокрутка не меняет ширину графика
        window._on_x_scroll('scroll', 5, 'units')
        retro_root.update_idletasks()
        assert window.ax.get_position().width == pytest.approx(width_default)
        x0, x1 = window.ax.get_xlim()
        for tick in window.ax.get_xticks():
            assert x0 < tick < x1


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
        assert window._highlight.get_visible() is True
        # Подсветка постоянная (без мигания): остаётся видимой
        assert not hasattr(window, '_blink_job')
        window.canvas.draw()
        assert window._highlight.get_visible() is True

        window._clear_highlight(reset_selection=True)
        assert window._selected_record_id is None
        assert window._highlight.get_visible() is False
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
        assert window._highlight.get_visible() is True

    def test_highlight_always_enabled_without_checkbox(self, window):
        """Чекбокса подсветки нет, подсветка не отключается настройками."""
        assert 'highlight' not in window._option_checks
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        window._on_option_changed()

        assert window._highlight.get_visible() is True
        assert window._vline.get_visible() is True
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

    def test_click_empty_area_clears_highlight(self, window):
        """Клик в пустом месте графика снимает зафиксированную подсветку."""
        window.canvas.draw()
        point = window._chart_points[0]
        px, py = window.ax.transData.transform((point['x'], point['y']))
        window._on_chart_click(SimpleNamespace(
            inaxes=window.ax, x=px, y=py, dblclick=False, button=1))
        assert window._selected_record_id is not None

        # Точка далеко от всех линий/записей
        window._on_chart_click(SimpleNamespace(
            inaxes=window.ax, x=1.0, y=1.0, dblclick=False, button=1))
        assert window._selected_record_id is None
        assert window._highlight.get_visible() is False
        assert window._vline.get_visible() is False
        assert window.tree.selection() == ()

    def test_hover_shows_point_only_under_cursor(self, window):
        """На графике нет точек; точка появляется при наведении на линию."""
        window.canvas.draw()
        # Основные линии — без маркеров
        main_lines = [l for l in window.ax.lines
                      if l.get_label() in {f'{sid:02d}' for sid in range(1, 9)}]
        assert main_lines
        assert all(l.get_marker() in ('', 'None', None) for l in main_lines)

        assert window._hover_marker is not None
        assert window._hover_marker.get_visible() is False

        point = window._chart_points[0]
        px, py = window.ax.transData.transform((point['x'], point['y']))
        window._on_mouse_move(SimpleNamespace(inaxes=window.ax, x=px, y=py))

        assert window._hover_marker.get_visible() is True
        xs, ys = window._hover_marker.get_data()
        assert list(xs) == [point['x']]
        assert list(ys) == [point['y']]
        assert mcolors.to_rgb(
            window._hover_marker.get_markerfacecolor()) == pytest.approx(
                mcolors.to_rgb(SENSOR_COLORS[point['level'].sensor_id]))

        # Курсор ушёл с графика — точка скрыта
        window._on_mouse_move(SimpleNamespace(inaxes=window.ax, x=1.0, y=1.0))
        assert window._hover_marker.get_visible() is False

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

        # На графике нет маркеров (ни «o», ни «×»): только разрыв линии 01
        data_lines = [l for l in window.ax.lines
                      if l.get_label() in {f'{sid:02d}' for sid in range(1, 9)}]
        assert data_lines
        assert all(l.get_marker() in ('', 'None', None) for l in data_lines)
        assert not any(l.get_marker() in ('x', 'X') for l in window.ax.lines)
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
        window._on_option_changed()

        data = json.loads(window.settings_path.read_text(encoding='utf-8'))
        assert data['retro_order'] is True
        assert data['retro_window'] is True
        # Настройка подсветки больше не хранится: она всегда включена
        assert 'retro_highlight' not in data
        assert 'retro_zones' not in data
        loaded = load_retro_settings(window.settings_path)
        assert loaded == {'order': True, 'window': True}

        # общий JSON: чужие ключи (last_dir) не затираются;
        # старый retro_highlight игнорируется
        window.settings_path.write_text(json.dumps({
            'last_dir': 'D:/x', 'retro_order': True,
            'retro_highlight': False,
        }), encoding='utf-8')
        loaded = load_retro_settings(window.settings_path)
        assert loaded['order'] is True
        assert loaded['window'] is False
        assert 'highlight' not in loaded

    def test_markevery_thins_large_series(self):
        assert markevery_for(100) == 1
        assert markevery_for(500) == 1
        assert markevery_for(501) == 2
        assert markevery_for(1000) == 5


class TestChronologicalOrder:
    def test_mixed_formats_sorted_by_datetime(self, window, tk_roots):
        """WTG7: ноябрьские записи 2025 и 2026 не должны перемешиваться."""
        _main_root, retro_root = tk_roots
        store = Store(window.store.path)
        raw = [
            '2026-11-09 17:44:55',
            '09.11.2025 17:44:55',
            '2025-09-02 20:14:24',
            '2025-12-01 10:37:25',
            '2026-12-02 10:57:27',
            '2025-11-09 00:48:49',
        ]
        for i, value in enumerate(raw):
            store.upsert_record(
                wtg_id='WTG7', record_number=str(41000 + i),
                recorded_at=value, rpm=1100, power_kw=3000,
                levels=_levels(1.0),
            )
        window.refresh()
        window._wtg_var.set('WTG7 (6)')
        retro_root.update_idletasks()

        assert window._wtg == 'WTG7'
        dates = [r.recorded_at for r in window._records]
        assert dates == [
            '2025-09-02 20:14:24',
            '2025-11-09 00:48:49',
            '09.11.2025 17:44:55',
            '2025-12-01 10:37:25',
            '2026-11-09 17:44:55',
            '2026-12-02 10:57:27',
        ]
        # На графике X монотонно растёт
        xs = [p['x'] for p in window._chart_points if p['record'] is window._records[0]]
        assert len(xs) == 8
        line = [l for l in window.ax.lines if l.get_label() == '01'][0]
        xdata = list(line.get_xdata())
        assert xdata == sorted(xdata)

    def test_sort_records_chronologically_helper(self):
        recs = [
            SimpleNamespace(id=1, recorded_at='2026-12-02 10:00:00'),
            SimpleNamespace(id=2, recorded_at='02.12.2025 10:00:00'),
            SimpleNamespace(id=3, recorded_at='not a date'),
            SimpleNamespace(id=4, recorded_at='2025-11-30 23:59:59'),
        ]
        ordered = sort_records_chronologically(recs)
        assert [r.id for r in ordered] == [4, 2, 1, 3]

    def test_date_column_sort_is_chronological(self, window):
        window._sort_col = 'recorded_at'
        window._sort_reverse = True
        ordered = window._sorted_records()
        assert [r.record_number for r in ordered] == ['102', '101', '100']


class TestYearBoundaries:
    def _add_multiyear(self, window, tk_roots):
        _main_root, retro_root = tk_roots
        store = Store(window.store.path)
        for i, value in enumerate([
            '2022-05-01 10:00:00', '2023-06-01 10:00:00',
            '2024-07-01 10:00:00', '2025-08-01 10:00:00',
            '2026-09-01 10:00:00', '2026-10-01 10:00:00',
        ]):
            store.upsert_record(
                wtg_id='WTG8', record_number=str(50000 + i),
                recorded_at=value, rpm=1100, power_kw=3000,
                levels=_levels(1.0),
            )
        window.refresh()
        window._wtg_var.set('WTG8 (6)')
        retro_root.update_idletasks()

    def test_year_lines_and_labels_date_mode(self, window, tk_roots):
        self._add_multiyear(window, tk_roots)
        assert [t.get_text() for t in window._year_labels] == [
            '2022', '2023', '2024', '2025', '2026']
        assert len(window._year_lines) == 5
        for line in window._year_lines:
            assert line.get_linestyle() == '--'
            assert line.get_alpha() == pytest.approx(0.45)
            assert line.get_color() == YEAR_LINE_COLOR
        # 2026 стоит на 1 января 2026, 2022 — на первой дате данных
        x_2026 = window._year_lines[4].get_xdata()[0]
        assert x_2026 == pytest.approx(
            mdates.date2num(datetime(2026, 1, 1)))
        x_2022 = window._year_lines[0].get_xdata()[0]
        assert x_2022 == pytest.approx(
            mdates.date2num(datetime(2022, 5, 1, 10, 0)))

    def test_year_lines_in_uniform_mode(self, window, tk_roots):
        self._add_multiyear(window, tk_roots)
        window._order_var.set(True)
        window._on_option_changed()
        assert [t.get_text() for t in window._year_labels] == [
            '2022', '2023', '2024', '2025', '2026']
        xs = [line.get_xdata()[0] for line in window._year_lines]
        assert xs == [0.0, 1.0, 2.0, 3.0, 4.0]

    def test_two_year_wtg7_has_two_lines(self, window, tk_roots):
        """Данные 2025 и 2026 — две границы, старые/актуальные различимы."""
        _main_root, retro_root = tk_roots
        store = Store(window.store.path)
        for i, value in enumerate([
            '2025-11-09 00:48:49', '2025-12-01 10:37:25',
            '2026-11-09 17:44:55', '2026-12-02 10:57:27',
        ]):
            store.upsert_record(
                wtg_id='WTG7', record_number=str(44000 + i),
                recorded_at=value, rpm=1100, power_kw=3000,
                levels=_levels(1.0),
            )
        window.refresh()
        window._wtg_var.set('WTG7 (4)')
        retro_root.update_idletasks()
        assert [t.get_text() for t in window._year_labels] == ['2025', '2026']

    def test_year_labels_outside_window_hidden(self, window, tk_roots):
        """В окне 30 записей подписи годов вне xlim скрыты (не сжимают график)."""
        _main_root, retro_root = tk_roots
        store = Store(window.store.path)
        for i in range(40):
            store.upsert_record(
                wtg_id='WTG9', record_number=str(1000 + i),
                recorded_at=f'2025-12-{i % 28 + 1:02d} {i % 24:02d}:00:00',
                rpm=1100, power_kw=3000, levels=_levels(1.0),
            )
        for i in range(10):
            store.upsert_record(
                wtg_id='WTG9', record_number=str(2000 + i),
                recorded_at=f'2026-01-{i + 1:02d} 10:00:00',
                rpm=1100, power_kw=3000, levels=_levels(1.0),
            )
        window.refresh()
        window._wtg_var.set('WTG9 (50)')
        retro_root.update_idletasks()
        window._order_var.set(True)
        window._window_var.set(True)
        window._on_option_changed()
        retro_root.update_idletasks()

        labels = dict((t.get_text(), t.get_visible())
                      for t in window._year_labels)
        assert labels == {'2025': True, '2026': False}
        lines = dict((t.get_text(), l.get_visible())
                     for t, l in zip(window._year_labels, window._year_lines))
        assert lines == {'2025': True, '2026': False}

        # Прокрутка в конец: видна только 2026
        window._on_x_scroll('moveto', 1.0)
        retro_root.update_idletasks()
        labels = dict((t.get_text(), t.get_visible())
                      for t in window._year_labels)
        assert labels == {'2025': False, '2026': True}


class TestHoverDim:
    """При наведении на график датчика остальные линии приглушаются."""

    def test_sensor_lines_collected_on_redraw(self, window):
        assert set(window._sensor_lines) == set(range(1, 9))
        assert window._hover_sensor_id is None

    def test_apply_hover_dim_colors_and_widths(self, window):
        import retrospective_window as rw

        window._apply_hover_dim(3)
        assert window._hover_sensor_id == 3
        for sid, line in window._sensor_lines.items():
            if sid == 3:
                assert line.get_color() == SENSOR_COLORS[3]
                assert line.get_linewidth() == pytest.approx(
                    rw.HOVER_LINE_WIDTH)
                assert line.get_zorder() == 5
            else:
                assert line.get_color() == rw.HOVER_DIM_COLOR
                assert line.get_linewidth() == pytest.approx(
                    rw.HOVER_DIM_LINE_WIDTH)
                assert line.get_zorder() == 2

        # Уход курсора — все линии снова своих цветов и обычной толщины
        window._apply_hover_dim(None)
        assert window._hover_sensor_id is None
        for sid, line in window._sensor_lines.items():
            assert line.get_color() == SENSOR_COLORS[sid]
            assert line.get_linewidth() == pytest.approx(rw.BASE_LINE_WIDTH)
            assert line.get_zorder() == 3

    def test_mouse_move_dims_under_cursor(self, window):
        import retrospective_window as rw

        point = window._chart_points[0]
        sid = int(point['level'].sensor_id)
        px, py = window.ax.transData.transform((point['x'], point['y']))
        window._on_mouse_move(
            SimpleNamespace(inaxes=window.ax, x=float(px), y=float(py)))

        assert window._hover_sensor_id == sid
        for other, line in window._sensor_lines.items():
            if other == sid:
                assert line.get_color() == SENSOR_COLORS[other]
            else:
                assert line.get_color() == rw.HOVER_DIM_COLOR

        # Курсор вне осей — приглушение снимается
        window._on_mouse_move(SimpleNamespace(inaxes=None, x=0.0, y=0.0))
        assert window._hover_sensor_id is None
        for other, line in window._sensor_lines.items():
            assert line.get_color() == SENSOR_COLORS[other]

    def test_highlight_clears_hover_dim(self, window):
        window._apply_hover_dim(2)
        assert window._hover_sensor_id == 2
        window._clear_highlight()
        assert window._hover_sensor_id is None
        for sid, line in window._sensor_lines.items():
            assert line.get_color() == SENSOR_COLORS[sid]


class TestAutoRefreshByToken:
    def test_auto_refresh_uses_change_token(self, window, monkeypatch):
        calls = []
        monkeypatch.setattr(window.store, 'stats',
                            lambda: calls.append('stats') or {'connected': True})
        monkeypatch.setattr(window, 'refresh',
                            lambda: calls.append('refresh'))
        window._auto_refresh()                  # БД не менялась — ничего
        assert calls == []
        window.store.upsert_record(
            wtg_id='WTG3', record_number='300',
            recorded_at='2026-12-03 10:00:00', levels=_levels(1.0))
        window._auto_refresh()                  # появилась запись
        assert calls == ['refresh']


class TestToolbarAndSingleton:
    def test_initial_wtg_selected_on_open(self, tk_roots, db_path,
                                          settings_path):
        _main_root, retro_root = tk_roots
        retro_root.withdraw()
        other = RetrospectiveWindow(
            retro_root, db_path=db_path, settings_path=settings_path,
            initial_wtg='WTG2')
        try:
            assert other._wtg == 'WTG2'
            assert other.wtg_combo.get() == 'WTG2 (2)'
            assert len(other.tree.get_children()) == 2
        finally:
            try:
                other.close()
            except Exception:
                pass

    def test_buttons_follow_sensors_not_right_edge(self, window, tk_roots):
        _main_root, retro_root = tk_roots
        retro_root.update_idletasks()
        assert window.refresh_btn is not None
        assert window.export_btn is not None
        assert window.refresh_btn.cget('text') == 'Обновить'
        assert window.export_btn.cget('text') == 'Экспорт CSV'
        info_r = window.refresh_btn.pack_info()
        info_e = window.export_btn.pack_info()
        assert info_r['side'] == 'left'
        assert info_e['side'] == 'left'
        # Кнопки идут после датчиков, а не прижаты к правому краю
        sensors_right = max(
            bar.winfo_x() for bar in window.sensor_color_bars.values())
        assert window.refresh_btn.winfo_x() >= sensors_right

    def test_singleton_retrospective_window(self, tk_roots, db_path, monkeypatch,
                                            settings_path):
        main_root, retro_root = tk_roots
        retro_root.destroy()
        monkeypatch.setenv('KUBATRON_SQLITE_DB', db_path)
        try:
            first = open_retrospective_window(
                db_path=db_path, settings_path=settings_path,
                master=main_root)
            assert first is not None
            second = open_retrospective_window(
                db_path=db_path, settings_path=settings_path,
                master=main_root)
            assert second is first
            children = [
                w for w in main_root.winfo_children()
                if isinstance(w, tk.Toplevel)]
            assert len(children) == 1
        finally:
            close_retrospective_window()
        assert open_retrospective_window(
            db_path=db_path, settings_path=settings_path,
            master=main_root) is not None
        close_retrospective_window()

    def test_singleton_switches_wtg_for_existing_window(self, tk_roots,
                                                        db_path, monkeypatch,
                                                        settings_path):
        """Повторный вызов с wtg_id переключает ВЭУ в открытом окне."""
        main_root, retro_root = tk_roots
        retro_root.destroy()
        monkeypatch.setenv('KUBATRON_SQLITE_DB', db_path)
        try:
            first = open_retrospective_window(
                db_path=db_path, settings_path=settings_path,
                master=main_root)
            assert first is not None
            assert first._wtg == 'WTG1'
            second = open_retrospective_window(
                db_path=db_path, settings_path=settings_path,
                master=main_root, wtg_id='WTG2')
            assert second is first
            assert second._wtg == 'WTG2'
            assert second.wtg_combo.get() == 'WTG2 (2)'
        finally:
            close_retrospective_window()
