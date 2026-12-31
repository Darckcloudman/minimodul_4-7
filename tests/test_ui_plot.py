# -*- coding: utf-8 -*-
"""Smoke-тесты UI: пороги ISO, шкалы, каналы, огибающая, кепстр, ШИМ."""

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
