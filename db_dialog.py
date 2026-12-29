# -*- coding: utf-8 -*-
"""
KUBATRON — окно выбора файла базы данных SQLite.

``DbPathDialog`` — безрамочное окно ``tk.Toplevel`` 392×262 (размер и
позиционирование — как у окна прогресса ``ParseProgressWindow``):
центрируется относительно родителя, поверх остальных окон (``-topmost``),
перетаскивается за заголовок. Палитра — как у главного окна и окна
прогресса: фон ``#3C4043``, панель ``#2F3337``, поле ``#2A2E31``, акцент
``#90CAF9``; кнопка «Отмена» — красная ``#B5544A`` без скруглений
(border 0, ``CANCEL_RADIUS = 0``), «ОК» — бирюзовая.

Внутри:
- заголовок «KUBATRON — база данных SQLite» и «✕» (закрытие = отмена);
- подпись «Файл базы данных» и поле с текущим путём;
- кнопка «Выбрать файл…» — системный диалог выбора файла БД;
- кнопки «ОК» и «Отмена».

``show()`` возвращает выбранный путь (str) или ``None`` при отмене.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Optional

from progress_window import (
    ACCENT,
    ACCENT_MAGENTA,
    ACCENT_PURPLE,
    BG,
    CANCEL_ACTIVE,
    CANCEL_BG,
    CANCEL_HOVER,
    CANCEL_RADIUS,
    DISABLED,
    FIELD_BG,
    FG,
    FONT_BTN,
    FONT_CHROME,
    FONT_HEAD,
    FONT_MONO,
    FONT_SMALL,
    LOG_BORDER,
    MUTED,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    _HAS_PIL,
    _build_plate_image,
)

try:
    from PIL import ImageTk
except Exception:  # pragma: no cover - Pillow ставится вместе с matplotlib
    ImageTk = None

WIN_BG = BG
GHOST_BG = '#56636A'
GHOST_HOVER = '#71838F'
OK_HOVER = '#4DB6AC'

# Геометрия внутренних элементов (px внутри окна 392×262)
_PAD_L = 14
_PAD_R = 378
_BTN_W = 78
_BTN_H = 26
_BTN_Y = WINDOW_HEIGHT - 10 - _BTN_H
_OK_X = _PAD_R - 2 * _BTN_W - 8
_CANCEL_X = _PAD_R - _BTN_W


class DbPathDialog:
    """Окно выбора файла БД (по размерам и позиции — как окно прогресса)."""

    def __init__(self, master: tk.Misc, current_path: str = '',
                 title: str = 'KUBATRON — база данных SQLite'):
        self.master = master
        self.result: Optional[str] = None
        self._closed = False
        self._placement = (0, 0)
        self._drag_origin = None
        self._plate = None
        self._plate_photo = None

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
        # overrideredirect на Windows создаёт окно без owner — держим поверх
        try:
            self.top.attributes('-topmost', True)
        except tk.TclError:
            pass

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

        self.path_var = tk.StringVar(master=self.top, value=str(current_path or ''))
        self.status_var = tk.StringVar(master=self.top, value='')

        self._build_chrome(title)
        self._build_body()
        self._center_on_parent()
        self._bind_drag(self.canvas)
        try:
            self.top.protocol('WM_DELETE_WINDOW', self._cancel)
        except tk.TclError:
            pass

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
        self._close_btn.bind('<Button-1>', lambda _e: self._cancel())
        self._close_btn.bind('<Enter>',
                             lambda _e: self._close_btn.configure(fg=FG))
        self._close_btn.bind('<Leave>',
                             lambda _e: self._close_btn.configure(fg=DISABLED))

    def _flat_button(self, x: int, y: int, width: int, height: int,
                     text: str, bg: str, hover: str, active: str,
                     command, fg: str = FG, font=FONT_BTN,
                     parent_bg: Optional[str] = None) -> tk.Button:
        """Прямоугольная кнопка без рамки и скруглений (border 0)."""
        base = parent_bg if parent_bg is not None else self._bg(
            x + width // 2, y + height // 2)
        btn = tk.Button(
            self.top, text=text, command=command, bg=bg, fg=fg,
            activebackground=active, activeforeground=fg,
            font=font, relief=tk.FLAT, bd=0, highlightthickness=0,
            padx=0, pady=0, cursor='hand2', takefocus=0,
        )
        btn.place(x=x, y=y, width=width, height=height)
        btn.bind('<Enter>', lambda _e: btn.configure(bg=hover))
        btn.bind('<Leave>', lambda _e: btn.configure(bg=bg))
        btn._base_bg = bg          # type: ignore[attr-defined]
        btn._hover_bg = hover      # type: ignore[attr-defined]
        return btn

    def _build_body(self) -> None:
        self._title_label = tk.Label(
            self.top, text='База данных SQLite', bg=self._bg(80, 38),
            fg=FG, font=FONT_HEAD, anchor='w', padx=0, pady=0)
        self._title_label.place(x=_PAD_L, y=29)
        self._bind_drag(self._title_label)

        tk.Label(
            self.top, text='Файл базы данных:', bg=self._bg(80, 68),
            fg=MUTED, font=FONT_SMALL, anchor='w', padx=0, pady=0,
        ).place(x=_PAD_L, y=64)

        self.path_entry = tk.Entry(
            self.top, textvariable=self.path_var, bg=FIELD_BG, fg=FG,
            insertbackground=FG, relief=tk.FLAT, highlightthickness=1,
            highlightbackground=LOG_BORDER, highlightcolor=ACCENT,
            font=FONT_MONO, bd=0,
        )
        self.path_entry.place(x=_PAD_L, y=86, width=_PAD_R - _PAD_L, height=26)

        self.status_label = tk.Label(
            self.top, textvariable=self.status_var, bg=self._bg(80, 120),
            fg=ACCENT, font=FONT_SMALL, anchor='w', padx=0, pady=0)
        self.status_label.place(x=_PAD_L, y=118)

        self.choose_btn = self._flat_button(
            _PAD_L, 148, 140, 26, 'Выбрать файл…',
            GHOST_BG, GHOST_HOVER, '#465056', self._choose_file,
            font=FONT_SMALL,
        )
        self.accept_btn = self._flat_button(
            _OK_X, _BTN_Y, _BTN_W, _BTN_H, 'ОК',
            ACCENT_MAGENTA, OK_HOVER, '#00695C', self._accept,
        )
        self.cancel_btn = self._flat_button(
            _CANCEL_X, _BTN_Y, _BTN_W, _BTN_H, 'Отмена',
            CANCEL_BG, CANCEL_HOVER, CANCEL_ACTIVE, self._cancel,
        )

    def _center_on_parent(self) -> None:
        """Поставить окно по центру родителя (или экрана) — как прогресс-бар."""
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
    # Действия
    # ------------------------------------------------------------------
    def _initial_dir(self) -> str:
        """Стартовая папка диалога: папка текущего файла БД (или домашняя)."""
        text = self.path_var.get().strip()
        if text:
            folder = Path(text).expanduser()
            if folder.is_dir():
                return str(folder)
            if folder.parent.is_dir():
                return str(folder.parent)
        return str(Path.home())

    def _choose_file(self) -> None:
        """Открыть системный диалог выбора файла БД."""
        try:
            chosen = filedialog.askopenfilename(
                parent=self.top,
                title='Выбрать файл базы данных SQLite',
                initialdir=self._initial_dir(),
                filetypes=[('SQLite', '*.sqlite3 *.db *.sqlite'),
                           ('Все файлы', '*.*')],
            )
        except Exception as exc:  # noqa: BLE001
            self.status_var.set(f'Ошибка диалога: {exc}')
            return
        if not chosen:
            return
        self.path_var.set(str(chosen))
        self.status_var.set('Файл выбран — нажмите «ОК»')

    def _accept(self) -> None:
        """Подтвердить выбор: вернуть путь (пустой путь не принимается)."""
        text = self.path_var.get().strip()
        if not text:
            self.status_var.set('Укажите путь к файлу базы данных')
            return
        self.result = text
        self._close()

    def _cancel(self) -> None:
        """Отмена: путь не меняется."""
        self.result = None
        self._close()

    def _close(self) -> None:
        self._closed = True
        try:
            self.top.destroy()
        except tk.TclError:
            pass

    def show(self) -> Optional[str]:
        """Показать окно модально и вернуть выбранный путь (или None)."""
        try:
            self.top.wait_window(self.top)
        except tk.TclError:
            pass
        return self.result


__all__ = ['DbPathDialog']
