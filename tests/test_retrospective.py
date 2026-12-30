# -*- coding: utf-8 -*-
"""M6: окно Retrospective — выбор ВЭУ, цвета датчиков, автообновление.

Тесты создают два Tk-корня: первый изображает TkAgg-корень главного окна
KUBATRON, второй — окно Retrospective. Именно в таком режиме проявлялся
баг: переменные без ``master`` привязывались к чужому интерпретатору,
и выбор другой ВЭУ не срабатывал.
"""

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
        main_root.withdraw()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    try:
        retro_root = tk.Tk()
        retro_root.withdraw()
    except tk.TclError:
        # На Windows второй Tcl-интерпретатор иногда не находит tcl-файлы
        try:
            main_root.destroy()
        except tk.TclError:
            pass
        pytest.skip('Tk недоступен для второго корня')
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
    win = RetrospectiveWindow(retro_root, db_path=db_path,
                              settings_path=settings_path)
    try:
        yield win
    finally:
        try:
            win.close()
        except Exception:
            pass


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


class TestZoneBadges:
    """Цветные бейджи зон в выделенной строке таблицы (оверлей Canvas)."""

    def _select_first(self, window, monkeypatch, bbox=(10, 30, 116, 22)):
        monkeypatch.setattr(window, '_zone_badge_bbox', lambda iid: bbox)
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        return iid

    def test_zone_badges_render_colors(self, window):
        canvas = tk.Canvas(window.root)
        items = window._render_zone_badges(
            canvas, ['A', 'A', 'A', 'A', 'B', 'A', 'B', 'A'], 116, 22)
        assert len(items) == 8
        for index, zone, text_id, rect_id in items:
            assert canvas.itemcget(text_id, 'text') == zone
            assert canvas.itemcget(text_id, 'fill') == ZONE_BADGE_COLORS[zone]
            assert canvas.itemcget(rect_id, 'outline') == ZONE_BADGE_COLORS[zone]
            assert canvas.itemcget(rect_id, 'fill') == ZONE_BADGE_BG
        # Плашки идут слева направо без наложений и не выходят за ячейку
        # (bbox в Tk добавляет запас на контур, поэтому сверяем координаты)
        edges = []
        for *_rest, rect_id in items:
            coords = canvas.coords(rect_id)
            xs = coords[0::2]
            edges.append((min(xs), max(xs)))
        assert edges[0][0] >= 0
        assert edges[-1][1] <= 116
        for left, right in zip(edges, edges[1:]):
            assert left[1] < right[0]

    def test_zone_badges_not_computed_gray(self, window):
        canvas = tk.Canvas(window.root)
        items = window._render_zone_badges(
            canvas, ['NOT_COMPUTED', 'A', 'A', 'A', 'A', 'A', 'A', 'A'],
            116, 22)
        _sid, _zone, text_id, rect_id = items[0]
        assert canvas.itemcget(text_id, 'text') == '—'
        assert canvas.itemcget(text_id, 'fill') == ZONE_BADGE_NOT_COMPUTED
        assert canvas.itemcget(rect_id, 'outline') == ZONE_BADGE_NOT_COMPUTED
        # Остальные зоны — как обычно
        assert canvas.itemcget(items[1][2], 'fill') == ZONE_BADGE_COLORS['A']

    def test_zone_badges_show_on_select_and_hide_on_clear(self, window,
                                                          monkeypatch):
        iid = self._select_first(window, monkeypatch)
        canvas = window._zone_badges
        info = canvas.place_info()
        assert info, 'оверлей должен быть размещён над выделенной строкой'
        assert int(info['x']) == 10
        assert int(info['y']) == 30
        assert int(info['width']) == 116
        assert int(info['height']) == 22
        assert canvas.cget('bg') == ZONE_BADGE_SELECTED_BG
        assert len(window._zone_badge_items) == 8
        assert window._zone_badge_record_id == int(iid)
        assert [zone for _sid, zone, _t, _r in window._zone_badge_items] == [
            'A'] * 8

        window._clear_highlight(reset_selection=True)
        assert canvas.place_info() == {}
        assert window._zone_badge_record_id is None

    def test_zone_badges_hidden_when_row_offscreen(self, window, monkeypatch):
        monkeypatch.setattr(window, '_zone_badge_bbox', lambda iid: None)
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        assert window._zone_badges.place_info() == {}
        assert window._zone_badge_record_id is None

    def test_zone_badge_bbox_checks_visibility(self, window, monkeypatch):
        iid = window.tree.get_children()[0]
        monkeypatch.setattr(window.tree, 'bbox',
                            lambda item, column=None: (10, 30, 116, 22))
        monkeypatch.setattr(window.tree, 'identify_region',
                            lambda x, y: 'cell')
        assert window._zone_badge_bbox(iid) == (10, 30, 116, 22)

        # Строка прокручена под заголовок — не рисуем
        monkeypatch.setattr(window.tree, 'bbox',
                            lambda item, column=None: (10, 10, 116, 22))
        monkeypatch.setattr(window.tree, 'identify_region',
                            lambda x, y: 'heading' if y < 30 else 'cell')
        assert window._zone_badge_bbox(iid) is None

        # Строка обрезана нижним краем области таблицы — не рисуем
        monkeypatch.setattr(window.tree, 'bbox',
                            lambda item, column=None: (10, 30, 116, 22))
        monkeypatch.setattr(window.tree, 'identify_region',
                            lambda x, y: 'nothing' if y > 40 else 'cell')
        assert window._zone_badge_bbox(iid) is None

        # Строка вне видимой области (bbox пуст)
        monkeypatch.setattr(window.tree, 'bbox',
                            lambda item, column=None: '')
        assert window._zone_badge_bbox(iid) is None

    def test_zone_badges_bg_matches_selection(self, window, monkeypatch):
        self._select_first(window, monkeypatch)
        iid = window.tree.get_children()[0]
        window.tree.item(iid, tags=('zone_B',))
        window._update_zone_badges()
        assert window._zone_badges.cget('bg') == ZONE_BADGE_SELECTED_BG

        window.tree.selection_remove(iid)
        assert window._zone_badge_row_bg(iid) == ZONE_TAG_BG['zone_B']
        assert window._zone_badge_row_bg('нет-такой') == '#2F3337'

    def test_zone_badges_cache_no_redraw_same_record(self, window,
                                                     monkeypatch):
        state = {'bbox': (10, 30, 116, 22)}
        monkeypatch.setattr(window, '_zone_badge_bbox',
                            lambda iid: state['bbox'])
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        calls = []
        original = window._render_zone_badges

        def spy(*args, **kwargs):
            calls.append(1)
            return original(*args, **kwargs)

        monkeypatch.setattr(window, '_render_zone_badges', spy)
        # Та же запись и размер: только сдвиг позиции, без перерисовки
        state['bbox'] = (10, 50, 116, 22)
        window._update_zone_badges()
        assert calls == []
        assert int(window._zone_badges.place_info()['y']) == 50
        # Размер ячейки изменился — перерисовка
        state['bbox'] = (10, 50, 130, 22)
        window._update_zone_badges()
        assert calls == [1]

    def test_zone_badges_update_on_scroll(self, window, monkeypatch):
        """Прокрутка не обновляет оверлей синхронно — только после idle."""
        calls = []
        monkeypatch.setattr(window, '_update_zone_badges',
                            lambda: calls.append(1))
        window._on_tree_wheel(SimpleNamespace(delta=-120))
        assert calls == []
        window.root.update_idletasks()
        assert calls == [1]
        window._on_table_scroll('scroll', 1, 'units')
        assert calls == [1]
        window.root.update_idletasks()
        assert calls == [1, 1]
        window._on_tree_configure()
        window.root.update_idletasks()
        assert len(calls) >= 3

    def test_scroll_hides_badges_until_idle(self, window, monkeypatch):
        """Во время прокрутки оверлей скрыт, после idle — снова на строке."""
        iid = self._select_first(window, monkeypatch)
        state = {'top': 0.0}

        def fake_yview(*args):
            if args:
                state['top'] = min(0.5, state['top'] + 0.1)
            return (state['top'], min(1.0, state['top'] + 0.5))

        monkeypatch.setattr(window.tree, 'yview', fake_yview)
        window._on_table_scroll('scroll', 1, 'units')
        assert window._zone_badges.place_info() == {}
        # Кэш содержимого сохранён — перерисовки не будет
        assert window._zone_badge_record_id == int(iid)
        window.root.update_idletasks()
        info = window._zone_badges.place_info()
        assert info
        assert int(info['y']) == 30
        assert window._zone_badge_record_id == int(iid)

    def test_scroll_coalesces_updates(self, window, monkeypatch):
        """Серия событий колеса/драга даёт одно обновление после idle."""
        self._select_first(window, monkeypatch)
        calls = []
        monkeypatch.setattr(window, '_update_zone_badges',
                            lambda: calls.append(1))
        for _ in range(5):
            window._on_table_scroll('scroll', 1, 'units')
        assert calls == []
        window.root.update_idletasks()
        assert calls == [1]

    def test_badge_position_follows_new_bbox(self, window, monkeypatch):
        """После прокрутки оверлей встаёт по новому bbox без перерисовки."""
        state = {'bbox': (10, 30, 116, 22)}
        monkeypatch.setattr(window, '_zone_badge_bbox',
                            lambda iid: state['bbox'])
        iid = window.tree.get_children()[0]
        window.tree.selection_set(iid)
        window._on_tree_select()
        window.root.update_idletasks()
        calls = []
        original = window._render_zone_badges

        def spy(*args, **kwargs):
            calls.append(1)
            return original(*args, **kwargs)

        monkeypatch.setattr(window, '_render_zone_badges', spy)
        state['bbox'] = (10, 52, 116, 22)
        window._schedule_zone_badges_update()
        window.root.update_idletasks()
        assert int(window._zone_badges.place_info()['y']) == 52
        assert calls == []

    def test_clear_highlight_cancels_pending_badges_job(self, window,
                                                        monkeypatch):
        self._select_first(window, monkeypatch)
        window._on_tree_configure()
        assert window._zone_badges_job is not None
        window._clear_highlight(reset_selection=True)
        assert window._zone_badges_job is None
        window.root.update_idletasks()
        assert window._zone_badges.place_info() == {}

    def test_close_cancels_badges_job(self, window, monkeypatch):
        self._select_first(window, monkeypatch)
        window._on_tree_configure()
        assert window._zone_badges_job is not None
        window.close()
        assert window._zone_badges_job is None

    def test_table_scrollbar_command_scrolls_tree(self, window, monkeypatch):
        calls = []
        monkeypatch.setattr(window.tree, 'yview',
                            lambda *a: calls.append(a) or (0.0, 1.0))
        window._on_table_scroll('scroll', 1, 'units')
        # yview() без аргументов — замер позиции до/после; сама прокрутка —
        # с аргументами команды скроллбара
        assert [c for c in calls if c] == [('scroll', 1, 'units')]
        assert window.table_scrollbar._command == window._on_table_scroll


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

    def test_zone_hist_title_includes_wtg(self, window):
        assert window._wtg == 'WTG1'
        assert window.hist_ax.get_title() == (
            'WTG1 — Статистика зон A/B/C/D (записей: 3)')

    def test_zone_hist_title_empty_state_has_wtg(self, window):
        window._records = []
        window._update_zone_stats()
        assert window.hist_ax.get_title() == (
            'WTG1 — Статистика зон A/B/C/D')
        # Без выбранной ВЭУ заголовок не падает и остаётся читаемым
        window._wtg = None
        assert window._zone_hist_title(0) == '— — Статистика зон A/B/C/D'

    def test_zone_hist_title_fits_panel(self, window):
        window._wtg = 'WTG57'
        window._draw_zone_histogram()
        window.hist_fig.canvas.draw()
        renderer = window.hist_fig.canvas.get_renderer()
        extent = window.hist_ax.title.get_window_extent(renderer)
        assert extent.width <= window.hist_fig.bbox.width

    def test_hist_bar_labels_vertical(self, window):
        labels = [t for t in window.hist_ax.texts
                  if t.get_rotation() % 180 == 90 and t.get_text()]
        assert len(labels) == 8
        assert all(t.get_text() == '3' for t in labels)
        assert all(t.get_color() == '#ECEFF1' for t in labels)

    def test_hist_bar_labels_use_counts(self, window):
        """Подпись — реальное число записей, а не обратный пересчёт из %."""
        store = Store(window.store.path)
        store.upsert_record(
            wtg_id='WTG1', record_number='199',
            recorded_at='2026-12-02 20:00:00', rpm=1120, power_kw=3000,
            levels=_levels(1.5, zone='B'),
        )
        window.refresh()
        assert window._zone_total == 4
        labels = [t.get_text() for t in window.hist_ax.texts
                  if t.get_rotation() % 180 == 90 and t.get_text()]
        assert labels.count('3') == 8  # зона A: 3 записи у всех датчиков
        assert labels.count('1') == 8  # зона B: 1 запись у всех датчиков
        # Проверяем и малую долю: 1 из 300 ≈ 0.33 % — обратный пересчёт
        # из процентов дал бы 0, а подпись должна остаться «1»
        for i in range(296):
            store.upsert_record(
                wtg_id='WTG1', record_number=str(300 + i),
                recorded_at='2026-12-02 21:00:00', rpm=1120, power_kw=3000,
                levels=_levels(1.0, zone='A'),
            )
        window.refresh()
        labels = [t.get_text() for t in window.hist_ax.texts
                  if t.get_rotation() % 180 == 90 and t.get_text()]
        assert '1' in labels
        assert '0' not in labels

    def test_hist_ylim_fits_vertical_labels(self, window):
        assert window.hist_ax.get_ylim()[1] >= 120
        assert list(window.hist_ax.get_yticks()) == [0, 20, 40, 60, 80, 100]

    def test_hist_bar_label_padding(self, window):
        """Цифры над столбцами отступают от шкалы на 2–3 px."""
        import retrospective_window as rw

        labels = [t for t in window.hist_ax.texts
                  if t.get_rotation() % 180 == 90 and t.get_text()]
        assert labels
        for t in labels:
            assert t.xyann[1] == pytest.approx(rw.HIST_BAR_LABEL_PADDING)
        px = rw.HIST_BAR_LABEL_PADDING * window.hist_fig.dpi / 72.0
        assert 2.0 <= px <= 3.0

    def test_hist_vertical_labels_fit_under_title(self, window):
        window.hist_fig.canvas.draw()
        renderer = window.hist_fig.canvas.get_renderer()
        labels = [t for t in window.hist_ax.texts
                  if t.get_rotation() % 180 == 90 and t.get_text()]
        title_box = window.hist_ax.title.get_window_extent(renderer)
        ax_box = window.hist_ax.get_window_extent(renderer)
        for t in labels:
            box = t.get_window_extent(renderer)
            assert box.y1 <= ax_box.y1 + 1.0
            assert box.y1 <= title_box.y0 + 1.0

    def test_hist_labels_do_not_overlap(self, window):
        window.hist_fig.canvas.draw()
        renderer = window.hist_fig.canvas.get_renderer()
        labels = [t for t in window.hist_ax.texts
                  if t.get_rotation() % 180 == 90 and t.get_text()]
        assert labels
        boxes = [t.get_window_extent(renderer) for t in labels]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                overlap = not (a.x1 <= b.x0 or b.x1 <= a.x0
                               or a.y1 <= b.y0 or b.y1 <= a.y0)
                assert not overlap

    def test_histogram_has_bars_and_colors(self, window):
        assert len(window._hist_bars) == 8 * 4
        bar = window._hist_bars[(1, 'A')]
        assert bar.get_facecolor()[:3] == mcolors.to_rgb(ZONE_COLORS['A'])
        labels = [t.get_text() for t in window.hist_ax.get_xticklabels()]
        assert labels == [f'{sid:02d}' for sid in range(1, 9)]

    def test_histogram_panel_always_visible(self, window):
        """Статистика зон всегда на месте: чекбокса для её скрытия нет."""
        assert window._hist_visible is True
        assert str(window.hist_frame) in tuple(
            str(p) for p in window.paned.panes())
        window._order_var.set(True)
        window._on_option_changed()
        window._order_var.set(False)
        window._on_option_changed()
        assert window._hist_visible is True
        assert str(window.hist_frame) in tuple(
            str(p) for p in window.paned.panes())

    def test_legend_below_sensors_label(self, window):
        """Легенда цветов — под словом «Датчики», не перекрывает шкалы."""
        assert window.hist_ax.get_xlabel() == 'Датчики'
        legend = window.hist_ax.get_legend()
        assert legend is not None
        anchor = legend.get_bbox_to_anchor().transformed(
            window.hist_ax.transAxes.inverted())
        assert anchor.y0 < 0.0
        labels = [t.get_text() for t in legend.get_texts()]
        assert labels == ['A', 'B', 'C', 'D']

    def test_zone_tooltip_format(self):
        assert format_zone_tooltip(6, 'B', 12, 51) == (
            'Датчик 06 | Зона B: 12 из 51 записей в БД (23.5 %)')
        tip = format_zone_tooltip(1, 'NOT_COMPUTED', 5, 51)
        assert 'нет данных' in tip
        assert '5 из 51 записей в БД' in tip
        assert format_zone_tooltip(1, 'A', 0, 0) == (
            'Датчик 01 | нет записей в БД')

    def test_histogram_hover_tooltip(self, window):
        window.hist_canvas.draw()
        rect = window._hist_bars[(1, 'A')]
        x = rect.get_x() + rect.get_width() / 2
        y = rect.get_height() / 2
        px, py = window.hist_ax.transData.transform((x, y))
        event = SimpleNamespace(inaxes=window.hist_ax, x=px, y=py)
        window._on_hist_motion(event)
        assert window._hist_hover_var.get() == (
            'Датчик 01 | Зона A: 3 из 3 записей в БД (100.0 %)')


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


class TestScanPanel:
    """Выбор сетевой папки и фоновая проверка перенесены в Retrospective."""

    def test_scan_controls_present(self, window):
        assert window.path_btn.cget('text') == 'Путь к архивам'
        assert window.check_btn.cget('text') == 'Обновить БД'
        assert window.gear_btn.cget('text') == '⚙'
        assert window.scan_log_btn.cget('text') == 'Журнал'
        assert window.path_label.cget('text') == 'Путь не выбран'
        assert window.added_label.cget('text').startswith('за 12 ч записей: ')
        assert 'путь не выбран' in window.scan_status_label.cget('text')
        assert window._scan_status_full() == 'Путь к архиву не выбран'
        assert window.scan_log_window.state() == 'withdrawn'

    def test_db_controls_compact_in_top_right(self, window):
        """Угловое меню: grid 3×3 — ⚙, кнопки в одной колонке, инфо справа."""
        corner = window.gear_btn.master
        assert window.check_btn.master is corner
        assert window.path_btn.master is corner
        assert window.scan_log_btn.master is corner
        assert window.scan_status_label.master is corner
        assert window.path_label.master is corner
        assert window.added_label.master is corner
        assert corner.pack_info()['side'] == 'right'
        gear = window.gear_btn.grid_info()
        assert (int(gear['row']), int(gear['column'])) == (0, 0)
        # Кнопки [Обновить БД]/[Путь к архивам]/[Журнал] — одна колонка
        for row, btn in enumerate((window.check_btn, window.path_btn,
                                   window.scan_log_btn)):
            info = btn.grid_info()
            assert (int(info['row']), int(info['column'])) == (row, 1)
            assert int(btn.cget('width')) == 16
            assert int(btn.cget('bd')) == 0
            assert int(btn.cget('highlightthickness')) == 0
        # Информативные подписи справа от кнопок, по строкам
        for row, label in enumerate((window.scan_status_label,
                                     window.path_label,
                                     window.added_label)):
            info = label.grid_info()
            assert (int(info['row']), int(info['column'])) == (row, 2)
        # Старая строка «SQLite: …» с главного окна перенесена в диалог БД
        assert not hasattr(window, 'db_label')

    def test_set_scan_root_saves_path_and_status(self, window, tmp_path,
                                                  monkeypatch):
        folder = tmp_path / 'RAW_DATA' / 'smp12c'
        folder.mkdir(parents=True)
        # Не запускаем реальный фоновый поток в этом тесте
        monkeypatch.setattr(window._scan_service, 'start', lambda: None)
        window.set_scan_root(folder)
        assert window._scan_service.root_path == folder
        # Длинный путь сокращается в подписи (42 символа), полный — в подсказке
        shown = window.path_label.cget('text')
        assert len(shown) <= 42
        assert str(folder).endswith(shown.lstrip('…'))
        assert window.path_label._tooltip.text == str(folder)
        assert load_monitor_path(window.settings_path) == str(folder)
        assert window._scanning is True
        assert window.scan_status_label.cget('text') == 'проверка…'
        log = window.scan_log_text.get('1.0', 'end')
        assert 'Путь к архивам' in log

    def test_status_countdown(self, window, tmp_path):
        service = window._scan_service
        service.root_path = tmp_path
        service.last_check_at = datetime.now()
        service.next_check_at = datetime.now() + timedelta(seconds=125)
        window._scanning = False
        window._update_scan_status()
        status = window.scan_status_label.cget('text')
        assert status.startswith('обновление через: 02:0')
        full = window._scan_status_full()
        assert 'Последняя проверка:' in full
        assert 'следующая через 02:0' in full
        assert window.scan_status_label._tooltip.text == full

    def test_check_now_without_path(self, window):
        window._check_scan_now()
        assert 'Сначала выберите путь' in window.scan_log_text.get(
            '1.0', 'end')

    def test_log_toggle(self, window):
        assert window._scan_log_visible is False
        window._toggle_scan_log()
        assert window._scan_log_visible is True
        assert window.scan_log_window.state() == 'normal'
        assert window.scan_log_btn.cget('text') == 'Скрыть журнал'
        window._toggle_scan_log()
        assert window._scan_log_visible is False
        assert window.scan_log_window.state() == 'withdrawn'
        assert window.scan_log_btn.cget('text') == 'Журнал'

    def test_scan_finished_refreshes_db_and_log(self, window):
        window.store.upsert_record(
            wtg_id='WTG3', record_number='300',
            recorded_at='2026-12-03 10:00:00', rpm=1000, power_kw=2500,
            levels=_levels(2.0))
        now = datetime.now()
        result = ScanResult(
            root='', started_at=now, finished_at=now,
            startup_date=date(2025, 10, 3),
            new_records=[{
                'record_id': 1, 'wtg_id': 'WTG3', 'record_number': '300',
                'recorded_at': '2026-12-03 10:00:00',
                'warning': False, 'source_path': 'x.zip',
            }])
        window._enqueue_scan_event('scan_started', {'root': 'x'})
        window._enqueue_scan_event('log', '+ WTG3 #300 2026-12-03 10:00:00')
        window._enqueue_scan_event('scan_finished', result)
        window._drain_scan_events()
        log = window.scan_log_text.get('1.0', 'end')
        assert '+ WTG3 #300' in log
        assert 'Скан' in log
        values = window.wtg_combo['values']
        assert any(str(v).startswith('WTG3 ') for v in values)
        assert window._scanning is False
        # Подпись «за 12 ч записей» обновилась по БД
        added = window.store.count_added_last_hours(12)
        assert added > 0
        assert window.added_label.cget('text') == f'за 12 ч записей: {added}'


class TestDbPanel:
    """Панель БД: шестерёнка-индикатор, диалог выбора БД, сохранение пути."""

    def test_gear_green_when_connected_red_when_not(self, window, monkeypatch,
                                                    tmp_path):
        import retrospective_window as rw

        # Без пути к архивам — предупреждение, шестерёнка красная
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_DISCONNECTED_BG
        assert window._gear_connected is False
        assert 'не выбран путь' in window.gear_btn._tooltip.text

        # Путь выбран, БД подключена, скан без ошибок — шестерёнка серая
        window._scan_service.root_path = tmp_path
        window._scan_service.last_result = None
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_BG
        assert window._gear_connected is True
        assert 'БД подключена' in window.gear_btn._tooltip.text

        # Последний скан с ошибками — шестерёнка красная
        window._scan_service.last_result = ScanResult(
            root='', started_at=datetime.now(), finished_at=datetime.now(),
            startup_date=date.today(), errors=['bad.zip'])
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_DISCONNECTED_BG
        assert 'ошибками' in window.gear_btn._tooltip.text
        window._scan_service.last_result = None

        # БД не подключена — шестерёнка красная, как кнопка «Отмена»
        monkeypatch.setattr(window.store, 'is_connected', lambda: False)
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_DISCONNECTED_BG
        assert rw.GEAR_DISCONNECTED_BG == '#B5544A'
        assert window._gear_connected is False
        assert 'нет подключения' in window.gear_btn._tooltip.text

    def test_db_dialog_info_moved_from_retrospective(self, window, tmp_path):
        """Инфоблок диалога: статус проверки + проба файла; зелёный при ОК."""
        import db_dialog as dd

        window._scan_service.root_path = tmp_path
        lines, ok = window._db_dialog_info(window._db_path)
        assert ok is True
        assert len(lines) == 4
        assert 'проверк' in lines[0].lower()
        text = '\n'.join(lines)
        assert 'SQLite: подключена' in text
        assert 'записей: 5' in text
        assert 'ВЭУ: 2' in text

        # Путь не выбран — предупреждение: красный цвет и ok=False
        window._scan_service.root_path = None
        lines, ok = window._db_dialog_info(window._db_path)
        assert ok is False
        assert lines[0] == 'Путь к архиву не выбран'

        # Несуществующий файл — ok=False, файл не создан
        missing = tmp_path / 'nope.sqlite3'
        lines, ok = window._db_dialog_info(str(missing))
        assert ok is False
        assert 'НЕТ ПОДКЛЮЧЕНИЯ' in '\n'.join(lines)
        assert not missing.exists()
        assert dd.INFO_WARN == '#EF9A9A'

    def test_db_path_saved_without_overwriting_other_keys(self, tmp_path):
        import retrospective_window as rw
        from kubatron.monitor import save_monitor_path

        settings = tmp_path / 'settings.json'
        save_monitor_path(tmp_path / 'RAW_DATA', settings)
        rw.save_retro_settings({'order': True, 'window': False}, settings)
        db_file = tmp_path / 'my_base.sqlite3'
        assert rw.save_db_path(db_file, settings) is True
        assert rw.load_db_path(settings) == str(db_file)
        # Прочие ключи общего JSON не затёрты
        assert load_monitor_path(settings) == str(tmp_path / 'RAW_DATA')
        assert rw.load_retro_settings(settings)['order'] is True
        # Пустой путь удаляет ключ, а не ломает JSON
        assert rw.save_db_path(None, settings) is True
        assert rw.load_db_path(settings) is None
        assert load_monitor_path(settings) == str(tmp_path / 'RAW_DATA')

    def test_db_path_restored_from_settings(self, tk_roots, db_path,
                                            settings_path):
        """Сохранённый путь к БД подхватывается при новом открытии окна."""
        _main_root, retro_root = tk_roots
        import retrospective_window as rw

        rw.save_db_path(db_path, settings_path)
        other = RetrospectiveWindow(retro_root, settings_path=settings_path)
        try:
            assert other._db_path == db_path
            assert str(other.store.path) == db_path
            assert other._wtg == 'WTG1'
        finally:
            try:
                other.close()
            except Exception:
                pass

    def test_apply_db_path_switches_store_and_saves(self, window, tmp_path):
        """Выбор другой БД: новый Store, путь сохранён, служба переключена."""
        import retrospective_window as rw

        other_path = tmp_path / 'other_base.sqlite3'
        other = Store.open(other_path)
        other.upsert_record(
            wtg_id='WTG9', record_number='900',
            recorded_at='2026-12-05 10:00:00', rpm=1000, power_kw=2000,
            levels=_levels(1.5))
        other.close()

        assert window._apply_db_path(str(other_path)) is True
        assert window._db_path == str(other_path)
        assert str(window.store.path) == str(other_path)
        assert rw.load_db_path(window.settings_path) == str(other_path)
        assert str(window._scan_service.store.path) == str(other_path)
        # Список ВЭУ перечитан из новой БД
        values = [str(v) for v in window.wtg_combo['values']]
        assert any(v.startswith('WTG9 ') for v in values)
        assert window._wtg == 'WTG9'
        # Шестерёнка серая, когда БД подключена, путь выбран и скан без ошибок
        window._scan_service.root_path = tmp_path
        window._scan_service.last_result = None
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_BG

    def test_apply_db_path_rejects_directory(self, window, tmp_path):
        """Путь-папка не принимается как файл БД: Store не меняется."""
        before = str(window.store.path)
        assert window._apply_db_path(str(tmp_path)) is False
        assert str(window.store.path) == before
        assert 'указывает на папку' in window.scan_log_text.get('1.0', 'end')

    def test_db_dialog_matches_progress_window(self, tk_roots, tmp_path):
        """Окно «Настройка подключения БД»: 460×310, версия SQLite, кнопки в ряд."""
        _main_root, retro_root = tk_roots
        import sqlite3
        import tkinter.font as tkfont

        import db_dialog as dd
        import progress_window as pw
        from db_dialog import DbPathDialog

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'a.db'))
        try:
            assert bool(dialog.top.overrideredirect()) is True
            # Прогресс-окно не изменилось — 392×262; диалог БД — 460×310
            assert pw.WINDOW_WIDTH == 392 and pw.WINDOW_HEIGHT == 262
            assert (dd.DIALOG_WIDTH, dd.DIALOG_HEIGHT) == (460, 310)
            assert dialog.top.minsize() == (dd.DIALOG_WIDTH, dd.DIALOG_HEIGHT)
            assert len(dialog._placement) == 2
            assert all(isinstance(v, int) and v >= 0
                       for v in dialog._placement)
            assert dialog.path_var.get() == str(tmp_path / 'a.db')
            assert int(dialog.accept_btn.cget('bd')) == 0
            assert int(dialog.cancel_btn.cget('bd')) == 0
            assert int(dialog.cancel_btn.cget('highlightthickness')) == 0
            assert dialog.cancel_btn.cget('bg') == pw.CANCEL_BG
            assert dialog.accept_btn.cget('bg') == pw.ACCENT_MAGENTA

            # Заголовки: chrome — «Настройка подключения БД» без KUBATRON,
            # крупный — «База данных SQLite <версия stdlib>» (не хардкод)
            assert dialog._chrome_title.cget('text') == 'Настройка подключения БД'
            assert 'KUBATRON' not in dialog._chrome_title.cget('text')
            assert dialog._title_label.cget('text') == (
                f'База данных SQLite {sqlite3.sqlite_version}')

            # Инфоблок из 4 строк виден целиком и не перекрыт строкой
            # статуса и кнопками; высота — по метрикам шрифта
            info = dialog.info_label.place_info()
            status = dialog.status_label.place_info()
            choose = dialog.choose_btn.place_info()
            accept = dialog.accept_btn.place_info()
            cancel = dialog.cancel_btn.place_info()
            info_y, info_h = int(info['y']), int(info['height'])
            linespace = tkfont.Font(root=retro_root,
                                    font=dd.INFO_FONT).metrics('linespace')
            assert info_h >= 4 * linespace
            assert info_y + info_h <= int(status['y'])
            assert int(status['y']) + 20 <= int(choose['y'])
            assert dialog.info_label.winfo_manager() == 'place'

            # Кнопки — один ряд: [Выбрать файл…][ОК][Отмена]
            assert int(choose['y']) == int(accept['y']) == int(cancel['y'])
            assert int(choose['x']) == 14 and int(choose['width']) == 240
            assert int(accept['x']) == 262 and int(accept['width']) == 88
            assert int(cancel['x']) == 358 and int(cancel['width']) == 88
            assert (int(cancel['x']) + int(cancel['width'])
                    == dd.DIALOG_WIDTH - 14)
            assert int(choose['y']) + int(choose['height']) <= dd.DIALOG_HEIGHT

            # Пустой путь не принимается — окно остаётся открытым
            dialog.path_var.set('   ')
            dialog._accept()
            assert dialog.result is None
            assert dialog._closed is False
            assert 'Укажите путь' in dialog.status_var.get()

            # Непустой путь подтверждается и закрывает окно
            target = tmp_path / 'chosen.sqlite3'
            dialog.path_var.set(str(target))
            dialog._accept()
            assert dialog.result == str(target)
            assert dialog._closed is True
        finally:
            try:
                dialog._close()
            except Exception:
                pass

    def test_db_dialog_engine_version_and_plate(self, tk_roots, tmp_path):
        """Версия SQLite подставляется динамически; пластина — под 460×310."""
        _main_root, retro_root = tk_roots
        import db_dialog as dd
        import progress_window as pw
        from db_dialog import DbPathDialog

        # Подмена версии (для будущих движков) отражается в заголовке
        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'a.db'),
                              engine_version='9.9.9')
        try:
            assert dialog.engine_version == '9.9.9'
            assert dialog._title_label.cget('text') == (
                'База данных SQLite 9.9.9')
            # Высота инфоблока: 4 строки + запас
            assert dialog.info_height >= 4 * dialog.info_linespace
            assert dialog.info_height > 4 * 10
        finally:
            dialog._close()

        # Пластина-фон: у прогресс-окна прежний размер, у диалога — свой
        if pw._HAS_PIL:
            assert pw._build_plate_image().size == (
                pw.WINDOW_WIDTH, pw.WINDOW_HEIGHT)
            assert pw._build_plate_image(dd.DIALOG_WIDTH,
                                         dd.DIALOG_HEIGHT).size == (
                dd.DIALOG_WIDTH, dd.DIALOG_HEIGHT)

    def test_db_dialog_cancel_returns_none(self, tk_roots):
        _main_root, retro_root = tk_roots
        from db_dialog import DbPathDialog

        dialog = DbPathDialog(retro_root, current_path='')
        try:
            dialog._cancel()
            assert dialog.result is None
            assert dialog._closed is True
        finally:
            try:
                dialog._close()
            except Exception:
                pass

    def test_db_dialog_info_green_when_ok(self, tk_roots, db_path):
        """Существующая БД: инфоблок зелёный, путь/статус/записи/ВЭУ видны."""
        _main_root, retro_root = tk_roots
        from db_dialog import INFO_OK, DbPathDialog

        dialog = DbPathDialog(retro_root, current_path=db_path)
        try:
            text = dialog.info_var.get()
            assert dialog.info_label.cget('fg') == INFO_OK
            assert 'SQLite: подключена' in text
            assert 'схема v' in text
            assert 'записей: 5' in text
            assert 'ВЭУ: 2' in text
            assert 'kubatron.sqlite3' in text
        finally:
            dialog._close()

    def test_db_dialog_info_red_when_missing_or_corrupt(self, tk_roots,
                                                        tmp_path):
        """Нет файла / битый файл / папка: инфоблок красный, файл не создаётся."""
        _main_root, retro_root = tk_roots
        from db_dialog import INFO_WARN, DbPathDialog

        missing = tmp_path / 'missing.sqlite3'
        dialog = DbPathDialog(retro_root, current_path=str(missing))
        try:
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'НЕТ ПОДКЛЮЧЕНИЯ' in dialog.info_var.get()
            assert 'не найден' in dialog.info_var.get()
            assert not missing.exists()
        finally:
            dialog._close()

        bad = tmp_path / 'bad.sqlite3'
        bad.write_bytes(b'not sqlite' * 20)
        dialog = DbPathDialog(retro_root, current_path=str(bad))
        try:
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'НЕТ ПОДКЛЮЧЕНИЯ' in dialog.info_var.get()
        finally:
            dialog._close()

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path))
        try:
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'папку' in dialog.info_var.get()
        finally:
            dialog._close()

    def test_db_dialog_info_provider_called_with_path(self, tk_roots,
                                                      tmp_path):
        """Провайдер получает путь и задаёт строки/цвет инфоблока."""
        _main_root, retro_root = tk_roots
        from db_dialog import INFO_OK, INFO_WARN, DbPathDialog

        calls = []

        def provider(path):
            calls.append(path)
            ok = path.endswith('good.db')
            return ([f'Строка 1: {path}', 'Строка 2'], ok)

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'bad.db'),
                              info_provider=provider)
        try:
            assert calls and calls[-1] == str(tmp_path / 'bad.db')
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'Строка 1:' in dialog.info_var.get()
            assert 'Строка 2' in dialog.info_var.get()

            good = str(tmp_path / 'good.db')
            dialog.path_var.set(good)
            dialog._refresh_info()
            assert calls[-1] == good
            assert dialog.info_label.cget('fg') == INFO_OK
            assert good in dialog.info_var.get()

            # Путь очищен — нейтральный серый, провайдер не вызывается
            before = len(calls)
            dialog.path_var.set('   ')
            dialog._refresh_info()
            assert len(calls) == before
            assert 'не выбран' in dialog.info_var.get()
        finally:
            dialog._close()

    def test_db_dialog_timer_cancelled_on_close(self, tk_roots, tmp_path):
        _main_root, retro_root = tk_roots
        from db_dialog import DbPathDialog

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'a.db'))
        assert dialog._info_timer is not None
        dialog._close()
        assert dialog._info_timer is None
        dialog._tick_info()          # после закрытия — безопасный no-op
        assert dialog._info_timer is None

    def test_shorten_path(self):
        from db_dialog import shorten_path

        assert shorten_path('D:\\short.db', 56) == 'D:\\short.db'
        long_path = 'D:\\Coding\\minimodul_4-7\\data\\very_long_folder_name\\kubatron.sqlite3'
        shown = shorten_path(long_path, 56)
        assert len(shown) <= 56
        assert '…' in shown
        assert shown.startswith('D:\\')
        assert shown.endswith('kubatron.sqlite3')


class TestScanJournal:
    """Журнал сканирования: сутки 00:00–00:00, карточки, график 30 дней."""

    @staticmethod
    def _set_created(store, wtg, number, local_dt):
        with store.connection() as conn:
            conn.execute(
                'UPDATE records SET created_at = ? '
                'WHERE wtg_id = ? AND record_number = ?',
                (local_to_utc_str(local_dt), wtg, number))
            conn.commit()

    @staticmethod
    def _reload(window):
        """Сбросить кэш статистики и перечитать журнал."""
        window._journal_cache.clear()
        window._last_change_token = None
        window._refresh_journal()

    @staticmethod
    def _seed_scan_run(store, day, added=0, duplicates=0, errors=0):
        stamp = f'{day} 10:00:00'
        with store.connection() as conn:
            conn.execute(
                'INSERT INTO scan_runs (started_at, finished_at, day, added, '
                'duplicates, errors_count) VALUES (?, ?, ?, ?, ?, ?)',
                (stamp, stamp, day, added, duplicates, errors))
            conn.commit()

    def test_journal_window_layout(self, window):
        """Окно журнала: заголовок без KUBATRON и все блоки на месте."""
        import retrospective_window as rw

        window._toggle_scan_log()
        win = window.scan_log_window
        assert win.title() == 'Журнал сканирования'
        assert 'KUBATRON' not in win.title()
        assert window.today_var.get().isdigit()
        assert window.week_var.get().isdigit()
        assert window.month_var.get().isdigit()
        assert '00:00–00:00' in window.period_note.cget('text')
        assert window.journal_summary_label.cget('text').startswith('За 30 дней')
        assert window.journal_total_label.cget('text').startswith('Всего в БД')
        # «Всего в БД» перенесено под кнопки фильтра в левую панель
        assert window.journal_total_label.master is window.stats_panel
        assert window.journal_total_label.winfo_manager() == 'pack'
        assert window.all_wtg_btn.cget('text') == 'Все ВЭУ'
        assert window.wtg_btn.cget('text') == 'WTG1'
        assert window.details_tree.cget('columns') == (
            'added', 'wtg', 'number', 'recorded', 'file')
        assert window.scan_log_text.winfo_manager() == 'pack'
        # Скроллбары-«пилюли» со стрелками, как в таблице Retrospective
        assert isinstance(window.scan_log_scroll, rw._PillScrollbar)
        assert isinstance(window.details_scroll, rw._PillScrollbar)
        assert int(window.scan_log_scroll.cget('width')) == rw.SCROLL_W
        assert int(window.details_scroll.cget('width')) == rw.SCROLL_W
        window._hide_scan_log()

    def test_journal_cards_and_summary(self, window):
        """Карточки суток, диапазоны и строка итогов за 30 дней."""
        now = datetime.now()
        today = now.date()
        # Фикстура: WTG1 100..102, WTG2 200..201 (created_at ≈ сейчас)
        self._set_created(window.store, 'WTG1', '100',
                          now - timedelta(days=20))
        self._set_created(window.store, 'WTG1', '101',
                          now - timedelta(days=3))
        self._set_created(window.store, 'WTG2', '200',
                          now - timedelta(days=40))
        self._set_created(window.store, 'WTG2', '201',
                          now - timedelta(days=40))
        self._seed_scan_run(window.store, today.isoformat(),
                            added=7, duplicates=2, errors=1)
        self._seed_scan_run(window.store,
                            (today - timedelta(days=40)).isoformat(),
                            added=100)
        self._reload(window)
        assert window.today_var.get() == '1'
        assert window.week_var.get() == '2'
        assert window.month_var.get() == '3'
        assert window.today_sub_var.get() == today.strftime('%d.%m.%Y')
        assert window.week_sub_var.get() == (
            f'{(today - timedelta(days=6)):%d.%m} — {today:%d.%m}')
        assert window.month_sub_var.get() == (
            f'{(today - timedelta(days=29)):%d.%m} — {today:%d.%m}')
        range_30d = (f'{(today - timedelta(days=29)):%d.%m.%Y} — '
                     f'{today:%d.%m.%Y}')
        assert range_30d in window.period_note.cget('text')
        assert '00:00–00:00' in window.period_note.cget('text')
        summary = window.journal_summary_label.cget('text')
        assert range_30d in summary
        assert '7 занесено' in summary
        assert '2 дублей' in summary
        assert '1 ошибок' in summary
        assert '(по сканам)' in summary
        assert window.journal_total_label.cget('text') == (
            'Всего в БД: 5 записей')

    def test_journal_chart_has_30_bars(self, window):
        self._reload(window)
        ax = window.journal_ax
        patches = ax.patches
        assert len(patches) == 30
        stats = window._journal_cache['stats']
        heights = [int(round(patch.get_height())) for patch in patches]
        assert heights == [item['count'] for item in stats['by_day']]
        assert mcolors.to_hex(patches[-1].get_facecolor()) == JOURNAL_BAR_TODAY.lower()
        assert mcolors.to_hex(patches[0].get_facecolor()) == JOURNAL_BAR_COLOR.lower()
        title = ax.get_title(loc='left')
        assert stats['range_30d'] in title
        assert '00:00–00:00' in title

    def test_journal_empty_state(self, window, tmp_path):
        empty = Store.open(tmp_path / 'empty.sqlite3')
        try:
            assert window._apply_db_path(str(empty.path)) is True
            self._reload(window)
            assert window.today_var.get() == '0'
            assert window.week_var.get() == '0'
            assert window.month_var.get() == '0'
            assert '0 занесено' in window.journal_summary_label.cget('text')
            assert window.journal_total_label.cget('text') == (
                'Всего в БД: 0 записей')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за 30 дней записей нет' in texts
        finally:
            empty.close()

    def test_journal_wtg_filter(self, window):
        window._toggle_scan_log()
        window._set_journal_filter('WTG1')
        assert window._journal_wtg == 'WTG1'
        assert window.today_var.get() == '3'
        assert window.month_var.get() == '3'
        summary = window.journal_summary_label.cget('text')
        assert 'WTG1' in summary
        assert '3 занесено' in summary
        assert 'дубли/ошибки: —' in summary
        assert window.journal_total_label.cget('text') == (
            'Всего в БД (WTG1): 3 записей')
        assert window.wtg_btn.cget('text') == 'WTG1'
        # Кнопка выбранного ВЭУ активна, «Все ВЭУ» — нет
        assert window.wtg_btn.cget('bg') == '#00897B'
        assert window.all_wtg_btn.cget('bg') == '#455A64'
        # Повторный клик по кнопке ВЭУ — сброс фильтра
        window._toggle_journal_wtg_filter()
        assert window._journal_wtg is None
        assert window.today_var.get() == '5'
        assert window.all_wtg_btn.cget('bg') == '#00897B'
        # Смена ВЭУ в окне: фильтр следует за выбранной ВЭУ
        window._set_journal_filter('WTG1')
        window._wtg_var.set('WTG2 (2)')
        window._load_wtg('WTG2')
        assert window._journal_wtg == 'WTG2'
        assert window.wtg_btn.cget('text') == 'WTG2'
        window._hide_scan_log()

    def test_journal_bar_click_shows_day_details(self, window):
        window._toggle_scan_log()
        self._reload(window)
        today = date.today()
        stats = window._journal_cache['stats']
        assert stats['by_day'][-1]['date'] == today.isoformat()
        event = SimpleNamespace(inaxes=window.journal_ax, xdata=29.0)
        window._on_journal_chart_click(event)
        assert window._journal_selected_day == today.isoformat()
        title = window.details_title_var.get()
        assert f'Детали за {today:%d.%m.%Y} (00:00–00:00)' in title
        assert '5 записей' in title
        rows = window.details_tree.get_children()
        assert len(rows) == 5
        values = window.details_tree.item(rows[0], 'values')
        assert values[0] == '00:00:00' or len(values[0]) == 8
        assert values[1] == 'WTG1'
        assert values[2] == '100'
        assert values[3] == '2026-12-02 10:00:00'
        assert values[4] == '—'
        assert mcolors.to_hex(
            window.journal_ax.patches[-1].get_facecolor()) == JOURNAL_BAR_SELECTED.lower()
        # Повторный клик — выбор снят, детали очищены
        window._on_journal_chart_click(event)
        assert window._journal_selected_day is None
        assert window.details_tree.get_children() == ()
        assert window.details_title_var.get() == 'Детали дня — кликните по столбцу'
        assert mcolors.to_hex(
            window.journal_ax.patches[-1].get_facecolor()) == JOURNAL_BAR_TODAY.lower()
        window._hide_scan_log()

    def test_journal_bar_click_outside_axes_ignored(self, window):
        window._toggle_scan_log()
        self._reload(window)
        window._on_journal_chart_click(
            SimpleNamespace(inaxes=None, xdata=29.0))
        window._on_journal_chart_click(
            SimpleNamespace(inaxes=window.journal_ax, xdata=None))
        assert window._journal_selected_day is None
        window._hide_scan_log()

    def test_journal_hover_tooltip(self, window):
        self._reload(window)
        today = date.today()
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=window.journal_ax, xdata=29.0))
        annotation = window._journal_hover_annotation
        assert annotation.get_visible() is True
        text = annotation.get_text()
        lines = text.split('\n')
        # Компактный тултип в две строки: дата и число записей
        assert lines == [f'{today:%d.%m.%Y}', '5 записей']
        assert '(00:00–00:00)' not in text
        # Курсор вне столбцов (правее последнего / левее первого) — скрыт
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=window.journal_ax, xdata=29.6))
        assert annotation.get_visible() is False
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=window.journal_ax, xdata=-0.8))
        assert annotation.get_visible() is False
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=None, xdata=None))
        assert annotation.get_visible() is False

    def test_journal_updates_on_scan_finished(self, window):
        window._toggle_scan_log()
        self._reload(window)
        before = int(window.today_var.get())
        window.store.upsert_record(
            wtg_id='WTG3', record_number='300',
            recorded_at='2026-12-03 10:00:00', rpm=1000, power_kw=2500,
            levels=_levels(2.0))
        now = datetime.now()
        result = ScanResult(
            root='', started_at=now, finished_at=now,
            startup_date=date.today(),
            new_records=[{
                'record_id': 1, 'wtg_id': 'WTG3', 'record_number': '300',
                'recorded_at': '2026-12-03 10:00:00',
                'warning': False, 'source_path': 'x.zip',
            }])
        window._enqueue_scan_event('scan_finished', result)
        window._drain_scan_events()
        assert int(window.today_var.get()) == before + 1
        window._hide_scan_log()

    def test_journal_refreshes_on_db_switch(self, window, tmp_path):
        window._toggle_scan_log()
        other_path = tmp_path / 'journal_other.sqlite3'
        other = Store.open(other_path)
        other.upsert_record(
            wtg_id='WTG9', record_number='900',
            recorded_at='2026-12-05 10:00:00', rpm=1000, power_kw=2000,
            levels=_levels(1.5))
        other.close()
        assert window._apply_db_path(str(other_path)) is True
        assert window.today_var.get() == '1'
        assert window.journal_total_label.cget('text') == (
            'Всего в БД: 1 записей')
        assert window._journal_selected_day is None
        assert window._journal_wtg is None
        window._hide_scan_log()

    def test_journal_hidden_does_not_query(self, window, monkeypatch):
        """Скрытый журнал не читает БД (обновление — только при показе)."""
        calls = []
        real = window.store.journal_stats

        def spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(window.store, 'journal_stats', spy)
        window._refresh_journal_if_visible()
        assert calls == []
        window._toggle_scan_log()
        assert len(calls) == 1
        window._hide_scan_log()

    def test_journal_helpers(self):
        assert RetrospectiveWindow._journal_day_short('2026-12-26') == '26.12.2026'
        assert RetrospectiveWindow._journal_range_short(
            '20.12.2026 — 26.12.2026') == '20.12 — 26.12'
        assert RetrospectiveWindow._journal_range_short('—') == '—'

    def test_journal_period_switch_changes_bars_and_xlim(self, window):
        """Клик по карточке: сутки — 1 столбец, неделя — 7, месяц — 30."""
        self._reload(window)
        today = date.today()
        month_xlim = window.journal_ax.get_xlim()
        assert len(window.journal_ax.patches) == 30

        window._select_journal_period('week')
        ax = window.journal_ax
        assert window._journal_period == 'week'
        assert len(ax.patches) == 7
        assert ax.get_xlim()[1] - ax.get_xlim()[0] < month_xlim[1] - month_xlim[0]
        assert len(ax.get_xticks()) == 7
        assert window._journal_cache['stats']['range_7d'] in ax.get_title(loc='left')
        assert 'За 7 дней' in window.journal_summary_label.cget('text')
        assert f'{(today - timedelta(days=6)):%d.%m.%Y} — {today:%d.%m.%Y}' in (
            window.period_note.cget('text'))

        window._select_journal_period('day')
        ax = window.journal_ax
        assert len(ax.patches) == 1
        assert ax.get_xlim() == pytest.approx((-0.6, 0.6))
        assert ax.get_xticklabels()[0].get_text() == today.strftime('%d.%m.%Y')
        assert today.strftime('%d.%m.%Y') in ax.get_title(loc='left')
        assert 'За сутки' in window.journal_summary_label.cget('text')
        assert window.period_note.cget('text').endswith(today.strftime('%d.%m.%Y'))

        # Повторный клик по активной карточке — без изменений
        window._select_journal_period('day')
        assert len(window.journal_ax.patches) == 1

        window._select_journal_period('month')
        assert len(window.journal_ax.patches) == 30

    def test_journal_period_empty_state(self, window, tmp_path):
        """Пустая БД: своё сообщение для каждого периода."""
        empty = Store.open(tmp_path / 'empty_period.sqlite3')
        try:
            assert window._apply_db_path(str(empty.path)) is True
            self._reload(window)
            window._select_journal_period('day')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за сутки записей нет' in texts
            window._select_journal_period('week')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за 7 дней записей нет' in texts
            window._select_journal_period('month')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за 30 дней записей нет' in texts
        finally:
            empty.close()

    def test_journal_period_resets_out_of_range_day(self, window):
        """Смена периода сбрасывает выбранный день вне видимого среза."""
        window._toggle_scan_log()
        self._reload(window)
        today = date.today()
        old_day = (today - timedelta(days=20)).isoformat()
        window._journal_selected_day = old_day
        window._select_journal_period('week')
        assert window._journal_selected_day is None
        assert window.details_tree.get_children() == ()
        # Сегодняшний день входит и в «сутки», и в «неделю» — остаётся
        window._select_journal_period('day')
        window._on_journal_chart_click(
            SimpleNamespace(inaxes=window.journal_ax, xdata=0.0))
        assert window._journal_selected_day == today.isoformat()
        window._select_journal_period('week')
        assert window._journal_selected_day == today.isoformat()
        window._hide_scan_log()

    def test_journal_period_filter_combination(self, window):
        """Период и фильтр ВЭУ работают вместе."""
        self._reload(window)
        window._set_journal_filter('WTG1')
        window._select_journal_period('week')
        heights = [int(round(p.get_height())) for p in window.journal_ax.patches]
        assert heights[-1] == 3
        assert sum(heights) == 3
        summary = window.journal_summary_label.cget('text')
        assert 'За 7 дней' in summary
        assert 'WTG1' in summary
        assert '3 занесено' in summary
        assert window.journal_total_label.cget('text') == (
            'Всего в БД (WTG1): 3 записей')
        # Переключение фильтра не сбрасывает выбранный период
        window._set_journal_filter(None)
        assert window._journal_period == 'week'
        heights = [int(round(p.get_height())) for p in window.journal_ax.patches]
        assert heights[-1] == 5

    def test_journal_period_switch_uses_cache(self, window, monkeypatch):
        """Смена периода не делает новый запрос в БД."""
        self._reload(window)
        calls = []
        real = window.store.journal_stats

        def spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(window.store, 'journal_stats', spy)
        window._select_journal_period('week')
        window._select_journal_period('day')
        window._select_journal_period('month')
        assert calls == []

    def test_journal_card_hover_and_active_style(self, window):
        """Hover светлеет, активная карточка — акцентный фон и рамка."""
        import retrospective_window as rw

        window._toggle_scan_log()
        self._reload(window)
        week = window.card_week
        month = window.card_month
        # По умолчанию активен месяц
        assert month.cget('bg') == rw.JOURNAL_CARD_ACTIVE_BG
        assert month.cget('highlightbackground') == rw.JOURNAL_CARD_ACTIVE_BORDER
        assert week.cget('bg') == rw.JOURNAL_CARD_BG

        window._on_journal_card_enter('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_HOVER
        assert window._journal_card_labels['week'][0].cget('bg') == (
            rw.JOURNAL_CARD_HOVER)
        window._on_journal_card_leave('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_BG

        window._select_journal_period('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_ACTIVE_BG
        assert week.cget('highlightbackground') == rw.JOURNAL_CARD_ACTIVE_BORDER
        assert month.cget('bg') == rw.JOURNAL_CARD_BG
        assert month.cget('highlightbackground') == rw.TABLE_BORDER
        window._on_journal_card_enter('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_ACTIVE_HOVER
        window._on_journal_card_leave('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_ACTIVE_BG
        window._hide_scan_log()

    def test_journal_auto_hide_on_focus_out(self, window, monkeypatch):
        """Уход фокуса в другое окно/приложение скрывает журнал."""
        window._toggle_scan_log()
        # Фокус внутри журнала — окно остаётся
        monkeypatch.setattr(
            window, '_journal_focused_widget', lambda: window.scan_log_text)
        window._check_journal_focus()
        assert window._scan_log_visible is True
        # Фокус в окне Retrospective — скрывается
        monkeypatch.setattr(
            window, '_journal_focused_widget', lambda: window.root)
        window._check_journal_focus()
        assert window._scan_log_visible is False
        # Повторно открыть и проверить уход фокуса в никуда
        window._toggle_scan_log()
        monkeypatch.setattr(window, '_journal_focused_widget', lambda: None)
        window._check_journal_focus()
        assert window._scan_log_visible is False
        assert window.scan_log_btn.cget('text') == 'Журнал'

    def test_journal_focus_out_schedules_check(self, window):
        """FocusOut ставит отложенную проверку, скрытие её отменяет."""
        window._toggle_scan_log()
        window._on_journal_focus_out()
        assert window._journal_focus_job is not None
        window._hide_scan_log()
        assert window._journal_focus_job is None
        # При скрытом журнале FocusOut ничего не планирует
        window._on_journal_focus_out()
        assert window._journal_focus_job is None

    def test_journal_auto_hide_on_root_click(self, window):
        """Клик по окну Retrospective скрывает журнал, кнопка — исключение."""
        window._toggle_scan_log()
        window._on_root_click_hide_journal(
            SimpleNamespace(widget=window.scan_log_btn))
        assert window._scan_log_visible is True
        window._on_root_click_hide_journal(
            SimpleNamespace(widget=window.root))
        assert window._scan_log_visible is False
        # Повторный вызов при скрытом журнале безопасен
        window._on_root_click_hide_journal(
            SimpleNamespace(widget=window.root))
        assert window._scan_log_visible is False

    def test_journal_close_cancels_focus_job(self, window):
        window._toggle_scan_log()
        window._on_journal_focus_out()
        assert window._journal_focus_job is not None
        window.close()
        assert window._journal_focus_job is None

    def test_journal_pill_scrollbars_scroll(self, window):
        """Пилюльные скроллбары реально листают лог и таблицу деталей."""
        window._toggle_scan_log()
        for i in range(60):
            window._append_scan_log(f'строка журнала {i}')
        window.scan_log_window.update()
        first, last = window.scan_log_scroll._range
        assert last - first < 1.0
        before = window.scan_log_text.yview()
        window.scan_log_scroll._scroll_by(-5)
        window.scan_log_window.update()
        after = window.scan_log_text.yview()
        assert after != before

        for i in range(30):
            window.details_tree.insert('', tk.END, values=(
                '10:00:00', 'WTG1', str(i), '2026-12-02 10:00:00', '—'))
        window.scan_log_window.update()
        first, last = window.details_scroll._range
        assert last - first < 1.0
        before = window.details_tree.yview()
        window.details_scroll._scroll_by(5)
        window.scan_log_window.update()
        assert window.details_tree.yview() != before
        window._hide_scan_log()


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


class TestTableAndHistDesign:
    def test_table_columns_compact_and_left_grouped(self, window):
        """Колонки таблицы компактные, сгруппированы слева; справа место под тренды."""
        columns = tuple(window.tree['columns'])
        assert columns[-1] == 'trends'
        total = 0
        for col in columns[:-1]:
            info = window.tree.column(col)
            assert info['stretch'] in (False, 0)
            total += int(info['width'])
        # Прежние ширины давали 940 px; теперь узкие колонки идут подряд слева
        assert total <= 800
        assert window.tree.column('trends')['stretch'] in (True, 1)
        assert window.tree.heading('trends')['text'] == ''
        # Значения строк не изменились: 6 колонок данных
        iid = window.tree.get_children()[0]
        assert len(window.tree.item(iid)['values']) == 6

    def test_table_has_pill_scrollbar(self, window):
        """Скроллбар таблицы — как в окне прогресса (▲/▼ + ползунок-«пилюля»)."""
        import retrospective_window as rw
        assert isinstance(window.table_scrollbar, rw._PillScrollbar)
        assert int(window.table_scrollbar.cget('width')) == rw.SCROLL_W
        assert window.table_scrollbar.cget('bg') == rw.PANEL_BG
        assert window.table_scrollbar._command == window._on_table_scroll
        # Поле таблицы в рамке, как список архивов главного окна
        assert window.table_box.cget('bg') == rw.PANEL_BG

    def test_hist_dark_theme_matches_monitor(self, window):
        """Гистограмма зон: тёмный фон, белый шрифт, палитра индикатора Monitor."""
        import monitor_window as mw
        import retrospective_window as rw
        assert window.hist_fig.get_facecolor()[:3] == pytest.approx(
            mcolors.to_rgb(rw.HIST_BG))
        assert window.hist_ax.get_facecolor()[:3] == pytest.approx(
            mcolors.to_rgb(rw.HIST_AX_BG))
        assert window.hist_ax.title.get_color() == rw.FG
        assert window.hist_ax.xaxis.label.get_color() == rw.FG
        assert window.hist_ax.yaxis.label.get_color() == rw.FG
        for t in window.hist_ax.get_xticklabels():
            assert t.get_color() == rw.FG
        legend = window.hist_ax.get_legend()
        assert legend is not None
        for t in legend.get_texts():
            assert t.get_color() == rw.FG
        for zone in ('A', 'B', 'C', 'D'):
            assert rw.ZONE_COLORS[zone] == mw.ZONE_BAR_COLORS[zone]
