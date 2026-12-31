# -*- coding: utf-8 -*-
"""Smoke-тесты UI: список архивов, скроллбар, сортировка, hover."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

import main
from parsers.rd2_parser import MultiSensorRD2Parser
from analysis.sensor_map import sensor_frequencies

from ui_helpers import (
    _ScrollEvent,
    _add_archive,
    _all_nav_buttons,
    _fake_archives,
    _make_archive,
    _parse_cached,
    _plot_2d,
    _plot_3d,
)


pytestmark = pytest.mark.ui


def test_archive_panel_scroll(viewer):
    """Окно списка — ARCHIVE_ROWS строк, прокрутка с клампингом, заголовок без диапазона."""
    import main

    viewer.archives = _fake_archives(20)
    viewer._update_checkboxes()
    assert viewer.archives_header.get_text() == 'Архивы [limit: 60]: 20'

    viewer._scroll_archives(1)
    assert viewer.archive_scroll == 1
    assert viewer.archives_header.get_text() == 'Архивы [limit: 60]: 20'

    viewer._scroll_archives(50)
    assert viewer.archive_scroll == 20 - main.ARCHIVE_ROWS

    viewer._scroll_archives(-99)
    assert viewer.archive_scroll == 0


def test_archive_header_shows_limit(viewer):
    """Заголовок списка показывает действующий лимит архивов."""
    import main
    assert main.ARCHIVE_LIMIT == 60
    assert viewer._archives_header_text(21) == 'Архивы [limit: 60]: 21'


def test_archive_limit_truncates_selection(viewer, monkeypatch):
    """За один разбор принимается не более ARCHIVE_LIMIT архивов."""
    import main
    monkeypatch.setattr(main, 'ARCHIVE_LIMIT', 60)
    paths = [f'archive_{i:03d}.zip' for i in range(100)]
    kept = viewer._apply_archive_limit(paths)
    assert len(kept) == 60
    assert kept[0] == 'archive_000.zip'
    assert kept[-1] == 'archive_059.zip'


def test_archive_limit_can_be_disabled(viewer, monkeypatch):
    """ARCHIVE_LIMIT = 0 — список файлов не обрезается."""
    import main
    monkeypatch.setattr(main, 'ARCHIVE_LIMIT', 0)
    paths = [f'a{i}.zip' for i in range(80)]
    assert viewer._apply_archive_limit(paths) == paths


def test_archive_scroll_by_wheel(viewer):
    """Колесо мыши над списком прокручивает его, вне списка — нет."""
    viewer.archives = _fake_archives(20)
    viewer._update_checkboxes()

    viewer._on_archive_scroll(_ScrollEvent(viewer.check_axes, 'down'))
    assert viewer.archive_scroll == 1

    viewer._on_archive_scroll(_ScrollEvent(viewer.check_axes, 'up'))
    assert viewer.archive_scroll == 0

    viewer._on_archive_scroll(_ScrollEvent(viewer.ax, 'down'))
    assert viewer.archive_scroll == 0


def test_archive_scrollbar_thumb(viewer):
    """Скролл-лента видна при переполнении, ползунок пропорционален окну."""
    import main

    viewer.archives = _fake_archives(20)
    viewer._update_checkboxes()
    assert viewer.scroll_ax.get_visible() is True
    visible = main.ARCHIVE_ROWS
    assert abs(viewer.scroll_thumb.get_height() - visible / 20) < 1e-9
    assert abs(viewer.scroll_thumb.get_y() - (1 - visible / 20)) < 1e-9

    viewer.archive_scroll = 20 - visible
    viewer._update_checkboxes()
    assert abs(viewer.scroll_thumb.get_y()) < 1e-9

    viewer.archives = _fake_archives(5)
    viewer.archive_scroll = 0
    viewer._update_checkboxes()
    assert viewer.scroll_ax.get_visible() is False


def test_archive_scrollbar_drag(viewer):
    """Перетаскивание ползунка меняет позицию списка."""
    import main

    viewer.archives = _fake_archives(20)
    viewer._update_checkboxes()

    viewer._scroll_to_y(0.0)      # низ ленты — конец списка
    assert viewer.archive_scroll == 20 - main.ARCHIVE_ROWS

    viewer._scroll_to_y(1.0)      # верх ленты — начало списка
    assert viewer.archive_scroll == 0


def test_archive_row_label_has_time(viewer):
    """В списке архивов показывается время записи, номер — отдельно."""
    archive = {'label': '01.09.2025 (WTG35) 1121rpm/2202kW #33680',
               'time': '00:43:39', 'record_num': '33680'}
    assert viewer._archive_row_label(archive) == (
        '01.09.2025 00:43:39 (WTG35) 1121rpm/2202kW')


def test_archive_row_has_eight_zone_letters(viewer):
    """В строке списка — 8 букв зон по датчикам и номер записи."""
    viewer.archives = _fake_archives(3)
    viewer._update_checkboxes()
    rows = len(viewer.check_axes.texts)
    # 3 строки × (8 зон + номер + мм/с) + 1 подпись «Нет данных» отсутствует
    assert rows >= 3 * 10
    record_texts = [t for t in viewer.check_axes.texts
                    if t.get_text().startswith('#361')]
    assert len(record_texts) == 3


def test_archive_zone_letters_colored(viewer):
    """Буквы зон в строке — жирные и в цвете зоны."""
    viewer.archives = _fake_archives(2)
    viewer._sensor_zone = lambda arch, sid: 'A'
    viewer._update_checkboxes()
    zone_texts = [t for t in viewer.check_axes.texts if t.get_text() == 'A']
    assert len(zone_texts) == 2 * 8
    assert zone_texts[0].get_fontweight() == 'bold'
    assert zone_texts[0].get_color() == main.ZONE_COLORS['A']


def test_selected_rows_are_highlighted(viewer):
    """Выбранные строки подсвечиваются бледным фоном."""
    viewer.archives = _fake_archives(5)
    viewer.selected_indices = {1, 3}
    viewer._update_checkboxes()
    assert len(viewer._row_highlights) == 2

    viewer.selected_indices = set()
    viewer._refresh_row_highlights()
    assert viewer._row_highlights == []


def test_hover_highlights_row(viewer):
    """Наведение на строку показывает бледную подсветку."""
    viewer.archives = _fake_archives(5)
    viewer._update_checkboxes()
    y = viewer._row_ys[viewer.archives[2]['label']]

    class _Hover:
        inaxes = viewer.check_axes
        ydata = y

    viewer._on_archive_hover(_Hover())
    assert viewer._hover_rect is not None
    assert viewer._hover_rect.get_visible() is True


def test_archive_sort_toggle(viewer):
    """Сортировка дата ⇄ зона."""
    viewer.archives = _fake_archives(3)
    viewer._update_checkboxes()
    assert viewer.archive_sort == 'date'
    assert viewer.sort_btn.label.get_text() == 'дата'

    viewer._sort_click(None)
    assert viewer.archive_sort == 'zone'
    assert viewer.sort_btn.label.get_text() == 'зона'

    viewer._sort_click(None)
    assert viewer.archive_sort == 'date'
    assert viewer.sort_btn.label.get_text() == 'дата'


def test_archive_badge_shows_zone(viewer, sample_zip):
    """Метка архива содержит бейдж зоны и уровень ISO."""
    archive = _add_archive(viewer, sample_zip)
    badge = viewer._archive_display_label(archive)
    assert badge.startswith(archive['label'])
    assert '· A' in badge
    assert 'мм/с' in badge


def test_record_days(viewer):
    """Дни от первой записи для тренда."""
    days = viewer._record_days([
        '03.10.2025 (WTG35) 1120rpm/3416kW #1',
        '10.10.2025 (WTG35) 1120rpm/3416kW #2',
        '24.10.2025 (WTG35) 1120rpm/3416kW #3',
    ])
    assert days == [0, 7, 21]
    assert viewer._record_days(['без даты']) is None


def test_archive_list_width_matches_process_btn(viewer):
    """Окно списка архивов по ширине равно кнопке «Обработать» (0.26)."""
    list_pos = viewer.check_axes.get_position()
    proc_pos = viewer.process_btn.ax.get_position()
    assert list_pos.x0 == pytest.approx(0.72)
    assert list_pos.width == pytest.approx(0.26)
    assert list_pos.width == pytest.approx(proc_pos.width)
    assert list_pos.x1 == pytest.approx(proc_pos.x1)
    # Скроллбар внутри поля списка, не выходит за правый край
    scroll_pos = viewer.scroll_ax.get_position()
    assert list_pos.x0 <= scroll_pos.x0
    assert scroll_pos.x1 <= list_pos.x1 + 1e-9


def test_archive_scrollbar_has_arrows(viewer):
    """Скроллбар списка — как в окне прогресса: стрелки ▲/▼ и ползунок-«пилюля»."""
    from matplotlib import colors as mcolors

    viewer.archives = _fake_archives(20)
    viewer._update_checkboxes()
    assert viewer.scroll_ax.get_visible() is True
    assert viewer.scroll_arrow_up.get_visible() is True
    assert viewer.scroll_arrow_down.get_visible() is True
    assert viewer.scroll_arrow_up.get_facecolor()[:3] == pytest.approx(
        mcolors.to_rgb(main.SCROLL_ARROW))
    assert viewer.scroll_thumb_pill.get_visible() is True
    assert viewer.scroll_thumb_pill.get_color() == main.SCROLL_THUMB

    # Клик по верхней стрелке — на строку вверх, по нижней — вниз
    viewer.archive_scroll = 5
    viewer._update_checkboxes()
    height_px = viewer._scroll_axes_metrics()[1]
    viewer._on_scroll_press(SimpleNamespace(inaxes=viewer.scroll_ax, button=1,
                                            ydata=1.0 - 0.5 / height_px))
    assert viewer.archive_scroll == 4
    viewer._on_scroll_press(SimpleNamespace(inaxes=viewer.scroll_ax, button=1,
                                            ydata=0.5 / height_px))
    assert viewer.archive_scroll == 5

    # Когда листать нечего — скроллбар скрыт
    viewer.archives = _fake_archives(5)
    viewer.archive_scroll = 0
    viewer._update_checkboxes()
    assert viewer.scroll_ax.get_visible() is False
