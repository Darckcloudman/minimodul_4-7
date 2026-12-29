# -*- coding: utf-8 -*-
"""
KUBATRON — окно Retrospective (M6).

Ретроспектива виброскорости по одной ВЭУ из локальной БД SQLite:
- выбор ВЭУ (WTG1 … WTG57) и датчиков 01–08;
- график виброскорости (мм/с) по датам записей с кусочно-линейной
  шкалой зон ISO 10816-21 (A/B/C/D равной высоты 0…4);
- равномерная шкала «По порядку записей» (X = 0…N−1) и окно 30 записей
  с горизонтальной прокруткой;
- подсветка выбранной строки таблицы (мигающие маркеры + вертикальная
  линия), обратная связь «клик по графику → строка таблицы»;
- таблица записей (№, дата/время, RPM, кВт, зоны и мм/с по 01–08);
- гистограмма зон A/B/C/D по датчикам 01–08 справа от таблицы
  (NOT_COMPUTED — серой подписью «н/д N» под группой);
- фильтр по датам, экспорт текущей таблицы и статистики зон в CSV;
- строка состояния БД, сводка динамики по датчикам;
- выбор сетевой папки архивных записей («Путь к архивам»),
  фоновая проверка каждые 30 минут (``MonitorService``), ручное
  «Обновить БД» (все найденные архивы вносятся в БД), статус и
  сворачиваемый журнал сканирования — перенесено из окна Monitor;
- выбор файла БД шестерёнкой (⚙) — окно 392×262, как окно прогресса;
  шестерёнка красная, когда БД не подключена или не выбрана;
- настройки чекбоксов, путь к архивам и путь к БД сохраняются в
  ``~/.kubatron_settings.json`` и переживают перезапуск.

Окно открывается кнопкой «Retrospective» на главной панели KUBATRON.
"""

from __future__ import annotations

import csv
import json
import queue
import re
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib.dates as mdates
import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from kubatron.monitor import MonitorService, format_scan_summary
from kubatron.store import (
    ZONE_ORDER,
    Store,
    default_db_path,
    format_db_stats,
    velocity_to_level,
    zone_for_velocity,
    zone_thresholds,
)
from progress_window import (
    SCROLL_ARROW, SCROLL_ARROW_DIM, SCROLL_ARROW_H, SCROLL_ARROW_HOVER,
    SCROLL_THUMB, SCROLL_THUMB_HOVER, SCROLL_THUMB_W, SCROLL_W,
)

# Цвета 8 датчиков: одинаковые на графике, в полосе под чекбоксом и в подписи
SENSOR_COLORS = {
    1: '#2196F3',
    2: '#4CAF50',
    3: '#9C27B0',
    4: '#00BCD4',
    5: '#FF9800',
    6: '#F44336',
    7: '#E91E63',
    8: '#A1887F',
}

# Более светлые оттенки тех же цветов — для текста чекбоксов на тёмном фоне
SENSOR_TEXT_COLORS = {
    1: '#64B5F6',
    2: '#81C784',
    3: '#CE93D8',
    4: '#4DD0E1',
    5: '#FFB74D',
    6: '#EF5350',
    7: '#F48FB1',
    8: '#BCAAA4',
}

# Цвета зон ISO — палитра индикатора зон окна Monitor (ZONE_BAR_COLORS)
ZONE_COLORS = {'A': '#4CAF50', 'B': '#FDD835', 'C': '#FB8C00', 'D': '#E53935'}

BG = '#3C4043'
FG = '#ECEFF1'
PANEL_BG = '#2F3337'

# Гистограмма зон: тёмная палитра индикатора Monitor
HIST_BG = PANEL_BG          # фон панели/графика
HIST_AX_BG = '#2A2E31'      # фон поля шкал (BAR_BG монитора)
HIST_GRID = '#5A6065'       # линии сетки и осей
HIST_MUTED = '#9E9E9E'      # «н/д» (NOT_COMPUTED монитора)
TABLE_BORDER = '#5A6065'    # рамка поля таблицы (как у списка архивов)

# Файл настроек пользователя (общий с main.py: last_dir + ключи retro_*)
SETTINGS_PATH = Path.home() / '.kubatron_settings.json'
# Ключ пути к файлу БД в общем JSON настроек (переживает перезапуск)
DB_PATH_SETTINGS_KEY = 'db_path'

# Кнопка-шестерёнка выбора БД: обычная и красная (как «Отмена»), когда
# БД не подключена или не выбрана
GEAR_BG = '#56636A'
GEAR_HOVER = '#71838F'
GEAR_DISCONNECTED_BG = '#B5544A'
GEAR_DISCONNECTED_HOVER = '#C6685D'

# Чекбоксы: ключ -> (ключ в JSON, значение по умолчанию).
# Подсветка записи всегда включена и чекбоксом не управляется.
SETTINGS_KEYS = {
    'order': 'retro_order',
    'window': 'retro_window',
}
DEFAULT_OPTIONS = {
    'order': False,
    'window': False,
}

# Окно прокрутки в равномерном режиме, записей
WINDOW_SIZE = 30

# Подсказки к чекбоксам
OPTION_TOOLTIPS = {
    'order': 'X = 0…N−1 вместо дат, без временных провалов',
    'window': 'Окно 30 записей + горизонтальный скроллбар',
}

# Цвет и прозрачность линий границ годов на графике
YEAR_LINE_COLOR = '#546E7A'
YEAR_LINE_ALPHA = 0.45

# Цвет «приглушённых» линий датчиков при наведении на один из графиков
HOVER_DIM_COLOR = '#C5CCD0'
HOVER_LINE_WIDTH = 2.2        # активная (наведённая) линия
HOVER_DIM_LINE_WIDTH = 1.2    # остальные линии датчиков
BASE_LINE_WIDTH = 1.6         # обычная толщина линии датчика


def parse_recorded_at(value: Any) -> Optional[datetime]:
    """Разобрать дату/время записи из БД (ISO или ДД.ММ.ГГГГ)."""
    text = str(value or '').strip()
    if not text:
        return None
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%d %H:%M', '%Y-%m-%d',
                '%d.%m.%Y %H:%M:%S', '%d.%m.%Y %H:%M', '%d.%m.%Y',
                '%d/%m/%Y %H:%M:%S'):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def chronological_key(rec: Any) -> Tuple[int, datetime, int]:
    """Ключ хронологической сортировки: год, месяц, день, время, id."""
    dt = parse_recorded_at(getattr(rec, 'recorded_at', ''))
    try:
        rec_id = int(getattr(rec, 'id', 0) or 0)
    except (TypeError, ValueError):
        rec_id = 0
    if dt is not None:
        return 0, dt, rec_id
    return 1, datetime.max, rec_id


def sort_records_chronologically(records: Sequence[Any]) -> List[Any]:
    """Отсортировать записи строго по дате/времени (год, месяц, день, время)."""
    return sorted(records, key=chronological_key)


def _parse_filter_date(text: Any) -> Tuple[bool, Optional[date]]:
    """Разобрать дату фильтра (ДД.ММ.ГГГГ / ГГГГ-ММ-ДД); пусто — (True, None)."""
    value = str(text or '').strip()
    if not value:
        return True, None
    for fmt in ('%d.%m.%Y', '%Y-%m-%d', '%d.%m.%y'):
        try:
            return True, datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return False, None


def slope_per_week(points: Sequence[Tuple[datetime, float]]) -> Optional[float]:
    """Наклон тренда по МНК в мм/с за неделю; None, если точек < 2."""
    clean = [(dt, float(value)) for dt, value in points
             if dt is not None and value is not None]
    if len(clean) < 2:
        return None
    base = clean[0][0]
    xs = [(dt - base).total_seconds() / 604800.0 for dt, _ in clean]
    ys = [value for _, value in clean]
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom <= 0:
        return None
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom


def markevery_for(count: int) -> int:
    """Прореживание маркеров: при 500+ точках рисуем не каждую."""
    count = int(count)
    if count <= 500:
        return 1
    return max(1, count // 200)


def format_zone_tooltip(sensor_id: int, zone: str, count: int,
                        total: int) -> str:
    """Текст подсказки гистограммы с пояснением, что это записи в БД.

    Пример: «Датчик 06 | Зона B: 12 из 51 записей в БД (23.5 %)».
    """
    sid = int(sensor_id)
    if total <= 0:
        return f'Датчик {sid:02d} | нет записей в БД'
    if zone == 'NOT_COMPUTED':
        return (f'Датчик {sid:02d} | нет данных: {count} из {total} '
                f'записей в БД')
    pct = count / total * 100.0
    return (f'Датчик {sid:02d} | Зона {zone}: {count} из {total} '
            f'записей в БД ({pct:.1f} %)')


def load_retro_settings(path: Optional[Any] = None) -> Dict[str, bool]:
    """Прочитать настройки чекбоксов Retrospective из JSON (с умолчаниями)."""
    target = Path(path) if path is not None else SETTINGS_PATH
    result = dict(DEFAULT_OPTIONS)
    try:
        data = json.loads(target.read_text(encoding='utf-8'))
    except Exception:
        return result
    if not isinstance(data, dict):
        return result
    for key, storage_key in SETTINGS_KEYS.items():
        if storage_key in data:
            result[key] = bool(data[storage_key])
    if not result['order']:
        result['window'] = False
    return result


def save_retro_settings(options: Dict[str, bool],
                        path: Optional[Any] = None) -> bool:
    """Сохранить настройки Retrospective в общий JSON, не затирая прочие ключи."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        data: Dict[str, Any] = {}
        if target.exists():
            try:
                loaded = json.loads(target.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        for key, storage_key in SETTINGS_KEYS.items():
            data[storage_key] = bool(options.get(key, DEFAULT_OPTIONS[key]))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding='utf-8')
        return True
    except Exception:
        return False


def load_db_path(path: Optional[Any] = None) -> Optional[str]:
    """Прочитать сохранённый путь к файлу БД из JSON настроек."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        data = json.loads(target.read_text(encoding='utf-8'))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    value = data.get(DB_PATH_SETTINGS_KEY)
    if not value:
        return None
    return str(value)


def save_db_path(db_path: Optional[Any], path: Optional[Any] = None) -> bool:
    """Сохранить путь к файлу БД, не затирая прочие ключи JSON настроек."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        data: Dict[str, Any] = {}
        if target.exists():
            try:
                loaded = json.loads(target.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        if db_path:
            data[DB_PATH_SETTINGS_KEY] = str(db_path)
        else:
            data.pop(DB_PATH_SETTINGS_KEY, None)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding='utf-8')
        return True
    except Exception:
        return False


class _Tooltip:
    """Простая всплывающая подсказка для Tk-виджета."""

    def __init__(self, widget: tk.Misc, text: str):
        self.widget = widget
        self.text = text
        self.tip: Optional[tk.Toplevel] = None
        widget.bind('<Enter>', self._show, add='+')
        widget.bind('<Leave>', self._hide, add='+')
        widget.bind('<ButtonPress>', self._hide, add='+')

    def _show(self, event=None) -> None:
        if self.tip is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 16
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            self.tip = tk.Toplevel(self.widget)
            self.tip.wm_overrideredirect(True)
            self.tip.wm_geometry(f'+{x}+{y}')
            tk.Label(
                self.tip, text=self.text, bg='#37474F', fg=FG,
                font=('Segoe UI', 8), padx=6, pady=3,
                wraplength=320, justify='left',
            ).pack()
        except tk.TclError:
            self.tip = None

    def _hide(self, event=None) -> None:
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None


class _PillScrollbar(tk.Canvas):
    """Вертикальный скроллбар как в окне прогресса: ▲/▼ и ползунок-«пилюля»."""

    def __init__(self, master: tk.Misc, command=None, **kwargs: Any) -> None:
        kwargs.setdefault('width', SCROLL_W)
        kwargs.setdefault('bg', PANEL_BG)
        kwargs.setdefault('highlightthickness', 0)
        kwargs.setdefault('bd', 0)
        kwargs.setdefault('cursor', 'hand2')
        super().__init__(master, **kwargs)
        self._command = command
        self._range = (0.0, 1.0)
        self._hover = False
        self._dragging = False
        self.bind('<Configure>', lambda _e: self._draw())
        self.bind('<Button-1>', self._press)
        self.bind('<B1-Motion>', self._motion)
        self.bind('<ButtonRelease-1>', self._release)
        self.bind('<Enter>', self._enter)
        self.bind('<Leave>', self._leave)
        self.bind('<MouseWheel>', self._wheel)

    def set(self, first: Any, last: Any) -> None:
        """Вызывается Treeview через yscrollcommand."""
        try:
            self._range = (float(first), float(last))
        except (TypeError, ValueError):
            return
        self._draw()

    @staticmethod
    def _track(height: int) -> Tuple[int, int]:
        """Область трека между стрелками: (top, height)."""
        top = SCROLL_ARROW_H + 1
        return top, max(1, height - 2 * SCROLL_ARROW_H - 2)

    def _draw(self) -> None:
        try:
            self.delete('all')
            height = self.winfo_height()
        except tk.TclError:
            return
        if height <= 2 * SCROLL_ARROW_H + 4:
            return
        cx = SCROLL_W / 2
        first, last = self._range
        scrollable = (last - first) < 0.999
        color = SCROLL_ARROW_HOVER if self._hover else SCROLL_ARROW
        if not scrollable:
            color = SCROLL_ARROW_DIM
        try:
            self.create_polygon(
                cx - 4, SCROLL_ARROW_H - 3, cx + 4, SCROLL_ARROW_H - 3,
                cx, 2, fill=color, outline='', tags=('arrow', 'arrow_up'))
            self.create_polygon(
                cx - 4, height - SCROLL_ARROW_H + 3,
                cx + 4, height - SCROLL_ARROW_H + 3,
                cx, height - 2, fill=color, outline='',
                tags=('arrow', 'arrow_down'))
            if not scrollable:
                return
            top, track_h = self._track(height)
            y0 = top + first * track_h
            y1 = top + last * track_h
            min_h = SCROLL_THUMB_W + 4
            if y1 - y0 < min_h:
                y1 = min(top + track_h, y0 + min_h)
                y0 = max(top, y1 - min_h)
            thumb_color = SCROLL_THUMB_HOVER if self._hover else SCROLL_THUMB
            r = SCROLL_THUMB_W / 2
            self.create_line(cx, y0 + r, cx, y1 - r, width=SCROLL_THUMB_W,
                             fill=thumb_color, capstyle=tk.ROUND,
                             tags='thumb')
        except tk.TclError:
            pass

    def _scroll_by(self, steps: int) -> None:
        if self._command:
            self._command('scroll', steps, 'units')

    def _press(self, event: Any) -> None:
        try:
            height = max(1, self.winfo_height())
        except tk.TclError:
            return
        if event.y < SCROLL_ARROW_H:
            self._scroll_by(-3)
            return
        if event.y > height - SCROLL_ARROW_H:
            self._scroll_by(3)
            return
        self._dragging = True
        self._drag_to(event.y)

    def _motion(self, event: Any) -> None:
        if self._dragging:
            self._drag_to(event.y)

    def _release(self, _event: Any = None) -> None:
        self._dragging = False

    def _drag_to(self, y: float) -> None:
        try:
            height = max(1, self.winfo_height())
        except tk.TclError:
            return
        first, last = self._range
        span = last - first
        if span >= 0.999 or not self._command:
            return
        top, track_h = self._track(height)
        frac = (y - top) / track_h - span / 2.0
        frac = max(0.0, min(1.0 - span, frac))
        self._command('moveto', frac)

    def _enter(self, _event: Any = None) -> None:
        self._hover = True
        self._draw()

    def _leave(self, _event: Any = None) -> None:
        self._hover = False
        self._draw()

    def _wheel(self, event: Any) -> None:
        steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
        self._scroll_by(steps * 3)


def attach_tooltip(widget: tk.Misc, text: str) -> tk.Misc:
    """Прикрепить подсказку к виджету и вернуть сам виджет."""
    widget._tooltip = _Tooltip(widget, text)  # type: ignore[attr-defined]
    return widget


class RetrospectiveWindow:
    """Окно ретроспективы виброскорости по ВЭУ из локальной БД."""

    def __init__(self, root: tk.Tk, db_path: Optional[str] = None,
                 settings_path: Optional[Any] = None,
                 initial_wtg: Optional[str] = None):
        self.root = root
        self.settings_path = (Path(settings_path) if settings_path is not None
                              else SETTINGS_PATH)
        # Путь к БД: явный аргумент → сохранённый в настройках → по умолчанию.
        # Сохранённый путь переживает перезапуск приложения.
        saved_db = (db_path if db_path is not None
                    else load_db_path(self.settings_path))
        self._db_path = str(saved_db) if saved_db else str(default_db_path())
        self.store = Store(self._db_path)
        self._gear_connected: Optional[bool] = None
        self._options_state = load_retro_settings(self.settings_path)
        # ВЭУ, которую нужно выбрать при первом заполнении списка
        # (переход из окна Monitor по кнопке «Открыть в Retrospective»)
        self._initial_wtg: Optional[str] = initial_wtg

        self._all_records: List[Any] = []
        self._records: List[Any] = []
        self._record_by_id: Dict[int, Any] = {}
        self._x_by_id: Dict[int, float] = {}
        self._wtg: Optional[str] = None
        self._sort_col: Optional[str] = None
        self._sort_reverse = False
        self._chart_points: List[Dict[str, Any]] = []
        self._gap_points: List[float] = []
        self._sensor_vars: Dict[int, tk.BooleanVar] = {}
        self._sensor_checks: Dict[int, tk.Checkbutton] = {}
        self.sensor_color_bars: Dict[int, tk.Frame] = {}
        self._option_checks: Dict[str, tk.Checkbutton] = {}

        # Фильтр по датам
        self._filter_from: Optional[date] = None
        self._filter_to: Optional[date] = None

        # Подсветка выбранной записи (всегда включена) и точка под курсором
        self._selected_record_id: Optional[int] = None
        self._highlight = None
        self._hover_marker = None
        self._vline = None
        # Линии датчиков на графике: sid -> Line2D; приглушение при наведении
        self._sensor_lines: Dict[int, Any] = {}
        self._hover_sensor_id: Optional[int] = None

        # Прокрутка равномерной шкалы
        self._scroll_start = 0
        self._scrollbar_visible = False

        # Гистограмма зон
        self._zone_stats: Dict[int, Dict[str, int]] = {}
        self._zone_total = 0
        self._hist_bars: Dict[Tuple[int, str], Any] = {}
        self._hist_visible = True

        # Линии границ годов на графике (пунктир + подписи)
        self._year_lines: List[Any] = []
        self._year_labels: List[Any] = []
        self._year_xs: List[float] = []
        self.refresh_btn: Optional[tk.Button] = None
        self.export_btn: Optional[tk.Button] = None

        # master=root обязателен: в главном окне KUBATRON уже есть свой Tk-корень
        # (TkAgg), и переменная без master привязалась бы к чужому интерпретатору.
        self._wtg_var = tk.StringVar(master=root)
        self._hover_var = tk.StringVar(
            master=root,
            value='Наведите курсор на точку графика — появится подпись записи.',
        )
        self._hist_hover_var = tk.StringVar(
            master=root,
            value='Наведите курсор на столбец — состав зон датчика.',
        )
        self._date_from_var = tk.StringVar(master=root, value='')
        self._date_to_var = tk.StringVar(master=root, value='')
        self._last_change_token: Optional[Tuple[int, int]] = None

        # Сканирование сетевой папки архивных записей (перенесено из Monitor)
        self._scan_events: 'queue.Queue[Tuple[str, Any]]' = queue.Queue()
        self._scan_events_job: Optional[str] = None
        self._scan_tick_job: Optional[str] = None
        self._scan_log_visible = False
        self._scanning = False
        self._closed = False
        self._scan_service = MonitorService(
            db_path=self._db_path, settings_path=self.settings_path,
            on_event=self._enqueue_scan_event,
        )
        self.path_btn: Optional[tk.Button] = None
        self.path_label: Optional[tk.Label] = None
        self.check_btn: Optional[tk.Button] = None
        self.gear_btn: Optional[tk.Button] = None
        self.scan_log_btn: Optional[tk.Button] = None
        self.scan_status_label: Optional[tk.Label] = None

        self._build_ui()
        self.refresh()
        self._schedule_auto_refresh()
        self._refresh_path_label()
        self._update_scan_status()
        self._append_scan_log(
            'KUBATRON – Retrospective: фоновая проверка каждые '
            f'{self._scan_service.config.get("poll_interval_minutes", 30)} мин')
        if self._scan_service.root_path is not None:
            try:
                self._scan_service.start()
            except Exception:
                pass
        self._schedule_scan_events()
        self._schedule_scan_tick()

    # ------------------------------------------------------------------
    # Интерфейс
    # ------------------------------------------------------------------
    def _option_check(self, parent: tk.Misc, key: str, text: str,
                      variable: tk.BooleanVar) -> tk.Checkbutton:
        check = tk.Checkbutton(
            parent, text=text, variable=variable,
            command=self._on_option_changed,
            bg=BG, fg=FG, selectcolor='#78909C',
            activebackground=BG, activeforeground=FG,
            disabledforeground='#777777',
            font=('Segoe UI', 9), highlightthickness=0, bd=0,
            padx=2, pady=0,
        )
        attach_tooltip(check, OPTION_TOOLTIPS[key])
        self._option_checks[key] = check
        return check

    def _build_ui(self) -> None:
        self.root.title('KUBATRON — Retrospective')
        self.root.geometry('1360x960')
        self.root.configure(bg=BG)

        # Панель работы с БД — компактно в правом верхнем углу окна:
        # строка 1 — статус слева + кнопки справа (Путь к архивам, ⚙,
        # Обновить БД, Журнал); строка 2 — текущий путь к архивам.
        scan_bar = tk.Frame(self.root, bg=BG)
        scan_bar.pack(fill=tk.X, padx=10, pady=(6, 0))
        buttons_row = tk.Frame(scan_bar, bg=BG)
        buttons_row.pack(fill=tk.X)

        compact_btn = dict(
            fg='white', font=('Segoe UI', 8, 'bold'),
            relief=tk.FLAT, bd=0, highlightthickness=0, padx=8, pady=1,
            cursor='hand2', takefocus=0,
        )
        self.scan_log_btn = tk.Button(
            buttons_row, text='Журнал', command=self._toggle_scan_log,
            bg='#455A64', activebackground='#607D8B', activeforeground='white',
            **compact_btn,
        )
        self.scan_log_btn.pack(side=tk.RIGHT, padx=(2, 0))
        self.check_btn = tk.Button(
            buttons_row, text='Обновить БД', command=self._check_scan_now,
            bg='#00897B', activebackground='#4DB6AC', activeforeground='white',
            **compact_btn,
        )
        self.check_btn.pack(side=tk.RIGHT, padx=(2, 0))
        attach_tooltip(
            self.check_btn,
            'Найти архивы в папке «Путь к архивам» и внести новые в БД')
        self.gear_btn = tk.Button(
            buttons_row, text='⚙', command=self._open_db_dialog,
            bg=GEAR_BG, activebackground=GEAR_HOVER, activeforeground='white',
            fg='white', font=('Segoe UI', 10), relief=tk.FLAT, bd=0,
            highlightthickness=0, padx=4, pady=0, cursor='hand2', takefocus=0,
        )
        self.gear_btn.pack(side=tk.RIGHT, padx=(2, 0))
        attach_tooltip(self.gear_btn, 'Выбор файла базы данных SQLite')
        self.path_btn = tk.Button(
            buttons_row, text='Путь к архивам',
            command=self._choose_scan_path, bg='#2196F3',
            activebackground='#1976D2', activeforeground='white',
            **compact_btn,
        )
        self.path_btn.pack(side=tk.RIGHT, padx=(2, 0))
        attach_tooltip(
            self.path_btn, 'Папка архивных записей сервера диагностики')

        self.scan_status_label = tk.Label(
            buttons_row, text='Ожидание проверки…', bg=BG, fg='#B0BEC5',
            font=('Consolas', 8), anchor='w',
        )
        self.scan_status_label.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.path_label = tk.Label(
            scan_bar, text='Путь не выбран', bg=BG, fg='#90CAF9',
            font=('Consolas', 8), anchor='w',
        )
        self.path_label.pack(fill=tk.X, pady=(1, 0))
        attach_tooltip(
            self.path_label, 'Папка архива сервера диагностики не выбрана')

        self.db_label = tk.Label(
            self.root, text='SQLite: …', bg=BG, fg='#A5D6A7',
            font=('Segoe UI', 9), anchor='w', justify='left',
        )
        self.db_label.pack(fill=tk.X, padx=10, pady=(0, 2))

        top = tk.Frame(self.root, bg=BG)
        top.pack(fill=tk.X, padx=10, pady=4)

        tk.Label(top, text='ВЭУ:', bg=BG, fg=FG,
                 font=('Segoe UI', 9, 'bold')).pack(side=tk.LEFT)
        style = ttk.Style(self.root)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('Retro.TCombobox', fieldbackground=PANEL_BG,
                        background='#455A64', foreground=FG, arrowcolor='white')
        style.map('Retro.TCombobox',
                  fieldbackground=[('readonly', PANEL_BG)],
                  foreground=[('readonly', FG)],
                  selectbackground=[('readonly', PANEL_BG)],
                  selectforeground=[('readonly', FG)])
        self.root.option_add('*TCombobox*Listbox.background', PANEL_BG)
        self.root.option_add('*TCombobox*Listbox.foreground', FG)
        self.root.option_add('*TCombobox*Listbox.selectBackground', '#1565C0')
        self.root.option_add('*TCombobox*Listbox.selectForeground', 'white')
        self.wtg_combo = ttk.Combobox(
            top, textvariable=self._wtg_var, state='readonly', width=20,
            font=('Segoe UI', 9), style='Retro.TCombobox',
        )
        self.wtg_combo.pack(side=tk.LEFT, padx=(4, 14))
        self.wtg_combo.bind('<<ComboboxSelected>>', self._on_wtg_changed)
        self._wtg_var.trace_add('write', self._on_wtg_var_changed)

        tk.Label(top, text='Датчики:', bg=BG, fg=FG,
                 font=('Segoe UI', 9, 'bold')).pack(side=tk.LEFT, padx=(0, 4))
        sensors_frame = tk.Frame(top, bg=BG)
        sensors_frame.pack(side=tk.LEFT)
        for sid in range(1, 9):
            column = tk.Frame(sensors_frame, bg=BG)
            column.pack(side=tk.LEFT, padx=2)
            var = tk.BooleanVar(master=self.root, value=True)
            self._sensor_vars[sid] = var
            check = tk.Checkbutton(
                column, text=f'{sid:02d}', variable=var,
                command=self._redraw_chart,
                bg=BG, fg=SENSOR_TEXT_COLORS[sid], selectcolor='#78909C',
                activebackground=BG, activeforeground=SENSOR_TEXT_COLORS[sid],
                font=('Segoe UI', 9, 'bold'), highlightthickness=0, bd=0,
                padx=0, pady=0,
            )
            check.pack(anchor='center')
            self._sensor_checks[sid] = check
            # Цветная полоса под чекбоксом: цвет датчика виден всегда,
            # в том числе когда галочка снята (линия на графике скрыта).
            bar = tk.Frame(column, bg=SENSOR_COLORS[sid], height=4, width=28)
            bar.pack(fill=tk.X, pady=(1, 0))
            bar.pack_propagate(False)
            self.sensor_color_bars[sid] = bar

        # Кнопки — сразу справа от датчиков, не прижаты к правому краю
        self.refresh_btn = tk.Button(
            top, text='Обновить', command=self.refresh, bg='#2196F3', fg='white',
            activebackground='#1976D2', activeforeground='white',
            font=('Segoe UI', 9, 'bold'), relief=tk.FLAT, padx=12,
        )
        self.refresh_btn.pack(side=tk.LEFT, padx=(28, 6))
        self.export_btn = tk.Button(
            top, text='Экспорт CSV', command=self._export_csv_dialog,
            bg='#455A64', fg='white', activebackground='#607D8B',
            activeforeground='white', font=('Segoe UI', 9, 'bold'),
            relief=tk.FLAT, padx=10,
        )
        self.export_btn.pack(side=tk.LEFT)

        # Полоса режимов: 2 чекбокса + фильтр по датам + сброс
        options = tk.Frame(self.root, bg=BG)
        options.pack(fill=tk.X, padx=10, pady=(0, 2))

        self._order_var = tk.BooleanVar(
            master=self.root, value=bool(self._options_state['order']))
        self._window_var = tk.BooleanVar(
            master=self.root, value=bool(self._options_state['window']))

        self._option_check(options, 'order', 'По порядку записей',
                           self._order_var).pack(side=tk.LEFT, padx=(0, 6))
        window_check = self._option_check(
            options, 'window', 'Фикс. шаг + прокрутка', self._window_var)
        window_check.pack(side=tk.LEFT, padx=(0, 12))

        tk.Label(options, text='Даты с', bg=BG, fg='#B0BEC5',
                 font=('Segoe UI', 8)).pack(side=tk.LEFT)
        tk.Entry(
            options, textvariable=self._date_from_var, width=11,
            bg=PANEL_BG, fg=FG, insertbackground=FG, relief=tk.FLAT,
            font=('Consolas', 9),
        ).pack(side=tk.LEFT, padx=(4, 4))
        tk.Label(options, text='по', bg=BG, fg='#B0BEC5',
                 font=('Segoe UI', 8)).pack(side=tk.LEFT)
        tk.Entry(
            options, textvariable=self._date_to_var, width=11,
            bg=PANEL_BG, fg=FG, insertbackground=FG, relief=tk.FLAT,
            font=('Consolas', 9),
        ).pack(side=tk.LEFT, padx=(4, 4))
        tk.Button(
            options, text='Применить', command=self._apply_date_filter,
            bg='#455A64', fg='white', activebackground='#607D8B',
            activeforeground='white', font=('Segoe UI', 8),
            relief=tk.FLAT, padx=8, pady=0,
        ).pack(side=tk.LEFT, padx=(2, 6))
        tk.Button(
            options, text='Сброс', command=self._reset_view,
            bg='#455A64', fg='white', activebackground='#607D8B',
            activeforeground='white', font=('Segoe UI', 8),
            relief=tk.FLAT, padx=8, pady=0,
        ).pack(side=tk.LEFT)

        self.chart_frame = tk.Frame(self.root, bg=BG)
        self.chart_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        self.fig = Figure(figsize=(12, 4.0), dpi=100, facecolor='white')
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.chart_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self._x_scrollbar = ttk.Scrollbar(
            self.chart_frame, orient=tk.HORIZONTAL, command=self._on_x_scroll)
        self.canvas.mpl_connect('motion_notify_event', self._on_mouse_move)
        self.canvas.mpl_connect('button_press_event', self._on_chart_click)
        self.canvas.mpl_connect('scroll_event', self._on_scroll)

        tk.Label(
            self.root, textvariable=self._hover_var, bg=BG, fg='#90CAF9',
            font=('Consolas', 9), anchor='w',
        ).pack(fill=tk.X, padx=10)

        # Нижняя часть: таблица 65 % / гистограмма зон 35 %
        self.paned = tk.PanedWindow(
            self.root, orient=tk.HORIZONTAL, bg=BG,
            sashwidth=4, bd=0, sashrelief=tk.FLAT, showhandle=False,
        )
        self.paned.pack(fill=tk.BOTH, expand=False, padx=10, pady=4)
        self.table_frame = tk.Frame(self.paned, bg=BG)
        self.hist_frame = tk.Frame(self.paned, bg=BG)

        style.configure('Retro.Treeview', background=PANEL_BG,
                        fieldbackground=PANEL_BG, foreground=FG,
                        rowheight=22, font=('Consolas', 9),
                        borderwidth=0, relief='flat')
        style.configure('Retro.Treeview.Heading', background='#4A565E',
                        foreground='white', font=('Segoe UI', 9, 'bold'),
                        borderwidth=0, relief='flat')
        style.map('Retro.Treeview',
                  background=[('selected', '#4C5A63')],
                  foreground=[('selected', 'white')])
        # clam-тема подсвечивает заголовок при наведении светлым — гасим
        style.map('Retro.Treeview.Heading',
                  background=[('active', '#4A565E')],
                  foreground=[('active', 'white')])
        try:
            style.layout('Retro.Treeview',
                         [('Treeview.treearea', {'sticky': 'nswe'})])
        except tk.TclError:
            pass

        # Поле таблицы в рамке, как список архивов главного окна;
        # колонки компактные, сгруппированы слева, stretch=False —
        # свободное место справа остаётся под будущие тренды 01–08.
        self.table_box = tk.Frame(
            self.table_frame, bg=PANEL_BG,
            highlightbackground=TABLE_BORDER, highlightthickness=1, bd=0)
        self.table_box.pack(fill=tk.BOTH, expand=True)
        columns = ('number', 'recorded_at', 'rpm', 'power', 'zones',
                   'velocities', 'trends')
        headings = {
            'number': '№ записи',
            'recorded_at': 'Дата и время',
            'rpm': 'RPM',
            'power': 'кВт',
            'zones': 'Зоны 01–08',
            'velocities': 'Виброскорость 01–08, мм/с',
            'trends': '',
        }
        widths = {
            'number': 64, 'recorded_at': 140, 'rpm': 48, 'power': 48,
            'zones': 116, 'velocities': 336,
        }
        self.tree = ttk.Treeview(
            self.table_box, columns=columns, show='headings', height=8,
            style='Retro.Treeview',
        )
        for col in columns:
            if col == 'trends':
                self.tree.heading(col, text='')
                self.tree.column(col, width=120, minwidth=80, anchor='w',
                                 stretch=True)
                continue
            self.tree.heading(col, text=headings[col],
                              command=lambda c=col: self._sort_by(c))
            anchor = 'w' if col in ('recorded_at', 'zones', 'velocities') else 'center'
            self.tree.column(col, width=widths[col], anchor=anchor,
                             stretch=False)

        self.table_scrollbar = _PillScrollbar(
            self.table_box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=self.table_scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.table_scrollbar.pack(side=tk.RIGHT, fill=tk.Y,
                                  padx=(0, 2), pady=2)
        self.tree.bind('<MouseWheel>', self._on_tree_wheel)
        self.tree.tag_configure('zone_B', background='#3A3520')
        self.tree.tag_configure('zone_C', background='#4A2B12')
        self.tree.tag_configure('zone_D', background='#4A1818')
        self.tree.tag_configure('nodata', foreground='#9E9E9E')
        self.tree.bind('<<TreeviewSelect>>', self._on_tree_select)

        self.hist_fig = Figure(figsize=(4.4, 2.4), dpi=100, facecolor=HIST_BG)
        self.hist_ax = self.hist_fig.add_subplot(111)
        self.hist_ax.set_facecolor(HIST_AX_BG)
        self.hist_canvas = FigureCanvasTkAgg(self.hist_fig, master=self.hist_frame)
        self.hist_canvas.get_tk_widget().configure(
            bg=HIST_BG, highlightthickness=0, bd=0)
        self.hist_canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.hist_canvas.mpl_connect('motion_notify_event', self._on_hist_motion)
        tk.Label(
            self.hist_frame, textvariable=self._hist_hover_var, bg=BG,
            fg='#90CAF9', font=('Consolas', 8), anchor='w', justify='left',
            wraplength=420,
        ).pack(fill=tk.X)

        self.summary_label = tk.Label(
            self.root, text='Сводка динамики: нет данных', bg=BG, fg='#B0BEC5',
            font=('Consolas', 9), anchor='w', justify='left',
        )
        self.summary_label.pack(fill=tk.X, padx=10, pady=(2, 8))

        # Журнал сканирования сетевой папки — отдельное сворачиваемое окно,
        # чтобы не отнимать высоту у графика и сводки Retrospective.
        self.scan_log_window = tk.Toplevel(self.root)
        self.scan_log_window.withdraw()
        self.scan_log_window.title('KUBATRON — Журнал сканирования')
        try:
            self.scan_log_window.geometry('760x240')
            self.scan_log_window.configure(bg=BG)
            self.scan_log_window.protocol(
                'WM_DELETE_WINDOW', self._hide_scan_log)
        except tk.TclError:
            pass
        self.scan_log_frame = tk.Frame(self.scan_log_window, bg=BG)
        self.scan_log_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.scan_log_text = tk.Text(
            self.scan_log_frame, height=5, bg=PANEL_BG, fg=FG,
            insertbackground=FG, relief=tk.FLAT, font=('Consolas', 8),
            state=tk.DISABLED, wrap=tk.NONE,
        )
        scan_log_scroll = ttk.Scrollbar(
            self.scan_log_frame, orient=tk.VERTICAL,
            command=self.scan_log_text.yview)
        self.scan_log_text.configure(yscrollcommand=scan_log_scroll.set)
        self.scan_log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scan_log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.scan_log_text.tag_configure('error', foreground='#EF9A9A')
        self.scan_log_text.tag_configure('new', foreground='#A5D6A7')
        self.scan_log_text.tag_configure('warn', foreground='#FFB74D')
        self.scan_log_text.tag_configure('time', foreground='#78909C')

        # Начальное состояние чекбоксов/панелей: статистика зон всегда видна
        window_check.configure(
            state=tk.NORMAL if self._order_var.get() else tk.DISABLED)
        self._hist_visible = True
        self.paned.add(self.table_frame, stretch='always', minsize=420)
        self.paned.add(self.hist_frame, stretch='never', minsize=240)
        try:
            self.root.after_idle(self._apply_pane_layout)
        except tk.TclError:
            pass

    def _apply_pane_layout(self) -> None:
        """Выставить перегородку таблица/гистограмма в пропорции 65/35."""
        if not self._hist_visible:
            return
        try:
            self.root.update_idletasks()
            width = self.paned.winfo_width()
            if width > 20:
                self.paned.sash_place(0, int(width * 0.65), 1)
        except tk.TclError:
            pass

    def _options(self) -> Dict[str, bool]:
        """Текущее состояние чекбоксов."""
        return {
            'order': bool(self._order_var.get()),
            'window': bool(self._window_var.get()),
        }

    def _on_option_changed(self) -> None:
        """Обработчик чекбоксов: шкала и прокрутка (подсветка всегда включена)."""
        order = bool(self._order_var.get())
        if not order:
            self._window_var.set(False)
            self._scroll_start = 0
        self._option_checks['window'].configure(
            state=tk.NORMAL if order else tk.DISABLED)
        save_retro_settings(self._options(), self.settings_path)
        self._redraw_chart()

    # ------------------------------------------------------------------
    # Данные
    # ------------------------------------------------------------------
    def _current_wtg(self) -> Optional[str]:
        text = self._wtg_var.get().strip()
        if not text:
            return None
        return text.split(' (', 1)[0].strip() or None

    def _schedule_auto_refresh(self) -> None:
        """Раз в 2 секунды проверять, не появились ли новые записи в БД."""
        try:
            self.root.after(2000, self._auto_refresh)
        except tk.TclError:
            pass

    def _auto_refresh(self) -> None:
        """Автообновление: при изменении БД перечитать список ВЭУ и график."""
        if self._closed:
            return
        try:
            token = self.store.change_token()
            if token != self._last_change_token:
                self.refresh()
        except Exception:
            pass
        finally:
            self._schedule_auto_refresh()

    # ------------------------------------------------------------------
    # Сканирование сетевой папки архивных записей (перенесено из Monitor)
    # ------------------------------------------------------------------
    def _enqueue_scan_event(self, kind: str, payload: Any) -> None:
        self._scan_events.put((kind, payload))

    def _schedule_scan_events(self) -> None:
        if self._closed:
            return
        try:
            self._scan_events_job = self.root.after(150, self._drain_scan_events)
        except tk.TclError:
            self._scan_events_job = None

    def _drain_scan_events(self) -> None:
        self._scan_events_job = None
        if self._closed:
            return
        try:
            while True:
                kind, payload = self._scan_events.get_nowait()
                if kind == 'log':
                    text = str(payload)
                    self._append_scan_log(text, self._scan_log_tag_for(text))
                elif kind == 'scan_started':
                    self._scanning = True
                    self._update_scan_status()
                elif kind == 'scan_finished':
                    self._handle_scan_finished(payload)
        except queue.Empty:
            pass
        except tk.TclError:
            return
        self._schedule_scan_events()

    def _handle_scan_finished(self, result: Any) -> None:
        self._scanning = False
        if result is not None:
            try:
                self._append_scan_log(format_scan_summary(result))
            except Exception:
                pass
            try:
                self.refresh()
            except Exception:
                pass
        self._update_scan_status()

    def _append_scan_log(self, text: str, tag: Optional[str] = None) -> None:
        if not hasattr(self, 'scan_log_text'):
            return
        try:
            stamp = datetime.now().strftime('%H:%M:%S')
            self.scan_log_text.configure(state=tk.NORMAL)
            self.scan_log_text.insert(tk.END, f'[{stamp}] ', 'time')
            self.scan_log_text.insert(tk.END, f'{text}\n', tag or ())
            lines = int(self.scan_log_text.index('end-1c').split('.')[0])
            if lines > 1000:
                self.scan_log_text.delete('1.0', f'{lines - 1000}.0')
            self.scan_log_text.see(tk.END)
            self.scan_log_text.configure(state=tk.DISABLED)
        except tk.TclError:
            pass

    @staticmethod
    def _scan_log_tag_for(text: str) -> Optional[str]:
        if text.startswith('✗') or 'Ошибка' in text or 'недоступна' in text:
            return 'error'
        if '⚠' in text:
            return 'warn'
        if text.startswith('+ '):
            return 'new'
        return None

    def _toggle_scan_log(self) -> None:
        self._scan_log_visible = not self._scan_log_visible
        if self._scan_log_visible:
            try:
                self.scan_log_window.deiconify()
                self.scan_log_window.lift()
            except tk.TclError:
                pass
            if self.scan_log_btn is not None:
                self.scan_log_btn.config(text='Скрыть журнал')
        else:
            self._hide_scan_log()

    def _hide_scan_log(self) -> None:
        self._scan_log_visible = False
        try:
            self.scan_log_window.withdraw()
        except tk.TclError:
            pass
        if self.scan_log_btn is not None:
            self.scan_log_btn.config(text='Журнал')

    def _refresh_path_label(self) -> None:
        if self.path_label is None:
            return
        path = self._scan_service.root_path
        if path is None:
            self.path_label.config(text='Путь не выбран', fg='#FFB74D')
            tooltip = 'Папка архива сервера диагностики не выбрана'
        else:
            text = str(path)
            shown = text if len(text) <= 120 else '…' + text[-119:]
            self.path_label.config(text=shown, fg='#90CAF9')
            tooltip = text
        try:
            if getattr(self.path_label, '_tooltip', None) is not None:
                self.path_label._tooltip.text = tooltip
        except Exception:
            pass

    def _choose_scan_path(self) -> None:
        initial = str(Path.home())
        root_path = self._scan_service.root_path
        if root_path is not None and Path(root_path).exists():
            initial = str(root_path)
        try:
            folder = filedialog.askdirectory(
                title='Путь к архивам', initialdir=initial,
                parent=self.root,
            )
        except Exception as exc:  # noqa: BLE001
            self._append_scan_log(f'✗ Диалог выбора папки: {exc}', 'error')
            return
        if not folder:
            return
        self.set_scan_root(folder)

    def set_scan_root(self, folder: Any) -> None:
        """Установить папку архива, сохранить в настройках и запустить скан."""
        self._scan_service.set_root(folder)
        self._refresh_path_label()
        self._append_scan_log(f'Путь к архивам: {folder}')
        self._scanning = True
        self._update_scan_status()

    def _check_scan_now(self) -> None:
        if self._scan_service.root_path is None:
            self._append_scan_log(
                'Сначала выберите путь к архивам (кнопка «Путь к архивам»)',
                'warn')
            return
        self._append_scan_log('Обновление БД: проверка по запросу…')
        self._scan_service.check_now()
        self._scanning = True
        self._update_scan_status()

    # ------------------------------------------------------------------
    # База данных: выбор файла, индикатор, сохранение пути
    # ------------------------------------------------------------------
    def _update_db_indicator(self) -> None:
        """Раскрасить шестерёнку: красная, если БД не подключена/не выбрана."""
        if self.gear_btn is None:
            return
        try:
            connected = bool(self.store.stats().get('connected'))
        except Exception:
            connected = False
        self._gear_connected = connected
        bg = GEAR_BG if connected else GEAR_DISCONNECTED_BG
        hover = GEAR_HOVER if connected else GEAR_DISCONNECTED_HOVER
        try:
            self.gear_btn.configure(bg=bg, activebackground=hover)
        except tk.TclError:
            pass
        tooltip = getattr(self.gear_btn, '_tooltip', None)
        if tooltip is not None:
            if connected:
                tooltip.text = f'БД подключена: {self._db_path}'
            else:
                tooltip.text = ('БД не подключена или не выбрана — '
                                'нажмите, чтобы выбрать файл БД')

    def _open_db_dialog(self) -> None:
        """Открыть окно выбора файла БД (392×262, как окно прогресса)."""
        from db_dialog import DbPathDialog
        dialog = DbPathDialog(self.root, current_path=self._db_path)
        chosen = dialog.show()
        if not chosen:
            return
        self._apply_db_path(chosen)

    def _apply_db_path(self, db_path: Any) -> bool:
        """Переключить окно и фоновую службу на другую БД, сохранить путь."""
        target = Path(str(db_path)).expanduser()
        if not target.is_absolute():
            target = Path.cwd() / target
        if target.exists() and target.is_dir():
            self._append_scan_log(
                f'✗ БД не выбрана: путь указывает на папку — {target}', 'error')
            return False
        try:
            new_store = Store(target)
            new_store.migrate()        # создаст файл и схему, если его нет
        except Exception as exc:  # noqa: BLE001
            self._append_scan_log(f'✗ Не удалось открыть БД: {exc}', 'error')
            return False
        old_store = self.store
        self.store = new_store
        self._db_path = str(target)
        save_db_path(self._db_path, self.settings_path)
        try:
            old_store.close()
        except Exception:
            pass
        try:
            self._scan_service.set_db_path(target)
        except Exception:
            pass
        self._wtg = None
        self._last_change_token = None
        self.refresh()
        self._update_db_indicator()
        self._append_scan_log(f'База данных: {target}')
        return True

    def _update_scan_status(self) -> None:
        if self.scan_status_label is None:
            return
        service = self._scan_service
        if service.root_path is None:
            text = 'Путь к архиву не выбран'
            color = '#FFB74D'
        elif self._scanning or service.busy:
            text = 'Проверка…'
            color = '#90CAF9'
        elif service.last_check_at is not None:
            last = service.last_check_at.strftime('%H:%M:%S')
            if service.next_check_at is not None:
                remaining = max(0, int(
                    (service.next_check_at - datetime.now()).total_seconds()))
                text = (f'Последняя проверка: {last} · следующая через '
                        f'{remaining // 60:02d}:{remaining % 60:02d}')
            else:
                text = f'Последняя проверка: {last}'
            color = '#A5D6A7'
        else:
            text = 'Ожидание проверки…'
            color = '#B0BEC5'
        try:
            self.scan_status_label.config(text=text, fg=color)
        except tk.TclError:
            pass

    def _schedule_scan_tick(self) -> None:
        if self._closed:
            return
        try:
            self._scan_tick_job = self.root.after(1000, self._scan_tick)
        except tk.TclError:
            self._scan_tick_job = None

    def _scan_tick(self) -> None:
        self._scan_tick_job = None
        if self._closed:
            return
        self._update_scan_status()
        self._schedule_scan_tick()

    def close(self) -> None:
        """Остановить фоновую службу сканирования и отменить таймеры окна."""
        self._closed = True
        try:
            self._scan_service.stop()
        except Exception:
            pass
        for job in (self._scan_events_job, self._scan_tick_job):
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
        self._scan_events_job = None
        self._scan_tick_job = None
        try:
            self.store.close()
        except Exception:
            pass

    def refresh(self) -> None:
        """Перечитать статистику БД, список ВЭУ и выбранную ВЭУ."""
        token = self.store.change_token()
        stats = self.store.stats()
        self._last_change_token = token
        self.db_label.config(
            text=format_db_stats(stats),
            fg='#A5D6A7' if stats.get('connected') else '#EF9A9A',
        )
        self._update_db_indicator()
        items = stats.get('by_wtg', []) if stats.get('connected') else []
        labels = [f"{item['wtg_id']} ({item['count']})" for item in items]
        self.wtg_combo['values'] = labels

        previous = self._wtg or self._initial_wtg or self._current_wtg()
        self._initial_wtg = None
        wtg_ids = [item['wtg_id'] for item in items]
        index = self._find_wtg_index(wtg_ids, previous) if previous else -1
        if index < 0:
            index = 0

        if labels:
            self._wtg = None
            self.wtg_combo.current(index)
            self._load_wtg(wtg_ids[index])
        else:
            self._wtg_var.set('')
            self._wtg = None
            self._all_records = []
            self._refresh_records()

    @staticmethod
    def _find_wtg_index(wtg_ids: Sequence[str], target: Optional[str]) -> int:
        """Найти ВЭУ в списке: точное совпадение или по номеру (WTG01 = WTG1)."""
        text = str(target or '').strip()
        if not text:
            return -1
        if text in wtg_ids:
            return wtg_ids.index(text)
        match = re.search(r'(\d+)', text)
        if not match:
            return -1
        number = int(match.group(1))
        for index, wtg_id in enumerate(wtg_ids):
            item = re.search(r'(\d+)', str(wtg_id))
            if item and int(item.group(1)) == number:
                return index
        return -1

    def select_wtg(self, wtg_id: Optional[str]) -> bool:
        """Выбрать ВЭУ в списке и загрузить её записи (переход из Monitor)."""
        target = str(wtg_id or '').strip()
        if not target:
            return False
        stats = self.store.stats()
        items = stats.get('by_wtg', []) if stats.get('connected') else []
        wtg_ids = [item['wtg_id'] for item in items]
        index = self._find_wtg_index(wtg_ids, target)
        if index < 0:
            self._initial_wtg = target
            self.refresh()
            return False
        labels = [f"{item['wtg_id']} ({item['count']})" for item in items]
        self.wtg_combo['values'] = labels
        self._wtg = None
        self._initial_wtg = None
        self.wtg_combo.current(index)
        self._load_wtg(wtg_ids[index])
        return True

    def _on_wtg_changed(self, event=None) -> None:
        wtg = self._current_wtg()
        if wtg:
            self._load_wtg(wtg)

    def _on_wtg_var_changed(self, *args) -> None:
        """Реакция на изменение переменной списка ВЭУ (надёжнее события)."""
        wtg = self._current_wtg()
        if wtg:
            self._load_wtg(wtg)

    def _load_wtg(self, wtg_id: str) -> None:
        if wtg_id == self._wtg:
            return
        self._wtg = wtg_id
        self._all_records = self.store.records_for_wtg(wtg_id)
        self._scroll_start = 0
        self._refresh_records()

    def _refresh_records(self) -> None:
        """Применить фильтр по датам и перестроить таблицу/график/сводку.

        Записи всегда упорядочиваются хронологически (год, месяц, день,
        время) — независимо от порядка строк в БД и формата recorded_at.
        """
        records = list(self._all_records)
        if self._filter_from is not None or self._filter_to is not None:
            filtered = []
            for rec in records:
                dt = parse_recorded_at(rec.recorded_at)
                if dt is None:
                    continue
                day = dt.date()
                if self._filter_from is not None and day < self._filter_from:
                    continue
                if self._filter_to is not None and day > self._filter_to:
                    continue
                filtered.append(rec)
            records = filtered
        records = sort_records_chronologically(records)
        self._records = records
        self._clear_highlight()
        self._fill_table()
        self._redraw_chart()
        self._update_summary()
        self._update_zone_stats()

    def _apply_date_filter(self) -> None:
        """Применить фильтр записей по датам «с / по» (ДД.ММ.ГГГГ)."""
        ok_from, d_from = _parse_filter_date(self._date_from_var.get())
        ok_to, d_to = _parse_filter_date(self._date_to_var.get())
        if not ok_from or not ok_to:
            self._hover_var.set(
                'Фильтр дат: неверный формат — используйте ДД.ММ.ГГГГ')
            return
        self._filter_from = d_from
        self._filter_to = d_to
        self._scroll_start = 0
        self._refresh_records()

    # ------------------------------------------------------------------
    # График
    # ------------------------------------------------------------------
    def _redraw_chart(self) -> None:
        ax = self.ax
        ax.clear()
        self._highlight = None
        self._hover_marker = None
        self._vline = None
        self._sensor_lines = {}
        self._hover_sensor_id = None
        self._gap_points = []
        self._year_lines = []
        self._year_labels = []
        a, b, c = zone_thresholds()
        thresholds = (a, b, c)

        ax.axhspan(0, 1, color=ZONE_COLORS['A'], alpha=0.10, zorder=0)
        ax.axhspan(1, 2, color=ZONE_COLORS['B'], alpha=0.10, zorder=0)
        ax.axhspan(2, 3, color=ZONE_COLORS['C'], alpha=0.10, zorder=0)
        ax.axhspan(3, 4, color=ZONE_COLORS['D'], alpha=0.10, zorder=0)
        for level in (1, 2, 3):
            ax.axhline(level, color='#666666', lw=0.8, ls='--', zorder=1)

        ax.set_ylim(0, 4)
        ax.set_yticks([0, 1, 2, 3, 4])
        ax.set_yticklabels(
            ['0', f'{a:g} (A/B)', f'{b:g} (B/C)', f'{c:g} (C/D)',
             f'>{c:g} (D)'],
            fontsize=8,
        )
        ax.set_ylabel('Виброскорость, мм/с (шкала зон A/B/C/D)', fontsize=9)
        ax.grid(True, axis='x', alpha=0.25)
        ax.tick_params(axis='x', labelsize=8)

        if not self._records:
            ax.text(
                0.5, 0.5,
                'Нет записей в БД — откройте архивы в главном окне KUBATRON',
                transform=ax.transAxes, ha='center', va='center',
                color='#777777', fontsize=10,
            )
            ax.set_xticks([])
            ax.set_xlabel('Дата и время записи', fontsize=9)
            ax.set_title(
                f'Виброскорость 10–1000 Гц — {self._wtg or "—"} '
                f'(записей: 0)',
                fontsize=10, fontweight='bold',
            )
            self._chart_points = []
            self._record_by_id = {}
            self._x_by_id = {}
            self._sync_scrollbar()
            self.fig.tight_layout()
            self.canvas.draw_idle()
            return

        uniform = bool(self._order_var.get())
        dates = [parse_recorded_at(rec.recorded_at) for rec in self._records]
        self._chart_points = []
        self._record_by_id = {int(rec.id): rec for rec in self._records}
        self._x_by_id = {}
        plotted = False

        for sid in range(1, 9):
            if not self._sensor_vars[sid].get():
                continue
            xs: List[float] = []
            ys: List[float] = []
            gap_xs: List[float] = []
            for idx, (rec, dt) in enumerate(zip(self._records, dates)):
                if uniform:
                    x = float(idx)
                else:
                    if dt is None:
                        continue
                    x = mdates.date2num(dt)
                self._x_by_id[int(rec.id)] = x
                level = rec.level(sid)
                y = None
                if level is not None and level.velocity_mm_s is not None:
                    y = velocity_to_level(level.velocity_mm_s, thresholds=thresholds)
                if y is None:
                    # Разрыв линии: NOT_COMPUTED → nan (без маркеров на графике)
                    xs.append(x)
                    ys.append(np.nan)
                    gap_xs.append(x)
                    continue
                xs.append(x)
                ys.append(y)
                self._chart_points.append({
                    'x': x, 'y': y, 'record': rec, 'level': level,
                })
            if xs:
                # Чистые линии без точек: маркеры появляются только при
                # наведении (hover) или клике (подсветка записи).
                line, = ax.plot(
                    xs, ys, lw=BASE_LINE_WIDTH,
                    color=SENSOR_COLORS[sid], label=f'{sid:02d}', zorder=3,
                )
                self._sensor_lines[sid] = line
                if gap_xs:
                    self._gap_points.extend(gap_xs)
                plotted = True

        if uniform:
            records = self._records

            def _uniform_formatter(value, _pos):
                idx = int(round(value))
                if idx < 0 or idx >= len(records):
                    return ''
                rec = records[idx]
                dt = parse_recorded_at(rec.recorded_at)
                date_part = (f'{dt:%d.%m %H:%M}' if dt is not None
                             else str(rec.recorded_at))
                return f'№{rec.record_number}\n{date_part}'

            ax.xaxis.set_major_formatter(FuncFormatter(_uniform_formatter))
            ax.set_xlabel('Порядок записей (№ записи / дата)', fontsize=9)
        else:
            # minticks=3: иначе диапазон в 4–5 лет не набирает 5 годовых
            # тиков и AutoDateLocator падает в месячный интервал с warning
            ax.xaxis.set_major_locator(
                mdates.AutoDateLocator(minticks=3, maxticks=8))
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%d.%m.%Y\n%H:%M'))
            ax.set_xlabel('Дата и время записи', fontsize=9)

        valid_dates = [dt for dt in dates if dt is not None]
        self._draw_year_boundaries(uniform, dates, valid_dates)
        period = ''
        if valid_dates:
            period = (f', период {min(valid_dates):%d.%m.%Y} – '
                      f'{max(valid_dates):%d.%m.%Y}')
        ax.set_title(
            f'Виброскорость 10–1000 Гц — {self._wtg} '
            f'(записей: {len(self._records)}){period}',
            fontsize=10, fontweight='bold',
        )

        self._apply_xlim()
        self._create_highlight_artists()
        self._sync_scrollbar()
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def _draw_year_boundaries(
        self,
        uniform: bool,
        dates: Sequence[Optional[datetime]],
        valid_dates: Sequence[datetime],
    ) -> None:
        """Полупрозрачный пунктир на границах годов с подписью года.

        Годы определяются по данным автоматически (2022…2026 и т.д.).
        В режиме дат линия стоит на 1 января (для первого года — на первой
        дате данных), в равномерном режиме — на первой записи года.
        """
        self._year_lines = []
        self._year_labels = []
        self._year_xs = []
        years = sorted({dt.year for dt in valid_dates})
        if not years:
            return
        first_dt = min(valid_dates)
        for index, year in enumerate(years):
            if uniform:
                idx = next(
                    (i for i, dt in enumerate(dates)
                     if dt is not None and dt.year == year), None)
                if idx is None:
                    continue
                x = float(idx)
            else:
                boundary = datetime(year, 1, 1)
                if boundary < first_dt:
                    boundary = first_dt
                x = mdates.date2num(boundary)
            line = self.ax.axvline(
                x, color=YEAR_LINE_COLOR, linestyle='--', linewidth=1.0,
                alpha=YEAR_LINE_ALPHA, zorder=2,
            )
            self._year_lines.append(line)
            self._year_xs.append(x)
            first = index == 0
            label = self.ax.annotate(
                str(year), xy=(x, 0.97), xycoords=('data', 'axes fraction'),
                xytext=(2 if first else 0, 0), textcoords='offset points',
                ha='left' if first else 'center', va='top',
                fontsize=8, fontweight='bold', color=YEAR_LINE_COLOR,
                alpha=0.85, zorder=11,
                bbox=dict(boxstyle='round,pad=0.15', facecolor='white',
                          edgecolor='none', alpha=0.65),
            )
            self._year_labels.append(label)

    def _update_year_visibility(self) -> None:
        """Скрыть линии и подписи годов вне текущего окна оси X.

        Без этого подпись года, оставшаяся за пределами xlim (режим
        «Фикс. шаг + прокрутка»), учитывается в tight_layout и сжимает
        график, оставляя пустое поле справа.
        """
        if not self._year_lines:
            return
        try:
            x0, x1 = self.ax.get_xlim()
        except Exception:
            return
        lo, hi = (x0, x1) if x0 <= x1 else (x1, x0)
        eps = max(1e-9, abs(hi - lo)) * 1e-6
        for x, line, label in zip(
                self._year_xs, self._year_lines, self._year_labels):
            visible = (lo - eps) <= x <= (hi + eps)
            try:
                line.set_visible(visible)
                label.set_visible(visible)
            except Exception:
                pass

    def _apply_xlim(self) -> None:
        """Границы оси X: окно 30 записей или весь диапазон."""
        if not self._records:
            return
        uniform = bool(self._order_var.get())
        if not uniform:
            # Пересчитать dataLim: после ax.clear() и axvline/axhspan в нём
            # остаётся точка 0 (matplotlib epoch 1970-01-01) и шкала дат
            # растягивается до 1970 года.
            self.ax.relim(visible_only=True)
            self.ax.autoscale_view(scalex=True, scaley=False)
            self._update_year_visibility()
            return
        if self._window_var.get():
            n = len(self._records)
            max_start = max(0, n - WINDOW_SIZE)
            self._scroll_start = max(0, min(self._scroll_start, max_start))
            self.ax.set_xlim(self._scroll_start,
                             self._scroll_start + WINDOW_SIZE)
        else:
            self.ax.set_xlim(-0.5, max(0.5, len(self._records) - 0.5))
        self._update_uniform_ticks()
        self._update_year_visibility()

    def _update_uniform_ticks(self) -> None:
        """Тики равномерной шкалы только внутри xlim (без краевых подписей).

        Подпись тика ровно на правой границе окна вылезает за ось, и
        ``tight_layout`` сжимает график, оставляя пустое поле справа.
        """
        if not self._order_var.get() or not self._records:
            return
        n = len(self._records)
        step = max(1, n // 8)
        try:
            x0, x1 = self.ax.get_xlim()
        except Exception:
            return
        lo, hi = sorted((float(x0), float(x1)))
        margin = step * 0.35
        ticks = [i for i in range(n)
                 if i % step == 0 and (lo + margin) <= i <= (hi - margin)]
        if not ticks:
            ticks = [int(round((lo + hi) / 2.0))]
        self.ax.set_xticks(ticks)

    # ------------------------------------------------------------------
    # Горизонтальная прокрутка
    # ------------------------------------------------------------------
    def _sync_scrollbar(self) -> None:
        """Показать/скрыть горизонтальный скроллбар под графиком."""
        visible = (bool(self._order_var.get())
                   and bool(self._window_var.get())
                   and bool(self._records))
        if visible:
            if not self._scrollbar_visible:
                self._x_scrollbar.pack(fill=tk.X)
                self._scrollbar_visible = True
            self._update_scrollbar_range()
        elif self._scrollbar_visible:
            self._x_scrollbar.pack_forget()
            self._scrollbar_visible = False

    def _update_scrollbar_range(self) -> None:
        """Ползунок скроллбара пропорционально окну 30 записей."""
        n = len(self._records)
        if n <= 0:
            try:
                self._x_scrollbar.set(0.0, 1.0)
            except tk.TclError:
                pass
            return
        start = max(0, min(self._scroll_start, max(0, n - WINDOW_SIZE)))
        first = start / n
        last = min(1.0, (start + WINDOW_SIZE) / n)
        try:
            self._x_scrollbar.set(first, last)
        except tk.TclError:
            pass

    def _on_x_scroll(self, *args) -> None:
        """Команда ttk.Scrollbar: moveto/scroll → set_xlim + draw_idle."""
        if not (self._order_var.get() and self._window_var.get()):
            return
        n = len(self._records)
        if n <= 0:
            return
        max_start = max(0, n - WINDOW_SIZE)
        if args and args[0] == 'moveto':
            try:
                fraction = float(args[1])
            except (IndexError, ValueError):
                return
            self._scroll_start = int(round(fraction * max_start))
        elif args and args[0] == 'scroll':
            try:
                step = int(args[1])
            except (IndexError, ValueError):
                return
            if len(args) > 2 and args[2] == 'pages':
                step *= WINDOW_SIZE
            self._scroll_start += step
        self._scroll_start = max(0, min(self._scroll_start, max_start))
        self._apply_xlim()
        self._update_scrollbar_range()
        self.canvas.draw_idle()

    def _on_scroll(self, event) -> None:
        """Колесо мыши по X в равномерном режиме с прокруткой."""
        if event.inaxes is not self.ax:
            return
        if not (self._order_var.get() and self._window_var.get()):
            return
        n = len(self._records)
        if n <= 0:
            return
        max_start = max(0, n - WINDOW_SIZE)
        step = -3 if getattr(event, 'button', None) == 'up' else 3
        self._scroll_start = max(0, min(self._scroll_start + step, max_start))
        self._apply_xlim()
        self._update_scrollbar_range()
        self.canvas.draw_idle()

    # ------------------------------------------------------------------
    # Подсветка выбранной записи и точка под курсором
    # ------------------------------------------------------------------
    def _create_highlight_artists(self) -> None:
        """Создать маркеры подсветки, hover-точку и вертикальную линию."""
        if not self._records:
            self._highlight = None
            self._hover_marker = None
            self._vline = None
            return
        self._highlight, = self.ax.plot(
            [], [], 'o', ms=9, mec='white', mew=1.5, zorder=10, ls='none')
        # Точка под курсором: одна, цвет датчика, поверх линий
        self._hover_marker, = self.ax.plot(
            [], [], 'o', ms=8, mfc='white', mec='white', mew=1.2,
            zorder=12, ls='none', visible=False)
        # x0 внутри диапазона данных: невидимая линия не должна растягивать
        # автошкалу дат до 1970 года
        x0 = next(iter(self._x_by_id.values()), 0.0)
        self._vline = self.ax.axvline(
            x0, color='#1565C0', lw=1.2, ls='--', alpha=0.85, zorder=9,
            visible=False)
        self._highlight.set_visible(False)
        if self._selected_record_id is not None:
            self._update_highlight_data()
            self._highlight.set_visible(True)
            if self._vline is not None:
                self._vline.set_visible(True)

    def _update_highlight_data(self) -> None:
        """Собрать (x, y) включённых датчиков выбранной записи."""
        if self._highlight is None:
            return
        rec = self._record_by_id.get(self._selected_record_id)
        x = self._x_by_id.get(self._selected_record_id)
        if rec is None or x is None:
            self._highlight.set_data([], [])
            if self._vline is not None:
                self._vline.set_visible(False)
            return
        thresholds = zone_thresholds()
        xs: List[float] = []
        ys: List[float] = []
        for sid in range(1, 9):
            if not self._sensor_vars[sid].get():
                continue
            level = rec.level(sid)
            if level is None or level.velocity_mm_s is None:
                continue
            y = velocity_to_level(level.velocity_mm_s, thresholds=thresholds)
            if y is None:
                continue
            xs.append(x)
            ys.append(y)
        self._highlight.set_data(xs, ys)
        if self._vline is not None:
            self._vline.set_xdata([x, x])
            self._vline.set_visible(True)

    def _on_tree_select(self, event=None) -> None:
        """Выбор строки таблицы → подсветка записи на графике."""
        selection = self.tree.selection()
        if not selection:
            self._selected_record_id = None
            self._clear_highlight()
            return
        try:
            rec_id = int(selection[0])
        except (TypeError, ValueError):
            return
        if rec_id not in self._record_by_id:
            return
        self._selected_record_id = rec_id
        self._start_highlight()

    def _start_highlight(self) -> None:
        """Показать точки/линию выбранной записи (постоянно, без мигания)."""
        self._hide_hover_marker()
        self._apply_hover_dim(None)
        self._update_highlight_data()
        if self._highlight is not None:
            self._highlight.set_visible(True)
            if self._vline is not None:
                self._vline.set_visible(True)
            self.canvas.draw_idle()

    def _clear_highlight(self, reset_selection: bool = False) -> None:
        """Снять подсветку, скрыть hover-точку и вернуть цвета линиям."""
        self._selected_record_id = None
        self._hide_hover_marker(draw=False)
        self._apply_hover_dim(None)
        if self._highlight is not None:
            self._highlight.set_visible(False)
        if self._vline is not None:
            self._vline.set_visible(False)
        if reset_selection:
            try:
                selection = self.tree.selection()
                if selection:
                    self.tree.selection_remove(*selection)
            except tk.TclError:
                pass

    def _hide_hover_marker(self, draw: bool = True) -> None:
        """Скрыть точку под курсором."""
        if self._hover_marker is None:
            return
        if self._hover_marker.get_visible():
            self._hover_marker.set_visible(False)
            if draw:
                self.canvas.draw_idle()

    def _show_hover_marker(self, point: Dict[str, Any]) -> None:
        """Показать точку на ближайшей записи под курсором."""
        if self._hover_marker is None:
            return
        level = point.get('level')
        sid = int(getattr(level, 'sensor_id', 0) or 0)
        self._hover_marker.set_data([point['x']], [point['y']])
        self._hover_marker.set_markerfacecolor(SENSOR_COLORS.get(sid, '#FFFFFF'))
        self._hover_marker.set_markeredgecolor('white')
        self._hover_marker.set_visible(True)
        self.canvas.draw_idle()

    def _apply_hover_dim(self, sensor_id: Optional[int]) -> None:
        """Приглушить остальные линии датчиков при наведении на один из них.

        В цвете остаётся только линия наведённого датчика (она чуть
        толще), остальные — светло-серые (``HOVER_DIM_COLOR``). При уходе
        курсора с точек (``sensor_id=None``) все линии возвращаются к своим
        цветам. Перерисовка — только при смене наведённого датчика.
        """
        try:
            sid = int(sensor_id) if sensor_id else None
        except (TypeError, ValueError):
            sid = None
        if sid == self._hover_sensor_id:
            return
        self._hover_sensor_id = sid
        if not self._sensor_lines:
            return
        for sensor, line in self._sensor_lines.items():
            try:
                if sid is None:
                    line.set_color(SENSOR_COLORS[sensor])
                    line.set_linewidth(BASE_LINE_WIDTH)
                    line.set_zorder(3)
                elif sensor == sid:
                    line.set_color(SENSOR_COLORS[sensor])
                    line.set_linewidth(HOVER_LINE_WIDTH)
                    line.set_zorder(5)
                else:
                    line.set_color(HOVER_DIM_COLOR)
                    line.set_linewidth(HOVER_DIM_LINE_WIDTH)
                    line.set_zorder(2)
            except Exception:
                pass
        self.canvas.draw_idle()

    def _reset_view(self) -> None:
        """Сброс выделения и масштаба (кнопка «Сброс» / двойной клик)."""
        self._clear_highlight(reset_selection=True)
        self._scroll_start = 0
        self._redraw_chart()

    # ------------------------------------------------------------------
    # Мышь на графике
    # ------------------------------------------------------------------
    def _nearest_point(self, event, max_d2: float = 900.0):
        """Ближайшая точка графика к курсору (в пикселях)."""
        if event.inaxes is not self.ax or not self._chart_points:
            return None
        best = None
        best_d2 = None
        for point in self._chart_points:
            px, py = self.ax.transData.transform((point['x'], point['y']))
            d2 = (px - event.x) ** 2 + (py - event.y) ** 2
            if best_d2 is None or d2 < best_d2:
                best_d2 = d2
                best = point
        if best is None or best_d2 is None or best_d2 > max_d2:
            return None
        return best

    def _on_mouse_move(self, event) -> None:
        best = self._nearest_point(event)
        if best is None:
            self._hide_hover_marker()
            self._apply_hover_dim(None)
            return
        rec = best['record']
        level = best['level']
        # Приглушение остальных графиков: в цвете остаётся только датчик
        # под курсором (на нём появляется точка).
        hover_sid = int(getattr(level, 'sensor_id', 0) or 0)
        self._apply_hover_dim(hover_sid or None)
        # Точка под курсором: если запись уже зафиксирована кликом,
        # её маркеры и так видны — не дублируем.
        if getattr(rec, 'id', None) != self._selected_record_id:
            self._show_hover_marker(best)
        else:
            self._hide_hover_marker()
        rpm = f'{rec.rpm:.0f}' if rec.rpm is not None else '—'
        power = f'{rec.power_kw:.0f}' if rec.power_kw is not None else '—'
        velocity = (f'{level.velocity_mm_s:.2f}'
                    if level.velocity_mm_s is not None else '—')
        self._hover_var.set(
            f'{self._wtg} | №{rec.record_number} | {rec.recorded_at} | '
            f'RPM {rpm} | {power} кВт | датчик {level.sensor_id:02d} | '
            f'{velocity} мм/с | зона {level.zone} | '
            f'канал {level.source_channel or "—"}'
        )

    def _select_record_in_table(self, rec: Any) -> None:
        """Выделить запись в таблице и прокрутить к ней (график → таблица)."""
        iid = str(rec.id)
        if not self.tree.exists(iid):
            return
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.tree.see(iid)
        self._selected_record_id = int(rec.id)
        self._start_highlight()

    def _on_chart_click(self, event) -> None:
        """Клик по точке графика → строка таблицы; двойной клик → сброс.

        Клик в пустом месте графика снимает подсветку: точка остаётся,
        пока не кликнуть в другом месте.
        """
        if event.inaxes is not self.ax:
            return
        if getattr(event, 'dblclick', False):
            self._reset_view()
            return
        best = self._nearest_point(event)
        if best is None:
            if self._selected_record_id is not None:
                self._clear_highlight(reset_selection=True)
                self.canvas.draw_idle()
            return
        self._select_record_in_table(best['record'])

    # ------------------------------------------------------------------
    # Таблица
    # ------------------------------------------------------------------
    def _sort_by(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = False
        self._clear_highlight()
        self._fill_table()

    def _sort_key(self, rec: Any):
        col = self._sort_col
        if col == 'number':
            try:
                return 0, int(rec.record_number)
            except (TypeError, ValueError):
                return 1, str(rec.record_number)
        if col == 'recorded_at':
            dt = parse_recorded_at(rec.recorded_at)
            if dt is not None:
                return 0, dt
            return 1, str(rec.recorded_at)
        if col == 'rpm':
            return 0, rec.rpm if rec.rpm is not None else -1.0
        if col == 'power':
            return 0, rec.power_kw if rec.power_kw is not None else -1.0
        if col == 'zones':
            return 0, ' '.join(rec.zones())
        if col == 'velocities':
            return 0, '; '.join(
                '' if v is None else f'{v:.2f}' for v in rec.velocities()
            )
        return 0, rec.id

    def _sorted_records(self) -> List[Any]:
        records = list(self._records)
        if self._sort_col:
            records.sort(key=self._sort_key, reverse=self._sort_reverse)
        return records

    @staticmethod
    def _zones_text(rec: Any) -> str:
        """Зоны 01–08: NOT_COMPUTED → «—» (коротко и без шума)."""
        return ' '.join('—' if z == 'NOT_COMPUTED' else z for z in rec.zones())

    @staticmethod
    def _velocity_text(rec: Any) -> str:
        return '; '.join(
            '—' if v is None else f'{v:.2f}' for v in rec.velocities())

    def _on_tree_wheel(self, event: Any) -> None:
        """Прокрутка таблицы колесом мыши."""
        try:
            steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
            self.tree.yview_scroll(steps * 3, 'units')
        except tk.TclError:
            pass

    def _fill_table(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._record_by_id = {int(rec.id): rec for rec in self._records}
        for rec in self._sorted_records():
            zones = rec.zones()
            known = [z for z in zones if z in ZONE_ORDER]
            worst = max(known, key=lambda z: ZONE_ORDER.index(z)) if known else None
            if worst in ('B', 'C', 'D'):
                tag = f'zone_{worst}'
            elif not known:
                tag = 'nodata'
            else:
                tag = ''
            rpm = f'{rec.rpm:.0f}' if rec.rpm is not None else '—'
            power = f'{rec.power_kw:.0f}' if rec.power_kw is not None else '—'
            self.tree.insert(
                '', tk.END, iid=str(rec.id),
                values=(rec.record_number, rec.recorded_at, rpm, power,
                        self._zones_text(rec), self._velocity_text(rec)),
                tags=(tag,) if tag else (),
            )

    # ------------------------------------------------------------------
    # Статистика зон (гистограмма справа от таблицы)
    # ------------------------------------------------------------------
    def _compute_zone_stats(self) -> Dict[int, Dict[str, int]]:
        """Счётчики зон A/B/C/D/NOT_COMPUTED по каждому датчику 01–08."""
        stats: Dict[int, Dict[str, int]] = {}
        for sid in range(1, 9):
            counts = {zone: 0 for zone in ZONE_ORDER}
            counts['NOT_COMPUTED'] = 0
            stats[sid] = counts
        for rec in self._records:
            zones = rec.zones()
            for sid in range(1, 9):
                zone = zones[sid - 1] if sid - 1 < len(zones) else 'NOT_COMPUTED'
                if zone in ZONE_ORDER:
                    stats[sid][zone] += 1
                else:
                    stats[sid]['NOT_COMPUTED'] += 1
        return stats

    def _update_zone_stats(self) -> None:
        """Пересчитать статистику зон и перерисовать гистограмму."""
        self._zone_stats = self._compute_zone_stats()
        self._zone_total = len(self._records)
        self._draw_zone_histogram()

    def _draw_zone_histogram(self) -> None:
        """Гистограмма: 8 групп × 4 столбца (доля записей, %) + «н/д N».

        Тёмная палитра индикатора зон окна Monitor: фон панели, тёмное поле
        шкал, белый шрифт, цвета зон A/B/C/D как ZONE_BAR_COLORS.
        """
        ax = self.hist_ax
        ax.clear()
        self.hist_fig.set_facecolor(HIST_BG)
        ax.set_facecolor(HIST_AX_BG)
        self._hist_bars = {}
        total = self._zone_total
        if total <= 0:
            ax.text(0.5, 0.5, 'Нет записей для статистики зон',
                    transform=ax.transAxes, ha='center', va='center',
                    color=FG, fontsize=9)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_title('Статистика зон A/B/C/D', fontsize=9,
                         fontweight='bold', pad=6, color=FG)
            self.hist_fig.subplots_adjust(left=0.10, right=0.98,
                                          top=0.86, bottom=0.30)
            self.hist_canvas.draw_idle()
            return

        width = 0.2
        xs = list(range(1, 9))
        for zi, zone in enumerate(ZONE_ORDER):
            counts = [self._zone_stats[sid][zone] for sid in xs]
            values = [count / total * 100.0 for count in counts]
            offsets = [x + (zi - 1.5) * width for x in xs]
            bars = ax.bar(offsets, values, width=width, color=ZONE_COLORS[zone],
                          label=zone, edgecolor='none', zorder=2)
            ax.bar_label(
                bars,
                fmt=lambda v: (str(int(round(v * total / 100.0)))
                               if v > 0 else ''),
                fontsize=7, padding=2, color=FG,
            )
            for rect, sid in zip(bars, xs):
                self._hist_bars[(sid, zone)] = rect

        ax.set_xticks(xs)
        ax.set_xticklabels([f'{sid:02d}' for sid in xs], fontsize=8,
                           color=FG)
        ax.set_ylabel('Доля записей, %', fontsize=8, color=FG)
        ax.set_xlabel('Датчики', fontsize=8, labelpad=2, color=FG)
        ax.set_ylim(0, 110)
        ax.set_title(f'Статистика зон A/B/C/D (записей: {total})',
                     fontsize=9, fontweight='bold', pad=6, color=FG)
        ax.set_axisbelow(True)
        ax.grid(True, axis='y', color=HIST_GRID, alpha=0.55)
        ax.tick_params(axis='x', labelsize=8, colors=FG, labelcolor=FG)
        ax.tick_params(axis='y', labelsize=7, colors=FG, labelcolor=FG)
        for side in ('top', 'right'):
            ax.spines[side].set_visible(False)
        for side in ('left', 'bottom'):
            ax.spines[side].set_color(HIST_GRID)
        for sid in xs:
            not_computed = self._zone_stats[sid].get('NOT_COMPUTED', 0)
            if not_computed > 0:
                ax.annotate(
                    f'н/д {not_computed}', xy=(sid, 0), xytext=(0, -14),
                    textcoords='offset points', ha='center', va='top',
                    fontsize=7, color=HIST_MUTED, annotation_clip=False,
                )
        # Описание цветов — под словом «Датчики», вне области шкал,
        # чтобы не перекрывать подписи столбцов и верхнюю границу.
        legend = ax.legend(ncol=4, fontsize=7, loc='upper center',
                           frameon=False, handlelength=1.0,
                           columnspacing=0.8, borderaxespad=0.0,
                           bbox_to_anchor=(0.5, -0.24))
        for text in legend.get_texts():
            text.set_color(FG)
        self.hist_fig.subplots_adjust(left=0.10, right=0.98,
                                      top=0.86, bottom=0.30)
        self.hist_canvas.draw_idle()

    def _on_hist_motion(self, event) -> None:
        """Подсказка при наведении на столбец гистограммы."""
        if event.inaxes is not self.hist_ax:
            return
        for (sid, zone), rect in self._hist_bars.items():
            try:
                inside = rect.contains(event)[0]
            except Exception:
                inside = False
            if inside:
                count = self._zone_stats.get(sid, {}).get(zone, 0)
                self._hist_hover_var.set(
                    format_zone_tooltip(sid, zone, count, self._zone_total))
                return

    # ------------------------------------------------------------------
    # Экспорт CSV
    # ------------------------------------------------------------------
    def _export_csv_dialog(self) -> None:
        """Кнопка «Экспорт CSV»: диалог выбора файла → _export_csv."""
        self._export_csv(None)

    def _export_csv(self, path: Optional[str] = None) -> Optional[str]:
        """Сохранить текущую таблицу и статистику зон в CSV (; utf-8-sig)."""
        if path is None:
            try:
                wtg = self._wtg or 'WTG'
                path = filedialog.asksaveasfilename(
                    parent=self.root, title='Экспорт CSV',
                    defaultextension='.csv',
                    initialfile=f'kubatron_{wtg}.csv',
                    filetypes=[('CSV', '*.csv'), ('Все файлы', '*.*')],
                )
            except tk.TclError:
                path = None
        if not path:
            return None
        out_path = Path(path)
        total = len(self._records)
        try:
            with out_path.open('w', encoding='utf-8-sig', newline='') as fh:
                writer = csv.writer(fh, delimiter=';')
                writer.writerow([f'ВЭУ: {self._wtg}', f'Записей: {total}'])
                writer.writerow([])
                writer.writerow(['№ записи', 'Дата и время', 'RPM', 'кВт',
                                 'Зоны 01–08', 'Виброскорость 01–08, мм/с'])
                for rec in self._sorted_records():
                    rpm = f'{rec.rpm:.0f}' if rec.rpm is not None else '—'
                    power = (f'{rec.power_kw:.0f}'
                             if rec.power_kw is not None else '—')
                    writer.writerow([
                        rec.record_number, rec.recorded_at, rpm, power,
                        self._zones_text(rec), self._velocity_text(rec),
                    ])
                writer.writerow([])
                writer.writerow(['Статистика зон', f'записей: {total}'])
                writer.writerow(['Датчик', 'Зона A', 'Зона B', 'Зона C',
                                 'Зона D', 'Нет данных'])
                for sid in range(1, 9):
                    stats = self._zone_stats.get(sid, {})
                    row = [f'{sid:02d}']
                    for zone in ZONE_ORDER:
                        count = stats.get(zone, 0)
                        row.append(f'{count} ({count / total * 100:.1f} %)'
                                   if total > 0 else 'нет данных')
                    not_computed = stats.get('NOT_COMPUTED', 0)
                    row.append(str(not_computed) if total > 0
                               else 'нет данных')
                    writer.writerow(row)
        except OSError as exc:
            self._hover_var.set(f'CSV: ошибка записи — {exc}')
            return None
        self._hover_var.set(f'CSV сохранён: {out_path}')
        return str(out_path)

    # ------------------------------------------------------------------
    # Сводка динамики
    # ------------------------------------------------------------------
    def _update_summary(self) -> None:
        if not self._records:
            self.summary_label.config(text='Сводка динамики: нет данных')
            return
        lines = [f'Сводка динамики — {self._wtg} '
                 f'(записей: {len(self._records)}):']
        for sid in range(1, 9):
            points: List[Tuple[datetime, float]] = []
            for rec in self._records:
                level = rec.level(sid)
                dt = parse_recorded_at(rec.recorded_at)
                if level is not None and level.velocity_mm_s is not None and dt is not None:
                    points.append((dt, level.velocity_mm_s))
            if not points:
                lines.append(f'{sid:02d}: нет данных')
                continue
            values = [value for _, value in points]
            last = values[-1]
            delta = last - values[0] if len(values) > 1 else 0.0
            slope = slope_per_week(points)
            slope_text = '—' if slope is None else f'{slope:+.2f} мм/с/нед'
            lines.append(
                f'{sid:02d}: послед. {last:.2f} мм/с ({zone_for_velocity(last)}), '
                f'мин {min(values):.2f}, макс {max(values):.2f}, '
                f'Δ {delta:+.2f}, наклон {slope_text}'
            )
        self.summary_label.config(text='\n'.join(lines))


# Единственное окно Retrospective (singleton): повторный вызов поднимает его
_retro_window: Optional[RetrospectiveWindow] = None
_retro_root: Optional[tk.Misc] = None


def _existing_retrospective() -> Optional[RetrospectiveWindow]:
    """Вернуть живое окно Retrospective или None (и очистить ссылки)."""
    global _retro_window, _retro_root
    if _retro_window is None or _retro_root is None:
        return None
    try:
        if _retro_root.winfo_exists():
            return _retro_window
    except tk.TclError:
        pass
    _retro_window = None
    _retro_root = None
    return None


def close_retrospective_window() -> None:
    """Закрыть окно Retrospective, если оно открыто."""
    global _retro_window, _retro_root
    window = _existing_retrospective()
    root = _retro_root
    _retro_window = None
    _retro_root = None
    if window is not None:
        try:
            window.close()
        except Exception:
            pass
    if window is not None and root is not None:
        try:
            root.destroy()
        except tk.TclError:
            pass


def open_retrospective_window(db_path: Optional[str] = None,
                              settings_path: Optional[Any] = None,
                              master: Optional[tk.Misc] = None,
                              wtg_id: Optional[str] = None
                              ) -> Optional[RetrospectiveWindow]:
    """Открыть единственное окно Retrospective (повторный вызов — поднять).

    Если передан ``master`` (главное окно KUBATRON), создаётся ``Toplevel``
    в его цикле событий. Без ``master`` — отдельный ``Tk`` с ``mainloop``.
    ``wtg_id`` — ВЭУ, которую нужно выбрать (переход из окна Monitor).
    """
    global _retro_window, _retro_root
    existing = _existing_retrospective()
    if existing is not None:
        if wtg_id:
            try:
                existing.select_wtg(wtg_id)
            except Exception:
                pass
        try:
            existing.root.deiconify()
            existing.root.lift()
            existing.root.focus_force()
        except tk.TclError:
            pass
        return existing

    standalone = master is None
    root: tk.Misc = tk.Tk() if standalone else tk.Toplevel(master)
    window = RetrospectiveWindow(
        root, db_path=db_path, settings_path=settings_path,
        initial_wtg=wtg_id)

    def _on_close() -> None:
        global _retro_window, _retro_root
        _retro_window = None
        _retro_root = None
        try:
            window.close()
        except Exception:
            pass
        try:
            root.destroy()
        except tk.TclError:
            pass

    try:
        root.protocol('WM_DELETE_WINDOW', _on_close)
    except tk.TclError:
        pass
    _retro_window = window
    _retro_root = root

    if standalone:
        try:
            root.mainloop()
        finally:
            try:
                window.close()
            except Exception:
                pass
            _retro_window = None
            _retro_root = None
            try:
                root.destroy()
            except tk.TclError:
                pass
        return None
    return window


__all__ = [
    'SENSOR_COLORS',
    'SENSOR_TEXT_COLORS',
    'ZONE_COLORS',
    'SETTINGS_PATH',
    'DB_PATH_SETTINGS_KEY',
    'DEFAULT_OPTIONS',
    'WINDOW_SIZE',
    'OPTION_TOOLTIPS',
    'YEAR_LINE_COLOR',
    'YEAR_LINE_ALPHA',
    'HOVER_DIM_COLOR',
    'GEAR_BG',
    'GEAR_HOVER',
    'GEAR_DISCONNECTED_BG',
    'GEAR_DISCONNECTED_HOVER',
    'parse_recorded_at',
    'chronological_key',
    'sort_records_chronologically',
    'slope_per_week',
    'markevery_for',
    'format_zone_tooltip',
    'load_retro_settings',
    'save_retro_settings',
    'load_db_path',
    'save_db_path',
    'RetrospectiveWindow',
    'open_retrospective_window',
    'close_retrospective_window',
]
