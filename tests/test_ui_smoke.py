# -*- coding: utf-8 -*-
"""Smoke-тесты UI: окно, режимы, чек-боксы, кэш, фоновый парсинг."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

import main
from parsers.rd2_parser import MultiSensorRD2Parser
from analysis.sensor_map import sensor_frequencies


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

    assert viewer.mode_2d_btn.label.get_text() == '2D анализ (0/1)'
    assert viewer.mode_3d_btn.label.get_text() == '3D анализ (0/7)'
    assert viewer.process_btn.label.get_text() == 'Обработать (0%)'
    assert viewer.process_btn.hovercolor == main.UI['btn_disabled_hover']
    # Активен режим 3D по умолчанию
    assert viewer.mode_3d_btn.color == main.UI['btn_on']
    assert viewer.mode_2d_btn.color == main.UI['btn']

    # Версия не хардкодится в тесте: её сверяет test_version_consistency.py
    assert main.APP_TITLE == f'{main.APP_NAME} v{main.APP_VERSION}'
    assert viewer.fig._suptitle.get_text() == 'Выберите архивы для анализа'
    assert viewer.empty_text is not None
    # Кнопки отображения: Y (g/мм/с), dB, Hz, Огиб., Retrospective
    assert viewer.y_btn.label.get_text() == 'g'
    assert viewer.db_btn is not None
    assert viewer.freq_btn is not None
    assert viewer.env_btn.label.get_text() == 'Огиб.'
    assert viewer.env_btn.color == main.UI['btn_ghost']
    assert viewer.retrospective_btn is not None
    assert viewer.retrospective_btn.label.get_text() == 'Retrospective'
    assert viewer.monitor_btn is not None
    assert viewer.monitor_btn.label.get_text() == 'Monitor'
    assert viewer.gauge_ax is not None
    assert viewer.legend_ax is not None


def test_hidden_tools_default_hidden(viewer):
    """Огиб., Кепстр, Заключение и прогноз скрыты до Ctrl+Alt+Shift+Home."""
    assert viewer._tools_visible is False
    assert len(viewer._hidden_tool_buttons) == 3
    for btn in (viewer.env_btn, viewer.cep_btn, viewer.conclusion_btn):
        assert btn is not None
        assert btn.ax.get_visible() is False
    # Остальные кнопки интерфейса остаются на месте
    assert viewer.y_btn.ax.get_visible() is True
    assert viewer.db_btn.ax.get_visible() is True
    assert viewer.freq_btn.ax.get_visible() is True
    assert viewer.retrospective_btn.ax.get_visible() is True
    assert viewer.select_btn.ax.get_visible() is True
    assert viewer.help_btn.ax.get_visible() is True


def test_hidden_tools_hotkey_tokens(viewer):
    """Комбинация Ctrl+Alt+Shift+Home распознаётся в любом порядке."""
    assert viewer._is_hidden_tools_hotkey('ctrl+alt+shift+home') is True
    assert viewer._is_hidden_tools_hotkey('ctrl+shift+alt+home') is True
    assert viewer._is_hidden_tools_hotkey('alt+ctrl+shift+home') is True
    assert viewer._is_hidden_tools_hotkey('control+alt+shift+home') is True
    assert viewer._is_hidden_tools_hotkey('ctrl+alt+home') is False
    assert viewer._is_hidden_tools_hotkey('shift+home') is False
    assert viewer._is_hidden_tools_hotkey('home') is False
    assert viewer._is_hidden_tools_hotkey('') is False
    assert viewer._is_hidden_tools_hotkey(None) is False


def test_hidden_tools_key_press_toggles(viewer):
    """mpl-событие клавиатуры показывает и снова скрывает инструменты."""
    viewer._on_key_press(SimpleNamespace(key='ctrl+alt+shift+home'))
    assert viewer._tools_visible is True
    for btn in (viewer.env_btn, viewer.cep_btn, viewer.conclusion_btn):
        assert btn.ax.get_visible() is True

    viewer._on_key_press(SimpleNamespace(key='ctrl+alt+shift+home'))
    assert viewer._tools_visible is False
    for btn in (viewer.env_btn, viewer.cep_btn, viewer.conclusion_btn):
        assert btn.ax.get_visible() is False

    # Посторонние комбинации ничего не меняют
    viewer._on_key_press(SimpleNamespace(key='ctrl+alt+home'))
    assert viewer._tools_visible is False


def test_hidden_tools_tk_binding(viewer):
    """В TkAgg горячая клавиша вешается через bind_all на виджет окна."""
    bound = {}

    class FakeWidget:
        def bind_all(self, sequence, callback):
            bound[sequence] = callback

    viewer._hotkey_bound = False
    viewer.fig.canvas.get_tk_widget = lambda: FakeWidget()
    viewer._bind_hidden_tools_hotkey()

    assert viewer._hotkey_bound is True
    assert '<Control-Alt-Shift-Home>' in bound
    assert '<Control-Alt-Shift-KP_Home>' in bound
    # Tk-обработчик переключает видимость; mpl-дубль не срабатывает
    bound['<Control-Alt-Shift-Home>'](None)
    assert viewer._tools_visible is True
    viewer._on_key_press(SimpleNamespace(key='ctrl+alt+shift+home'))
    assert viewer._tools_visible is True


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


def test_top_buttons_three_equal_width(viewer):
    """Верхняя строка панели: 3 равные по ширине кнопки без наложений."""
    buttons = [viewer.select_btn, viewer.retrospective_btn,
               viewer.monitor_btn]
    assert [b.label.get_text() for b in buttons] == [
        'Выбрать архивы', 'Retrospective', 'Monitor']
    positions = [b.ax.get_position() for b in buttons]
    for pos in positions:
        assert pos.y0 == pytest.approx(positions[0].y0)
        assert pos.height == pytest.approx(positions[0].height)
        assert pos.width == pytest.approx(positions[0].width)
    assert positions[0].x0 == pytest.approx(0.72)
    assert positions[2].x1 == pytest.approx(0.98)
    for left, right in zip(positions, positions[1:]):
        gap = right.x0 - left.x1
        assert 0 < gap < 0.01
    for btn in buttons:
        assert btn.ax.get_visible() is True
        assert btn.eventson is True
    # Кнопка справки выше и не пересекает строку кнопок
    help_pos = viewer.help_btn.ax.get_position()
    assert help_pos.y0 > positions[0].y1


def test_monitor_button_opens_monitor_window(viewer, monkeypatch):
    """Кнопка Monitor открывает окно мониторинга (в фоне загрузки — нет)."""
    import monitor_window

    calls = []
    monkeypatch.setattr(
        monitor_window, 'open_monitor_window',
        lambda **kwargs: calls.append(kwargs))
    viewer._show_monitor()
    assert len(calls) == 1
    assert 'master' in calls[0]
    viewer.is_loading = True
    viewer._show_monitor()
    assert len(calls) == 1
    viewer.is_loading = False


def test_archive_checkboxes_enlarged(viewer):
    """Чекбоксы списка архивов крупнее (~x2), колонки не перекрываются."""
    import main

    viewer.archives = _fake_archives(3)
    viewer._update_checkboxes()
    cb = viewer.check_buttons
    assert cb is not None
    # Прежний маркер при шрифте 6: s = (6/2)^2 = 9 pt^2; теперь >= 36
    old_area = (main.CHECKBOX_FONT_SIZE / 2) ** 2
    assert main.CHECKBOX_MARKER_SIZE >= 4 * old_area
    # matplotlib 3.11 переименовал _checks -> _buttons
    checks = getattr(cb, '_checks', None)
    if checks is None:
        checks = getattr(cb, '_buttons', None)
    assert all(size >= main.CHECKBOX_MARKER_SIZE
               for size in cb._frames.get_sizes())
    assert all(size >= main.CHECKBOX_MARKER_SIZE
               for size in checks.get_sizes())
    assert all(lw >= 1.4 for lw in cb._frames.get_linewidths())
    assert all(lw >= 1.8 for lw in checks.get_linewidths())
    assert cb.labels[0].get_fontsize() == main.CHECKBOX_FONT_SIZE
    # Маркер слева, подпись правее маркера
    offset = cb._frames.get_offsets()[0]
    label_x, _label_y = cb.labels[0].get_position()
    assert 0.01 < offset[0] < label_x < 0.08
    # Строки и колонки зон/номера/мм/с на месте (по 10 текстов на строку
    # плюс подписи CheckButtons)
    assert len(viewer._row_ys) == 3
    assert len(viewer.check_axes.texts) >= 3 * 10
    num_texts = [t for t in viewer.check_axes.texts
                 if t.get_text().startswith('#')]
    # У фейковых архивов без данных датчика уровень — прочерк «—»
    vel_texts = [t for t in viewer.check_axes.texts
                 if t.get_text().endswith('мм/с') or t.get_text() == '—']
    assert len(num_texts) == 3
    assert len(vel_texts) == 3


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


def test_3d_panes_are_white_like_retro(viewer):
    """Грани 3D-куба — как фон графика Retrospective (белые), разметка светло-серая."""
    from matplotlib import colors as mcolors
    import main

    # Грани куба — белые, как фон 2D-графика и графика Retrospective
    assert main.UI['pane'] == '#FFFFFF'
    assert main.UI['pane'] == main.UI['plot_bg']
    pane = viewer.ax.xaxis.pane
    face = pane.get_facecolor()
    assert face[:3] == pytest.approx(mcolors.to_rgb(main.UI['pane']))
    # Подписи осей снаружи куба — светлые (контраст с тёмным фоном окна)
    assert viewer.ax.xaxis.label.get_color() == main.UI['fg']
    # Разметка (сетка и рёбра куба) — светло-серая, не тёмная
    grid_rgb = mcolors.to_rgb(main.UI['pane_grid'])
    assert 0.75 < sum(grid_rgb) / 3.0 < 0.95
    for axis in (viewer.ax.xaxis, viewer.ax.yaxis, viewer.ax.zaxis):
        assert axis.line.get_color() == main.UI['pane_grid']
        assert axis._axinfo['grid']['color'] == main.UI['pane_grid']


def test_archive_list_label_fits_large_font(viewer):
    """Строка списка без rpm/kW и крупнее прежней (шрифт 8)."""
    import main

    archive = {'label': '03.10.2025 (WTG35) 1120rpm/3416kW #36106',
               'time': '00:43:39', 'record_num': '36106'}
    assert viewer._archive_list_label(archive) == '03.10.2025 00:43:39 (WTG35)'
    assert main.CHECKBOX_FONT_SIZE >= 8.0
    assert main.ARCHIVE_ROWS <= 11


def test_hover_colors_follow_state(viewer):
    viewer.selected_indices = set(range(4))
    viewer._update_process_btn()
    viewer._update_mode_btn()
    assert viewer.process_btn.hovercolor == main.UI['btn_on_hover']
    assert viewer.mode_2d_btn.hovercolor == main.UI['btn_hover']   # неактивный режим
    assert viewer.mode_3d_btn.hovercolor == main.UI['btn_on_hover']  # активный режим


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
        time.sleep(0.02)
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
        time.sleep(0.02)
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
        time.sleep(0.02)
    viewer._parse_timer.callbacks[0]()


def test_parsing_cancel_keeps_list_empty(viewer, sample_zip):
    """Отмена разбора: список пуст, выбор архивов доступен снова."""
    viewer._start_parsing([str(sample_zip)] * 10)
    viewer._cancel_parsing()
    assert viewer._parse_cancel is True

    deadline = time.time() + 15
    while not viewer._parse_finished and time.time() < deadline:
        time.sleep(0.02)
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
        time.sleep(0.02)
    viewer._parse_timer.callbacks[0]()

    assert any(line.startswith('✓') for line in viewer._progress_log)
    assert any(line.startswith('SQLite:') for line in viewer._progress_log)
    assert viewer._progress_done == 1


def test_progress_window_widgets():
    """ParseProgressWindow: компактное окно, полоса, счётчик, журнал, «Отмена»."""
    import tkinter as tk
    from progress_window import (
        SCROLL_THUMB,
        SCROLL_W,
        WINDOW_HEIGHT,
        WINDOW_WIDTH,
        ParseProgressWindow,
        detect_log_tag,
    )

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    root.withdraw()
    root.geometry('800x600+100+100')
    root.update_idletasks()
    cancelled = []
    try:
        win = ParseProgressWindow(root, on_cancel=lambda: cancelled.append(True))
        # Окно 392x262: прямоугольная пластина на всё окно, border=0
        assert (WINDOW_WIDTH, WINDOW_HEIGHT) == (392, 262)
        assert win.top.minsize() == (WINDOW_WIDTH, WINDOW_HEIGHT)
        # overrideredirect-окно без owner: topmost держит его над главным
        assert str(win.top.attributes('-topmost')).lower() in ('1', 'true')
        # Окно центрируется относительно главного окна
        x, y = win._placement
        expected_x = root.winfo_rootx() + (root.winfo_width() - WINDOW_WIDTH) // 2
        expected_y = root.winfo_rooty() + (root.winfo_height() - WINDOW_HEIGHT) // 2
        assert abs(x - expected_x) <= 1
        assert abs(y - expected_y) <= 1
        win.set_total(4)
        # Справа в шапке только процент: «0 из 4» уже в заголовке слева
        assert win.count_var.get() == '(0%)'
        win.update_progress(2, 4)
        assert win.count_var.get() == '(50%)'
        assert abs(win.bar_value - 50.0) < 1e-9
        assert '2 из 4' in win.status_var.get()

        win.log('✓ WTG35 #36106', 'ok')
        win.log('RWD → archive.zip')
        win.log('✗ broken.zip: формат не распознан')
        win.log('SQLite: +1 запись #36106 (WTG35)')
        win.log('SQLite: дубль #35453 (WTG30)')
        lines = win.log_lines()
        assert len(lines) == 5
        # Метрики считаются по строкам журнала: Внесено в БД / Дублей / Ошибок / ВЭУ
        assert win._added == 1 and win._skipped == 1 and win._errors == 1
        assert win._last_wtg == 'WTG30'
        # В шапке журнала только число событий (без дубля «2 из 4»)
        assert win.log_meta.cget('text') == '5 событий'
        assert detect_log_tag('✓ ok') == 'ok'
        assert detect_log_tag('RWD → x') == 'rwd'
        assert detect_log_tag('✗ err') == 'error'
        assert detect_log_tag('SQLite: дубль') == 'sqlite'

        # Кнопка «Отмена» перенесена в нижнюю часть окна (под журнал),
        # журнал заканчивается выше кнопки
        place = win.cancel_btn.place_info()
        btn_y = int(place['y'])
        btn_h = int(place['height'])
        assert btn_y + btn_h <= WINDOW_HEIGHT
        assert btn_y >= WINDOW_HEIGHT - 40
        assert btn_y > win._log_frame.winfo_y() + win._log_frame.winfo_height()
        # Скроллбар журнала — серый ползунок и стрелки ▲/▼ в палитре
        # главного окна, ширина 10 px
        assert SCROLL_THUMB == '#71838F'
        assert SCROLL_W == 10
        assert str(win._log_scroll.cget('width')) == str(SCROLL_W)
        # Скруглённая кнопка в стиле «Удалить» (картинки состояний, если PIL)
        if win._btn_photos:
            assert set(win._btn_photos) >= {'normal', 'hover', 'disabled'}

        win.cancel_btn.invoke()
        assert cancelled == [True]
        assert win.cancelled is True
        assert 'отмена' in win.status_var.get()
        assert win.log_lines()[-1].startswith('■ Отмена')
        win.close()
        assert win.closed is True
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_progress_window_gray_palette():
    """Окно прогресса — в тёмно-серой палитре главного окна, без «радуги»."""
    import progress_window as pw

    assert pw.BG == '#3C4043'
    assert pw.PANEL_BG == '#2F3337'
    assert pw.FG == '#ECEFF1'
    # Кнопка «Отмена» — красная #B5544A, при наведении светлее
    assert pw.CANCEL_BG == '#B5544A'
    assert pw.CANCEL_HOVER == '#C6685D'
    assert pw.BAR_TRACK == '#262A2D'
    # Перелив полосы — бирюзовый/голубой, без фиолетово-малинового Aurora
    colors = [c.lower() for _, c in pw._AURORA_STOPS]
    assert '#7A5CFF'.lower() not in colors
    assert '#C45CE8'.lower() not in colors
    assert '#00897b' in colors
    assert pw.SCROLL_THUMB == '#71838F'


def test_progress_cancel_button_no_rounding():
    """Кнопка «Отмена» — прямоугольная, без скруглений и рамки (border 0)."""
    import progress_window as pw

    assert pw.CANCEL_RADIUS == 0
    # Картинка кнопки без скруглений: угловой пиксель залит цветом кнопки
    image = pw._build_rounded_image(pw._BTN_W, pw._BTN_H, pw.CANCEL_BG,
                                    pw.CANCEL_RADIUS, pw.BG)
    assert image.getpixel((0, 0)) == pw._hex_rgb(pw.CANCEL_BG)
    assert image.getpixel((pw._BTN_W - 1, pw._BTN_H - 1)) == pw._hex_rgb(
        pw.CANCEL_BG)


def test_progress_cancel_button_tk_borderless():
    """Tk-кнопка «Отмена»: bd=0, highlightthickness=0, без скруглений."""
    import tkinter as tk
    import progress_window as pw

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    try:
        win = pw.ParseProgressWindow(root)
        try:
            assert int(win.cancel_btn.cget('bd')) == 0
            assert int(win.cancel_btn.cget('highlightthickness')) == 0
            assert win.cancel_btn.cget('relief') == tk.FLAT
            assert pw.CANCEL_RADIUS == 0
            if win._btn_photos:
                assert set(win._btn_photos) >= {'normal', 'hover', 'disabled'}
        finally:
            win.close()
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_progress_window_reopens_each_load(viewer, monkeypatch):
    """Окно прогресса создаётся заново при каждой новой загрузке архивов."""
    import main

    created = []

    class _FakeProgressWindow:
        def __init__(self, master, on_cancel=None):
            self.master = master
            self.on_cancel = on_cancel
            self.total = None
            self.closed = False
            created.append(self)

        def set_total(self, total):
            self.total = total

        def close(self):
            self.closed = True

    monkeypatch.setattr(main, 'ParseProgressWindow', _FakeProgressWindow)
    monkeypatch.setattr(viewer, '_progress_master', lambda: object())

    viewer._show_progress(3)
    viewer._show_progress(5)
    assert len(created) == 2
    assert created[0].closed is True
    assert created[1].closed is False
    assert created[1].total == 5
    assert viewer._progress_window is created[1]
    viewer._hide_progress()
    assert created[1].closed is True
    assert viewer._progress_window is None


def test_save_last_dir_keeps_retro_settings(viewer, tmp_path, monkeypatch):
    """main._save_last_dir не затирает ключи retro_* в общем JSON настроек."""
    import json
    import main

    settings = tmp_path / '.kubatron_settings.json'
    settings.write_text(json.dumps({'retro_order': True, 'retro_highlight': False}),
                        encoding='utf-8')
    monkeypatch.setattr(main, 'SETTINGS_PATH', settings)
    viewer._save_last_dir('D:/archives')

    data = json.loads(settings.read_text(encoding='utf-8'))
    assert data['last_dir'] == 'D:/archives'
    assert data['retro_order'] is True
    assert data['retro_highlight'] is False


def test_store_report_text(viewer):
    """Строки журнала SQLite: +1 запись, дубль, ошибка."""
    assert viewer._store_report_text({
        'inserted': True, 'record_number': '36106', 'wtg_id': 'WTG35',
    }) == 'SQLite: +1 запись #36106 (WTG35)'
    assert viewer._store_report_text({
        'inserted': False, 'record_number': '36106', 'wtg_id': 'WTG35',
    }) == 'SQLite: дубль #36106 (WTG35)'
    assert viewer._store_report_text({'error': 'disk full'}) == '✗ SQLite: disk full'


def test_build_archive_label(viewer, sample_zip):
    archive = _add_archive(viewer, sample_zip)
    assert archive['label'] == '03.10.2025 (WTG35) 1120rpm/3416kW #36106'
    assert archive['time'] == '00:43:39'
    assert archive['wtg'] == 'WTG35'
    assert archive['record_num'] == '36106'


# ─── Блок 1: пороги ISO, индикатор запаса, ось Y ───

def _plot_2d(viewer, sample_zip):
    """Подготовить 2D-график по одной записи."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer._mode_click(None)
    assert viewer.analysis_mode == '2D'
    assert viewer.load_spectra(2, 'HIGH') is True
    viewer._has_data = True
    viewer.plot_cascade('2D test')


def test_y_mode_adds_iso_thresholds(viewer, sample_zip):
    """В 2D по умолчанию мм/с: есть пороги и заливка зон; переключение — g ⇄ мм/с."""
    # При переходе в 2D включается мм/с и Hz, логарифм dB выключается
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer.y_mode = 'accel'
    viewer.db_scale = True
    viewer.show_char_freqs = False
    viewer._set_mode('2D')
    assert viewer.analysis_mode == '2D'
    assert viewer.y_mode == 'velocity'
    assert viewer.db_scale is False
    assert viewer.show_char_freqs is True
    assert viewer.y_btn.label.get_text() == 'мм/с'
    assert viewer.db_btn.color == main.UI['btn']
    assert viewer.freq_btn.color == main.UI['btn_on']

    # Возвращаемся в 3D и снова в 2D — стартовая конфигурация та же
    viewer._set_mode('3D')
    _plot_2d(viewer, sample_zip)
    assert viewer.y_mode == 'velocity'
    assert viewer.y_btn.label.get_text() == 'мм/с'
    assert len(viewer.threshold_lines) == 3
    assert len(viewer.zone_spans) == 4
    assert 'Velocity' in viewer.ax.get_ylabel()

    viewer._y_mode_click(None)
    assert viewer.y_mode == 'accel'
    assert viewer.threshold_lines == []
    assert viewer.zone_spans == []
    assert 'Acceleration (g)' == viewer.ax.get_ylabel()

    viewer._y_mode_click(None)
    assert viewer.y_mode == 'velocity'
    assert viewer.y_btn.label.get_text() == 'мм/с'
    assert len(viewer.threshold_lines) == 3


def test_iso_gauge_shows_level_and_margin(viewer, sample_zip):
    """Индикатор показывает уровень, зону и запас до D в разах."""
    _plot_2d(viewer, sample_zip)

    level = viewer._current_iso_level()
    assert level is not None
    # Синтетика: 1 м/с² @ 50 Гц -> ~2.25 мм/с -> зона A
    assert 0.1 < level < 2.3
    title = viewer.gauge_ax.get_title()
    assert 'мм/с' in title
    assert 'зона A' in title
    assert 'запас до D' in title
    assert '×' in title


def test_iso_gauge_empty_state(viewer):
    """Без данных индикатор не падает и пишет «нет данных»."""
    assert viewer._current_iso_level() is None
    assert 'нет данных' in viewer.gauge_ax.get_title()


def test_db_scale(viewer, sample_zip):
    """Логарифмическая шкала: 0 dB = 1e-3 мм/с (мм/с) и 1 mg (g)."""
    _plot_2d(viewer, sample_zip)
    assert viewer.y_mode == 'velocity'
    assert not viewer.db_scale

    viewer._db_click(None)
    assert viewer.db_scale is True
    assert 'dB' in viewer.ax.get_ylabel()
    y0, y1 = viewer.ax.get_ylim()
    assert y1 - y0 == pytest.approx(100.0, abs=1e-6)
    viewer._db_click(None)
    assert viewer.db_scale is False
    assert 'Velocity (mm/s)' == viewer.ax.get_ylabel()

    # Переключаем ось Y в g — логарифмическая шкала относительно 1 mg
    viewer._y_mode_click(None)
    assert viewer.y_mode == 'accel'
    viewer._db_click(None)
    assert viewer.db_scale is True
    assert 'dB' in viewer.ax.get_ylabel()
    y0, y1 = viewer.ax.get_ylim()
    assert y1 - y0 == pytest.approx(100.0, abs=1e-6)
    viewer._db_click(None)
    assert viewer.db_scale is False
    assert 'Acceleration (g)' == viewer.ax.get_ylabel()


def test_char_freq_lines(viewer, sample_zip):
    """Линии частот включены в 2D, привязаны к датчику и семействам."""
    _plot_2d(viewer, sample_zip)
    assert viewer.show_char_freqs is True
    assert viewer.char_lines

    rpm = viewer.current_rpm or 1125.0
    x_lo, x_hi = viewer.ax.get_xlim()
    expected = sorted(e['freq'] for e in sensor_frequencies(2, rpm)
                      if x_lo <= e['freq'] <= x_hi)
    xdata = sorted(line.get_xdata()[0] for line in viewer.char_lines)
    assert xdata == pytest.approx(expected)
    assert len(viewer.char_bands) == len(viewer.char_lines)

    # Выключение GMF1 убирает линию 900 Гц
    viewer.freq_family_state['GMF1'] = False
    viewer._draw_lines()
    viewer._setup_axes()
    xdata = [line.get_xdata()[0] for line in viewer.char_lines]
    assert all(abs(x - 900.0 * rpm / 1125.0) > 1.0 for x in xdata)
    viewer.freq_family_state['GMF1'] = True

    # Датчик 4 — быстроходный вал: GMF3 есть, GMF1 нет
    viewer.current_sensor = 4
    viewer._rebuild_freq_checks()
    viewer._draw_lines()
    xdata4 = [line.get_xdata()[0] for line in viewer.char_lines]
    assert min(abs(x - 543.75 * rpm / 1125.0) for x in xdata4) < 1e-6
    assert all(abs(x - 900.0 * rpm / 1125.0) > 1.0 for x in xdata4)


def test_freq_checks_only_2d(viewer, sample_zip):
    """Чекбоксы семейств частот созданы и видны только в 2D."""
    _plot_2d(viewer, sample_zip)
    assert viewer.freq_check_axes
    assert all(ax.get_visible() for ax in viewer.freq_check_axes)
    labels = set()
    for chk in viewer.freq_check_widgets:
        labels.update(t.get_text() for t in chk.labels)
    assert {'GMF1', 'BPFO', 'BPFI', '1X/2X'} <= labels

    viewer._set_mode('3D')
    assert all(not ax.get_visible() for ax in viewer.freq_check_axes)


def test_freq_checks_enlarged(viewer, sample_zip):
    """Чекбоксы «Частоты (2D)» крупные: шрифт и маркеры как в списке архивов."""
    import main

    _plot_2d(viewer, sample_zip)
    assert viewer.freq_check_widgets
    for chk in viewer.freq_check_widgets:
        assert chk.labels
        assert all(lbl.get_fontsize() >= main.FREQ_CHECK_FONT_SIZE
                   for lbl in chk.labels)
        frames = getattr(chk, '_frames', None)
        assert frames is not None
        assert frames.get_sizes()[0] >= main.FREQ_CHECK_MARKER_SIZE
    assert viewer.freq_checks_title is not None
    assert viewer.freq_checks_title.get_fontsize() >= 9


def test_freq_checks_hidden_in_3d_with_artists(viewer, sample_zip):
    """В 3D скрыты не только оси чекбоксов частот, но и маркеры/подписи."""
    _plot_2d(viewer, sample_zip)
    viewer._set_mode('3D')

    assert all(not ax.get_visible() for ax in viewer.freq_check_axes)
    for chk in viewer.freq_check_widgets:
        assert all(not lbl.get_visible() for lbl in chk.labels)
        assert not getattr(chk, '_frames').get_visible()
        # matplotlib 3.10 хранит маркеры в _checks, 3.11 — в _buttons
        checks = getattr(chk, '_checks', None)
        if checks is None:
            checks = getattr(chk, '_buttons', None)
        assert checks is not None
        assert not checks.get_visible()

    # Возврат в 2D (одна выбранная запись) — чекбоксы снова видны
    viewer._set_mode('2D')
    assert all(ax.get_visible() for ax in viewer.freq_check_axes)
    for chk in viewer.freq_check_widgets:
        assert all(lbl.get_visible() for lbl in chk.labels)


def test_char_freq_labels_at_top(viewer, sample_zip):
    """Подписи характерных частот — в верхней части 2D-графика, поверх спектра."""
    _plot_2d(viewer, sample_zip)
    labels = [t for t in viewer.ax.texts
              if t.get_rotation() == 90 and t.get_text().strip()]
    assert labels
    assert all(t.get_position()[1] >= 0.35 for t in labels)
    assert max(t.get_position()[1] for t in labels) >= 0.9
    assert all(t.get_zorder() >= 5 for t in labels)


def test_iso_gauge_labels_clear_of_bar(viewer, sample_zip):
    """Подписи порогов ISO — крупные и расположены ниже цветной полосы."""
    _plot_2d(viewer, sample_zip)
    texts = [t for t in viewer.gauge_ax.texts
             if t.get_text() in ('2.3', '4.5', '7.8')]
    assert len(texts) == 3
    for t in texts:
        assert t.get_fontsize() >= 8
        assert t.get_position()[1] < 0.5
    bars = [p for p in viewer.gauge_ax.patches if p.get_y() > 0.4]
    assert bars
    bar_bottom = min(p.get_y() for p in bars)
    assert bar_bottom > max(t.get_position()[1] for t in texts) + 0.15


def test_envelope_toggle(viewer, sample_zip):
    """Кнопка «Огиб.»: демодуляция 5–10 кГц, пик BPFO и линии модели M2."""
    _plot_2d(viewer, sample_zip)
    fs, n = 25600.0, 65536
    t = np.arange(n, dtype=float) / fs
    values = (1.0 + 0.6 * np.sin(2 * np.pi * 130.6 * t)) * np.sin(2 * np.pi * 8000.0 * t)
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (values, fs)
    viewer.current_sensor = 4

    viewer._envelope_click(None)

    assert viewer.show_envelope is True
    assert viewer.env_btn.color == main.UI['btn_on']
    assert viewer.envelope_band == (5000.0, 10000.0)
    assert label in viewer.envelope_data
    freq, amp = viewer.envelope_data[label]
    peak = float(freq[int(np.argmax(amp))])
    assert peak == pytest.approx(130.6, abs=1.5)
    assert viewer.ax.get_xlabel() == 'Envelope frequency (Hz)'
    assert 'Envelope' in viewer.ax.get_ylabel()
    assert viewer.ax.get_xlim() == pytest.approx((0.0, 500.0))
    # Линии BPFO/BPFI и гармоник из FrequencyModel
    rpm = viewer.current_rpm or 1125.0
    xdata = sorted(float(line.get_xdata()[0]) for line in viewer.char_lines)
    bpfo = 130.6 * rpm / 1125.0
    bpfi = 206.9 * rpm / 1125.0
    assert any(abs(x - bpfo) < 1.0 for x in xdata)
    assert any(abs(x - bpfi) < 1.0 for x in xdata)
    # Чекбоксы семейств в огибающей скрыты
    assert all(not ax.get_visible() for ax in viewer.freq_check_axes)

    viewer._envelope_click(None)
    assert viewer.show_envelope is False
    assert viewer.env_btn.color == main.UI['btn_ghost']
    assert viewer.ax.get_xlabel() == 'Frequency (Hz)'
    assert all(ax.get_visible() for ax in viewer.freq_check_axes)


def test_envelope_requires_2d(viewer, sample_zip):
    _plot_2d(viewer, sample_zip)
    viewer.analysis_mode = '3D'
    viewer._envelope_click(None)
    assert viewer.show_envelope is False


def test_envelope_disabled_on_3d_switch(viewer, sample_zip):
    _plot_2d(viewer, sample_zip)
    viewer.show_envelope = True
    viewer.envelope_data = {'x': (np.array([1.0]), np.array([1.0]))}
    viewer.selected_indices = set(range(4))
    viewer._set_mode('3D')
    assert viewer.show_envelope is False
    assert viewer.envelope_data == {}


def test_cepstrum_toggle(viewer, sample_zip):
    """Кнопка «Кепстр»: пик периода BPFO и линии 1/BPFO, 1/BPFI, GMF3."""
    _plot_2d(viewer, sample_zip)
    fs, n = 25600.0, 65536
    values = np.zeros(n)
    period = int(round(fs / 130.6))  # 196 отсчётов ≈ 7.66 мс
    values[::period] = 1.0
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (values, fs)
    viewer.current_sensor = 4

    viewer._cepstrum_click(None)

    assert viewer.show_cepstrum is True
    assert viewer.cep_btn.color == main.UI['btn_on']
    assert label in viewer.cepstrum_data
    quef, amp = viewer.cepstrum_data[label]
    peak_ms = float(quef[int(np.argmax(amp))])
    assert peak_ms == pytest.approx(1000.0 / 130.6, abs=0.15)
    assert viewer.ax.get_xlabel() == 'Quefrency (ms)'
    assert viewer.ax.get_xlim() == pytest.approx((0.0, 50.0))
    assert all(not ax.get_visible() for ax in viewer.freq_check_axes)

    # Линии периодов из модели M2: 1/BPFO, 1/BPFI, 1/GMF3
    rpm = viewer.current_rpm or 1125.0
    xdata = sorted(float(line.get_xdata()[0]) for line in viewer.char_lines)
    for f_hz in (130.6 * rpm / 1125.0, 206.9 * rpm / 1125.0, 543.75 * rpm / 1125.0):
        assert any(abs(x - 1000.0 / f_hz) < 0.2 for x in xdata)

    viewer._cepstrum_click(None)
    assert viewer.show_cepstrum is False
    assert viewer.cep_btn.color == main.UI['btn_ghost']
    assert viewer.ax.get_xlabel() == 'Frequency (Hz)'
    assert all(ax.get_visible() for ax in viewer.freq_check_axes)


def test_cepstrum_requires_2d(viewer, sample_zip):
    _plot_2d(viewer, sample_zip)
    viewer.analysis_mode = '3D'
    viewer._cepstrum_click(None)
    assert viewer.show_cepstrum is False


def test_cepstrum_disabled_on_3d_switch(viewer, sample_zip):
    _plot_2d(viewer, sample_zip)
    viewer.show_cepstrum = True
    viewer.cepstrum_data = {'x': (np.array([1.0]), np.array([1.0]))}
    viewer.selected_indices = set(range(4))
    viewer._set_mode('3D')
    assert viewer.show_cepstrum is False
    assert viewer.cepstrum_data == {}


def test_cepstrum_blocks_db_and_velocity(viewer, sample_zip):
    """В кепстре dB и мм/с недоступны: амплитуда знакопеременная."""
    _plot_2d(viewer, sample_zip)
    fs, n = 25600.0, 4096
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (np.random.default_rng(0).normal(size=n), fs)
    viewer.current_sensor = 4
    viewer._cepstrum_click(None)
    assert viewer.show_cepstrum is True

    viewer._db_click(None)
    assert viewer.db_scale is False
    viewer._y_mode_click(None)
    assert viewer.y_mode == 'velocity'


def test_cepstrum_and_envelope_mutually_exclusive(viewer, sample_zip):
    """Включение кепстра выключает огибающую и наоборот."""
    _plot_2d(viewer, sample_zip)
    fs, n = 25600.0, 65536
    t = np.arange(n, dtype=float) / fs
    values = (1.0 + 0.6 * np.sin(2 * np.pi * 130.6 * t)) * np.sin(2 * np.pi * 8000.0 * t)
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (values, fs)
    viewer.current_sensor = 4

    viewer._envelope_click(None)
    assert viewer.show_envelope is True
    viewer._cepstrum_click(None)
    assert viewer.show_cepstrum is True
    assert viewer.show_envelope is False

    viewer._envelope_click(None)
    assert viewer.show_envelope is True
    assert viewer.show_cepstrum is False


def test_pwm_note_generator_sensors(viewer, sample_zip):
    """Строка ШИМ: видна / частично / не видна в зависимости от Fs."""
    _plot_2d(viewer, sample_zip)
    label = next(iter(viewer.spectra_data))
    viewer.current_sensor = 7

    viewer.raw_values[label] = (np.zeros(4096), 25600.0)
    viewer._update_pwm_note()
    assert 'видна целиком' in viewer.pwm_note.get_text()
    assert viewer.pwm_note.get_color() == main.STATUS_COLORS['ok']

    viewer.raw_values[label] = (np.zeros(5120), 5120.0)
    viewer._update_pwm_note()
    assert 'частично 28' in viewer.pwm_note.get_text()
    assert viewer.pwm_note.get_color() == main.STATUS_COLORS['warn']

    viewer.raw_values[label] = (np.zeros(2560), 2560.0)
    viewer._update_pwm_note()
    assert 'не видна' in viewer.pwm_note.get_text()
    assert viewer.pwm_note.get_color() == main.STATUS_COLORS['err']

    # Не генератор — строка скрыта
    viewer.current_sensor = 2
    viewer._update_pwm_note()
    assert viewer.pwm_note.get_text() == ''


def test_hf_badge_in_regular_2d(viewer, sample_zip):
    """Рост HF/ref в обычном 2D даёт плашку с подсказкой включить «Огиб.»."""
    _plot_2d(viewer, sample_zip)
    fs, n = 25600.0, 65536
    t = np.arange(n, dtype=float) / fs
    values = 0.01 * np.sin(2 * np.pi * 50.0 * t) + np.sin(2 * np.pi * 8000.0 * t)
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (values, fs)
    viewer._hf_cache.clear()
    viewer.current_sensor = 4

    viewer.plot_cascade('2D HF')

    texts = [t.get_text() for t in viewer.ax.texts]
    assert any('HF/ref' in s and 'Огиб.' in s for s in texts)

    # Датчик 2 (не ВЧ) — плашки нет
    viewer.current_sensor = 2
    viewer.plot_cascade('2D no HF')
    texts = [t.get_text() for t in viewer.ax.texts]
    assert not any('HF/ref' in s for s in texts)


def test_hss_assumption_badge(viewer, sample_zip):
    """Для датчиков 7/8 в огибающей — плашка о допущении HSS."""
    _plot_2d(viewer, sample_zip)
    fs, n = 25600.0, 65536
    t = np.arange(n, dtype=float) / fs
    values = (1.0 + 0.6 * np.sin(2 * np.pi * 130.6 * t)) * np.sin(2 * np.pi * 8000.0 * t)
    label = next(iter(viewer.spectra_data))
    viewer.raw_values[label] = (values, fs)

    viewer.current_sensor = 7
    viewer._envelope_click(None)
    texts = [t.get_text() for t in viewer.ax.texts]
    assert any('допущение' in s and 'HSS' in s for s in texts)

    # Датчик 4 — геометрия подтверждена, плашки допущения нет
    viewer._set_envelope_off()
    viewer.current_sensor = 4
    viewer._envelope_click(None)
    texts = [t.get_text() for t in viewer.ax.texts]
    assert not any('допущение' in s for s in texts)


def test_auto_ylim_clips_single_outlier(viewer):
    """Одиночный выброс (x20 над полом) не сжимает шумовую дорожку."""
    viewer.analysis_mode = '2D'
    viewer._rebuild_axes('2D')

    freq = np.linspace(0.625, 5120.0, 1001)
    amp = np.concatenate([np.full(1000, 0.01), [1.0]])
    viewer._apply_auto_ylim([amp], [freq])
    top = viewer.ax.get_ylim()[1]
    assert 0 < top < 0.5

    # Много пиков (реальный спектр) — масштаб по максимуму, без обрезки
    amp = np.linspace(0.0, 1.0, 1001) ** 3
    viewer._apply_auto_ylim([amp], [freq])
    assert viewer.ax.get_ylim()[1] == pytest.approx(1.05, rel=0.02)


def test_auto_ylim_velocity_keeps_iso_bounds(viewer):
    """В мм/с ось включает порог D=7.8, а X — полосу ISO с запасом до 2xGMF3."""
    viewer.analysis_mode = '2D'
    viewer._rebuild_axes('2D')
    viewer.y_mode = 'velocity'

    freq = np.linspace(0.625, 5120.0, 1001)
    viewer._apply_auto_ylim([np.full(1001, 0.01)], [freq])

    assert viewer.ax.get_ylim()[1] >= 7.8
    assert viewer.ax.get_xlim() == (10.0, 1100.0)


def test_no_autosave_on_plot(viewer, sample_zip, monkeypatch):
    """PNG не сохраняется автоматически при перерисовке графика."""
    import main

    calls = []
    monkeypatch.setattr(main.plt, 'savefig', lambda *a, **k: calls.append(a))
    monkeypatch.setattr(viewer.fig, 'savefig', lambda *a, **k: calls.append(a))

    _plot_2d(viewer, sample_zip)
    assert calls == []

    viewer._save_snapshot(None)
    assert len(calls) == 1


def test_legend_in_right_panel(viewer, sample_zip):
    """Легенда вынесена из области графика в правую панель."""
    _plot_2d(viewer, sample_zip)
    assert viewer.legend is not None
    assert viewer.legend.axes is viewer.legend_ax
    assert viewer.ax.get_legend() is None


# ─── Блок 2: каналы HIGH/FILTER/BOTH, панель архивов, заключение ───

def test_channel_buttons_exist(viewer):
    """Три кнопки каналов; активен HIGH."""
    assert set(viewer.channel_buttons) == {'HIGH', 'FILTER', 'BOTH'}
    assert viewer.channel_mode == 'HIGH'
    assert viewer.channel_buttons['HIGH'].color == main.UI['btn_on']
    assert viewer.channel_buttons['FILTER'].color == main.UI['btn_ghost']
    assert viewer.conclusion_btn is not None


def test_filter_channel_keeps_iso_from_high(viewer, sample_zip):
    """ISO-зона всегда по HIGH: FILTER не меняет уровень."""
    _plot_2d(viewer, sample_zip)
    label = next(iter(viewer.spectra_data))
    level_high = viewer._iso_for(label)[0]

    viewer._channel_click('FILTER')

    assert viewer.channel_mode == 'FILTER'
    assert viewer._channel_label().startswith('FILTER')
    assert label in viewer.spectra_high
    # Даже 10x FILTER не меняет ISO-уровень: он считается по HIGH
    viewer.archive_iso = {}
    viewer.spectra_data = {lbl: [(f, a * 10.0) for f, a in pts]
                           for lbl, pts in viewer.spectra_data.items()}
    viewer._draw_lines()
    assert viewer.iso_levels[label] == pytest.approx(level_high)


def test_both_mode_draws_two_lines(viewer, sample_zip):
    """BOTH: HIGH сплошной + FILTER пунктиром."""
    _plot_2d(viewer, sample_zip)
    viewer._channel_click('BOTH')

    assert viewer.channel_mode == 'BOTH'
    assert len(viewer.lines) == 2
    assert viewer.lines[1].get_linestyle() == '--'
    assert 'HIGH + FILTER' in viewer.fig._suptitle.get_text()


def test_peak_bands_expand_in_filter(viewer):
    """В FILTER/BOTH полоса High-маркеров расширяется до 12800 Гц."""
    assert viewer._peak_bands()[-1] == (500, 5000)
    viewer.channel_mode = 'FILTER'
    assert viewer._peak_bands()[-1] == (500, 12800)
    viewer.channel_mode = 'BOTH'
    assert viewer._peak_bands()[-1] == (500, 12800)
    viewer.channel_mode = 'HIGH'


def _fake_archives(n=8):
    return [{'label': f'{i:02d}.10.2025 (WTG35) 1120rpm/3416kW #{36100 + i}',
             'record_num': str(36100 + i)}
            for i in range(1, n + 1)]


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


class _ScrollEvent:
    def __init__(self, inaxes, button):
        self.inaxes = inaxes
        self.button = button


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


def test_conclusion_text_has_blocks(viewer, sample_zip):
    """Текст заключения содержит все блоки."""
    _plot_2d(viewer, sample_zip)
    text = viewer._build_conclusion_text()
    for block in ('СОСТОЯНИЕ', 'ПРИЗНАКИ В ЗАПИСИ',
                  'ПРЕДПОЛАГАЕМЫЕ НЕИСПРАВНОСТИ', 'ПРОГНОЗ РАЗВИТИЯ',
                  'ОГРАНИЧЕНИЯ'):
        assert block in text
    assert 'HIGH' in text
    assert 'мм/с' in text


def test_export_conclusion_writes_md(viewer, sample_zip, tmp_path, monkeypatch):
    """Экспорт .md пишет Markdown-файл с текстом заключения."""
    import main

    _plot_2d(viewer, sample_zip)
    viewer.last_conclusion = 'ТЕКСТ ЗАКЛЮЧЕНИЯ'
    real_path = main.Path

    class FakePath:
        def __init__(self, *args):
            self._p = real_path(*args)

        @property
        def parent(self):
            return tmp_path

        def __truediv__(self, other):
            return tmp_path / other

    monkeypatch.setattr(main, 'Path', FakePath)
    viewer._export_conclusion()

    files = list(tmp_path.glob('kubatron_conclusion_*.md'))
    assert len(files) == 1
    content = files[0].read_text(encoding='utf-8')
    assert content.startswith('# KUBATRON')
    assert 'ТЕКСТ ЗАКЛЮЧЕНИЯ' in content


# ─── Блок: 3D-тултип, ширина списка, скроллбар со стрелками, верхний ряд ───

def _plot_3d(viewer, sample_zip):
    """Подготовить 3D-каскад по одной записи."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer._set_mode('3D')
    assert viewer.load_spectra(2, 'HIGH') is True
    viewer._has_data = True
    viewer.plot_cascade('3D test')
    viewer.fig.canvas.draw()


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


def _make_archive(viewer, tmp_path, record, sensors=(1, 2, 3, 4, 5, 6, 7, 8)):
    """Разобрать ZIP с заданным номером записи и набором датчиков."""
    from conftest import build_zip

    path = build_zip(tmp_path / f'W1436 WTG35 SMP_20251003_{record}_W.zip',
                     sensors=sensors, filters=('HIGH',), record=record)
    parser = MultiSensorRD2Parser(str(path))
    assert parser.parse() is True
    return viewer._build_archive(str(path), parser)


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


def test_top_row_labels_level_with_buttons(viewer):
    """Надписи Sensor/Bands/Peaks/Y — на уровне кнопок; скрытые кнопки помещаются."""
    buttons = (list(viewer.buttons) + list(viewer.band_buttons)
               + list(viewer.peak_buttons)
               + [viewer.y_btn, viewer.db_btn, viewer.freq_btn,
                  viewer.env_btn, viewer.cep_btn])
    centers = {round(b.ax.get_position().y0
                     + b.ax.get_position().height / 2.0, 6) for b in buttons}
    assert len(centers) == 1
    center_y = centers.pop()

    texts = {t.get_text(): t for t in viewer.fig.texts}
    for name in ('Sensor:', 'Bands:', 'Peaks:', 'Y:'):
        assert texts[name].get_va() == 'center'
        assert texts[name].get_position()[1] == pytest.approx(center_y, abs=1e-3)

    # Ряд вместе со скрытыми «Огиб.» и «Кепстр» умещается до правой панели
    right = max(b.ax.get_position().x1 for b in buttons)
    assert right <= 0.712
    # Кнопки не накладываются друг на друга
    ordered = sorted((b.ax.get_position() for b in buttons),
                     key=lambda p: p.x0)
    for left, nxt in zip(ordered, ordered[1:]):
        assert left.x1 <= nxt.x0 + 1e-9
    # Надписи не заходят на кнопки своего блока
    assert texts['Sensor:'].get_position()[0] < viewer.buttons[0].ax.get_position().x0
    assert texts['Bands:'].get_position()[0] < viewer.band_buttons[0].ax.get_position().x0
    assert texts['Peaks:'].get_position()[0] < viewer.peak_buttons[0].ax.get_position().x0
    assert texts['Y:'].get_position()[0] < viewer.y_btn.ax.get_position().x0
    # «Заключение и прогноз» под списком — та же ширина, что и список
    concl = viewer.conclusion_btn.ax.get_position()
    assert concl.width == pytest.approx(0.26)
    assert concl.y1 < viewer.check_axes.get_position().y0


def test_right_panel_buttons_same_font(viewer):
    """Кнопки правой панели — один размер и начертание шрифта."""
    buttons = [viewer.select_btn, viewer.retrospective_btn,
               viewer.monitor_btn, viewer.mode_2d_btn, viewer.mode_3d_btn,
               viewer.clear_btn, viewer.process_btn, viewer.conclusion_btn,
               viewer.sort_btn, *viewer.channel_buttons.values()]
    sizes = {b.label.get_fontsize() for b in buttons}
    weights = {b.label.get_fontweight() for b in buttons}
    assert len(sizes) == 1
    assert len(weights) == 1
    # Пропорции верхних кнопок не изменились
    top = viewer.select_btn.ax.get_position()
    assert top.width == pytest.approx((0.26 - 2 * 0.004) / 3.0)
    assert viewer.mode_2d_btn.ax.get_position().width == pytest.approx(0.13)
    assert viewer.clear_btn.ax.get_position().width == pytest.approx(0.26)
    # «Очистить список» — красная #B5544A, при наведении светлее
    assert viewer.clear_btn.color == '#B5544A'
    assert viewer.clear_btn.hovercolor == '#C6685D'


# ─── Блок: кнопки навигации (плоские сегменты), рамки, 3D-куб ───

def _all_nav_buttons(viewer):
    return (list(viewer.buttons) + list(viewer.band_buttons)
            + list(viewer.peak_buttons)
            + [viewer.y_btn, viewer.db_btn, viewer.freq_btn,
               viewer.env_btn, viewer.cep_btn, viewer.select_btn,
               viewer.retrospective_btn, viewer.monitor_btn,
               viewer.mode_2d_btn, viewer.mode_3d_btn, viewer.clear_btn,
               viewer.process_btn, viewer.conclusion_btn, viewer.sort_btn,
               viewer.help_btn, *viewer.channel_buttons.values()])


def test_nav_buttons_are_flat_segments(viewer):
    """Кнопки навигации — плоские сегменты без рамки (border 0)."""
    from matplotlib import colors as mcolors
    from matplotlib.widgets import Button as MplButton

    buttons = _all_nav_buttons(viewer)
    assert buttons
    assert all(isinstance(b, MplButton) for b in buttons)
    # Изометрической кнопки и её палитры больше нет — откат к прежним кнопкам
    assert not hasattr(main, 'IsoButton')
    assert main.UI['btn_on'] == '#00897B'
    assert main.UI['btn_on_hover'] == '#4DB6AC'

    btn = viewer.select_btn
    # Фон кнопки — её цвет, рамки нет (border 0), спины скрыты
    assert mcolors.to_rgba(btn.ax.patch.get_facecolor()) == pytest.approx(
        mcolors.to_rgba(btn.color))
    assert btn.ax.patch.get_linewidth() == pytest.approx(0.0)
    edge = btn.ax.patch.get_edgecolor()
    assert edge[3] == pytest.approx(0.0)   # edgecolor 'none' → прозрачная
    for spine in btn.ax.spines.values():
        assert not spine.get_visible()
    # Активная кнопка — btn_on, hover — btn_on_hover
    assert btn.color == main.UI['btn_on']
    assert btn.hovercolor == main.UI['btn_on_hover']


def test_all_buttons_borderless(viewer):
    """Все кнопки главного окна (2D/3D, панель, датчики, Bands/Peaks/Y) — border 0."""
    for btn in _all_nav_buttons(viewer):
        assert btn.ax.patch.get_linewidth() == pytest.approx(0.0), (
            btn.label.get_text())
        assert btn.ax.patch.get_edgecolor()[3] == pytest.approx(0.0), (
            btn.label.get_text())
        for spine in btn.ax.spines.values():
            assert not spine.get_visible()


def test_2d_plot_white_background(viewer, sample_zip):
    """Фон 2D-графика белый (как у куба и Retrospective), подписи читаемы."""
    from matplotlib import colors as mcolors

    _plot_2d(viewer, sample_zip)
    assert viewer.analysis_mode == '2D'
    assert main.UI['plot_bg'] == '#FFFFFF'
    assert main.UI['pane'] == main.UI['plot_bg']       # куб — как фон 2D
    assert mcolors.to_rgb(viewer.ax.get_facecolor()) == pytest.approx(
        mcolors.to_rgb(main.UI['plot_bg']))
    # Подписи осей и тики вынесены за белую область на тёмный фон окна —
    # светлые; сетка светло-серая, рамка серая.
    assert viewer.ax.xaxis.label.get_color() == main.UI['muted']
    assert viewer.ax.yaxis.label.get_color() == main.UI['muted']
    assert all(t.get_color() == main.UI['muted']
               for t in viewer.ax.get_xticklabels())
    for spine in viewer.ax.spines.values():
        assert spine.get_edgecolor()[:3] == pytest.approx(
            mcolors.to_rgb(main.UI['plot_axis']))
    grid_color = main.UI['plot_grid']
    assert mcolors.to_rgb(grid_color) == pytest.approx(
        mcolors.to_rgb(main.UI['pane_grid']))
    # Подписи порогов/зон на белом — тёмные (UI['plot_fg'])
    assert main.UI['plot_fg'] == '#455A64'
    # Фон фигуры и правая панель остаются тёмными
    assert mcolors.to_rgb(viewer.fig.get_facecolor()) == pytest.approx(
        mcolors.to_rgb(main.UI['bg']))
    assert mcolors.to_rgb(viewer.panel_bg.get_facecolor()) == pytest.approx(
        mcolors.to_rgb(main.UI['panel']))


def test_2d_iso_zones_transparent_on_white(viewer, sample_zip):
    """Заливка зон ISO на белом фоне прозрачная (alpha 0.10), подписи тёмные."""
    _plot_2d(viewer, sample_zip)
    viewer.y_mode = 'velocity'
    viewer._draw_iso_zones()
    assert viewer.zone_spans
    for span in viewer.zone_spans:
        assert span.get_alpha() == pytest.approx(0.10)
    labels = [t for t in viewer.ax.texts if t.get_text().startswith('Зона ')]
    assert labels
    for t in labels:
        assert t.get_color() in main.ISO_ZONE_TEXT_COLORS.values()


def test_nav_button_click_calls_callback(viewer):
    """Клик по плоской кнопке вызывает on_clicked (press + release)."""
    # db_btn без данных безопасен: _db_click сразу выходит (не открывает окно)
    btn = viewer.db_btn
    clicked = []
    btn.on_clicked(lambda event: clicked.append(event))
    viewer.fig.canvas.draw()
    pos = btn.ax.get_position()
    fig_w = viewer.fig.get_figwidth() * viewer.fig.dpi
    fig_h = viewer.fig.get_figheight() * viewer.fig.dpi
    cx = (pos.x0 + pos.width / 2.0) * fig_w
    cy = (pos.y0 + pos.height / 2.0) * fig_h
    event = SimpleNamespace(inaxes=btn.ax, x=cx, y=cy, button=1,
                            dblclick=False, canvas=viewer.fig.canvas)

    # Клик: press + release с захватом мыши вызывает on_clicked
    btn._click(event)
    btn._release(event)
    assert len(clicked) == 1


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


def test_legend_and_gauge_frames_light_gray(viewer, sample_zip):
    """Рамки легенды и индикатора ISO — светло-серые, как у списка архивов."""
    from matplotlib import colors as mcolors

    _plot_2d(viewer, sample_zip)
    border = mcolors.to_rgb(main.UI['border'])
    # Рамка поля списка архивов — эталон UI['border']
    for spine in viewer.check_axes.spines.values():
        assert spine.get_edgecolor()[:3] == pytest.approx(border)
    assert sum(border) > 0.9          # светло-серая, не чёрная
    for ax in (viewer.legend_ax, viewer.gauge_ax):
        for spine in ax.spines.values():
            assert spine.get_visible() is True
            assert spine.get_edgecolor()[:3] == pytest.approx(border)


def test_iso_gauge_bottom_frame_compact(viewer):
    """Индикатор ISO: нижняя рамка поджата — нет пустого поля под цифрами."""
    y0, y1 = viewer.gauge_ax.get_ylim()
    assert y0 > 0.0
    assert y0 <= 0.2
    assert viewer.gauge_ax.get_position().height <= 0.09
    texts = [t for t in viewer.gauge_ax.texts
             if t.get_text() in ('2.3', '4.5', '7.8')]
    assert len(texts) == 3
    # Подписи порогов — у нижней кромки поля (в пределах 20% высоты)
    for t in texts:
        assert (t.get_position()[1] - y0) / (y1 - y0) < 0.2
    bars = [p for p in viewer.gauge_ax.patches if p.get_y() > 0.4]
    assert bars
