# -*- coding: utf-8 -*-
"""Smoke-тесты UI: режимы 2D/3D, кэш спектров, фоновый парсинг."""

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


def test_hidden_tools_work_after_reveal(viewer, sample_zip):
    """После показа скрытые кнопки работают как положено."""
    _plot_2d(viewer, sample_zip)
    viewer._toggle_hidden_tools()
    assert viewer._tools_visible is True

    fs, n = 25600.0, 65536
    t = np.arange(n, dtype=float) / fs
    values = (1.0 + 0.6 * np.sin(2 * np.pi * 130.6 * t)) * np.sin(2 * np.pi * 8000.0 * t)
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (values, fs)
    viewer.current_sensor = 4
    viewer._envelope_click(None)
    assert viewer.show_envelope is True
    assert viewer.env_btn.color == main.UI['btn_on']
    viewer._envelope_click(None)
    assert viewer.show_envelope is False

    # Заключение доступно: кнопка видима и не заблокирована
    assert viewer.conclusion_btn.ax.get_visible() is True
    assert viewer.conclusion_btn.eventson is True


def test_hidden_tools_stay_visible_across_modes(viewer, sample_zip):
    """Переключение 2D/3D не скрывает показанные инструменты."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer._set_mode('2D')
    viewer._toggle_hidden_tools()

    viewer._set_mode('3D')
    for btn in (viewer.env_btn, viewer.cep_btn, viewer.conclusion_btn):
        assert btn.ax.get_visible() is True

    viewer._set_mode('2D')
    for btn in (viewer.env_btn, viewer.cep_btn, viewer.conclusion_btn):
        assert btn.ax.get_visible() is True


def test_mode_buttons_switch(viewer, sample_zip):
    """Две кнопки режима: активная подсвечена, 2D требует ровно 1 запись."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()

    viewer._set_mode('2D')          # выбрана одна запись — можно
    assert viewer.analysis_mode == '2D'
    assert viewer.mode_2d_btn.color == main.UI['btn_on']
    assert viewer.mode_3d_btn.color == main.UI['btn']
    assert viewer.mode_2d_btn.label.get_text() == '2D анализ (1/1)'

    viewer._set_mode('3D')
    assert viewer.analysis_mode == '3D'
    assert viewer.mode_3d_btn.color == main.UI['btn_on']
    assert viewer.mode_2d_btn.color == main.UI['btn']


def test_set_mode_2d_needs_one_record(viewer, sample_zip):
    """Переключение в 2D без выбора записи не происходит."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = set()
    viewer._set_mode('2D')
    assert viewer.analysis_mode == '3D'


def test_2d_builds_automatically_on_mode_switch(viewer, sample_zip):
    """В 2D выбранная запись строится сразу при переключении режима."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    assert viewer.analysis_mode == '3D'
    assert viewer.spectra_data == {}

    viewer._set_mode('2D')

    assert viewer.analysis_mode == '2D'
    assert viewer._has_data is True
    assert viewer.spectra_data
    assert viewer.lines


def test_process_btn_disabled_in_2d(viewer, sample_zip):
    """В 2D кнопка «Обработать» неактивна; в 3D — снова активна."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()

    viewer._set_mode('2D')
    assert viewer.process_btn.eventson is False
    assert '2D' in viewer.process_btn.label.get_text()

    viewer._set_mode('3D')
    assert viewer.process_btn.eventson is True
    assert '2D' not in viewer.process_btn.label.get_text()


def test_2d_checkbox_change_auto_builds(viewer, sample_zip):
    """В 2D выбор записи в списке сразу строит график, снятие — пустое состояние."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer._set_mode('2D')
    viewer.selected_indices = set()
    viewer._show_empty_state()
    assert viewer.spectra_data == {}

    arch_label = viewer.archives[0]['label']
    display = viewer._archive_list_label(viewer.archives[0])
    viewer._on_checkbox_change(display)

    assert viewer.selected_indices == {0}
    assert viewer.spectra_data

    viewer._on_checkbox_change(display)
    assert viewer.selected_indices == set()
    assert viewer.spectra_data == {}
    assert viewer._has_data is False


def test_checkboxes_recreated_without_crash(viewer, sample_zip):
    """Регрессия: старый CheckButtons падал на draw_event."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer._update_checkboxes()  # повторное создание не должно падать
    assert viewer.check_buttons is not None
    assert viewer.archives_header.get_text() == 'Архивы [limit: 60]: 1'


def test_mode_switch_hides_bands(viewer, sample_zip):
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}

    viewer._mode_click(None)
    assert viewer.analysis_mode == '2D'
    assert viewer.ax.name != '3d'
    assert all(not b.ax.get_visible() for b in viewer.band_buttons)
    assert not viewer.bands_label.get_visible()

    viewer._mode_click(None)
    assert viewer.analysis_mode == '3D'
    assert viewer.ax.name == '3d'
    assert all(b.ax.get_visible() for b in viewer.band_buttons)
    assert viewer.bands_label.get_visible()


def test_plot_2d_and_3d(viewer, sample_zip):
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}

    # 2D: одна линия, инструкция исчезает
    viewer._mode_click(None)
    assert viewer.load_spectra(2, 'HIGH') is True
    viewer._has_data = True
    viewer.plot_cascade('2D test')
    assert len(viewer.lines) == 1
    assert viewer.empty_text is None
    assert viewer.legend is not None

    # 3D: линия и подписи оси Y в три строки
    viewer._mode_click(None)
    assert viewer.load_spectra(2, 'HIGH') is True  # смена режима сбрасывает данные
    viewer._has_data = True
    viewer.plot_cascade('3D test')
    assert viewer.ax.name == '3d'
    assert len(viewer.lines) == 1
    labels = [t.get_text() for t in viewer.ax.get_yticklabels()]
    assert all(lbl.count('\n') == 2 for lbl in labels)


def test_spectrum_cache(viewer, sample_zip):
    archive = _add_archive(viewer, sample_zip)

    assert viewer.load_spectra(2, 'HIGH') is True
    key = (archive['label'], 2, 'HIGH')
    assert key in viewer.spectrum_cache
    first = viewer.spectrum_cache[key]

    assert viewer.load_spectra(2, 'HIGH') is True
    assert viewer.spectrum_cache[key] is first  # повторно FFT не считается

    viewer._clear_archives(None)
    assert viewer.spectrum_cache == {}


def test_missing_sensor_message(viewer, partial_zip):
    _add_archive(viewer, partial_zip)
    viewer._has_data = True

    viewer._sensor_click(8)

    assert viewer.current_sensor == 8
    assert viewer.empty_text is not None
    assert 'отсутствует' in viewer.empty_text.get_text()
    assert 'нет данных' in viewer.fig._suptitle.get_text()


def test_missing_sensor_not_fake_zone_a(viewer, partial_zip):
    """Отсутствующий у датчика данные не превращаются в фиктивную зону «A».

    Раньше _iso_for кэшировал (0.0, 'A') для записей без данных, и после
    переключения датчиков _sensor_zone показывал «A» вместо «·».
    """
    archive = _add_archive(viewer, partial_zip)
    viewer._has_data = True

    viewer._sensor_click(8)          # датчика 8 нет в архиве
    viewer._update_checkboxes()      # повторная отрисовка списка
    viewer._sensor_click(2)          # датчик 2 есть
    viewer._sensor_click(8)          # снова отсутствующий
    viewer._update_checkboxes()

    assert viewer._iso_for(archive['label']) is None
    assert viewer._sensor_zone(archive, 8) is None
    assert not any(key[1] == 8 for key in viewer.archive_iso)
    assert 'нет данных' in viewer._archive_display_label(archive)
    # В колонке датчика 8 — «·», в колонке мм/с — «—», а не «A» и «0.0»
    x8 = 0.47 + (8 - 1) * 0.024
    zone8 = [t for t in viewer.check_axes.texts
             if abs(t.get_position()[0] - x8) < 1e-6]
    assert zone8 and all(t.get_text() == '·' for t in zone8)
    levels = [t for t in viewer.check_axes.texts
              if abs(t.get_position()[0] - 0.945) < 1e-6]
    assert levels and all(t.get_text() == '—' for t in levels)


def test_sensor_buttons_neutral_in_3d(viewer, sample_zip):
    """В 3D кнопки датчиков нейтральные, полос зон нет."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    assert viewer.analysis_mode == '3D'
    assert viewer.buttons[1].color == main.UI['btn_ghost']   # выбранный датчик 2
    assert viewer.buttons[0].color == main.UI['btn']
    assert all(not strip.get_visible()
               for strip in viewer.sensor_zone_strips.values())


def test_sensor_zone_strips_in_2d(viewer, sample_zip):
    """В 2D под кнопками датчиков — полосы зон ISO."""
    from matplotlib import colors as mcolors

    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer._mode_click(None)
    assert viewer.analysis_mode == '2D'

    strips = viewer.sensor_zone_strips
    assert len(strips) == 8
    assert all(strip.get_visible() for strip in strips.values())
    allowed = {mcolors.to_rgb(color) for color in main.ZONE_COLORS.values()}
    for strip in strips.values():
        assert tuple(strip.get_facecolor()[:3]) in allowed


def test_background_parsing(viewer, sample_zip):
    viewer._start_parsing([str(sample_zip)])

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.005)
    assert viewer._parse_finished is True

    # Финализация выполняется колбэком таймера в главном потоке
    assert viewer._parse_timer.callbacks
    assert viewer._parse_timer.callbacks[0]() is False

    assert viewer.is_loading is False
    assert len(viewer.archives) == 1
    assert viewer.select_btn.label.get_text() == 'Выбрать архивы'


def test_parsing_blocks_main_buttons(viewer, sample_zip):
    """Пока идёт разбор, кнопки главного окна отключены, прогресс учитывается."""
    viewer._start_parsing([str(sample_zip)])
    assert viewer.select_btn.eventson is False
    assert viewer.buttons[0].eventson is False
    assert viewer.clear_btn.eventson is False
    assert viewer._progress_total == 1
    # В безголовом Agg Tk-окно прогресса не создаётся
    assert viewer._progress_window is None

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.005)
    viewer._parse_timer.callbacks[0]()

    assert viewer.select_btn.eventson is True
    assert viewer.buttons[0].eventson is True
    assert viewer._progress_done == 1
    assert viewer._progress_window is None


def test_progress_bar_fills(viewer, sample_zip):
    """Счётчик прогресса соответствует доле разобранных файлов."""
    viewer._start_parsing([str(sample_zip)] * 4)
    viewer._update_progress(2, 4)
    assert viewer._progress_done == 2
    assert viewer._progress_total == 4

    viewer._update_progress(4, 4)
    assert viewer._progress_done == 4
    assert viewer._progress_total == 4

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.005)
    viewer._parse_timer.callbacks[0]()


def test_parsing_cancel_keeps_list_empty(viewer, sample_zip):
    """Отмена разбора: список пуст, выбор архивов доступен снова."""
    viewer._start_parsing([str(sample_zip)] * 10)
    viewer._cancel_parsing()
    assert viewer._parse_cancel is True

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.005)
    assert viewer._parse_timer.callbacks[0]() is False

    assert viewer.archives == []
    assert viewer.is_loading is False
    assert viewer.select_btn.eventson is True
    assert viewer.select_btn.label.get_text() == 'Выбрать архивы'


def test_parse_progress_log_contains_result(viewer, sample_zip):
    """Журнал прогресса: ✓ разобранный архив и строка SQLite (+1/дубль)."""
    viewer._start_parsing([str(sample_zip)])

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.005)
    viewer._parse_timer.callbacks[0]()

    assert any(line.startswith('✓') for line in viewer._progress_log)
    assert any(line.startswith('SQLite:') for line in viewer._progress_log)
    assert viewer._progress_done == 1
