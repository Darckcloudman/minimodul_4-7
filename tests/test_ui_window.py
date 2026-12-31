# -*- coding: utf-8 -*-
"""Smoke-тесты UI: пустое окно, кнопки, рамки, чекбоксы."""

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
    # Monitor открывается на той же БД, что читает Retrospective
    assert calls[0].get('db_path')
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
