# -*- coding: utf-8 -*-
"""
KUBATRON — окно Monitor (KUBATRON – Monitor).

Оперативный мониторинг 57 ВЭУ для дежурного персонала 24/7 в тёмной
стилистике окна Retrospective. Окно читает ТОЛЬКО БД SQLite — выбор
сетевой папки и фоновый парсинг перенесены в окно Retrospective:

- главный экран: скроллируемый список-дашборд всех 57 ВЭУ (WTG01…WTG57),
  отсортированный по убыванию ОБЩЕГО вибросостояния ВЭУ (худшая сверху);
  общее вибросостояние вычисляется по всем записям ВЭУ в БД: средние
  значения замеров по датчикам 01–08 → среднее этих средних (мм/с);
  каждая строка: номер ВЭУ, многоцветная градиентная шкала (бирюзовый →
  зелёный → жёлтый → оранжевый → красный → пурпурный), вертикальные
  пунктирные линии порогов зон A/B/C/D (2.3 / 4.5 / 7.8 мм/с),
  общее среднее мм/с и худший датчик (по средним), число записей ВЭУ
  в БД, тренд общего состояния (↑ / ↓ / =) с дельтой Δ мм/с;
- свежие записи (``created_at`` за последние 24 ч) подсвечиваются бейджем
  ``NEW``, записи из папок WARNING — ``⚠ NEW`` / ``⚠``;
- клик по строке ВЭУ открывает нижнюю панель: средние значения замеров
  по каждому датчику 01–08 (мм/с), зона ISO по среднему и доля датчика
  в общем вибрационном состоянии ВЭУ (%); кнопка «Открыть в Retrospective»;
- автообновление раз в 2 секунды при изменении БД и кнопка «Обновить».

Текстовых рекомендаций и советов по остановке оборудования нет — только
объективная телеметрия.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any, Dict, List, Optional, Tuple

from kubatron.monitor import (
    TurbineRank,
    ZoneStatistics,
    build_ranking,
    build_zone_statistics,
    format_trend,
    format_velocity,
    gradient_color,
    load_monitor_config,
    parse_recorded_at,
    scale_fraction,
)
from kubatron.store import Store, zone_thresholds
from ui_buttons import style_flat_button

# Светло-серая палитра — как в главном окне и окне Retrospective
BG = '#3C4043'
FG = '#ECEFF1'
PANEL_BG = '#2F3337'

ROW_BG_EVEN = '#3C4043'
ROW_BG_ODD = '#363A3E'
ROW_SELECTED = '#4C5A63'
ROW_FRESH = '#454B50'
HEADER_BG = '#4A565E'
BAR_BG = '#2A2E31'
BAR_BORDER = '#71838F'
THRESHOLD_COLOR = '#CFD8DC'

ZONE_TEXT_COLORS = {
    'A': '#81C784',
    'B': '#FFD54F',
    'C': '#FFB74D',
    'D': '#EF5350',
    'NOT_COMPUTED': '#9E9E9E',
}
TREND_COLORS = {
    'up': '#EF5350',
    'down': '#81C784',
    'flat': '#B0BEC5',
    'none': '#757575',
}

ROW_HEIGHT = 34
HEADER_HEIGHT = 28
GRADIENT_SEGMENTS = 48

# Геометрия колонок (пиксели от левого края canvas): столбцы перенесены
# в левую часть, шкала общего вибросостояния растягивается вправо.
WTG_X = 12
BADGE_X = 78
BADGE_WIDTH = 58
VALUE_X = 146          # «Среднее, мм/с · датчик»
COUNT_X = 350          # «Записей»
TREND_X = 425          # «Тренд»
BAR_X = 520            # шкала общего вибросостояния
DEFAULT_CANVAS_WIDTH = 1320
HEADER_FONT = ('Segoe UI', 8, 'bold')
SORT_MARK_COLOR = '#FFD54F'

# Нижняя правая панель: статистика зон A/B/C/D по датчикам 01–08
ZONE_PANEL_WIDTH = 560
ZONE_PANEL_HEIGHT = 236
ZONE_ROW_HEIGHT = 20
ZONE_FIRST_ROW_Y = 48
ZONE_BAR_X0 = 78
ZONE_BAR_X1 = ZONE_PANEL_WIDTH - 130
ZONE_ORDER = ('A', 'B', 'C', 'D', 'NOT_COMPUTED')
ZONE_BAR_COLORS = {
    'A': '#4CAF50',
    'B': '#FDD835',
    'C': '#FB8C00',
    'D': '#E53935',
    'NOT_COMPUTED': '#616161',
}
ZONE_BAR_LABELS = {
    'A': 'Зона A (норма)',
    'B': 'Зона B (допустимо)',
    'C': 'Зона C (предупреждение)',
    'D': 'Зона D (опасно)',
    'NOT_COMPUTED': 'Нет данных (н/д)',
}


class MonitorWindow:
    """Окно KUBATRON – Monitor: рейтинг 57 ВЭУ по данным БД (без сканера)."""

    def __init__(
        self,
        root: tk.Misc,
        db_path: Optional[Any] = None,
        settings_path: Optional[Any] = None,
        *,
        config: Optional[Dict[str, Any]] = None,
    ):
        self.root = root
        self.store = Store(db_path)
        self.config = config if config is not None else load_monitor_config()
        self._ranking: List[TurbineRank] = []
        self._row_hits: List[Tuple[float, float, int]] = []
        self._selected_wtg: Optional[int] = None
        self._closed = False
        self._auto_job: Optional[str] = None
        self._last_change_token: Optional[Tuple[int, int]] = None
        self._detail_cells: Dict[int, Dict[str, tk.Label]] = {}
        self.refresh_btn: Optional[tk.Button] = None
        self.detail_hint: Optional[tk.Label] = None
        # Сортировка по клику на заголовок столбца (None — по умолчанию:
        # по убыванию общего вибросостояния)
        self._sort_key: Optional[str] = None
        self._sort_reverse: bool = False
        self._header_hits: List[Tuple[float, float, str]] = []
        self._fonts: Dict[Tuple[Any, ...], tkfont.Font] = {}
        self._zone_stats: Optional[ZoneStatistics] = None

        self._build_ui()
        self.refresh_ranking()
        self._schedule_auto_refresh()

    # ------------------------------------------------------------------
    # Интерфейс
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.root.title('Monitor')
        try:
            self.root.geometry('1400x920')
        except tk.TclError:
            pass
        try:
            self.root.configure(bg=BG)
        except tk.TclError:
            pass

        # Верхняя панель: только БД (путь и сканирование — в Retrospective)
        top = tk.Frame(self.root, bg=BG)
        top.pack(fill=tk.X, padx=10, pady=(8, 4))

        tk.Label(
            top, text='Monitor · рейтинг 57 ВЭУ по БД',
            bg=BG, fg=FG, font=('Segoe UI', 11, 'bold'), anchor='w',
        ).pack(side=tk.LEFT)
        self.refresh_btn = tk.Button(
            top, text='Обновить', command=self.refresh_ranking,
            bg='#00897B', fg='white', activebackground='#4DB6AC',
            activeforeground='white', font=('Segoe UI', 9, 'bold'),
            relief=tk.FLAT, padx=12, pady=3,
        )
        style_flat_button(self.refresh_btn, hover='#4DB6AC', active='#00695C')
        self.refresh_btn.pack(side=tk.RIGHT)
        tk.Label(
            top, text='Автообновление при изменении БД', bg=BG, fg='#78909C',
            font=('Segoe UI', 8), anchor='e',
        ).pack(side=tk.RIGHT, padx=(0, 10))

        a, b, c = zone_thresholds()
        info_text = (
            f'Шкала — общее вибросостояние ВЭУ: среднее замеров по датчикам 01–08 · '
            f'0…{float(self.config.get("scale_max_mm_s", 10.0)):.0f} мм/с · '
            f'пороги зон: A ≤ {a:g} · B ≤ {b:g} · C ≤ {c:g} · D > {c:g} мм/с'
        )
        self.info_label = tk.Label(
            self.root, text=info_text, bg=BG, fg='#B0BEC5',
            font=('Segoe UI', 8), anchor='w',
        )
        self.info_label.pack(fill=tk.X, padx=10, pady=(0, 4))

        # Заголовок колонок и скроллируемый дашборд
        self.header_canvas = tk.Canvas(
            self.root, height=HEADER_HEIGHT, bg=HEADER_BG,
            highlightthickness=0, bd=0,
        )
        self.header_canvas.pack(fill=tk.X, padx=10, pady=(0, 0))
        self.header_canvas.configure(cursor='hand2')
        self.header_canvas.bind('<Button-1>', self._on_header_click)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 4))
        self.canvas = tk.Canvas(
            body, bg=BG, highlightthickness=0, bd=0,
            yscrollincrement=ROW_HEIGHT,
        )
        self.vscroll = ttk.Scrollbar(
            body, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vscroll.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.bind('<Configure>', lambda event: self._draw_rows())
        self.canvas.bind('<Button-1>', self._on_canvas_click)
        self.canvas.bind('<MouseWheel>', self._on_mouse_wheel)
        self.canvas.bind('<Button-4>', lambda event: self._scroll_lines(1))
        self.canvas.bind('<Button-5>', lambda event: self._scroll_lines(-1))

        # Нижняя панель: слева — средние значения по 8 датчикам выбранной
        # ВЭУ, справа (нижний правый угол) — статистика зон A/B/C/D по
        # всем записям БД (как на гистограмме окна Retrospective).
        self.detail_frame = tk.Frame(self.root, bg=PANEL_BG)
        self.detail_frame.pack(fill=tk.X, padx=10, pady=(0, 8))
        detail_body = tk.Frame(self.detail_frame, bg=PANEL_BG)
        detail_body.pack(fill=tk.X, padx=8, pady=(6, 6))

        self.zone_canvas = tk.Canvas(
            detail_body, width=ZONE_PANEL_WIDTH, height=ZONE_PANEL_HEIGHT,
            bg=PANEL_BG, highlightthickness=0, bd=0,
        )
        self.zone_canvas.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))

        detail_left = tk.Frame(detail_body, bg=PANEL_BG)
        detail_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        detail_top = tk.Frame(detail_left, bg=PANEL_BG)
        detail_top.pack(fill=tk.X, pady=(0, 2))
        self.detail_title = tk.Label(
            detail_top, text='Выберите ВЭУ в списке — появится разбивка по датчикам 01–08.',
            bg=PANEL_BG, fg=FG, font=('Consolas', 9, 'bold'), anchor='w',
        )
        self.detail_title.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.retro_btn = tk.Button(
            detail_top, text='Открыть в Retrospective',
            command=self._open_retrospective, bg='#6A1B9A', fg='white',
            activebackground='#AB47BC', activeforeground='white',
            font=('Segoe UI', 8, 'bold'), relief=tk.FLAT, padx=10,
            state=tk.DISABLED,
        )
        style_flat_button(self.retro_btn, hover='#AB47BC', active='#4A148C')
        self.retro_btn.pack(side=tk.RIGHT)

        self.detail_hint = tk.Label(
            detail_left,
            text=('Среднее значение замеров в точке (мм/с) и зона ISO по среднему · '
                  '% — доля датчика в общем вибрационном состоянии ВЭУ '
                  '(по всем замерам ВЭУ в БД)'),
            bg=PANEL_BG, fg='#90A4AE', font=('Segoe UI', 8), anchor='w',
        )
        self.detail_hint.pack(fill=tk.X, pady=(0, 2))

        cells = tk.Frame(detail_left, bg=PANEL_BG)
        cells.pack(fill=tk.X, pady=(0, 0))
        for sid in range(1, 9):
            column = tk.Frame(cells, bg=PANEL_BG)
            column.pack(side=tk.LEFT, expand=True, fill=tk.X)
            title = tk.Label(
                column, text=f'Датчик {sid:02d}', bg=PANEL_BG, fg='#90CAF9',
                font=('Segoe UI', 8, 'bold'),
            )
            title.pack(anchor='center')
            zone = tk.Label(
                column, text='—', bg=PANEL_BG, fg='#9E9E9E',
                font=('Segoe UI', 10, 'bold'),
            )
            zone.pack(anchor='center')
            velocity = tk.Label(
                column, text='—', bg=PANEL_BG, fg=FG,
                font=('Consolas', 9),
            )
            velocity.pack(anchor='center')
            share = tk.Label(
                column, text='—', bg=PANEL_BG, fg='#B0BEC5',
                font=('Consolas', 8),
            )
            share.pack(anchor='center')
            self._detail_cells[sid] = {
                'title': title, 'zone': zone, 'velocity': velocity,
                'share': share,
            }

    # ------------------------------------------------------------------
    # Рейтинг и автообновление (только чтение БД)
    # ------------------------------------------------------------------
    def _schedule_auto_refresh(self) -> None:
        if self._closed:
            return
        try:
            self._auto_job = self.root.after(2000, self._auto_refresh)
        except tk.TclError:
            self._auto_job = None

    def _auto_refresh(self) -> None:
        self._auto_job = None
        if self._closed:
            return
        try:
            token = self.store.change_token()
            if token != self._last_change_token:
                self.refresh_ranking()
        except Exception:
            pass
        finally:
            self._schedule_auto_refresh()

    def set_db_path(self, db_path: Optional[Any]) -> bool:
        """Переключить окно на другую БД (та же, что читает Retrospective).

        Создаёт новый ``Store``, сбрасывает токен изменений и перестраивает
        рейтинг. Используется при смене БД в Retrospective и при повторном
        открытии окна с другим путём.
        """
        try:
            new_store = Store(db_path)
        except Exception:
            return False
        old = self.store
        self.store = new_store
        self._last_change_token = None
        try:
            old.close()
        except Exception:
            pass
        self.refresh_ranking()
        return True

    def refresh_ranking(self) -> None:
        """Перечитать БД и перестроить рейтинг 57 ВЭУ по общему состоянию."""
        try:
            token = self.store.change_token()
        except Exception:
            token = None
        self._last_change_token = token
        try:
            self._ranking = build_ranking(
                self.store,
                turbine_count=int(self.config.get('turbine_count', 57)),
                delta_epsilon=float(self.config.get('delta_epsilon', 0.01)),
            )
        except Exception:  # noqa: BLE001 - ошибка БД не должна ронять окно
            self._ranking = []
        try:
            self._zone_stats = build_zone_statistics(self.store)
        except Exception:  # noqa: BLE001 - ошибка БД не должна ронять окно
            self._zone_stats = None
        self._draw_rows()
        self._update_detail()
        self._draw_zone_statistics()

    def _canvas_width(self) -> int:
        try:
            width = int(self.canvas.winfo_width())
        except tk.TclError:
            width = 0
        return width if width > 1 else DEFAULT_CANVAS_WIDTH

    def _text_width(self, font_spec: Tuple[Any, ...], text: str) -> int:
        """Ширина текста в пикселях (для стрелок сортировки и подписей)."""
        try:
            font = self._fonts.get(font_spec)
            if font is None:
                family = font_spec[0]
                size = font_spec[1]
                weight = font_spec[2] if len(font_spec) > 2 else 'normal'
                font = tkfont.Font(family=family, size=size, weight=weight)
                self._fonts[font_spec] = font
            return int(font.measure(text))
        except tk.TclError:
            return len(text) * 7

    def _draw_header(self, width: int) -> None:
        header = self.header_canvas
        header.delete('all')
        self._header_hits = []
        try:
            header.configure(width=width)
        except tk.TclError:
            pass
        mid = HEADER_HEIGHT // 2
        font = HEADER_FONT
        columns = (
            ('wtg', WTG_X, 'ВЭУ', BADGE_X - 4),
            ('value', VALUE_X, 'Среднее, мм/с · датчик', COUNT_X - 4),
            ('count', COUNT_X, 'Записей', TREND_X - 4),
            ('trend', TREND_X, 'Тренд', BAR_X - 4),
            ('overall', BAR_X,
             'Общее вибросостояние ВЭУ, мм/с (среднее замеров по датчикам 01–08)',
             width),
        )
        for key, x, text, limit in columns:
            header.create_text(x, mid, text=text, anchor='w',
                               fill='white', font=font)
            if self._sort_key == key:
                mark = '▼' if self._sort_reverse else '▲'
                header.create_text(x + self._text_width(font, text) + 6, mid,
                                   text=mark, anchor='w',
                                   fill=SORT_MARK_COLOR, font=font)
            self._header_hits.append((float(x - 4), float(limit), key))

    def _sorted_ranking(self) -> List[TurbineRank]:
        """Порядок строк: по умолчанию — по убыванию общего состояния."""
        key = self._sort_key
        if key is None:
            return list(self._ranking)
        reverse = bool(self._sort_reverse)
        base = sorted(self._ranking, key=lambda rank: rank.wtg_number)
        if key == 'wtg':
            return sorted(base, key=lambda rank: rank.wtg_number,
                          reverse=reverse)
        if key == 'count':
            base.sort(key=lambda rank: rank.record_count, reverse=reverse)
            return base
        if key == 'trend':
            value_of = lambda rank: rank.delta
        else:  # 'value' | 'overall' — общее вибросостояние ВЭУ
            value_of = lambda rank: rank.overall_velocity
        known = [rank for rank in base if value_of(rank) is not None]
        unknown = [rank for rank in base if value_of(rank) is None]
        known.sort(key=value_of, reverse=reverse)
        return known + unknown

    def _on_header_click(self, event: Any) -> None:
        """Клик по заголовку: сортировка по возрастанию, повторный — обратно."""
        try:
            x = float(event.x)
        except (AttributeError, TypeError, ValueError):
            return
        for x0, x1, key in self._header_hits:
            if x0 <= x <= x1:
                if self._sort_key == key:
                    self._sort_reverse = not self._sort_reverse
                else:
                    self._sort_key = key
                    self._sort_reverse = False
                self._draw_rows()
                return

    def _draw_rows(self) -> None:
        canvas = self.canvas
        try:
            canvas.delete('all')
        except tk.TclError:
            return
        width = self._canvas_width()
        self._draw_header(width)
        self._row_hits = []
        if not self._ranking:
            canvas.create_text(width // 2, 60, text='Нет данных',
                               fill='#9E9E9E', font=('Segoe UI', 10))
            canvas.configure(scrollregion=(0, 0, width, 120))
            return
        ordered = self._sorted_ranking()
        for index, rank in enumerate(ordered):
            y0 = index * ROW_HEIGHT
            y1 = y0 + ROW_HEIGHT
            self._row_hits.append((float(y0), float(y1), rank.wtg_number))
            self._draw_row(index, rank, y0, y1, width)
        canvas.configure(scrollregion=(0, 0, width, len(ordered) * ROW_HEIGHT))

    def _draw_row(self, index: int, rank: TurbineRank, y0: float, y1: float,
                  width: int) -> None:
        canvas = self.canvas
        mid = (y0 + y1) / 2.0
        if rank.wtg_number == self._selected_wtg:
            bg = ROW_SELECTED
        elif rank.is_new:
            bg = ROW_FRESH
        else:
            bg = ROW_BG_EVEN if index % 2 == 0 else ROW_BG_ODD
        canvas.create_rectangle(0, y0, width, y1, fill=bg, outline='')

        # Номер ВЭУ
        canvas.create_text(WTG_X, mid, text=rank.wtg_label, anchor='w',
                           fill=FG, font=('Segoe UI', 10, 'bold'))

        # Бейдж: выброс парка (FLEET) / свежая запись / WARNING
        if rank.is_new or rank.is_warning or rank.fleet_outlier:
            if rank.fleet_outlier:
                badge_text = '⚠Z' if (rank.is_new or rank.is_warning) else 'FLEET'
                badge_bg = '#C62828'
            elif rank.is_new and rank.is_warning:
                badge_text = '⚠ NEW'
                badge_bg = '#EF6C00'
            elif rank.is_new:
                badge_text = 'NEW'
                badge_bg = '#00897B'
            else:
                badge_text = '⚠'
                badge_bg = '#EF6C00'
            canvas.create_rectangle(
                BADGE_X, mid - 9, BADGE_X + BADGE_WIDTH, mid + 9,
                fill=badge_bg, outline='')
            canvas.create_text(
                BADGE_X + BADGE_WIDTH / 2, mid, text=badge_text,
                fill='white', font=('Segoe UI', 7, 'bold'))

        # Шкала виброскорости
        bar_x0 = float(BAR_X)
        bar_x1 = float(max(BAR_X + 60, width - 10))
        bar_w = bar_x1 - bar_x0
        bar_y0 = y0 + 8
        bar_y1 = y1 - 8
        canvas.create_rectangle(bar_x0, bar_y0, bar_x1, bar_y1,
                                fill=BAR_BG, outline=BAR_BORDER)

        scale_max = float(self.config.get('scale_max_mm_s', 10.0))
        fraction = scale_fraction(rank.overall_velocity, scale_max)
        if fraction > 0:
            seg_w = bar_w / GRADIENT_SEGMENTS
            for seg in range(GRADIENT_SEGMENTS):
                position = (seg + 0.5) / GRADIENT_SEGMENTS
                if position > fraction:
                    break
                x0 = bar_x0 + seg * seg_w
                canvas.create_rectangle(
                    x0, bar_y0 + 1, x0 + seg_w + 0.6, bar_y1 - 1,
                    fill=gradient_color(position), outline='')

        # Вертикальные пунктирные линии порогов зон A / B / C / D
        a, b, c = zone_thresholds()
        for threshold in (a, b, c):
            if scale_max <= 0 or threshold >= scale_max:
                continue
            x = bar_x0 + bar_w * (threshold / scale_max)
            canvas.create_line(x, bar_y0, x, bar_y1,
                               fill=THRESHOLD_COLOR, dash=(3, 2))

        # Общее среднее вибросостояние и худший датчик (по средним)
        if rank.overall_velocity is not None:
            sensor_part = (f' · Д{rank.worst_sensor:02d}'
                           if rank.worst_sensor else '')
            value_text = (f'{format_velocity(rank.overall_velocity)} мм/с'
                          f'{sensor_part}')
        else:
            value_text = '—'
        canvas.create_text(
            VALUE_X, mid, text=value_text, anchor='w',
            fill=ZONE_TEXT_COLORS.get(rank.worst_zone, FG),
            font=('Consolas', 9, 'bold'))

        # Количество записей ВЭУ в БД
        canvas.create_text(
            COUNT_X, mid,
            text=(str(rank.record_count) if rank.record_count else '—'),
            anchor='w', fill='#B0BEC5', font=('Consolas', 9))

        # Тренд общего состояния: ↑ ухудшение / ↓ улучшение / = / —
        canvas.create_text(
            TREND_X, mid,
            text=format_trend(rank.trend, rank.delta), anchor='w',
            fill=TREND_COLORS.get(rank.trend, '#757575'),
            font=('Consolas', 10, 'bold'))

    # ------------------------------------------------------------------
    # Клики и прокрутка
    # ------------------------------------------------------------------
    def _on_canvas_click(self, event: Any) -> None:
        try:
            y = self.canvas.canvasy(event.y)
        except tk.TclError:
            return
        for y0, y1, number in self._row_hits:
            if y0 <= y < y1:
                self._select_wtg(number)
                return

    def _select_wtg(self, number: int) -> None:
        self._selected_wtg = int(number)
        self._draw_rows()
        self._update_detail()

    def _on_mouse_wheel(self, event: Any) -> None:
        delta = getattr(event, 'delta', 0) or 0
        if delta:
            steps = int(-1 * (delta / 120.0))
            if steps == 0:
                steps = -1 if delta > 0 else 1
            self._scroll_lines(steps)

    def _scroll_lines(self, steps: int) -> None:
        try:
            self.canvas.yview_scroll(int(steps), 'units')
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Нижняя панель по выбранной ВЭУ
    # ------------------------------------------------------------------
    def _selected_rank(self) -> Optional[TurbineRank]:
        if self._selected_wtg is None:
            return None
        for rank in self._ranking:
            if rank.wtg_number == self._selected_wtg:
                return rank
        return None

    def _update_detail(self) -> None:
        rank = self._selected_rank()
        if rank is None:
            self.detail_title.config(
                text='Выберите ВЭУ в списке — появится разбивка по датчикам 01–08.')
            self.retro_btn.config(state=tk.DISABLED)
            for sid in range(1, 9):
                cell = self._detail_cells[sid]
                cell['zone'].config(text='—', fg='#9E9E9E')
                cell['velocity'].config(text='—', fg=FG)
                cell['share'].config(text='—', fg='#757575')
            return
        if not rank.has_record:
            self.detail_title.config(
                text=f'{rank.wtg_label} • записей в БД нет')
            self.retro_btn.config(state=tk.DISABLED)
        else:
            first = parse_recorded_at(rank.first_recorded_at)
            last = parse_recorded_at(rank.last_recorded_at)
            period = ''
            if first is not None and last is not None:
                if first.date() == last.date():
                    period = f' • {first.strftime("%d.%m.%Y")}'
                else:
                    period = (f' • {first.strftime("%d.%m.%Y")} – '
                              f'{last.strftime("%d.%m.%Y")}')
            title = (f'{rank.wtg_label} • записей в БД: {rank.record_count}'
                     f'{period} • общее среднее: '
                     f'{format_velocity(rank.overall_velocity)} мм/с')
            if rank.fleet_outlier:
                z_text = (f'{rank.baseline_z:.1f}'
                          if rank.baseline_z is not None else '—')
                sensors = ', '.join(f'Д{sid:02d}' for sid in rank.outlier_sensors)
                title += f' • выброс парка: |z|={z_text} ({sensors})'
            self.detail_title.config(text=title)
            self.retro_btn.config(
                state=tk.NORMAL if rank.wtg_id else tk.DISABLED)
        for sid in range(1, 9):
            cell = self._detail_cells[sid]
            zone = rank.zones[sid - 1] if rank.has_record else 'NOT_COMPUTED'
            velocity = rank.velocities[sid - 1] if rank.has_record else None
            share = rank.shares[sid - 1] if rank.has_record else None
            zone_text = 'н/д' if zone == 'NOT_COMPUTED' else zone
            cell['zone'].config(
                text=zone_text,
                fg=ZONE_TEXT_COLORS.get(zone, '#9E9E9E'))
            cell['velocity'].config(
                text=(f'{velocity:.2f} мм/с' if velocity is not None else '—'),
                fg=FG if velocity is not None else '#757575')
            cell['share'].config(
                text=(f'{share:.0f} %' if share is not None else '—'),
                fg=('#CFD8DC' if share is not None else '#757575'))

    # ------------------------------------------------------------------
    # Статистика зон A/B/C/D по датчикам (нижний правый угол)
    # ------------------------------------------------------------------
    def _draw_zone_statistics(self) -> None:
        """Накопительные полосы A/B/C/D/н-д по датчикам 01–08 за все записи."""
        canvas = self.zone_canvas
        try:
            canvas.delete('all')
        except tk.TclError:
            return
        stats = self._zone_stats
        total = int(stats.total_records) if stats is not None else 0
        canvas.create_text(
            8, 12,
            text=(f'Статистика зон вибрации A / B / C / D по датчикам '
                  f'(всего записей: {total})'),
            anchor='w', fill=FG, font=('Segoe UI', 8, 'bold'))
        if stats is None or total <= 0:
            canvas.create_text(
                ZONE_PANEL_WIDTH // 2, ZONE_PANEL_HEIGHT // 2,
                text='Нет записей для статистики зон',
                fill='#9E9E9E', font=('Segoe UI', 9))
            return

        # Легенда зон
        legend_font = ('Segoe UI', 7)
        x = 8.0
        for zone in ZONE_ORDER:
            label = ZONE_BAR_LABELS[zone]
            canvas.create_rectangle(x, 24, x + 9, 33,
                                    fill=ZONE_BAR_COLORS[zone], outline='')
            canvas.create_text(x + 12, 28.5, text=label, anchor='w',
                               fill='#B0BEC5', font=legend_font)
            x += 12 + self._text_width(legend_font, label) + 10

        label_font = ('Segoe UI', 8)
        inner_font = ('Segoe UI', 7, 'bold')
        summary_font = ('Segoe UI', 7)

        # Сначала собираем сводки и меряем их ширину: правая колонка
        # резервируется под текст, чтобы он не наезжал на шкалу-полосу.
        rows: List[Tuple[int, Dict[str, int], str]] = []
        max_summary_w = 0
        for sid in range(1, 9):
            counts = stats.by_sensor.get(sid, {})
            parts: List[str] = []
            for zone in ('A', 'B', 'C', 'D'):
                count = int(counts.get(zone, 0))
                if count > 0:
                    parts.append(f'{zone}: {count}')
            not_computed = int(counts.get('NOT_COMPUTED', 0))
            if not_computed > 0:
                parts.append(f'н/д: {not_computed}')
            summary = ' | '.join(parts) if parts else '—'
            max_summary_w = max(max_summary_w,
                                self._text_width(summary_font, summary))
            rows.append((sid, counts, summary))

        summary_w = max_summary_w + 14
        bar_x0 = float(ZONE_BAR_X0)
        bar_x1 = min(float(ZONE_BAR_X1),
                     float(ZONE_PANEL_WIDTH - summary_w - 6))
        bar_x1 = max(bar_x0 + 80.0, bar_x1)
        bar_w = bar_x1 - bar_x0
        summary_x = bar_x1 + 8.0

        for sid, counts, summary in rows:
            y0 = ZONE_FIRST_ROW_Y + (sid - 1) * ZONE_ROW_HEIGHT
            mid = y0 + ZONE_ROW_HEIGHT / 2.0
            top = y0 + 3
            bottom = y0 + ZONE_ROW_HEIGHT - 3
            canvas.create_text(8, mid, text=f'Датчик {sid:02d}', anchor='w',
                               fill=FG, font=label_font)
            canvas.create_rectangle(bar_x0, top, bar_x1, bottom,
                                    fill=BAR_BG, outline='')
            cursor = bar_x0
            for zone in ZONE_ORDER:
                count = int(counts.get(zone, 0))
                if count <= 0:
                    continue
                seg_w = bar_w * count / total
                x0, x1 = cursor, cursor + seg_w
                canvas.create_rectangle(x0, top, x1, bottom,
                                        fill=ZONE_BAR_COLORS[zone], outline='')
                inner = f'{count} ({count / total * 100.0:.1f}%)'
                if seg_w >= self._text_width(inner_font, inner) + 6:
                    canvas.create_text(
                        (x0 + x1) / 2.0, mid, text=inner,
                        fill=('#102027' if zone in ('A', 'B', 'C')
                              else '#FFFFFF'),
                        font=inner_font)
                cursor = x1
            # Сводка — в отдельной колонке справа от шкалы (не поверх неё)
            canvas.create_text(
                summary_x, mid, text=summary, anchor='w',
                fill='#CFD8DC', font=summary_font)

        # Ось 0…100 %
        axis_y = ZONE_FIRST_ROW_Y + 8 * ZONE_ROW_HEIGHT + 4
        for pct in (0, 20, 40, 60, 80, 100):
            tx = bar_x0 + bar_w * pct / 100.0
            canvas.create_line(tx, axis_y - 2, tx, axis_y + 2,
                               fill='#546E7A')
            canvas.create_text(tx, axis_y + 10, text=f'{pct}%',
                               fill='#90A4AE', font=summary_font)

    def _open_retrospective(self) -> None:
        rank = self._selected_rank()
        if rank is None or not rank.wtg_id:
            return
        try:
            from retrospective_window import open_retrospective_window
            # Родитель — главное окно приложения, а не окно Monitor:
            # Retrospective не должен закрываться вместе с Monitor
            parent = getattr(self.root, 'master', None) or self.root
            open_retrospective_window(master=parent, wtg_id=rank.wtg_id)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------
    # Закрытие
    # ------------------------------------------------------------------
    def close(self) -> None:
        """Отменить таймеры автообновления окна."""
        self._closed = True
        if self._auto_job is not None:
            try:
                self.root.after_cancel(self._auto_job)
            except Exception:
                pass
        self._auto_job = None
        try:
            self.store.close()
        except Exception:
            pass


# Единственное окно Monitor (singleton): повторный вызов поднимает его
_monitor_window: Optional[MonitorWindow] = None
_monitor_root: Optional[tk.Misc] = None


def _existing_monitor() -> Optional[MonitorWindow]:
    global _monitor_window, _monitor_root
    if _monitor_window is None or _monitor_root is None:
        return None
    try:
        if _monitor_root.winfo_exists():
            return _monitor_window
    except tk.TclError:
        pass
    _monitor_window = None
    _monitor_root = None
    return None


def close_monitor_window() -> None:
    """Закрыть окно Monitor, если оно открыто."""
    global _monitor_window, _monitor_root
    window = _existing_monitor()
    root = _monitor_root
    _monitor_window = None
    _monitor_root = None
    if window is not None:
        window.close()
    if root is not None:
        try:
            root.destroy()
        except tk.TclError:
            pass


def open_monitor_window(db_path: Optional[Any] = None,
                        settings_path: Optional[Any] = None,
                        master: Optional[tk.Misc] = None
                        ) -> Optional[MonitorWindow]:
    """Открыть единственное окно Monitor (повторный вызов — поднять).

    Если передан ``master`` (главное окно KUBATRON), создаётся ``Toplevel``
    в его цикле событий. Без ``master`` — отдельный ``Tk`` с ``mainloop``.
    """
    global _monitor_window, _monitor_root
    existing = _existing_monitor()
    if existing is not None:
        # Открытое окно могло быть создано с другой БД (например, БД
        # выбирали в Retrospective) — переключить на актуальную.
        if db_path is not None:
            try:
                current = existing.store.path
                target = Path(str(db_path)).expanduser()
                if not target.is_absolute():
                    target = Path.cwd() / target
                if current.resolve() != target.resolve():
                    existing.set_db_path(db_path)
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
    # settings_path оставлен в сигнатуре для совместимости: Monitor читает
    # только БД, настройки сканирования хранит окно Retrospective.
    window = MonitorWindow(root, db_path=db_path)

    def _on_close() -> None:
        global _monitor_window, _monitor_root
        _monitor_window = None
        _monitor_root = None
        window.close()
        try:
            root.destroy()
        except tk.TclError:
            pass

    try:
        root.protocol('WM_DELETE_WINDOW', _on_close)
    except tk.TclError:
        pass
    _monitor_window = window
    _monitor_root = root

    if standalone:
        try:
            root.mainloop()
        finally:
            window.close()
            _monitor_window = None
            _monitor_root = None
            try:
                root.destroy()
            except tk.TclError:
                pass
        return None
    return window


__all__ = [
    'BG',
    'FG',
    'PANEL_BG',
    'ROW_HEIGHT',
    'GRADIENT_SEGMENTS',
    'ZONE_TEXT_COLORS',
    'TREND_COLORS',
    'MonitorWindow',
    'open_monitor_window',
    'close_monitor_window',
]
