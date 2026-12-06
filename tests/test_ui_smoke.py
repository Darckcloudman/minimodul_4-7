# -*- coding: utf-8 -*-
"""Smoke-тесты UI: окно, режимы, чек-боксы, кэш, фоновый парсинг."""

import time

import numpy as np
import pytest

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

    assert main.APP_TITLE == 'KUBATRON v1.8.0'
    assert 'KUBATRON' in viewer.fig._suptitle.get_text()
    assert viewer.empty_text is not None
    # Кнопки отображения: Y (g/мм/с), dB, Hz, Снимок
    assert viewer.y_btn.label.get_text() == 'g'
    assert viewer.db_btn is not None
    assert viewer.freq_btn is not None
    assert viewer.snapshot_btn is not None
    assert viewer.gauge_ax is not None
    assert viewer.legend_ax is not None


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
    """В режиме мм/с появляются линии порогов и заливка зон."""
    _plot_2d(viewer, sample_zip)
    assert viewer.y_mode == 'accel'
    assert viewer.threshold_lines == []
    assert viewer.zone_spans == []

    viewer._y_mode_click(None)

    assert viewer.y_mode == 'velocity'
    assert viewer.y_btn.label.get_text() == 'мм/с'
    assert len(viewer.threshold_lines) == 3
    assert len(viewer.zone_spans) == 4
    assert 'Velocity' in viewer.ax.get_ylabel()

    viewer._y_mode_click(None)
    assert viewer.y_mode == 'accel'
    assert viewer.threshold_lines == []
    assert 'Acceleration (g)' == viewer.ax.get_ylabel()


def test_iso_gauge_shows_level_and_margin(viewer, sample_zip):
    """Индикатор показывает уровень, зону и запас до D."""
    _plot_2d(viewer, sample_zip)

    level = viewer._current_iso_level()
    assert level is not None
    # Синтетика: 1 м/с² @ 50 Гц -> ~2.25 мм/с -> зона A
    assert 0.1 < level < 2.3
    title = viewer.gauge_ax.get_title()
    assert 'мм/с' in title
    assert 'зона A' in title
    assert 'до D' in title


def test_iso_gauge_empty_state(viewer):
    """Без данных индикатор не падает и пишет «нет данных»."""
    assert viewer._current_iso_level() is None
    assert 'нет данных' in viewer.gauge_ax.get_title()


def test_db_scale(viewer, sample_zip):
    """Логарифмическая шкала: 0 dB = 1 mg."""
    _plot_2d(viewer, sample_zip)
    assert not viewer.db_scale

    viewer._db_click(None)

    assert viewer.db_scale is True
    assert 'dB' in viewer.ax.get_ylabel()
    y0, y1 = viewer.ax.get_ylim()
    assert y1 - y0 == pytest.approx(100.0, abs=1e-6)

    viewer._db_click(None)
    assert viewer.db_scale is False
    assert 'Acceleration (g)' == viewer.ax.get_ylabel()


def test_char_freq_lines(viewer, sample_zip):
    """Линии характерных частот: 100 Гц, GMF3, 2xGMF3."""
    _plot_2d(viewer, sample_zip)
    assert viewer.char_lines == []

    viewer._char_freq_click(None)

    assert viewer.show_char_freqs is True
    assert len(viewer.char_lines) == 3
    xdata = sorted(line.get_xdata()[0] for line in viewer.char_lines)
    assert xdata == [100.0, 541.0, 1082.0]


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
    """PNG сохраняется только по кнопке «Снимок»."""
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
    assert viewer.channel_buttons['HIGH'].color == '#00897B'
    assert viewer.channel_buttons['FILTER'].color == '#455A64'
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
    return [{'label': f'{i:02d}.10.2025 (WTG35) 1120rpm/3416kW #{36100 + i}'}
            for i in range(1, n + 1)]


def test_archive_panel_scroll(viewer):
    """Окно списка — 7 строк, прокрутка с клампингом."""
    viewer.archives = _fake_archives(8)
    viewer._update_checkboxes()
    assert viewer.check_axes.get_title() == 'Архивов: 8 · 1-7'

    viewer._scroll_archives(1)
    assert viewer.archive_scroll == 1
    assert viewer.check_axes.get_title() == 'Архивов: 8 · 2-8'

    viewer._scroll_archives(5)
    assert viewer.archive_scroll == 1

    viewer._scroll_archives(-9)
    assert viewer.archive_scroll == 0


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
