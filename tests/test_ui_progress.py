# -*- coding: utf-8 -*-
"""Smoke-тесты UI: окно прогресса разбора архивов."""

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
