# -*- coding: utf-8 -*-
"""M6: окно Retrospective — бейджи зон, гистограмма, дизайн таблицы."""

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

    @pytest.mark.slow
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
