# -*- coding: utf-8 -*-
"""
KUBATRON — окно Retrospective (M6).

Ретроспектива виброскорости по одной ВЭУ из локальной БД SQLite:
- выбор ВЭУ (WTG1 … WTG57) и датчиков 01–08;
- график виброскорости (мм/с) по датам записей с кусочно-линейной
  шкалой зон ISO 10816-21 (A/B/C/D равной высоты 0…4);
- таблица записей (№, дата/время, RPM, кВт, зоны и мм/с по 01–08);
- строка состояния БД: подключение, путь, вес, всего записей, ВЭУ;
- сводка динамики по датчикам (последнее, мин/макс, Δ, наклон).

Окно открывается кнопкой «Retrospective» на главной панели KUBATRON.
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import ttk
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib.dates as mdates
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from kubatron.store import (
    ZONE_ORDER,
    Store,
    format_db_stats,
    velocity_to_level,
    zone_for_velocity,
    zone_thresholds,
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

# Цвета зон ISO — как в главном окне (main.ZONE_COLORS)
ZONE_COLORS = {'A': '#2E7D32', 'B': '#F9A825', 'C': '#EF6C00', 'D': '#C62828'}

BG = '#2B2B2B'
FG = '#E0E0E0'
PANEL_BG = '#1E1E1E'


def parse_recorded_at(value: Any) -> Optional[datetime]:
    """Разобрать дату/время записи из БД (ISO или ДД.ММ.ГГГГ)."""
    text = str(value or '').strip()
    if not text:
        return None
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S',
                '%d.%m.%Y %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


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


class RetrospectiveWindow:
    """Окно ретроспективы виброскорости по ВЭУ из локальной БД."""

    def __init__(self, root: tk.Tk, db_path: Optional[str] = None):
        self.root = root
        self.store = Store(db_path)
        self._records: List[Any] = []
        self._wtg: Optional[str] = None
        self._sort_col: Optional[str] = None
        self._sort_reverse = False
        self._chart_points: List[Dict[str, Any]] = []
        self._sensor_vars: Dict[int, tk.BooleanVar] = {}
        self._sensor_checks: Dict[int, tk.Checkbutton] = {}
        self.sensor_color_bars: Dict[int, tk.Frame] = {}
        # master=root обязателен: в главном окне KUBATRON уже есть свой Tk-корень
        # (TkAgg), и переменная без master привязалась бы к чужому интерпретатору.
        self._wtg_var = tk.StringVar(master=root)
        self._hover_var = tk.StringVar(
            master=root,
            value='Наведите курсор на точку графика — появится подпись записи.',
        )
        self._last_stats_key: Optional[Tuple[Any, ...]] = None
        self._build_ui()
        self.refresh()
        self._schedule_auto_refresh()

    # ------------------------------------------------------------------
    # Интерфейс
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.root.title('KUBATRON — Retrospective')
        self.root.geometry('1300x900')
        self.root.configure(bg=BG)

        self.db_label = tk.Label(
            self.root, text='SQLite: …', bg=BG, fg='#A5D6A7',
            font=('Segoe UI', 9), anchor='w', justify='left',
        )
        self.db_label.pack(fill=tk.X, padx=10, pady=(8, 2))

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

        tk.Button(
            top, text='Обновить', command=self.refresh, bg='#2196F3', fg='white',
            activebackground='#1976D2', activeforeground='white',
            font=('Segoe UI', 9, 'bold'), relief=tk.FLAT, padx=12,
        ).pack(side=tk.RIGHT)

        self.fig = Figure(figsize=(12, 4.6), dpi=100, facecolor='white')
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.root)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        self.canvas.mpl_connect('motion_notify_event', self._on_mouse_move)

        tk.Label(
            self.root, textvariable=self._hover_var, bg=BG, fg='#90CAF9',
            font=('Consolas', 9), anchor='w',
        ).pack(fill=tk.X, padx=10)

        table_frame = tk.Frame(self.root, bg=BG)
        table_frame.pack(fill=tk.BOTH, expand=False, padx=10, pady=4)
        style.configure('Retro.Treeview', background=PANEL_BG,
                        fieldbackground=PANEL_BG, foreground=FG,
                        rowheight=22, font=('Consolas', 9))
        style.configure('Retro.Treeview.Heading', background='#37474F',
                        foreground='white', font=('Segoe UI', 9, 'bold'))
        style.map('Retro.Treeview',
                  background=[('selected', '#1565C0')],
                  foreground=[('selected', 'white')])

        columns = ('number', 'recorded_at', 'rpm', 'power', 'zones', 'velocities')
        headings = {
            'number': '№ записи',
            'recorded_at': 'Дата и время',
            'rpm': 'RPM',
            'power': 'кВт',
            'zones': 'Зоны 01–08',
            'velocities': 'Виброскорость 01–08, мм/с',
        }
        widths = {
            'number': 80, 'recorded_at': 150, 'rpm': 60, 'power': 60,
            'zones': 150, 'velocities': 440,
        }
        self.tree = ttk.Treeview(
            table_frame, columns=columns, show='headings', height=8,
            style='Retro.Treeview',
        )
        for col in columns:
            self.tree.heading(col, text=headings[col],
                              command=lambda c=col: self._sort_by(c))
            anchor = 'w' if col in ('recorded_at', 'zones', 'velocities') else 'center'
            self.tree.column(col, width=widths[col], anchor=anchor)

        scrollbar = ttk.Scrollbar(table_frame, orient='vertical',
                                  command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.tag_configure('zone_B', background='#3A3520')
        self.tree.tag_configure('zone_C', background='#4A2B12')
        self.tree.tag_configure('zone_D', background='#4A1818')

        self.summary_label = tk.Label(
            self.root, text='Сводка динамики: нет данных', bg=BG, fg='#B0BEC5',
            font=('Consolas', 9), anchor='w', justify='left',
        )
        self.summary_label.pack(fill=tk.X, padx=10, pady=(2, 8))

    # ------------------------------------------------------------------
    # Данные
    # ------------------------------------------------------------------
    def _current_wtg(self) -> Optional[str]:
        text = self._wtg_var.get().strip()
        if not text:
            return None
        return text.split(' (', 1)[0].strip() or None

    def _stats_key(self, stats: Dict[str, Any]) -> Tuple[Any, ...]:
        """Сигнатура состояния БД для автообновления окна."""
        return (
            bool(stats.get('connected')),
            int(stats.get('records_total', 0)),
            int(stats.get('turbines_total', 0)),
            int(stats.get('size_bytes', 0)),
        )

    def _schedule_auto_refresh(self) -> None:
        """Раз в 2 секунды проверять, не появились ли новые записи в БД."""
        try:
            self.root.after(2000, self._auto_refresh)
        except tk.TclError:
            pass

    def _auto_refresh(self) -> None:
        """Автообновление: при изменении БД перечитать список ВЭУ и график."""
        try:
            stats = self.store.stats()
            if self._stats_key(stats) != self._last_stats_key:
                self.refresh()
        except Exception:
            pass
        finally:
            self._schedule_auto_refresh()

    def refresh(self) -> None:
        """Перечитать статистику БД, список ВЭУ и выбранную ВЭУ."""
        stats = self.store.stats()
        self._last_stats_key = self._stats_key(stats)
        self.db_label.config(
            text=format_db_stats(stats),
            fg='#A5D6A7' if stats.get('connected') else '#EF9A9A',
        )
        items = stats.get('by_wtg', []) if stats.get('connected') else []
        labels = [f"{item['wtg_id']} ({item['count']})" for item in items]
        self.wtg_combo['values'] = labels

        previous = self._wtg or self._current_wtg()
        wtg_ids = [item['wtg_id'] for item in items]
        if previous and previous in wtg_ids:
            index = wtg_ids.index(previous)
        else:
            index = 0

        if labels:
            self._wtg = None
            self.wtg_combo.current(index)
            self._load_wtg(wtg_ids[index])
        else:
            self._wtg_var.set('')
            self._wtg = None
            self._records = []
            self._fill_table()
            self._redraw_chart()
            self._update_summary()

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
        self._records = self.store.records_for_wtg(wtg_id)
        self._fill_table()
        self._redraw_chart()
        self._update_summary()

    # ------------------------------------------------------------------
    # График
    # ------------------------------------------------------------------
    def _redraw_chart(self) -> None:
        ax = self.ax
        ax.clear()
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
            ['0', f'{a:g} (A/B)', f'{b:g} (B/C)', f'{c:g} (C/D)', 'D'],
            fontsize=8,
        )
        ax.set_ylabel('Виброскорость, мм/с (шкала зон A/B/C/D)', fontsize=9)
        ax.set_xlabel('Дата и время записи', fontsize=9)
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
            self._chart_points = []
            self.fig.tight_layout()
            self.canvas.draw_idle()
            return

        dates = [parse_recorded_at(rec.recorded_at) for rec in self._records]
        self._chart_points = []
        plotted = False
        for sid in range(1, 9):
            if not self._sensor_vars[sid].get():
                continue
            xs: List[float] = []
            ys: List[float] = []
            for rec, dt in zip(self._records, dates):
                if dt is None:
                    continue
                level = rec.level(sid)
                if level is None or level.velocity_mm_s is None:
                    continue
                y = velocity_to_level(level.velocity_mm_s, thresholds=thresholds)
                if y is None:
                    continue
                x = mdates.date2num(dt)
                xs.append(x)
                ys.append(y)
                self._chart_points.append({
                    'x': x, 'y': y, 'record': rec, 'level': level,
                })
            if xs:
                # Подпись линии — для тултипа; легенда в графике не нужна:
                # цвета датчиков показаны полосами под чекбоксами.
                ax.plot(
                    xs, ys, marker='o', ms=4, lw=1.6,
                    color=SENSOR_COLORS[sid], label=f'{sid:02d}', zorder=3,
                )
                plotted = True

        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=8))
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%d.%m.%Y\n%H:%M'))
        ax.set_title(
            f'Виброскорость 10–1000 Гц — {self._wtg} '
            f'(записей: {len(self._records)})',
            fontsize=10, fontweight='bold',
        )
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def _on_mouse_move(self, event) -> None:
        if event.inaxes is not self.ax or not self._chart_points:
            return
        best = None
        best_d2 = None
        for point in self._chart_points:
            px, py = self.ax.transData.transform((point['x'], point['y']))
            d2 = (px - event.x) ** 2 + (py - event.y) ** 2
            if best_d2 is None or d2 < best_d2:
                best_d2 = d2
                best = point
        if best is None or best_d2 is None or best_d2 > 900:
            return
        rec = best['record']
        level = best['level']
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

    # ------------------------------------------------------------------
    # Таблица
    # ------------------------------------------------------------------
    def _sort_by(self, col: str) -> None:
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = False
        self._fill_table()

    def _sort_key(self, rec: Any):
        col = self._sort_col
        if col == 'number':
            try:
                return 0, int(rec.record_number)
            except (TypeError, ValueError):
                return 1, str(rec.record_number)
        if col == 'recorded_at':
            return 0, rec.recorded_at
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

    def _fill_table(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        records = list(self._records)
        if self._sort_col:
            records.sort(key=self._sort_key, reverse=self._sort_reverse)

        for rec in records:
            zones = rec.zones()
            velocities = rec.velocities()
            known = [z for z in zones if z in ZONE_ORDER]
            worst = max(known, key=lambda z: ZONE_ORDER.index(z)) if known else None
            tag = f'zone_{worst}' if worst in ('B', 'C', 'D') else ''
            zones_text = ' '.join(zones)
            velocity_text = '; '.join(
                '—' if v is None else f'{v:.2f}' for v in velocities
            )
            rpm = f'{rec.rpm:.0f}' if rec.rpm is not None else '—'
            power = f'{rec.power_kw:.0f}' if rec.power_kw is not None else '—'
            self.tree.insert(
                '', tk.END,
                values=(rec.record_number, rec.recorded_at, rpm, power,
                        zones_text, velocity_text),
                tags=(tag,) if tag else (),
            )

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


def open_retrospective_window(db_path: Optional[str] = None) -> None:
    """Открыть окно Retrospective в отдельном Tk-цикле."""
    root = tk.Tk()
    RetrospectiveWindow(root, db_path=db_path)
    try:
        root.mainloop()
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


__all__ = [
    'SENSOR_COLORS',
    'SENSOR_TEXT_COLORS',
    'ZONE_COLORS',
    'parse_recorded_at',
    'slope_per_week',
    'RetrospectiveWindow',
    'open_retrospective_window',
]
