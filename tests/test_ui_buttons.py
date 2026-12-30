# -*- coding: utf-8 -*-
"""Единый стиль кнопок KUBATRON: hover-подсветка и эффект нажатия.

Проверяется общий модуль ``ui_buttons``: осветление/затемнение цвета,
``style_flat_button`` для ``tk.Button`` (hover → светлее, press → темнее,
disabled не реагирует), ``set_button_base`` для кнопок со сменой базового
цвета, ``FlatButton`` для matplotlib-кнопок (press-эффект), а также то,
что кнопки окон Retrospective, Monitor, диалога БД и главного окна
используют общий стиль.
"""

import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

import pytest
from matplotlib import colors as mcolors
from matplotlib.backend_bases import MouseEvent
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from ui_buttons import (
    FlatButton,
    darken,
    lighten,
    set_button_base,
    style_flat_button,
)


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    root.withdraw()
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


def _rgb(color):
    return mcolors.to_rgb(color)


def _levels(velocity=1.0):
    from kubatron.store import SensorLevel

    return [
        SensorLevel(sensor_id=sid, zone='A', velocity_mm_s=velocity,
                    source_channel='HIGH', status='OK')
        for sid in range(1, 9)
    ]


def _make_db(tmp_path):
    from kubatron.store import Store

    store = Store.open(tmp_path / 'ui_buttons.sqlite3')
    store.upsert_record(
        wtg_id='WTG1', record_number='1',
        recorded_at='2026-12-02 10:00:00', rpm=1120, power_kw=3000,
        levels=_levels(),
    )
    return store


# ----------------------------------------------------------------------
# Цвета
# ----------------------------------------------------------------------
def test_lighten_darken():
    assert lighten('#56636A', 0.0) == '#56636A'
    assert lighten('#56636A', 1.0) == '#FFFFFF'
    assert darken('#56636A', 0.0) == '#56636A'
    assert darken('#56636A', 1.0) == '#000000'
    lighter = lighten('#56636A')
    darker = darken('#56636A')
    assert int(lighter[1:3], 16) > 0x56
    assert int(darker[1:3], 16) < 0x56
    # Короткая запись и пробелы вокруг значения
    assert lighten(' #000 ', 0.0) == '#000000'
    # Значения за пределами 0…1 обрезаются
    assert lighten('#123456', 5.0) == '#FFFFFF'
    assert darken('#123456', 5.0) == '#000000'


# ----------------------------------------------------------------------
# tk.Button: hover + press
# ----------------------------------------------------------------------
def test_style_flat_button_hover_press(tk_root):
    btn = tk.Button(tk_root, text='OK', bg='#00897B', fg='white')
    style_flat_button(btn, hover='#4DB6AC', active='#00695C')
    handlers = btn._flat_handlers

    assert btn.cget('relief') == tk.FLAT
    assert int(btn.cget('bd')) == 0
    assert int(btn.cget('highlightthickness')) == 0
    assert btn.cget('cursor') == 'hand2'
    assert btn.cget('activebackground') == '#00695C'
    assert btn._base_bg == '#00897B'
    assert btn._hover_bg == '#4DB6AC'
    assert btn._active_bg == '#00695C'
    assert btn._flat_style is True

    handlers['enter'](None)
    assert btn.cget('bg') == '#4DB6AC'
    handlers['press'](None)
    assert btn.cget('bg') == '#00695C'
    # Отпускание внутри кнопки → hover
    handlers['release'](SimpleNamespace(x=0, y=0))
    assert btn.cget('bg') == '#4DB6AC'
    # Отпускание вне кнопки → базовый цвет
    handlers['press'](None)
    handlers['release'](SimpleNamespace(x=10000, y=10000))
    assert btn.cget('bg') == '#00897B'
    handlers['leave'](None)
    assert btn.cget('bg') == '#00897B'


def test_style_flat_button_defaults_from_base(tk_root):
    btn = tk.Button(tk_root, text='X', bg='#455A64', fg='white')
    style_flat_button(btn)
    assert btn._hover_bg == lighten('#455A64')
    assert btn._active_bg == darken('#455A64')
    btn._flat_handlers['enter'](None)
    assert btn.cget('bg') == lighten('#455A64')
    btn._flat_handlers['press'](None)
    assert btn.cget('bg') == darken('#455A64')


def test_style_flat_button_disabled(tk_root):
    btn = tk.Button(tk_root, text='X', bg='#6A1B9A', fg='white',
                    state=tk.DISABLED)
    style_flat_button(btn, hover='#AB47BC', active='#4A148C')
    handlers = btn._flat_handlers
    handlers['enter'](None)
    handlers['press'](None)
    assert btn.cget('bg') == '#6A1B9A'
    btn.configure(state=tk.NORMAL)
    handlers['enter'](None)
    assert btn.cget('bg') == '#AB47BC'


def test_set_button_base_recalculates_hover_active(tk_root):
    btn = tk.Button(tk_root, text='G', bg='#56636A', fg='white')
    style_flat_button(btn, hover='#71838F', active='#465056')
    set_button_base(btn, '#B5544A', hover='#C6685D', active='#9C463D')
    assert btn.cget('bg') == '#B5544A'
    assert btn._base_bg == '#B5544A'
    assert btn._hover_bg == '#C6685D'
    assert btn._active_bg == '#9C463D'
    assert btn.cget('activebackground') == '#9C463D'
    btn._flat_handlers['enter'](None)
    assert btn.cget('bg') == '#C6685D'
    btn._flat_handlers['leave'](None)
    assert btn.cget('bg') == '#B5544A'
    # Без явных hover/active — пересчёт от нового базового цвета
    set_button_base(btn, '#455A64')
    assert btn._hover_bg == lighten('#455A64')
    assert btn._active_bg == darken('#455A64')


# ----------------------------------------------------------------------
# matplotlib.widgets.Button: FlatButton с press-эффектом
# ----------------------------------------------------------------------
def _mpl_button(color='#00897B', hovercolor='#4DB6AC'):
    fig = Figure(figsize=(2, 1), dpi=100)
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    btn = FlatButton(ax, 'X', color=color, hovercolor=hovercolor)
    fig.canvas.draw()
    return fig, canvas, ax, btn


def test_mpl_flat_button_press_effect():
    from matplotlib.widgets import Button as MplButton

    fig, canvas, ax, btn = _mpl_button()
    assert isinstance(btn, MplButton)
    clicked = []
    btn.on_clicked(lambda _e: clicked.append(1))
    x, y = ax.transAxes.transform((0.5, 0.5))

    press = MouseEvent('button_press_event', canvas, x, y, button=1)
    btn._click(press)
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb(darken('#00897B')))

    release = MouseEvent('button_release_event', canvas, x, y, button=1)
    btn._release(release)
    assert clicked == [1]
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb('#4DB6AC'))
    assert btn._pressed is False


def test_mpl_flat_button_release_outside_returns_base():
    fig, canvas, ax, btn = _mpl_button()
    x, y = ax.transAxes.transform((0.5, 0.5))
    btn._click(MouseEvent('button_press_event', canvas, x, y, button=1))
    # Отпускание вне осей (за пределами кнопки) — возврат к базовому цвету
    outside = MouseEvent('button_release_event', canvas, -50.0, -50.0,
                         button=1)
    btn._release(outside)
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb('#00897B'))


def test_mpl_flat_button_disabled_no_press():
    fig, canvas, ax, btn = _mpl_button(color='#3A4045',
                                       hovercolor='#465056')
    btn.eventson = False
    x, y = ax.transAxes.transform((0.5, 0.5))
    btn._click(MouseEvent('button_press_event', canvas, x, y, button=1))
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb('#3A4045'))


def test_mpl_flat_button_motion_hover_and_pressed():
    fig, canvas, ax, btn = _mpl_button()
    x, y = ax.transAxes.transform((0.5, 0.5))
    btn._motion(MouseEvent('motion_notify_event', canvas, x, y))
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb('#4DB6AC'))
    btn._click(MouseEvent('button_press_event', canvas, x, y, button=1))
    btn._motion(MouseEvent('motion_notify_event', canvas, x, y))
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb(darken('#00897B')))
    # Курсор ушёл с кнопки при зажатой — базовый цвет
    btn._motion(MouseEvent('motion_notify_event', canvas, -50.0, -50.0))
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb('#00897B'))


def test_mpl_flat_button_draws_press_synchronously(monkeypatch):
    """Press-эффект рисуется сразу, а не откладывается на idle.

    Иначе при обычном клике press и release приходят подряд, и тёмный фон
    нажатия пользователь не успевает увидеть.
    """
    fig, canvas, ax, btn = _mpl_button()
    btn._useblit = False
    draws = []
    idles = []
    monkeypatch.setattr(canvas, 'draw', lambda *a, **k: draws.append(1))
    monkeypatch.setattr(canvas, 'draw_idle',
                        lambda *a, **k: idles.append(1))
    x, y = ax.transAxes.transform((0.5, 0.5))
    btn._click(MouseEvent('button_press_event', canvas, x, y, button=1))
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb(darken('#00897B')))
    assert len(draws) == 1
    assert idles == []
    btn._release(MouseEvent('button_release_event', canvas, x, y, button=1))
    assert len(draws) == 2
    assert idles == []


def test_mpl_flat_button_blit_used_when_supported(monkeypatch):
    """На бэкенде с blit (TkAgg) перерисовывается только область кнопки."""
    fig, canvas, ax, btn = _mpl_button()
    btn._useblit = True
    blits = []
    draws = []
    idles = []
    monkeypatch.setattr(canvas, 'blit', lambda *a, **k: blits.append(1))
    monkeypatch.setattr(canvas, 'draw', lambda *a, **k: draws.append(1))
    monkeypatch.setattr(canvas, 'draw_idle',
                        lambda *a, **k: idles.append(1))
    monkeypatch.setattr(ax, 'draw_artist', lambda *a, **k: None)
    x, y = ax.transAxes.transform((0.5, 0.5))
    btn._click(MouseEvent('button_press_event', canvas, x, y, button=1))
    assert _rgb(ax.get_facecolor()) == pytest.approx(_rgb(darken('#00897B')))
    assert len(blits) == 1
    assert draws == [] and idles == []
    btn._release(MouseEvent('button_release_event', canvas, x, y, button=1))
    assert len(blits) == 2
    assert draws == [] and idles == []


# ----------------------------------------------------------------------
# Кнопки окон приложения используют общий стиль
# ----------------------------------------------------------------------
def test_retrospective_buttons_styled(tmp_path):
    from retrospective_window import RetrospectiveWindow

    store = _make_db(tmp_path)
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    win = RetrospectiveWindow(root, db_path=str(store.path),
                              settings_path=tmp_path / 'settings.json')
    try:
        buttons = (win.gear_btn, win.check_btn, win.path_btn,
                   win.scan_log_btn, win.refresh_btn, win.export_btn,
                   win.all_wtg_btn, win.wtg_btn)
        for btn in buttons:
            assert getattr(btn, '_flat_style', False) is True
            assert btn._hover_bg and btn._active_bg
            assert int(btn.cget('bd')) == 0
            assert int(btn.cget('highlightthickness')) == 0
            assert btn.cget('relief') == tk.FLAT
        # Шестерёнка после обновления индикатора сохраняет актуальный базовый
        assert win.gear_btn._base_bg == win.gear_btn.cget('bg')
        # Фильтр журнала: активная/неактивная — свои hover/press
        win._set_journal_filter('WTG1')
        assert win.wtg_btn._base_bg == '#00897B'
        assert win.wtg_btn._hover_bg == '#4DB6AC'
        assert win.wtg_btn._active_bg == '#00695C'
        assert win.all_wtg_btn._base_bg == '#455A64'
        assert win.all_wtg_btn._hover_bg == '#607D8B'
        assert win.all_wtg_btn._active_bg == '#37474F'
    finally:
        win.close()
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_db_dialog_buttons_styled(tmp_path):
    from db_dialog import DbPathDialog

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    dialog = DbPathDialog(root, current_path=str(tmp_path / 'a.db'))
    try:
        for btn in (dialog.choose_btn, dialog.accept_btn,
                    dialog.cancel_btn):
            assert getattr(btn, '_flat_style', False) is True
            assert btn._hover_bg and btn._active_bg
            assert btn.cget('relief') == tk.FLAT
            assert int(btn.cget('bd')) == 0
            assert int(btn.cget('highlightthickness')) == 0
    finally:
        try:
            dialog._close()
        except Exception:
            pass
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_monitor_buttons_styled(tmp_path):
    from monitor_window import MonitorWindow

    store = _make_db(tmp_path)
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip('Tk недоступен')
    win = MonitorWindow(root, db_path=str(store.path))
    try:
        for btn in (win.refresh_btn, win.retro_btn):
            assert getattr(btn, '_flat_style', False) is True
            assert btn._hover_bg and btn._active_bg
            assert int(btn.cget('bd')) == 0
            assert int(btn.cget('highlightthickness')) == 0
            assert btn.cget('relief') == tk.FLAT
        # «Открыть в Retrospective» недоступна до выбора ВЭУ
        assert win.retro_btn.cget('state') == 'disabled'
        win.retro_btn._flat_handlers['enter'](None)
        assert win.retro_btn.cget('bg') == '#6A1B9A'
    finally:
        win.close()
        try:
            root.destroy()
        except tk.TclError:
            pass


def test_main_viewer_buttons_are_flat_button():
    """Кнопки главного окна — FlatButton (подкласс Button с press-эффектом)."""
    from matplotlib.widgets import Button as MplButton

    import main

    assert issubclass(FlatButton, MplButton)
    source = Path(main.__file__).read_text(encoding='utf-8')
    assert 'FlatButton(ax, label, color=color, hovercolor=hovercolor)' in source
