# -*- coding: utf-8 -*-
"""
Окно «Настройка подключения БД» — выбор файла базы данных SQLite.

``DbPathDialog`` — безрамочное окно ``tk.Toplevel`` 460×310 (фон —
та же пластина с градиентом, что у окна прогресса, но своего размера):
центрируется относительно родителя, поверх остальных окон (``-topmost``),
перетаскивается за заголовок. Палитра — как у главного окна и окна
прогресса: фон ``#3C4043``, панель ``#2F3337``, поле ``#2A2E31``, акцент
``#90CAF9``; кнопка «Отмена» — красная ``#B5544A`` без скруглений
(border 0, ``CANCEL_RADIUS = 0``), «ОК» — бирюзовая.

Внутри:
- chrome-заголовок «Настройка подключения БД» (без KUBATRON) и «✕»
  (закрытие = отмена);
- крупный заголовок «База данных SQLite <версия>» — версия библиотеки
  SQLite из stdlib (``sqlite_library_version()``, не хардкод);
- подпись «Файл базы данных» и поле с текущим путём;
- инфоблок (4 строки, Consolas): статус фоновой проверки, путь, статус
  SQLite и схема, размер/записи/ВЭУ — зелёный ``#A5D6A7``, когда всё ОК,
  и красный ``#EF9A9A`` при предупреждении (нет файла, битый файл, скан с
  ошибками и т.п.); высота блока считается по метрикам шрифта, чтобы все
  4 строки были видны целиком;
- строка статуса действий (под инфоблоком);
- один ряд кнопок внизу: «Выбрать файл…» (широкая, слева), «ОК» и
  «Отмена» (справа) — как в макете, текст инфоблока ничем не перекрыт.

Информацию поставляет ``info_provider(path) -> (lines, ok)`` (в
Retrospective — статус скана + read-only проба файла); по умолчанию —
``probe_db_file`` + ``format_size``. Раз в секунду блок обновляется
(тикает обратный отсчёт «следующая через MM:SS»).

``show()`` возвращает выбранный путь (str) или ``None`` при отмене.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog
from typing import Callable, List, Optional, Tuple

from kubatron.store import (
    format_size,
    probe_db_file,
    sqlite_library_version,
)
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
INFO_OK = '#A5D6A7'          # зелёный: всё ОК (как «подключена» в Retrospective)
INFO_WARN = '#EF9A9A'        # красный: предупреждение (как ошибки в журнале)
INFO_PERIOD_MS = 1000        # период обновления обратного отсчёта
INFO_CACHE_S = 2.0           # кэш read-only пробы файла (по mtime/size)

# Окно «Настройка подключения БД» (шире и выше окна прогресса, чтобы
# инфоблок из 4 строк был виден целиком, а кнопки стояли в один ряд)
DIALOG_WIDTH = 460
DIALOG_HEIGHT = 310
DEFAULT_TITLE = 'Настройка подключения БД'
INFO_LINES = 4
INFO_FONT = ('Consolas', -12)     # 12 px: 4 строки читаемы и влезают в ширину
STATUS_FONT = FONT_SMALL

# Геометрия внутренних элементов (px внутри окна 460×310)
_PAD_L = 14
_PAD_R = DIALOG_WIDTH - _PAD_L            # 446
_BTN_H = 28
_BTN_W = 88                               # «ОК» и «Отмена» — равные
_BTN_Y = DIALOG_HEIGHT - 10 - _BTN_H      # 272
_CHOOSE_X = _PAD_L                        # 14
_CHOOSE_W = 240                           # 14…254
_OK_X = _CHOOSE_X + _CHOOSE_W + 8         # 262…350
_CANCEL_X = _OK_X + _BTN_W + 8            # 358…446
_INFO_X = _PAD_L
_INFO_Y = 122
_INFO_W = _PAD_R - _PAD_L                 # 432
_STATUS_Y = 202

InfoProvider = Callable[[str], Tuple[List[str], bool]]


def info_block_height(widget: tk.Misc, font=INFO_FONT,
                      lines: int = INFO_LINES) -> Tuple[int, int]:
    """Высота инфоблока под ``lines`` строк шрифта ``font`` и line-space.

    Возвращает ``(height_px, linespace_px)``: высота = все строки целиком
    + небольшой запас, чтобы 4-я строка не обрезалась при любом DPI.
    """
    try:
        metrics = tkfont.Font(root=widget, font=font)
        linespace = int(metrics.metrics('linespace'))
    except (tk.TclError, RuntimeError):
        linespace = 16
    linespace = max(10, linespace)
    return linespace * int(lines) + 6, linespace


def shorten_path(path: str, limit: int = 56) -> str:
    """Сократить длинный путь по центру: ``D:\\Coding\\…\\kubatron.sqlite3``."""
    text = str(path or '')
    if len(text) <= limit:
        return text
    keep = max(4, limit - 3)
    head = keep // 3
    tail = keep - head
    return f'{text[:head]}…{text[-tail:]}'


def default_info_provider(path: str) -> Tuple[List[str], bool]:
    """Инфоблок по умолчанию: read-only проба файла (без записи в БД)."""
    info = probe_db_file(path)
    shown = shorten_path(info['db_path'])
    if not info['exists']:
        return ([shown, 'SQLite: НЕТ ПОДКЛЮЧЕНИЯ • файл не найден',
                 'Файл будет создан при подтверждении'], False)
    if info['error']:
        return ([shown, f'SQLite: НЕТ ПОДКЛЮЧЕНИЯ • {info["error"]}', '—'],
                False)
    schema = info.get('schema_version')
    status = 'SQLite: подключена'
    if schema:
        status += f' • схема v{int(schema)}'
    return ([shown, status,
             f'{format_size(int(info["size_bytes"]))} • '
             f'записей: {int(info["records_total"])} • '
             f'ВЭУ: {int(info["turbines_total"])}'], True)


class DbPathDialog:
    """Окно выбора файла БД (по размерам и позиции — как окно прогресса)."""

    def __init__(self, master: tk.Misc, current_path: str = '',
                 title: str = DEFAULT_TITLE,
                 info_provider: Optional[InfoProvider] = None,
                 engine_version: Optional[str] = None):
        self.master = master
        self.result: Optional[str] = None
        self.info_provider = info_provider or default_info_provider
        self.engine_version = str(engine_version or sqlite_library_version())
        self._closed = False
        self._info_timer: Optional[str] = None
        self._placement = (0, 0)
        self._drag_origin = None
        self._plate = None
        self._plate_photo = None
        self.info_height = 0
        self.info_linespace = 0

        self.top = tk.Toplevel(master)
        self.top.title(title)
        self.top.configure(bg=WIN_BG)
        self.top.overrideredirect(True)
        self.top.resizable(False, False)
        self.top.minsize(DIALOG_WIDTH, DIALOG_HEIGHT)
        try:
            self.top.transient(master)
        except tk.TclError:
            pass
        # overrideredirect на Windows создаёт окно без owner — держим поверх
        try:
            self.top.attributes('-topmost', True)
        except tk.TclError:
            pass

        self.canvas = tk.Canvas(self.top, width=DIALOG_WIDTH,
                                height=DIALOG_HEIGHT, bg=WIN_BG,
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        if _HAS_PIL:
            try:
                self._plate = _build_plate_image(DIALOG_WIDTH, DIALOG_HEIGHT)
            except Exception:
                self._plate = None
        if self._plate is not None:
            self._plate_photo = ImageTk.PhotoImage(self._plate, master=self.top)
            self.canvas.create_image(0, 0, image=self._plate_photo, anchor='nw')
        else:
            self.canvas.create_rectangle(
                0, 0, DIALOG_WIDTH, DIALOG_HEIGHT, fill=WIN_BG, outline='')

        self.path_var = tk.StringVar(master=self.top, value=str(current_path or ''))
        self.status_var = tk.StringVar(master=self.top, value='')
        self.info_var = tk.StringVar(master=self.top, value='')

        self._build_chrome(title)
        self._build_body()
        self._refresh_info()
        self._center_on_parent()
        self._bind_drag(self.canvas)
        self.path_entry.bind('<FocusOut>', lambda _e: self._refresh_info())
        self.path_entry.bind('<Return>', lambda _e: self._accept())
        try:
            self.top.bind('<Escape>', lambda _e: self._cancel())
        except tk.TclError:
            pass
        try:
            self.top.protocol('WM_DELETE_WINDOW', self._cancel)
        except tk.TclError:
            pass
        try:
            self._info_timer = self.top.after(INFO_PERIOD_MS, self._tick_info)
        except tk.TclError:
            self._info_timer = None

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
            self.top, text='✕', bg=self._bg(DIALOG_WIDTH - 22, 18),
            fg=DISABLED, font=FONT_CHROME, cursor='hand2', padx=0, pady=0)
        self._close_btn.place(x=DIALOG_WIDTH - 28, y=10, width=16, height=16)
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
        # Крупный заголовок с версией библиотеки SQLite (не хардкод)
        self._title_label = tk.Label(
            self.top, text=f'База данных SQLite {self.engine_version}',
            bg=self._bg(80, 44), fg=FG, font=FONT_HEAD, anchor='w',
            padx=0, pady=0)
        self._title_label.place(x=_PAD_L, y=32)
        self._bind_drag(self._title_label)

        tk.Label(
            self.top, text='Файл базы данных', bg=self._bg(80, 72),
            fg=MUTED, font=FONT_SMALL, anchor='w', padx=0, pady=0,
        ).place(x=_PAD_L, y=66)

        self.path_entry = tk.Entry(
            self.top, textvariable=self.path_var, bg=FIELD_BG, fg=FG,
            insertbackground=FG, relief=tk.FLAT, highlightthickness=1,
            highlightbackground=LOG_BORDER, highlightcolor=ACCENT,
            font=FONT_MONO, bd=0,
        )
        self.path_entry.place(x=_PAD_L, y=88, width=_INFO_W, height=26)

        # Инфоблок: 4 строки целиком — высота по метрикам шрифта
        self.info_height, self.info_linespace = info_block_height(
            self.top, INFO_FONT, INFO_LINES)
        self.info_label = tk.Label(
            self.top, textvariable=self.info_var, bg=self._bg(80, 140),
            fg=INFO_OK, font=INFO_FONT, anchor='nw', justify='left',
            padx=0, pady=0, wraplength=_INFO_W,
        )
        self.info_label.place(x=_INFO_X, y=_INFO_Y, width=_INFO_W,
                              height=self.info_height)

        self.status_label = tk.Label(
            self.top, textvariable=self.status_var, bg=self._bg(80, _STATUS_Y),
            fg=ACCENT, font=STATUS_FONT, anchor='w', padx=0, pady=0)
        self.status_label.place(x=_PAD_L, y=_STATUS_Y)

        # Один ряд кнопок: широкая «Выбрать файл…» слева, «ОК»/«Отмена» справа
        self.choose_btn = self._flat_button(
            _CHOOSE_X, _BTN_Y, _CHOOSE_W, _BTN_H, 'Выбрать файл…',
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

    # ------------------------------------------------------------------
    # Инфоблок (зелёный при ОК / красный при предупреждении)
    # ------------------------------------------------------------------
    def _refresh_info(self) -> None:
        """Перечитать инфоблок по текущему пути и раскрасить зелёным/красным."""
        if self._closed:
            return
        text = self.path_var.get().strip()
        if not text:
            lines, ok, color = ['Файл БД не выбран'], False, MUTED
        else:
            try:
                lines, ok = self.info_provider(text)
            except Exception as exc:  # noqa: BLE001 - сбой пробы не ломает окно
                lines, ok = [f'Ошибка проверки БД: {exc}'], False
            color = INFO_OK if ok else INFO_WARN
        try:
            self.info_var.set('\n'.join(str(line) for line in lines))
            self.info_label.configure(fg=color)
        except tk.TclError:
            pass

    def _tick_info(self) -> None:
        """Раз в секунду обновлять инфоблок (обратный отсчёт «следующая через»)."""
        self._info_timer = None
        if self._closed:
            return
        self._refresh_info()
        try:
            self._info_timer = self.top.after(INFO_PERIOD_MS, self._tick_info)
        except tk.TclError:
            self._info_timer = None

    def _center_on_parent(self) -> None:
        """Поставить окно по центру родителя (или экрана) — как прогресс-бар."""
        try:
            width = DIALOG_WIDTH
            height = DIALOG_HEIGHT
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
        self._refresh_info()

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
        if self._info_timer is not None:
            try:
                self.top.after_cancel(self._info_timer)
            except Exception:
                pass
            self._info_timer = None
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


__all__ = ['DbPathDialog', 'default_info_provider', 'shorten_path',
           'info_block_height', 'DIALOG_WIDTH', 'DIALOG_HEIGHT',
           'DEFAULT_TITLE', 'INFO_FONT', 'INFO_LINES', 'INFO_OK', 'INFO_WARN']
