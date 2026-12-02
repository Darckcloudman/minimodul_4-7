# -*- coding: utf-8 -*-
"""Smoke-тесты UI: окно, режимы, чек-боксы, кэш, фоновый парсинг."""

import time

from parsers.rd2_parser import MultiSensorRD2Parser


def _add_archive(viewer, zip_path):
    """Разобрать ZIP и добавить запись в список архивов приложения."""
    parser = MultiSensorRD2Parser(str(zip_path))
    assert parser.parse() is True
    archive = viewer._build_archive(str(zip_path), parser)
    viewer.archives = [archive]
    viewer.selected_indices = {0}
    viewer.use_archives = True
    return archive


def test_plot_empty_creates_ui(viewer):
    import main

    assert viewer.fig is not None
    assert viewer.ax.name == '3d'
    assert viewer._buttons_created is True
    assert len(viewer.buttons) == 8
    assert len(viewer.band_buttons) == 3
    assert len(viewer.peak_buttons) == 3

    assert viewer.mode_btn.label.get_text() == '2D анализ (0/1)'
    assert viewer.process_btn.label.get_text() == 'Обработать (0%)'
    assert viewer.process_btn.hovercolor == '#8A8A8A'
    assert viewer.mode_btn.hovercolor == '#8A8A8A'

    assert main.APP_TITLE == 'KUBATRON v1.6.1'
    assert 'KUBATRON' in viewer.fig._suptitle.get_text()
    assert viewer.empty_text is not None


def test_hover_colors_follow_state(viewer):
    viewer.selected_indices = set(range(4))
    viewer._update_process_btn()
    viewer._update_mode_btn()
    assert viewer.process_btn.hovercolor == '#8BC34A'
    assert viewer.mode_btn.hovercolor == '#8A8A8A'   # нужна ровно 1 запись

    viewer.selected_indices = {0}
    viewer._update_mode_btn()
    assert viewer.mode_btn.hovercolor == '#8BC34A'


def test_checkboxes_recreated_without_crash(viewer, sample_zip):
    """Регрессия: старый CheckButtons падал на draw_event."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer._update_checkboxes()  # повторное создание не должно падать
    assert viewer.check_buttons is not None
    assert viewer.check_axes.get_title() == 'Архивов: 1'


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


def test_background_parsing(viewer, sample_zip):
    viewer._start_parsing([str(sample_zip)])

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.02)
    assert viewer._parse_finished is True

    # Финализация выполняется колбэком таймера в главном потоке
    assert viewer._parse_timer.callbacks
    assert viewer._parse_timer.callbacks[0]() is False

    assert viewer.is_loading is False
    assert len(viewer.archives) == 1
    assert viewer.select_btn.label.get_text() == 'Выбрать архивы'


def test_build_archive_label(viewer, sample_zip):
    archive = _add_archive(viewer, sample_zip)
    assert archive['label'] == '03.10.2025 (WTG35) 1120rpm/3416kW #36106'
    assert archive['time'] == '00:43:39'
    assert archive['wtg'] == 'WTG35'
    assert archive['record_num'] == '36106'
