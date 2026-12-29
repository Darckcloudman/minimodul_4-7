# -*- coding: utf-8 -*-
"""
KUBATRON — окно прогресса фонового разбора архивов (тёмно-серая тема).

``ParseProgressWindow`` — безрамочное прямоугольное окно ``tk.Toplevel``
392×262 (border=0, без скруглений), поверх остальных окон
(``-topmost``: у overrideredirect-окна нет owner, и без этого клик по
главному окну перекрывал бы прелоадер). Палитра — как у главного окна
(``UI``): фон ``#3C4043``, панель ``#2F3337``, акцент ``#90CAF9`` /
бирюзовый ``#4DB6AC`` / ``#00897B``, статусные ok/warn/err. Внутри:
- заголовок «Загрузка архивов: N из M» и процент «(P%)» справа;
- полоса прогресса (бесшовный бирюзово-голубой перелив) на всю ширину;
- строка метрик «Внесено в БД · Дублей · Ошибок · ВЭУ»;
- журнал ``tk.Text`` (Consolas 10 px): ✓ разобран, RWD → контейнер, ✗ ошибка,
  SQLite: +1 запись / дубль; скроллбар — серый ползунок-«пилюля»
  ``#71838F`` и стрелки ▲/▼;
- кнопка «Отмена» внизу справа — прямоугольная (без скруглений,
  border 0), красная ``#B5544A``, hover ``#C6685D`` (на тон светлее).

Фоновый поток не обращается к Tk напрямую: события кладутся в
``queue.Queue``, а главный поток забирает их в ``_poll_parsing`` и
передаёт в окно (``log`` / ``update_progress``).
"""

from __future__ import annotations

import math
import re
import tkinter as tk
from typing import Callable, Optional

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageTk
    _HAS_PIL = True
except Exception:  # pragma: no cover - Pillow ставится вместе с matplotlib
    np = None
    Image = ImageDraw = ImageTk = None
    _HAS_PIL = False

# ── Тёмно-серая тема KUBATRON (та же палитра, что UI главного окна) ──
BG = '#3C4043'
PANEL_BG = '#2F3337'
FIELD_BG = '#2A2E31'
FG = '#ECEFF1'
TEXT2 = '#D5DBE0'
MUTED = '#B0BEC5'
DISABLED = '#78909C'
ACCENT = '#90CAF9'
ACCENT_GREEN = '#81C784'
ACCENT_PURPLE = '#4DB6AC'
ACCENT_MAGENTA = '#00897B'
BAR_TRACK = '#262A2D'
LOG_BORDER = '#5A6065'
SELECT_BG = '#4C5A63'
CANCEL_BG = '#B5544A'
CANCEL_HOVER = '#C6685D'      # на тон светлее при наведении
CANCEL_ACTIVE = '#9C463D'
CANCEL_DISABLED = '#3A4045'
CANCEL_DISABLED_FG = '#78909C'
CANCEL_RADIUS = 0             # без скруглений (border 0, как у кнопок главного окна)
WIN_BG = '#3C4043'

# Окно 392×262: прямоугольная пластина на всё окно, border=0
WINDOW_WIDTH = 392
WINDOW_HEIGHT = 262
PLATE_WIDTH = WINDOW_WIDTH
PLATE_HEIGHT = WINDOW_HEIGHT
PLATE_INSET = 0
WINDOW_MIN_WIDTH = WINDOW_WIDTH
WINDOW_MIN_HEIGHT = WINDOW_HEIGHT

# Геометрия внутренних элементов (px внутри окна)
_PAD_L = 14
_PAD_R = 378
_BAR_W = _PAD_R - _PAD_L
_BAR_H = 6
_BAR_Y = 52
_BTN_W = 66
_BTN_H = 24
_BTN_X = _PAD_R - _BTN_W              # кнопка «Отмена» — внизу справа
_BTN_Y = WINDOW_HEIGHT - 10 - _BTN_H
_LOG_Y = 108
_LOG_H = _BTN_Y - 8 - _LOG_Y
_LOG_W = _PAD_R - _PAD_L

# Скроллбар журнала — серый ползунок-«пилюля» и стрелки ▲/▼,
# трек прозрачный (фон поля журнала), в палитре главного окна
SCROLL_THUMB = '#71838F'
SCROLL_THUMB_HOVER = '#90A4AE'
SCROLL_ARROW = '#71838F'
SCROLL_ARROW_HOVER = '#90A4AE'
SCROLL_ARROW_DIM = '#4A5055'   # приглушённые стрелки, если листать нечего
SCROLL_W = 10
SCROLL_THUMB_W = 6
SCROLL_ARROW_H = 12

# Шрифты (отрицательный размер в Tk = пиксели, как в HTML-макете)
FONT_CHROME = ('Segoe UI', -11)
FONT_HEAD = ('Segoe UI', -14, 'bold')
FONT_COUNTER = ('Consolas', -11)
FONT_COUNTER_B = ('Consolas', -11, 'bold')
FONT_SMALL = ('Segoe UI', -10)
FONT_TINY = ('Segoe UI', -9, 'bold')
FONT_MONO = ('Consolas', -10)
FONT_MONO_B = ('Consolas', -10, 'bold')
FONT_BTN = ('Segoe UI', -11, 'bold')

# Цвета строк журнала: тег -> цвет текста (статусные цвета главного окна)
LOG_COLORS = {
    'ok': TEXT2,
    'rwd': ACCENT,
    'error': '#EF5350',
    'sqlite': '#FFD54F',
    'dup': '#FFB74D',
    'info': ACCENT,
    'cancel': '#FFB74D',
    'summary': FG,
}

_WTG_RE = re.compile(r'\((WTG[^)]+)\)')

# Перелив полосы прогресса: бирюзовый → голубой → бирюзовый (без «радуги»)
_AURORA_STOPS = (
    (0.00, '#00897B'),
    (0.25, '#4DB6AC'),
    (0.50, '#90CAF9'),
    (0.75, '#4DB6AC'),
    (1.00, '#00897B'),
)

if _HAS_PIL:
    _RESAMPLE = getattr(getattr(Image, 'Resampling', Image), 'LANCZOS')
else:  # pragma: no cover
    _RESAMPLE = None


def _hex_rgb(color: str):
    """#RRGGBB → (r, g, b) как int."""
    c = color.lstrip('#')
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _rgb(color: str):
    """#RRGGBB → массив float32 (3,) для numpy-градиентов."""
    r, g, b = _hex_rgb(color)
    return np.array((r, g, b), dtype=np.float32)


def _plural_events(n: int) -> str:
    """Склонение слова «событие» для счётчика в шапке журнала."""
    if n % 10 == 1 and n % 100 != 11:
        return 'событие'
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return 'события'
    return 'событий'


def detect_log_tag(message: str) -> str:
    """Определить тег строки журнала по её началу."""
    text = str(message or '').lstrip()
    if text.startswith('✓'):
        return 'ok'
    if text.startswith('RWD'):
        return 'rwd'
    if text.startswith('✗'):
        return 'error'
    if text.startswith('SQLite'):
        return 'sqlite'
    return 'info'


# ── Отрисовка фона и элементов (Pillow) ──────────────────────────────
def _build_plate_image(width: int = WINDOW_WIDTH, height: int = WINDOW_HEIGHT):
    """Фон окна: прямоугольная пластина с градиентом, без рамки и свечения.

    Размер по умолчанию — окно прогресса (392×262); диалоги могут передать
    свои размеры, чтобы градиент совпал с их геометрией.
    """
    if not _HAS_PIL:
        return None

    w, h = int(width), int(height)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # Линейный градиент 145deg: светло-серый верх → фон окна → панель
    dx = math.sin(math.radians(145))
    dy = -math.cos(math.radians(145))
    corners = ((0, 0), (w, 0), (0, h), (w, h))
    t = xx * dx + yy * dy
    vals = [cx * dx + cy * dy for cx, cy in corners]
    tn = np.clip((t - min(vals)) / max(1e-6, max(vals) - min(vals)), 0.0, 1.0)
    c0, c1, c2 = _rgb('#474C50'), _rgb('#3C4043'), _rgb('#33373A')
    k1 = np.clip(tn / 0.58, 0.0, 1.0)[..., None]
    k2 = np.clip((tn - 0.58) / 0.42, 0.0, 1.0)[..., None]
    plate = np.where((tn <= 0.58)[..., None],
                     c0 + (c1 - c0) * k1,
                     c1 + (c2 - c1) * k2)

    # Лёгкое радиальное свечение акцентом (справа-снизу), без контура
    gx = w - 0.18 * w
    gy = h - 0.05 * h
    gr = 0.55 * w
    d = np.sqrt((xx - gx) ** 2 + (yy - gy) ** 2) / gr
    glow = _rgb(ACCENT_PURPLE)
    glow_a = np.clip(1.0 - d, 0.0, 1.0) ** 2 * 0.16
    plate = plate * (1.0 - glow_a[..., None]) + glow * glow_a[..., None]

    out = np.clip(plate, 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(out, 'RGB')


def _build_rounded_image(width: int, height: int, fill: str, radius: int,
                         bg_color: str):
    """Скруглённый прямоугольник, вписанный в фон ``bg_color``."""
    s = 2
    img = Image.new('RGB', (width * s, height * s), _hex_rgb(bg_color))
    ImageDraw.Draw(img).rounded_rectangle(
        (0, 0, width * s - 1, height * s - 1),
        radius=min(radius, width // 2, height // 2) * s,
        fill=_hex_rgb(fill),
    )
    return img.resize((width, height), _RESAMPLE)


def _build_rounded_on(bg_img, fill: str, radius: int):
    """Скруглённый прямоугольник поверх готового фона ``bg_img``.

    Углы берутся из самого фона (вырезки пластины), поэтому скругление
    бесшовно сливается с градиентом и не даёт «двойной рамки».
    """
    w, h = bg_img.size
    s = 2
    mask = Image.new('L', (w * s, h * s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, w * s - 1, h * s - 1),
        radius=min(radius, w // 2, h // 2) * s,
        fill=255,
    )
    mask = mask.resize((w, h), _RESAMPLE)
    solid = Image.new('RGB', (w, h), _hex_rgb(fill))
    return Image.composite(solid, bg_img, mask)


def _build_aurora_lut(size: int = 512):
    """Палитра Aurora (бесшовный цикл): a1 → a2 → a3 → a4 → a3 → a2 → a1."""
    lut = np.zeros((size, 3), dtype=np.float32)
    stops = [(t, _rgb(c)) for t, c in _AURORA_STOPS]
    for i in range(len(stops) - 1):
        t0, col0 = stops[i]
        t1, col1 = stops[i + 1]
        i0 = int(round(t0 * size))
        i1 = int(round(t1 * size))
        if i1 <= i0:
            continue
        k = np.linspace(0.0, 1.0, i1 - i0, endpoint=False,
                        dtype=np.float32)[:, None]
        lut[i0:i1] = col0 + (col1 - col0) * k
    lut[-1] = lut[0]
    return lut


def _build_aurora_strip(width: int, height: int, phase: float, lut,
                        track_color: str):
    """Полоса Aurora: бесшовный перелив (период 2 ширины полосы)."""
    period = 2.0 * _BAR_W
    xs = np.arange(width, dtype=np.float32)
    offset = (phase % 1.0) * period
    u = (xs + offset) % period
    idx = (u / period * len(lut)).astype(np.int32) % len(lut)
    strip = np.tile(lut[idx], (height, 1, 1))

    s = 2
    mask = Image.new('L', (width * s, height * s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, width * s - 1, height * s - 1),
        radius=min(3, width // 2, height // 2) * s,
        fill=255,
    )
    alpha = np.asarray(mask.resize((width, height), _RESAMPLE),
                       dtype=np.float32)[..., None] / 255.0
    track = _rgb(track_color)
    out = strip * alpha + track * (1.0 - alpha)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGB')


class ParseProgressWindow:
    """Окно прогресса разбора архивов (Toplevel поверх главного окна)."""

    def __init__(self, master: tk.Misc, title: str = 'Загрузка архивов',
                 on_cancel: Optional[Callable[[], None]] = None):
        self.master = master
        self.on_cancel = on_cancel
        self.total = 0
        self.done = 0
        self.bar_value = 0.0
        self._events = 0
        self._added = 0
        self._skipped = 0
        self._errors = 0
        self._last_wtg = '—'
        self._phase = 0.0
        self._cancelled = False
        self._cancel_logged = False
        self._closed = False
        self._placement = (0, 0)
        self._drag_origin = None
        self._anim_after = None
        self._bar_photo = None
        self._lut = None
        self._scroll_range = (0.0, 1.0)
        self._scroll_hover = False
        self._scroll_dragging = False

        self.top = tk.Toplevel(master)
        self.top.title(title)
        self.top.configure(bg=WIN_BG)
        self.top.overrideredirect(True)
        self.top.resizable(False, False)
        self.top.minsize(WINDOW_WIDTH, WINDOW_HEIGHT)
        try:
            self.top.transient(master)
        except tk.TclError:
            pass
        # overrideredirect на Windows создаёт окно без owner, поэтому
        # transient не спасает: клик по главному окну поднимает его поверх
        # прелоадера и окно «пропадает». Держим окно поверх, пока открыто.
        try:
            self.top.attributes('-topmost', True)
        except tk.TclError:
            pass
        self.top.protocol('WM_DELETE_WINDOW', self._on_close)

        # Фон: прямоугольная пластина с градиентом, border=0
        self._plate = None
        self._plate_photo = None
        self.canvas = tk.Canvas(self.top, width=WINDOW_WIDTH,
                                height=WINDOW_HEIGHT, bg=WIN_BG,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        if _HAS_PIL:
            try:
                self._plate = _build_plate_image()
            except Exception:
                self._plate = None
        if self._plate is not None:
            self._plate_photo = ImageTk.PhotoImage(self._plate, master=self.top)
            self.canvas.create_image(0, 0, image=self._plate_photo, anchor='nw')
        else:
            self.canvas.create_rectangle(
                0, 0, WINDOW_WIDTH, WINDOW_HEIGHT, fill=WIN_BG, outline='')

        self.status_var = tk.StringVar(master=self.top,
                                       value='Загрузка архивов: 0 из 0')
        self.count_var = tk.StringVar(master=self.top, value='(0%)')

        self._build_chrome(title)
        self._build_header()
        self._build_bar()
        self._build_metrics()
        self._build_log()

        self._render_counts()
        self._render_metrics()
        self._render_meta()
        self._redraw_bar()
        self._center_on_parent()
        self._bind_drag(self.canvas)
        try:
            self._anim_after = self.top.after(40, self._animate)
        except tk.TclError:
            self._anim_after = None

    # ------------------------------------------------------------------
    # Сборка интерфейса
    # ------------------------------------------------------------------
    def _bg(self, x: int, y: int, default: str = BG) -> str:
        """Цвет пластины в точке (x, y) — фон для дочерних виджетов."""
        if self._plate is not None:
            r, g, b = self._plate.getpixel((int(x), int(y)))
            return f'#{r:02x}{g:02x}{b:02x}'
        return default

    def _bind_drag(self, widget: tk.Misc) -> None:
        widget.bind('<ButtonPress-1>', self._drag_start)
        widget.bind('<B1-Motion>', self._drag_move)
        widget.bind('<ButtonRelease-1>', self._drag_end)

    def _drag_start(self, event) -> None:
        self._drag_origin = (event.x_root - self.top.winfo_x(),
                             event.y_root - self.top.winfo_y())

    def _drag_move(self, event) -> None:
        if self._drag_origin is None:
            return
        x = event.x_root - self._drag_origin[0]
        y = event.y_root - self._drag_origin[1]
        try:
            self.top.geometry(f'+{x}+{y}')
        except tk.TclError:
            return
        self._placement = (x, y)

    def _drag_end(self, _event) -> None:
        self._drag_origin = None

    def _build_chrome(self, title: str) -> None:
        # Точка-индикатор + заголовок окна + «✕» (закрытие = отмена)
        self.canvas.create_oval(16, 15, 22, 21, fill=ACCENT_PURPLE, outline='')
        self.canvas.create_oval(18, 17, 20, 19, fill='#B2DFDB', outline='')
        self._chrome_title = tk.Label(
            self.top, text=title, bg=self._bg(60, 18), fg=MUTED,
            font=FONT_CHROME, anchor='w', padx=0, pady=0)
        self._chrome_title.place(x=28, y=11)
        self._bind_drag(self._chrome_title)

        self._close_btn = tk.Label(
            self.top, text='✕', bg=self._bg(370, 18), fg=DISABLED,
            font=FONT_CHROME, cursor='hand2', padx=0, pady=0)
        self._close_btn.place(x=364, y=10, width=16, height=16)
        self._close_btn.bind('<Button-1>', lambda _e: self._on_close())
        self._close_btn.bind('<Enter>',
                             lambda _e: self._close_btn.configure(fg=FG))
        self._close_btn.bind('<Leave>',
                             lambda _e: self._close_btn.configure(fg=DISABLED))

    def _build_header(self) -> None:
        self._title_label = tk.Label(
            self.top, textvariable=self.status_var, bg=self._bg(80, 38),
            fg=FG, font=FONT_HEAD, anchor='w', padx=0, pady=0)
        self._title_label.place(x=_PAD_L, y=29)
        self._bind_drag(self._title_label)

        # Справа только процент: «N из M» уже в заголовке слева
        counter_bg = self._bg(330, 38)
        self._pct_label = tk.Label(self.top, text='(0%)', bg=counter_bg,
                                   fg=ACCENT, font=FONT_COUNTER_B,
                                   padx=0, pady=0)
        self._pct_label.place(x=_PAD_R, y=30, anchor='ne')

    def _build_bar(self) -> None:
        bar_bg = self._bg(160, 55)
        self._bar_canvas = tk.Canvas(
            self.top, width=_BAR_W, height=_BAR_H, bg=bar_bg,
            highlightthickness=0, bd=0)
        self._bar_canvas.place(x=_PAD_L, y=_BAR_Y)
        if _HAS_PIL:
            self._lut = _build_aurora_lut()
            if self._plate is not None:
                track = _build_rounded_on(
                    self._plate.crop((_PAD_L, _BAR_Y,
                                      _PAD_L + _BAR_W, _BAR_Y + _BAR_H)),
                    BAR_TRACK, 3)
            else:
                track = _build_rounded_image(_BAR_W, _BAR_H, BAR_TRACK, 3,
                                             bar_bg)
            self._track_photo = ImageTk.PhotoImage(track, master=self.top)
            self._bar_canvas.create_image(0, 0, image=self._track_photo,
                                          anchor='nw')
            self._fill_item = self._bar_canvas.create_image(0, 0, anchor='nw')
            self._fill_rect = None
        else:
            self._bar_canvas.create_rectangle(0, 0, _BAR_W, _BAR_H,
                                              fill=BAR_TRACK, outline='')
            self._fill_rect = self._bar_canvas.create_rectangle(
                0, 0, 0, _BAR_H, fill=ACCENT_PURPLE, outline='')
            self._fill_item = None

        # Кнопка «Отмена» — красная #B5544A, прямоугольная (без скруглений,
        # border 0), без градиента. Картинки состояний — прямоугольники
        # (CANCEL_RADIUS = 0) на фоне пластины; tk.Button не умеет border-radius.
        btn_bg = self._bg(_BTN_X + _BTN_W // 2, _BTN_Y + _BTN_H // 2)
        self._btn_photos = {}
        if _HAS_PIL:
            btn_crop = None
            if self._plate is not None:
                btn_crop = self._plate.crop(
                    (_BTN_X, _BTN_Y, _BTN_X + _BTN_W, _BTN_Y + _BTN_H))
            for state, color in (
                ('normal', CANCEL_BG),
                ('hover', CANCEL_HOVER),
                ('active', CANCEL_ACTIVE),
                ('disabled', CANCEL_DISABLED),
            ):
                if btn_crop is not None:
                    image = _build_rounded_on(btn_crop, color, CANCEL_RADIUS)
                else:
                    image = _build_rounded_image(_BTN_W, _BTN_H, color,
                                                 CANCEL_RADIUS, btn_bg)
                self._btn_photos[state] = ImageTk.PhotoImage(
                    image, master=self.top)
        self.cancel_btn = tk.Button(
            self.top, text='Отмена', command=self._cancel,
            bg=(btn_bg if self._btn_photos else CANCEL_BG), fg=FG,
            activebackground=(btn_bg if self._btn_photos else CANCEL_ACTIVE),
            activeforeground=FG, disabledforeground=CANCEL_DISABLED_FG,
            font=FONT_BTN, relief=tk.FLAT, bd=0, highlightthickness=0,
            padx=0, pady=0, cursor='hand2', takefocus=0,
        )
        if self._btn_photos:
            self.cancel_btn.configure(image=self._btn_photos['normal'],
                                      compound='center')
        self.cancel_btn.place(x=_BTN_X, y=_BTN_Y, width=_BTN_W, height=_BTN_H)
        self.cancel_btn.bind('<Enter>', self._btn_enter)
        self.cancel_btn.bind('<Leave>', self._btn_leave)
        self.cancel_btn.bind('<ButtonPress-1>', self._btn_press)
        self.cancel_btn.bind('<ButtonRelease-1>', self._btn_release)

    def _set_btn_image(self, state: str) -> None:
        """Сменить картинку кнопки «Отмена» (normal/hover/active/disabled)."""
        photo = getattr(self, '_btn_photos', {}).get(state)
        if photo is None:
            return
        try:
            self.cancel_btn.configure(image=photo)
        except tk.TclError:
            pass

    def _btn_enter(self, _event=None) -> None:
        if self._cancelled or self._closed:
            return
        self._set_btn_image('hover')

    def _btn_leave(self, _event=None) -> None:
        if self._cancelled or self._closed:
            return
        self._set_btn_image('normal')

    def _btn_press(self, _event=None) -> None:
        if self._cancelled or self._closed:
            return
        self._set_btn_image('active')

    def _btn_release(self, _event=None) -> None:
        if self._cancelled or self._closed:
            return
        self._set_btn_image('hover')

    def _build_metrics(self) -> None:
        bg = self._bg(80, 80)
        row = tk.Frame(self.top, bg=bg)
        row.place(x=_PAD_L, y=73)

        def _add(text, fg, font, attr=None):
            lbl = tk.Label(row, text=text, bg=bg, fg=fg, font=font,
                           padx=0, pady=0)
            lbl.pack(side=tk.LEFT)
            if attr:
                setattr(self, attr, lbl)
            return lbl

        _add('Внесено в БД: ', MUTED, FONT_SMALL)
        _add('0', ACCENT_GREEN, FONT_MONO_B, '_added_label')
        _add(' · ', DISABLED, FONT_SMALL)
        _add('Дублей: ', MUTED, FONT_SMALL)
        _add('0', FG, FONT_MONO_B, '_skipped_label')
        _add(' · ', DISABLED, FONT_SMALL)
        _add('Ошибок: ', MUTED, FONT_SMALL)
        _add('0', FG, FONT_MONO_B, '_errors_label')
        _add(' · ', DISABLED, FONT_SMALL)
        _add('ВЭУ: ', MUTED, FONT_SMALL)
        _add('—', FG, FONT_MONO_B, '_wtg_label')

    def _build_log(self) -> None:
        head_bg = self._bg(60, 99)
        tk.Label(self.top, text='ЖУРНАЛ РАЗБОРА', bg=head_bg, fg=MUTED,
                 font=FONT_TINY, padx=0, pady=0).place(x=_PAD_L, y=94)
        # Только счётчик событий: «N из M» уже в заголовке «Загрузка архивов»
        self.log_meta = tk.Label(self.top, text='0 событий',
                                 bg=head_bg, fg=TEXT2,
                                 font=('Consolas', -10),
                                 anchor='e', padx=0, pady=0)
        self.log_meta.place(x=_PAD_R, y=94, anchor='ne')

        self._log_frame = tk.Frame(self.top, bg=FIELD_BG,
                                   highlightbackground=LOG_BORDER,
                                   highlightthickness=1)
        self._log_frame.place(x=_PAD_L, y=_LOG_Y, width=_LOG_W,
                              height=_LOG_H)
        # Скроллбар внутри поля журнала, с отступом от рамки
        self._log_scroll = tk.Canvas(self._log_frame, width=SCROLL_W,
                                     bg=FIELD_BG, highlightthickness=0, bd=0,
                                     cursor='hand2')
        self._log_scroll.pack(side=tk.RIGHT, fill=tk.Y,
                              padx=(0, 2), pady=2)
        self.log_text = tk.Text(
            self._log_frame, bg=FIELD_BG, fg=TEXT2, insertbackground=TEXT2,
            selectbackground=SELECT_BG, selectforeground=FG,
            font=FONT_MONO, wrap='word', state='disabled',
            relief=tk.FLAT, highlightthickness=0, bd=0,
            padx=5, pady=4, spacing1=0, spacing2=0, spacing3=0,
        )
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.log_text.configure(yscrollcommand=self._on_log_scroll)
        for tag, color in LOG_COLORS.items():
            self.log_text.tag_configure(tag, foreground=color)
        self.log_text.tag_configure('ok_icon', foreground=ACCENT_GREEN,
                                    font=FONT_MONO_B)
        self.log_text.tag_configure('cancel', font=FONT_MONO_B)
        self._log_scroll.bind('<Configure>',
                              lambda _e: self._draw_scrollbar())
        self._log_scroll.bind('<Button-1>', self._scroll_press)
        self._log_scroll.bind('<B1-Motion>', self._scroll_motion)
        self._log_scroll.bind('<ButtonRelease-1>', self._scroll_release)
        self._log_scroll.bind('<Enter>', self._scroll_enter)
        self._log_scroll.bind('<Leave>', self._scroll_leave)
        self.log_text.bind('<MouseWheel>', self._on_mousewheel)
        self._log_scroll.bind('<MouseWheel>', self._on_mousewheel)

    # ------------------------------------------------------------------
    # Прокрутка журнала (ползунок-«пилюля» + стрелки ▲/▼)
    # ------------------------------------------------------------------
    @staticmethod
    def _scroll_track(height: int):
        """Область трека между стрелками: (top, height)."""
        top = SCROLL_ARROW_H + 1
        return top, max(1, height - 2 * SCROLL_ARROW_H - 2)

    def _on_log_scroll(self, first, last) -> None:
        try:
            self._scroll_range = (float(first), float(last))
        except (TypeError, ValueError):
            return
        self._draw_scrollbar()

    def _draw_scrollbar(self) -> None:
        if self._closed:
            return
        try:
            canvas = self._log_scroll
            canvas.delete('all')
            height = canvas.winfo_height()
        except tk.TclError:
            return
        if height <= 2 * SCROLL_ARROW_H + 4:
            return
        cx = SCROLL_W / 2
        first, last = self._scroll_range
        scrollable = (last - first) < 0.999
        arrow_color = SCROLL_ARROW_HOVER if self._scroll_hover else SCROLL_ARROW
        if not scrollable:
            arrow_color = SCROLL_ARROW_DIM   # приглушённые стрелки, если листать нечего
        try:
            # ▲ вверху
            canvas.create_polygon(
                cx - 4, SCROLL_ARROW_H - 3, cx + 4, SCROLL_ARROW_H - 3,
                cx, 2, fill=arrow_color, outline='',
                tags=('arrow', 'arrow_up'))
            # ▼ внизу
            canvas.create_polygon(
                cx - 4, height - SCROLL_ARROW_H + 3,
                cx + 4, height - SCROLL_ARROW_H + 3,
                cx, height - 2, fill=arrow_color, outline='',
                tags=('arrow', 'arrow_down'))
            if not scrollable:
                return
            top, track_h = self._scroll_track(height)
            y0 = top + first * track_h
            y1 = top + last * track_h
            min_h = SCROLL_THUMB_W + 4
            if y1 - y0 < min_h:
                y1 = min(top + track_h, y0 + min_h)
                y0 = max(top, y1 - min_h)
            color = SCROLL_THUMB_HOVER if self._scroll_hover else SCROLL_THUMB
            r = SCROLL_THUMB_W / 2
            canvas.create_line(cx, y0 + r, cx, y1 - r, width=SCROLL_THUMB_W,
                               fill=color, capstyle=tk.ROUND, tags='thumb')
        except tk.TclError:
            pass

    def _scroll_enter(self, _event=None) -> None:
        self._scroll_hover = True
        self._draw_scrollbar()

    def _scroll_leave(self, _event=None) -> None:
        self._scroll_hover = False
        self._draw_scrollbar()

    def _on_mousewheel(self, event) -> None:
        if self._closed:
            return
        try:
            steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
            self.log_text.yview_scroll(steps, 'units')
        except tk.TclError:
            pass

    def _scroll_by(self, steps: int) -> None:
        """Прокрутить журнал на ``steps`` строк (клик по стрелке)."""
        try:
            self.log_text.yview_scroll(steps, 'units')
        except tk.TclError:
            pass

    def _scroll_press(self, event) -> None:
        """Клик по скроллбару: стрелки листают, трек — перетаскивание."""
        if self._closed:
            return
        try:
            height = max(1, self._log_scroll.winfo_height())
        except tk.TclError:
            return
        if event.y < SCROLL_ARROW_H:
            self._scroll_by(-3)
            return
        if event.y > height - SCROLL_ARROW_H:
            self._scroll_by(3)
            return
        self._scroll_dragging = True
        self._scroll_drag_to(event.y)

    def _scroll_motion(self, event) -> None:
        if self._closed or not getattr(self, '_scroll_dragging', False):
            return
        self._scroll_drag_to(event.y)

    def _scroll_release(self, _event=None) -> None:
        self._scroll_dragging = False

    def _scroll_drag_to(self, y: float) -> None:
        """Перетащить ползунок к координате ``y`` внутри трека."""
        try:
            height = max(1, self._log_scroll.winfo_height())
        except tk.TclError:
            return
        first, last = self._scroll_range
        span = last - first
        if span >= 0.999:
            return
        top, track_h = self._scroll_track(height)
        frac = (y - top) / track_h - span / 2.0
        frac = max(0.0, min(1.0 - span, frac))
        try:
            self.log_text.yview_moveto(frac)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Геометрия окна
    # ------------------------------------------------------------------
    def _center_on_parent(self) -> None:
        """Поставить окно по центру главного окна (или экрана)."""
        try:
            width = WINDOW_WIDTH
            height = WINDOW_HEIGHT
            x = y = None
            try:
                parent = self.master.winfo_toplevel()
                pw = parent.winfo_width()
                ph = parent.winfo_height()
                if pw > 1 and ph > 1:
                    px = parent.winfo_rootx()
                    py = parent.winfo_rooty()
                    x = px + (pw - width) // 2
                    y = py + (ph - height) // 2
            except (tk.TclError, AttributeError):
                x = y = None
            if x is None or y is None:
                sw = self.top.winfo_screenwidth()
                sh = self.top.winfo_screenheight()
                x = (sw - width) // 2
                y = (sh - height) // 2
            x = max(0, int(x))
            y = max(0, int(y))
            self._placement = (x, y)
            self.top.geometry(f'{width}x{height}+{x}+{y}')
            try:
                self.top.lift()
            except tk.TclError:
                pass
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Состояние
    # ------------------------------------------------------------------
    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def set_total(self, total: int) -> None:
        """Задать общее число архивов и сбросить счётчики/журнал."""
        if self._closed:
            return
        self.total = max(0, int(total))
        self.done = 0
        self.bar_value = 0.0
        self._events = 0
        self._added = 0
        self._skipped = 0
        self._errors = 0
        self._last_wtg = '—'
        self.count_var.set('(0%)')
        self.status_var.set(f'Загрузка архивов: 0 из {self.total}')
        self._clear_log()
        self._render_counts()
        self._render_metrics()
        self._render_meta()
        self._redraw_bar()

    def update_progress(self, done: int, total: int) -> None:
        """Обновить полосу и счётчик «N из M (P%)»."""
        if self._closed:
            return
        total = max(1, int(total))
        done = max(0, min(int(done), total))
        self.done = done
        self.total = total
        fraction = done / total
        self.bar_value = fraction * 100.0
        self.count_var.set(f'({int(fraction * 100)}%)')
        self._render_counts()
        if not self._cancelled:
            if done >= total:
                self.status_var.set(f'Загрузка завершена: {done} из {total}')
            else:
                self.status_var.set(f'Загрузка архивов: {done} из {total}')
        self._render_meta()
        self._redraw_bar()

    def log(self, message: str, tag: Optional[str] = None) -> None:
        """Добавить строку в журнал (тег — ok/rwd/error/sqlite/info)."""
        if self._closed:
            return
        text = str(message)
        tag = tag or detect_log_tag(text)
        if tag == 'sqlite' and 'дубль' in text.lower():
            tag = 'dup'
        if tag not in LOG_COLORS:
            tag = 'info'
        self._events += 1
        self._track_metrics(text)
        self._append_log_line(text, tag)
        self._render_meta()

    def _append_log_line(self, text: str, tag: str) -> None:
        try:
            self.log_text.configure(state='normal')
            if text.startswith('✓'):
                self.log_text.insert(tk.END, '✓', ('ok_icon',))
                self.log_text.insert(tk.END, text[1:] + '\n', (tag,))
            else:
                self.log_text.insert(tk.END, text + '\n', (tag,))
            self.log_text.see(tk.END)
            self.log_text.configure(state='disabled')
        except tk.TclError:
            pass

    def _clear_log(self) -> None:
        try:
            self.log_text.configure(state='normal')
            self.log_text.delete('1.0', tk.END)
            self.log_text.configure(state='disabled')
        except tk.TclError:
            pass

    def _track_metrics(self, text: str) -> None:
        """Считать метрики по строке журнала: +1 запись, дубль, ошибка, ВЭУ."""
        s = text.strip()
        low = s.lower()
        if low.startswith('sqlite: +1'):
            self._added += 1
        elif low.startswith('sqlite: дубль'):
            self._skipped += 1
        elif s.startswith('✗'):
            self._errors += 1
        match = _WTG_RE.search(s)
        if match:
            self._last_wtg = match.group(1)
        self._render_metrics()

    def _render_counts(self) -> None:
        try:
            self._pct_label.configure(text=f'({int(self.bar_value)}%)')
        except tk.TclError:
            pass

    def _render_metrics(self) -> None:
        try:
            self._added_label.configure(text=str(self._added))
            self._skipped_label.configure(text=str(self._skipped))
            self._errors_label.configure(text=str(self._errors))
            self._wtg_label.configure(text=self._last_wtg)
        except tk.TclError:
            pass

    def _render_meta(self) -> None:
        try:
            self.log_meta.configure(
                text=f'{self._events} {_plural_events(self._events)}')
        except tk.TclError:
            pass

    def log_lines(self) -> list:
        """Содержимое журнала списком строк (для тестов/диагностики)."""
        if self._closed:
            return []
        content = self.log_text.get('1.0', tk.END)
        return [line for line in content.splitlines() if line]

    def mark_cancelled(self) -> None:
        """Показать, что разбор отменяется."""
        if self._closed:
            return
        already = self._cancelled
        self._cancelled = True
        try:
            self.status_var.set('Загрузка архивов: отмена...')
            # state='disabled' не ставим: Tk «штрихует» картинку кнопки;
            # повторный клик безопасен — _cancel() проверяет _cancelled.
            self._set_btn_image('disabled')
            self.cancel_btn.configure(cursor='arrow')
        except tk.TclError:
            pass
        if not already and not self._cancel_logged:
            self._cancel_logged = True
            self.log('■ Отмена — останавливаем разбор…', 'cancel')

    # ------------------------------------------------------------------
    # Полоса Aurora
    # ------------------------------------------------------------------
    def _redraw_bar(self) -> None:
        if self._closed:
            return
        width_px = int(round(_BAR_W * max(0.0, min(100.0, self.bar_value)) / 100.0))
        if width_px <= 0:
            if self._fill_item is not None:
                try:
                    self._bar_canvas.itemconfigure(self._fill_item, image='')
                except tk.TclError:
                    pass
            elif self._fill_rect is not None:
                try:
                    self._bar_canvas.coords(self._fill_rect, 0, 0, 0, _BAR_H)
                except tk.TclError:
                    pass
            return
        if not _HAS_PIL or self._lut is None:
            if self._fill_rect is not None:
                try:
                    self._bar_canvas.coords(self._fill_rect, 0, 0,
                                            width_px, _BAR_H)
                except tk.TclError:
                    pass
            return
        try:
            strip = _build_aurora_strip(width_px, _BAR_H, self._phase,
                                        self._lut, BAR_TRACK)
            self._bar_photo = ImageTk.PhotoImage(strip, master=self.top)
            self._bar_canvas.itemconfigure(self._fill_item,
                                           image=self._bar_photo)
        except Exception:
            pass

    def _animate(self) -> None:
        self._anim_after = None
        if self._closed:
            return
        self._phase = (self._phase + 0.012) % 1.0
        if self.bar_value > 0:
            self._redraw_bar()
        try:
            self._anim_after = self.top.after(40, self._animate)
        except tk.TclError:
            self._anim_after = None

    # ------------------------------------------------------------------
    # Закрытие
    # ------------------------------------------------------------------
    def _cancel(self) -> None:
        if self._cancelled:
            return
        self.mark_cancelled()
        if callable(self.on_cancel):
            try:
                self.on_cancel()
            except Exception:
                pass

    def _on_close(self) -> None:
        """Закрытие окна крестиком трактуется как отмена разбора."""
        self._cancel()
        self.close()

    def close(self) -> None:
        """Закрыть окно (идемпотентно)."""
        if self._closed:
            return
        self._closed = True
        if self._anim_after is not None:
            try:
                self.top.after_cancel(self._anim_after)
            except tk.TclError:
                pass
            self._anim_after = None
        try:
            self.top.destroy()
        except tk.TclError:
            pass


__all__ = [
    'BG',
    'PANEL_BG',
    'FG',
    'LOG_COLORS',
    'WINDOW_WIDTH',
    'WINDOW_HEIGHT',
    'WINDOW_MIN_WIDTH',
    'WINDOW_MIN_HEIGHT',
    'PLATE_WIDTH',
    'PLATE_HEIGHT',
    'SCROLL_THUMB',
    'SCROLL_THUMB_HOVER',
    'SCROLL_ARROW',
    'SCROLL_ARROW_HOVER',
    'SCROLL_ARROW_DIM',
    'SCROLL_W',
    'SCROLL_THUMB_W',
    'SCROLL_ARROW_H',
    'detect_log_tag',
    'ParseProgressWindow',
]