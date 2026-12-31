# -*- coding: utf-8 -*-
"""Smoke-тесты UI: 3D-куб, линии, тултип."""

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


def test_3d_tooltip_on_hover(viewer, sample_zip):
    """Тултип 3D: только частота (Hz), значение с единицей и зона ISO.

    Дата/WTG/номер записи в тултип не дублируются — они есть на оси Records.
    """
    _plot_3d(viewer, sample_zip)
    entries = viewer._project_3d_lines()
    assert entries, 'линии 3D-каскада должны проецироваться'
    pts, _xs, _zs, _meta = entries[0]
    event = SimpleNamespace(inaxes=viewer.ax, x=float(pts[0, 0]),
                            y=float(pts[0, 1]))
    viewer._on_3d_motion(event)
    tip = viewer._cube_tooltip
    assert tip is not None and tip.get_visible() is True
    text = viewer._cube_tip_text
    assert 'Hz' in text
    assert 'зона' in text
    assert ' g' in text or 'мм/с' in text or 'dB' in text
    # Запись (дата/WTG/номер) и канал в тултип не попадают
    assert '03.10' not in text
    assert '36106' not in text
    assert 'WTG' not in text
    assert '#' not in text
    assert 'FILTER' not in text

    # Курсор далеко от линий — тултип скрывается
    viewer._on_3d_motion(SimpleNamespace(inaxes=viewer.ax, x=1.0, y=1.0))
    assert tip.get_visible() is False

    # Курсор вне осей — тултип тоже скрыт
    viewer._on_3d_motion(SimpleNamespace(inaxes=None, x=float(pts[0, 0]),
                                         y=float(pts[0, 1])))
    assert tip.get_visible() is False


def test_3d_axes_white_ticks_gray_grid(viewer, sample_zip):
    """3D: плоскости светлые, сетка серая, тики и подписи осей белые."""
    from matplotlib import colors as mcolors

    assert sum(mcolors.to_rgb(main.UI['pane_grid'])) < sum(
        mcolors.to_rgb(main.UI['pane']))
    assert main.UI['pane_tick'] == '#FFFFFF'
    grid = viewer.ax.xaxis._axinfo['grid']
    assert grid['color'] == main.UI['pane_grid']
    for axis in (viewer.ax.xaxis, viewer.ax.yaxis, viewer.ax.zaxis):
        assert axis.label.get_color() == main.UI['fg']

    _plot_3d(viewer, sample_zip)
    labels = viewer.ax.get_xticklabels()
    assert labels
    assert all(t.get_color() == main.UI['pane_tick'] for t in labels)


def test_3d_lines_zone_colors_and_thinner(viewer, sample_zip):
    """Линии 3D-каскада — цвета зон ISO (A/B/C/D) и тоньше 2D-линий."""
    _plot_3d(viewer, sample_zip)
    assert viewer.lines
    for line in viewer.lines:
        zone = viewer._line_meta[line]['zone']
        assert line.get_color() == main.ZONE_COLORS[zone]
        assert line.get_linewidth() == pytest.approx(main.CASCADE_3D_LINEWIDTH)
    assert main.CASCADE_3D_LINEWIDTH < 1.2
    # В 2D линии по-прежнему цветные по зонам ISO и толще
    viewer._set_mode('2D')
    viewer.load_spectra(2, 'HIGH')
    viewer._has_data = True
    viewer.plot_cascade('2D test')
    assert viewer.lines[0].get_color() == main.ZONE_COLORS[
        viewer._line_meta[viewer.lines[0]]['zone']]


def test_3d_missing_record_keeps_position_and_blinks_red(viewer, tmp_path):
    """В 3D запись без датчика сохраняет позицию и помечается красной линией."""
    from matplotlib import colors as mcolors

    archives = [
        _make_archive(viewer, tmp_path, '36201'),
        _make_archive(viewer, tmp_path, '36202'),
        # У этой записи нет датчика 3 — позиция должна остаться на месте
        _make_archive(viewer, tmp_path, '36203', sensors=(1, 2, 4, 5, 6, 7, 8)),
        _make_archive(viewer, tmp_path, '36204'),
    ]
    viewer.archives = archives
    viewer.selected_indices = {0, 1, 2, 3}
    viewer.use_archives = True
    viewer.current_sensor = 3
    viewer.analysis_mode = '3D'
    viewer._has_data = True

    viewer._load_selected()

    # 4 позиции на оси Records, но спектров только 3
    labels = viewer._ordered_record_labels()
    assert len(labels) == 4
    assert len(viewer.lines) == 3
    assert len(viewer.ax.get_yticklabels()) == 4
    # Пропущенная запись — третья по счёту (индекс 2), соседние не сдвинуты
    ys = sorted(int(round(float(line.get_data_3d()[1][0])))
                for line in viewer.lines)
    assert ys == [0, 1, 3]

    assert len(viewer.missing_lines) == 1
    missing = viewer.missing_lines[0]
    xs, my, zs = missing.get_data_3d()
    assert list(my) == [2.0, 2.0]
    assert list(zs) == [0.0, 0.0]
    assert min(xs) > 0 and max(xs) > min(xs)
    assert mcolors.to_rgb(missing.get_color()) == mcolors.to_rgb(
        main.MISSING_3D_COLOR)
    assert missing.get_linewidth() == pytest.approx(2.0)
    assert 'нет данных' in missing.get_label()
    # Мерцание: отдельный таймер с периодом 2 с и интерполяция к цвету куба
    assert len(viewer.animation_timers) == 2
    assert main.MISSING_3D_PERIOD_S == 2.0
    assert mcolors.to_rgb(main.MISSING_3D_COLOR) == mcolors.to_rgb('#ff4b4b')
    assert viewer._blend_color('#ff4b4b', main.UI['pane'], 0.0) == pytest.approx(
        mcolors.to_rgb('#ff4b4b'))
    assert viewer._blend_color('#ff4b4b', main.UI['pane'], 1.0) == pytest.approx(
        mcolors.to_rgb(main.UI['pane']))
    timer = viewer.animation_timers[-1]
    assert timer.callbacks[0]() == main.MISSING_3D_INTERVAL_MS


def test_3d_cube_larger_and_shifted_to_panel(viewer, sample_zip):
    """3D-куб крупнее и сдвинут вправо, к панели навигации со списком архивов."""
    assert main.CASCADE_3D_ZOOM > 1.0
    assert 100 <= main.CASCADE_3D_SHIFT_PX <= 120
    _plot_3d(viewer, sample_zip)
    assert viewer.ax.name == '3d'
    # Сдвиг вправо на CASCADE_3D_SHIFT_PX пикселей фигуры (16×10 дюймов, 100 dpi)
    width_px = viewer.fig.get_figwidth() * viewer.fig.dpi
    shift = main.CASCADE_3D_SHIFT_PX / width_px
    assert shift == pytest.approx(0.07, abs=1e-3)
    pos = viewer.ax.get_position(original=True)
    assert pos.x0 == pytest.approx(0.03 + 2.0 * shift)
    assert pos.y0 == pytest.approx(0.08)
    assert pos.x1 == pytest.approx(0.71)   # правый край — у панели
    assert pos.y1 == pytest.approx(0.89)
    # Центр области сдвинут вправо к панели: 0.37 + shift (≈112 px)
    active = viewer.ax.get_position()
    assert (active.x0 + active.x1) / 2.0 == pytest.approx(0.37 + shift, abs=0.01)
    assert (active.y0 + active.y1) / 2.0 == pytest.approx(0.485, abs=0.02)
    # Куб равносторонний (1:1:1), сцена масштабируется ровно в CASCADE_3D_ZOOM
    # раз (при сдвиге куб не увеличивается — только смещается вправо)
    viewer.ax.set_box_aspect((1, 1, 1), zoom=1.0)
    base = np.linalg.norm(viewer.ax.get_box_aspect())
    viewer._apply_layout()
    scaled_aspect = viewer.ax.get_box_aspect()
    assert np.ptp(scaled_aspect) == pytest.approx(0.0, abs=1e-9)
    scaled = np.linalg.norm(scaled_aspect)
    assert scaled / base == pytest.approx(main.CASCADE_3D_ZOOM, rel=1e-6)
    # Подписи Records не выходят за левый край фигуры
    viewer.fig.canvas.draw()
    renderer = viewer.fig.canvas.get_renderer()
    for label in viewer.ax.get_yticklabels():
        assert label.get_window_extent(renderer).x0 >= -1.0


def test_3d_cube_pixels_shifted_right(viewer):
    """Рендер 3D: белый куб сдвинут вправо на ~112 px и не уходит под панель."""
    viewer.fig.canvas.draw()
    img = np.asarray(viewer.fig.canvas.buffer_rgba())[:, :, :3]
    h, w, _ = img.shape
    white = (img > 240).all(axis=2)
    white[:, int(0.712 * w):] = False     # исключаем правую панель
    white[:int(0.11 * h), :] = False      # исключаем ряд кнопок сверху
    cols = np.where(white.any(axis=0))[0]
    assert cols.size > 0
    center_frac = (cols.min() + cols.max()) / 2.0 / w
    # Центр куба сдвинут вправо от центра области (0.37) на ~112 px / 1600
    expected = 0.37 + main.CASCADE_3D_SHIFT_PX / w
    assert center_frac == pytest.approx(expected, abs=0.01)
    # Правый край куба не заходит под правую панель (0.712)
    assert cols.max() / w < 0.712
    # Грани куба — белые (как фон Retrospective)
    from matplotlib import colors as mcolors
    assert mcolors.to_rgb(main.UI['pane']) == pytest.approx(
        mcolors.to_rgb(main.UI['plot_bg']))
