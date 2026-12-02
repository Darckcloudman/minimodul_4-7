# -*- coding: utf-8 -*-
"""
KUBATRON v1.5 - Cascade Spectrum Viewer
2D/3D визуализация спектров вибрации ветрогенераторов

Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021
Данные: файлы .rd2 (SMP12C), ZIP-архивы

Запуск: python main.py
"""

import matplotlib; matplotlib.use('TkAgg')
import sys
import json
import threading
from pathlib import Path
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.widgets import Button, CheckButtons
from matplotlib.patches import FancyBboxPatch
import re

import tkinter as tk
from tkinter import filedialog, scrolledtext

sys.path.insert(0, str(Path(__file__).parent))
from parsers.rd2_parser import RD2Parser, VibrationAnalyzer, MultiSensorRD2Parser

# Название и версия приложения
APP_NAME = 'KUBATRON'
APP_VERSION = '1.5'
APP_TITLE = f'{APP_NAME} v{APP_VERSION}'

# Файл настроек пользователя (запоминает последнюю папку выбора архивов)
SETTINGS_PATH = Path.home() / '.kubatron_settings.json'
LEGACY_SETTINGS_PATH = Path.home() / '.minimodul_4-7_settings.json'


class CascadeSpectrumViewer:
    """Просмотрщик каскадных спектров вибрации с поддержкой архивов."""

    def __init__(self):
        self.data_path = None
        self.spectra_data = {}
        self.all_dates = []
        self.analyzer = VibrationAnalyzer()
        self.current_sensor = 2
        self.fig = None
        self.ax = None
        self.buttons = []
        self.lines = []
        self.is_loading = False
        self.peak_points = []
        self.band_line_objects = []
        self.peak_bands = [(0, 50), (50, 500), (500, 5000)]
        self.band_colors = ['#9C27B0', '#E91E63', '#FF5722']
        self.band_names = ['Low', 'Med', 'High']
        self.show_band_lines = [False, False, False]
        self.band_buttons = []
        self.bands_label = None
        self.show_peaks = [True, True, True]
        self.peak_buttons = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.record_times = {}
        self.animation_timers = []
        self.legend = None

        # Архивы
        self.archives = []
        self.selected_indices = set()
        self.check_buttons = None
        self.check_axes = None
        self.select_btn = None
        self.clear_btn = None
        self.process_btn = None
        self.mode_btn = None
        self.help_btn = None
        self.use_archives = False
        self._in_callback = False
        self._has_data = False
        self._buttons_created = False
        self.empty_text = None
        # Режим анализа: '2D' (1 запись) или '3D' (4-7 записей)
        self.analysis_mode = '3D'
        # Кэш спектров: (label, sensor_id, filter_type) -> [(freq, amp), ...]
        self.spectrum_cache = {}
        # Фоновый парсинг архивов
        self._parse_timer = None
        self._parse_total = 0
        self._parse_done = 0
        self._parse_results = []
        self._parse_finished = False

    # ─── ЗАГРУЗКА ДАННЫХ ───

    def load_spectra(self, sensor_id=2, filter_type='HIGH'):
        if self.use_archives and self.archives:
            return self._load_from_archives(sensor_id, filter_type)
        return self._load_from_files(sensor_id, filter_type)

    def _load_from_files(self, sensor_id=2, filter_type='HIGH'):
        if not self.data_path or not self.data_path.exists():
            return False
        self.is_loading = True
        print(f'Data: sensor {sensor_id}, {filter_type}')
        pattern = f'*SENSOR_{sensor_id:02d}_{filter_type}_*.rd2'
        rd2_files = list(self.data_path.glob(pattern))
        dates = set()
        for f in rd2_files:
            m = re.search(r'SMP_(\d{8})', f.name)
            if m: dates.add(m.group(1))
        self.all_dates = sorted(list(dates))
        if not self.all_dates:
            self.is_loading = False
            return False
        selected = self.all_dates[:7]
        print(f'Dates ({len(selected)}, chronological): {selected}')
        self.spectra_data = {}
        for date_str in selected:
            files = [f for f in rd2_files if date_str in f.name]
            if not files: continue
            try:
                parser = RD2Parser(str(files[0]))
                res = parser.parse()
                if not res or 'values' not in res: continue
                dt = datetime.strptime(date_str, '%Y%m%d')
                values = res['values']
                fs = res['metadata'].get('sampling_frequency', 25600)
                if len(values) > 0:
                    freq, amp = self.analyzer.calculate_spectrum(values, fs)
                    if len(freq) > 0 and len(amp) > 0:
                        label = dt.strftime('%d.%m.%Y')
                        self.spectra_data[label] = list(zip(freq, amp))
                        t = self._extract_time_str(res['metadata'].get('record_datetime'))
                        if t:
                            self.record_times[label] = t
            except Exception as e:
                print(f'  Error loading {date_str}: {e}')
        self.is_loading = False
        return len(self.spectra_data) > 0

    def _load_from_archives(self, sensor_id=2, filter_type='HIGH'):
        self.is_loading = True
        self.spectra_data = {}
        selected = [self.archives[i] for i in sorted(self.selected_indices)]
        print(f'Loading {len(selected)} archives for sensor {sensor_id}, {filter_type}')
        for arch in selected:
            try:
                label = arch['label']
                cache_key = (label, sensor_id, filter_type)
                points = self.spectrum_cache.get(cache_key)
                if points is not None:
                    print(f'  Cache: {label}')
                else:
                    sd = arch['parsed'].get_sensor_data(sensor_id)
                    if not sd: continue
                    if filter_type == 'HIGH':
                        values = sd.get('high_freq')
                        fs = sd.get('high_freq_fs', 25600)
                    elif filter_type == 'LOW':
                        values = sd.get('velocity')
                        fs = sd.get('velocity_fs', 25600)
                    else:
                        values = sd.get('acceleration')
                        fs = sd.get('acceleration_fs', 25600)
                    if values is None or len(values) == 0: continue
                    freq, amp = self.analyzer.calculate_spectrum(values, fs)
                    if len(freq) == 0 or len(amp) == 0: continue
                    points = list(zip(freq, amp))
                    self.spectrum_cache[cache_key] = points
                    print(f'  OK: {label}')
                self.spectra_data[label] = points
                t = arch.get('time', '')
                if t:
                    self.record_times[label] = t
            except Exception as e:
                print(f'  Error: {e}')
        self.is_loading = False
        return len(self.spectra_data) > 0

    # ─── ОТРИСОВКА ───

    def plot_empty(self):
        """Показать пустое окно с интерфейсом."""
        self.fig = plt.figure(figsize=(16, 10))
        try:
            self.fig.canvas.manager.set_window_title(APP_TITLE)
        except Exception:
            pass
        self.fig.suptitle(f'{APP_NAME} — Выберите архивы для анализа',
                          fontsize=14, fontweight='bold', y=0.995)
        left = 0.20 if self.analysis_mode == '2D' else 0.15
        plt.subplots_adjust(top=0.90, right=0.71, left=left, bottom=0.11)
        self.ax = self.fig.add_subplot(111, projection='3d')
        self._setup_empty_axes()
        self._add_buttons()
        self._add_right_panel()
        self._buttons_created = True
        plt.savefig(Path(__file__).parent / 'cascade_spectrum.png', dpi=150, bbox_inches='tight')
        print('Saved: cascade_spectrum.png')
        plt.show()

    def _remove_empty_text(self):
        """Убрать инструкцию пустого окна с графика."""
        if self.empty_text is not None:
            try:
                self.empty_text.remove()
            except Exception:
                pass
            self.empty_text = None

    def _setup_empty_axes(self):
        """Настройка пустых осей (2D или 3D по текущему режиму)."""
        self._remove_empty_text()
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold', labelpad=15)
        if self.analysis_mode == '2D':
            self.ax.set_ylabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
            self.ax.set_xticks([])
            self.ax.set_yticks([])
        else:
            self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold', labelpad=30)
            self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
            self.ax.set_xticks([])
            self.ax.set_yticks([])
            self.ax.set_zticks([])
            self.ax.view_init(elev=25, azim=-60)
        # Инструкция поверх figure — не перекрывается плоскостью 3D
        need = '1 запись' if self.analysis_mode == '2D' else '4-7 записей'
        self.empty_text = self.fig.text(0.42, 0.55,
                      'Нет данных\n\n'
                      '1. Нажмите «Выбрать архивы»\n'
                      f'2. Отметьте {need}\n'
                      '3. Нажмите «Обработать»',
                      fontsize=12, ha='center', va='center', color='#555',
                      linespacing=1.6)
        self.ax.grid(False)
        left = 0.20 if self.analysis_mode == '2D' else 0.15
        self.fig.subplots_adjust(top=0.90, right=0.71, left=left, bottom=0.11)

    def plot_cascade(self, title):
        """Построить каскад спектров (2D или 3D по текущему режиму)."""
        if not self.fig or not self.ax:
            self.fig = plt.figure(figsize=(16, 10))
            left = 0.20 if self.analysis_mode == '2D' else 0.15
            plt.subplots_adjust(top=0.90, right=0.71, left=left, bottom=0.11)
            if self.analysis_mode == '2D':
                self.ax = self.fig.add_subplot(111)
            else:
                self.ax = self.fig.add_subplot(111, projection='3d')
            if not self._buttons_created:
                self._add_buttons()
                self._add_right_panel()
                self._buttons_created = True
        self._remove_empty_text()
        self.fig.suptitle(title, fontsize=14, fontweight='bold', y=0.995)
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        plt.savefig(Path(__file__).parent / 'cascade_spectrum.png', dpi=150, bbox_inches='tight')
        print('Saved: cascade_spectrum.png')

    def _draw_lines(self):
        colors = {'A': '#2E7D32', 'B': '#F9A825', 'C': '#EF6C00', 'D': '#C62828'}
        self._stop_animation()
        self._remove_empty_text()
        # Удаляем старую легенду
        if self.legend:
            try: self.legend.remove()
            except: pass
            self.legend = None
        self.ax.clear()
        for pt in self.peak_points:
            try: pt.remove()
            except: pass
        for bl in self.band_line_objects:
            if bl:
                try: bl.remove()
                except: pass
        self.lines = []
        self.peak_points = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.band_line_objects = [None, None, None]
        dates_sorted = self._sorted_labels()
        band_peaks = {0: [], 1: [], 2: []}
        for i, date in enumerate(dates_sorted):
            pts = self.spectra_data[date]
            freq = np.array([p[0] for p in pts])
            amp = np.array([p[1] for p in pts])
            zone = self._get_zone(np.max(amp))
            # В легенду добавляем время записи (из метаданных .rd2)
            t = self.record_times.get(date, '')
            if t:
                disp = re.sub(r'^(\d{2}\.\d{2}\.\d{4})', lambda m: f'{m.group(1)} {t}', date)
            else:
                disp = date
            if self.analysis_mode == '2D':
                line, = self.ax.plot(freq, amp, color=colors[zone],
                                   linewidth=1.2, label=f'{disp} ({zone})', alpha=0.9)
            else:
                line, = self.ax.plot(freq, [i]*len(freq), amp, color=colors[zone],
                                   linewidth=1.2, label=f'{disp} ({zone})', alpha=0.9)
            self.lines.append(line)
            for band_idx, (f_min, f_max) in enumerate(self.peak_bands):
                mask = (freq >= f_min) & (freq < f_max)
                if np.any(mask):
                    band_freq = freq[mask]
                    band_amp = amp[mask]
                    max_idx = np.argmax(band_amp)
                    peak_f, peak_a = band_freq[max_idx], band_amp[max_idx]
                    band_peaks[band_idx].append((i, peak_f, peak_a))
                    if self.analysis_mode == '2D':
                        pt = self.ax.scatter([peak_f], [peak_a],
                                           color=self.band_colors[band_idx], s=14, zorder=10)
                    else:
                        pt = self.ax.scatter([peak_f], [i], [peak_a],
                                           color=self.band_colors[band_idx], s=10, depthshade=True, zorder=10)
                    pt.set_visible(self.show_peaks[band_idx])
                    self.peak_points.append(pt)
                    self.peak_points_by_band[band_idx].append(pt)
        for band_idx in range(3):
            if (self.analysis_mode == '3D' and self.show_band_lines[band_idx]
                    and len(band_peaks[band_idx]) > 1):
                peaks = band_peaks[band_idx]
                ys = [p[0] for p in peaks]
                freqs = [p[1] for p in peaks]
                amps = [p[2] for p in peaks]
                line, = self.ax.plot(freqs, ys, amps, color=self.band_colors[band_idx],
                                   linestyle='--', linewidth=1, alpha=0.8,
                                   label=f'{self.band_names[band_idx]} trend')
                self.band_line_objects[band_idx] = line
        self._start_blink_animation()

    def _stop_animation(self):
        """Остановить все таймеры анимации."""
        for timer in self.animation_timers:
            try: timer.stop()
            except: pass
        self.animation_timers = []

    def _start_blink_animation(self):
        self.blink_state = True
        def toggle_blink():
            self.blink_state = not self.blink_state
            for band_idx, pts in self.peak_points_by_band.items():
                vis = self.blink_state and self.show_peaks[band_idx]
                for pt in pts:
                    pt.set_visible(vis)
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
            return 500
        timer = self.fig.canvas.new_timer(interval=500)
        timer.add_callback(toggle_blink)
        timer.start()
        self.animation_timers.append(timer)

    def _sorted_labels(self):
        """Хронологический порядок записей: дата → время → номер записи."""
        def key(lbl):
            m = re.match(r'^(\d{2})\.(\d{2})\.(\d{4})', lbl)
            date_key = (m.group(3), m.group(2), m.group(1)) if m else ('', '', '')
            t = self.record_times.get(lbl, '')
            rec = re.search(r'#(\d+)', lbl)
            rec_key = int(rec.group(1)) if rec else 0
            return (date_key, t, rec_key)
        return sorted(self.spectra_data.keys(), key=key)

    def _setup_axes(self):
        dates = self._sorted_labels()
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold', labelpad=15)
        if self.analysis_mode == '2D':
            self.ax.set_ylabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
            self.ax.grid(True, alpha=0.3)
        else:
            short_labels = []
            for d in dates:
                m = re.match(r'(\d{2}\.\d{2}\.\d{4}) \((WTG\d+)\)', d)
                if m:
                    date_str, wtg = m.group(1), m.group(2)
                    rec_m = re.search(r'#(\d+)', d)
                    rec_num = f"#{rec_m.group(1)}" if rec_m else ""
                    time_str = self.record_times.get(d, '')
                    time_hm = time_str[:5] if time_str else ''
                    first = f'{date_str}, {time_hm}' if time_hm else date_str
                    short_labels.append(f'{first}\n{wtg}\n{rec_num}')
                else:
                    short_labels.append(d[:16] if len(d) > 16 else d)
            self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold', labelpad=30)
            self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
            self.ax.set_yticks(range(len(dates)))
            self.ax.set_yticklabels(short_labels, fontsize=7)
            self.ax.view_init(elev=25, azim=-60)
            self.ax.grid(True, alpha=0.3)
        # Легенда слева
        handles, labels = self.ax.get_legend_handles_labels()
        if handles:
            self.legend = self.fig.legend(handles, labels, loc='upper left',
                                          bbox_to_anchor=(0.01, 0.84),
                                          fontsize=7, frameon=True,
                                          facecolor='#F5F5F5', edgecolor='#CCC',
                                          title='Записи (ISO зоны)')
        self._fit_axes_left()

    def _fit_axes_left(self):
        """Сдвинуть график вправо, чтобы он не наезжал на фрейм легенды.

        Зазор минимальный (0.004 ширины фигуры), чтобы рамка графика была
        как можно шире и начиналась сразу за фреймом «Записи (ISO зоны)».
        """
        base = 0.20 if self.analysis_mode == '2D' else 0.15
        left = base
        if self.legend is not None:
            try:
                self.fig.canvas.draw()
                renderer = self.fig.canvas.get_renderer()
                bbox = self.legend.get_window_extent(renderer=renderer)
                fig_w = self.fig.bbox.width
                left = max(base, bbox.x1 / fig_w + 0.004)
            except Exception:
                pass
        self.fig.subplots_adjust(top=0.90, right=0.71, left=left, bottom=0.11)

    def _make_button(self, rect, label, color, hovercolor, fontsize=9):
        """Создать кнопку с закруглёнными углами."""
        ax = plt.axes(rect)
        btn = Button(ax, label, color=color, hovercolor=hovercolor)
        # Закруглённые углы
        ax.patch = FancyBboxPatch(
            (0, 0), 1, 1,
            boxstyle="round,pad=0.04,rounding_size=0.2",
            transform=ax.transAxes,
            facecolor=color, edgecolor='none'
        )
        if fontsize:
            btn.label.set_fontsize(fontsize)
        return btn

    def _add_buttons(self):
        btn_w, btn_h = 0.028, 0.032
        self.buttons = []
        # Компактные кнопки датчиков 1-8
        for sid in range(1, 9):
            rect = [0.03 + (sid-1)*0.033, 0.92, btn_w, btn_h]
            col = '#4CAF50' if sid == self.current_sensor else '#E0E0E0'
            btn = self._make_button(rect, f'{sid}', col, '#8BC34A', fontsize=9)
            btn.label.set_color('white' if sid == self.current_sensor else 'black')
            btn.label.set_weight('bold')
            btn.on_clicked(lambda e, s=sid: self._sensor_click(s))
            self.buttons.append(btn)
        plt.figtext(0.01, 0.958, 'Sensor:', fontsize=11, fontweight='bold')

        # Компактные кнопки диапазонов справа от датчиков
        self.bands_label = plt.figtext(0.30, 0.958, 'Bands:', fontsize=11, fontweight='bold')
        for i, name in enumerate(self.band_names):
            rect = [0.33 + i*0.037, 0.92, 0.032, btn_h]
            col = self.band_colors[i] if self.show_band_lines[i] else '#666666'
            btn = self._make_button(rect, name, col, self.band_colors[i], fontsize=8)
            btn.label.set_color('white')
            btn.label.set_weight('bold')
            btn.on_clicked(lambda e, idx=i: self._band_click(idx))
            self.band_buttons.append(btn)
        self._update_band_visibility()

        # Кнопки выделения пиков (маркеров) по диапазонам
        plt.figtext(0.47, 0.958, 'Peaks:', fontsize=11, fontweight='bold')
        for i, name in enumerate(self.band_names):
            rect = [0.50 + i*0.037, 0.92, 0.032, btn_h]
            col = '#FF9800' if self.show_peaks[i] else '#666666'
            btn = self._make_button(rect, name, col, '#FFB74D', fontsize=8)
            btn.label.set_color('white')
            btn.label.set_weight('bold')
            btn.on_clicked(lambda e, idx=i: self._peak_click(idx))
            self.peak_buttons.append(btn)

    # ─── ПРАВАЯ ПАНЕЛЬ ───

    def _add_right_panel(self):
        # Компактная панель справа
        self.select_btn = self._make_button([0.72, 0.90, 0.26, 0.03], 'Выбрать архивы', '#2196F3', '#64B5F6', fontsize=9)
        self.select_btn.label.set_color('white')
        self.select_btn.label.set_weight('bold')
        self.select_btn.on_clicked(self._select_archives)

        # Переключение режима анализа: 2D (1 запись) / 3D (4-7 записей)
        self.mode_btn = self._make_button([0.72, 0.86, 0.26, 0.03], '2D анализ (0/1)', '#666666', '#8BC34A', fontsize=9)
        self.mode_btn.label.set_color('white')
        self.mode_btn.label.set_weight('bold')
        self.mode_btn.on_clicked(self._mode_click)

        self.clear_btn = self._make_button([0.72, 0.82, 0.26, 0.03], 'Очистить список', '#F44336', '#EF9A9A', fontsize=9)
        self.clear_btn.label.set_color('white')
        self.clear_btn.label.set_weight('bold')
        self.clear_btn.on_clicked(self._clear_archives)

        plt.figtext(0.72, 0.79, 'Архивы:', fontsize=11, fontweight='bold')

        self.check_axes = plt.axes([0.72, 0.36, 0.26, 0.41])
        self.check_axes.set_facecolor('#F5F5F5')
        self.check_axes.set_xticks([])
        self.check_axes.set_yticks([])
        self.check_axes.set_xlim(0, 1)
        self.check_axes.set_ylim(0, 7)
        self.check_axes.set_title('Нет данных', fontsize=9, color='#999')

        self.process_btn = self._make_button([0.72, 0.32, 0.26, 0.03], 'Обработать (0%)', '#666666', '#8BC34A', fontsize=10)
        self.process_btn.label.set_color('white')
        self.process_btn.label.set_weight('bold')
        self.process_btn.on_clicked(self._process_archives)

        self.help_btn = self._make_button([0.955, 0.955, 0.03, 0.028], '?', '#FF9800', '#FFB74D', fontsize=12)
        self.help_btn.label.set_color('white')
        self.help_btn.label.set_weight('bold')
        self.help_btn.on_clicked(self._show_help)

        # Начальные hover-цвета: серые, пока условия не выполнены
        self._update_process_btn()
        self._update_mode_btn()

    # ─── АРХИВЫ ───

    @staticmethod
    def _extract_time_str(record_datetime):
        """Извлечь время ЧЧ:ММ:СС из строки метаданных .rd2."""
        if not record_datetime:
            return ''
        m = re.search(r'(\d{2}:\d{2}:\d{2})', str(record_datetime))
        return m.group(1) if m else ''

    def _load_last_dir(self):
        """Папка последнего выбора архивов (или домашняя директория)."""
        for path in (SETTINGS_PATH, LEGACY_SETTINGS_PATH):
            try:
                if path.exists():
                    data = json.loads(path.read_text(encoding='utf-8'))
                    d = data.get('last_dir', '')
                    if d and Path(d).exists():
                        return d
            except Exception:
                pass
        return str(Path.home())

    def _save_last_dir(self, directory):
        """Запомнить папку выбора архивов между запусками."""
        try:
            SETTINGS_PATH.write_text(
                json.dumps({'last_dir': str(directory)}, ensure_ascii=False),
                encoding='utf-8'
            )
        except Exception:
            pass

    def _select_archives(self, event):
        if self.is_loading: return
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        file_paths = filedialog.askopenfilenames(
            title='Выберите архивы ВЭУ (ZIP)',
            filetypes=[('ZIP архивы', '*.zip'), ('RD2 файлы', '*.rd2'), ('Все файлы', '*.*')],
            initialdir=self._load_last_dir()
        )
        root.destroy()
        if not file_paths:
            return
        # Запоминаем папку для следующего выбора
        self._save_last_dir(Path(file_paths[0]).parent)
        print(f'Selected {len(file_paths)} archives')
        self._start_parsing(list(file_paths))

    def _start_parsing(self, file_paths):
        """Запустить разбор архивов в фоновом потоке."""
        self.is_loading = True
        self.spectrum_cache = {}
        self.archives = []
        self.selected_indices = set()
        self._parse_total = len(file_paths)
        self._parse_done = 0
        self._parse_results = []
        self._parse_finished = False
        self.select_btn.label.set_text('Выбрать архивы (0%)')
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        thread = threading.Thread(target=self._parse_worker, args=(file_paths,), daemon=True)
        thread.start()
        self._poll_parsing()

    def _parse_worker(self, file_paths):
        """Фоновый разбор ZIP-архивов (без обращения к UI)."""
        results = []
        for i, fp in enumerate(file_paths, 1):
            try:
                parser = MultiSensorRD2Parser(fp)
                if parser.parse():
                    archive = self._build_archive(fp, parser)
                    if archive:
                        results.append(archive)
                        print(f"  Parsed: {archive['label']} ({archive['time']})")
            except Exception as e:
                print(f'  Error parsing {fp}: {e}')
            self._parse_done = i
        self._parse_results = results
        self._parse_finished = True

    def _build_archive(self, fp, parser):
        """Собрать словарь архива из разобранного парсера."""
        fname = Path(fp).name
        m = re.search(r'SMP_(\d{8})_(\d+)', fname)
        if m:
            date_str = m.group(1)
            record_num = m.group(2)
        else:
            date_str = '00000000'
            record_num = '------'
        dt = datetime.strptime(date_str, '%Y%m%d')
        date_formatted = dt.strftime('%d.%m.%Y')
        metrics = parser.get_turbine_metrics()
        wtg = metrics.get('wtg_id', 'WTG??')
        gen_speed = metrics.get('generator_speed_rpm', 0)
        active_power = metrics.get('power_kw', 0)
        time_str = self._extract_time_str(metrics.get('record_datetime'))
        label = f"{date_formatted} ({wtg}) {int(gen_speed)}rpm/{int(active_power)}kW #{record_num}"
        return {
            'label': label, 'wtg': wtg, 'date': date_formatted,
            'time': time_str,
            'record_num': record_num,
            'generator_speed': gen_speed,
            'active_power': active_power,
            'path': fp, 'parsed': parser
        }

    def _poll_parsing(self):
        """Опрос прогресса фонового парсинга (главный поток)."""
        def poll():
            total = self._parse_total or 1
            pct = int(self._parse_done / total * 100)
            self.select_btn.label.set_text(f'Выбрать архивы ({pct}%)')
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
            if not self._parse_finished:
                return True
            # Финализация в главном потоке: чек-боксы и разблокировка UI
            self.archives = self._parse_results
            self.select_btn.label.set_text('Выбрать архивы')
            self.is_loading = False
            self._update_checkboxes()
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
            print(f'Parsed {len(self.archives)} archives')
            return False
        timer = self.fig.canvas.new_timer(interval=150)
        timer.add_callback(poll)
        timer.start()
        self._parse_timer = timer

    def _update_checkboxes(self):
        if self.check_buttons is not None:
            # Отписываем старый виджет от draw_event, иначе он падает
            # при повторном выборе архивов (ссылки на удалённые artists)
            try:
                self.check_buttons.disconnect_events()
            except Exception:
                pass
            self.check_buttons = None
            self.check_axes.clear()
        self.check_axes.set_facecolor('#F5F5F5')
        self.check_axes.set_xticks([])
        self.check_axes.set_yticks([])
        self.check_axes.set_xlim(0, 1)
        self.check_axes.set_ylim(0, max(7, len(self.archives)))
        if not self.archives:
            self.check_axes.set_title('Нет данных', fontsize=9, color='#999')
            self._update_process_btn()
            self._update_mode_btn()
            self.fig.canvas.draw_idle()
            return
        labels = [a['label'] for a in self.archives]
        self.check_axes.set_title(f'Архивов: {len(labels)}', fontsize=9, fontweight='bold')
        self.check_buttons = CheckButtons(self.check_axes, labels, [False]*len(labels))
        self.check_buttons.on_clicked(self._on_checkbox_change)
        for label in self.check_buttons.labels:
            label.set_fontsize(7)
        self.selected_indices = set()
        self._update_process_btn()
        self._update_mode_btn()
        self.fig.canvas.draw_idle()

    def _on_checkbox_change(self, label):
        if self._in_callback or self.is_loading:
            return
        self._in_callback = True
        idx = None
        for i, a in enumerate(self.archives):
            if a['label'] == label:
                idx = i
                break
        max_sel = 1 if self.analysis_mode == '2D' else 7
        if idx is not None:
            if idx in self.selected_indices:
                self.selected_indices.discard(idx)
            else:
                if len(self.selected_indices) >= max_sel:
                    self.check_buttons.set_active(idx)
                    print(f'Максимум {max_sel} архивов!')
                else:
                    self.selected_indices.add(idx)
        count = len(self.selected_indices)
        print(f'Выбрано: {count} архивов')
        self._update_process_btn()
        self._update_mode_btn()
        self.fig.canvas.draw_idle()
        self._in_callback = False

    def _update_process_btn(self):
        count = len(self.selected_indices)
        if self.analysis_mode == '2D':
            pct = 100 if count == 1 else 0
            ready = count == 1
        else:
            pct = min(int(count / 4 * 100), 100)
            ready = 4 <= count <= 7
        if ready:
            self.process_btn.color = '#4CAF50'
            self.process_btn.hovercolor = '#8BC34A'
            self.process_btn.label.set_text(f'Обработать ({pct}% ✓)')
        else:
            self.process_btn.color = '#666666'
            self.process_btn.hovercolor = '#8A8A8A'
            self.process_btn.label.set_text(f'Обработать ({pct}%)')
        # Обновляем цвет фона кнопки
        self.process_btn.ax.patch.set_facecolor(self.process_btn.color)

    def _update_mode_btn(self):
        """Обновить надпись и цвет кнопки переключения 2D/3D режима."""
        if self.mode_btn is None:
            return
        count = len(self.selected_indices)
        if self.analysis_mode == '3D':
            # Кнопка предлагает перейти в 2D (нужна ровно 1 запись)
            self.mode_btn.label.set_text(f'2D анализ ({count}/1)')
            ready = count == 1
        else:
            # Кнопка предлагает перейти в 3D (нужно 4-7 записей)
            self.mode_btn.label.set_text(f'3D анализ ({count}/7)')
            ready = 4 <= count <= 7
        col = '#4CAF50' if ready else '#666666'
        self.mode_btn.color = col
        self.mode_btn.hovercolor = '#8BC34A' if ready else '#8A8A8A'
        self.mode_btn.ax.patch.set_facecolor(col)

    def _update_band_visibility(self):
        """Bands нужны только в 3D-режиме: в 2D трендов нет."""
        visible = self.analysis_mode == '3D'
        if self.bands_label is not None:
            self.bands_label.set_visible(visible)
        for btn in self.band_buttons:
            try:
                btn.ax.set_visible(visible)
            except Exception:
                pass

    def _mode_click(self, event):
        """Переключить режим анализа 2D ⇄ 3D."""
        if self.is_loading:
            return
        count = len(self.selected_indices)
        if self.analysis_mode == '3D':
            if count != 1:
                print(f'Для 2D анализа выберите ровно 1 архив (выбрано: {count})')
                return
            target = '2D'
        else:
            # Из 2D в 3D переключаемся всегда: в 2D-режиме список
            # ограничен одной записью, иначе выйти из режима невозможно.
            target = '3D'
        self.analysis_mode = target
        self._rebuild_axes(target)
        self._show_empty_state()
        self._update_band_visibility()
        self._update_process_btn()
        self._update_mode_btn()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        print(f'Режим анализа: {target}')

    def _rebuild_axes(self, mode):
        """Пересоздать область графика под 2D или 3D."""
        if self.ax is not None:
            try:
                self.ax.remove()
            except Exception:
                pass
        if mode == '2D':
            self.ax = self.fig.add_subplot(111)
            left = 0.20
        else:
            self.ax = self.fig.add_subplot(111, projection='3d')
            left = 0.15
        self.fig.subplots_adjust(top=0.90, right=0.71, left=left, bottom=0.11)

    def _show_empty_state(self):
        """Сбросить график и показать инструкцию для текущего режима."""
        self._stop_animation()
        if self.legend:
            try:
                self.legend.remove()
            except Exception:
                pass
            self.legend = None
        self.ax.clear()
        self.spectra_data = {}
        self.record_times = {}
        self._has_data = False
        self.lines = []
        self.peak_points = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.band_line_objects = [None, None, None]
        self._setup_empty_axes()
        self.fig.suptitle(f'{APP_NAME} — Выберите архивы для анализа',
                          fontsize=14, fontweight='bold', y=0.995)

    def _clear_archives(self, event):
        if self.is_loading: return
        self.archives = []
        self.selected_indices = set()
        self.record_times = {}
        self.spectrum_cache = {}
        self.use_archives = False
        self._has_data = False
        self._update_checkboxes()
        print('Список архивов очищен')

    def _process_archives(self, event):
        count = len(self.selected_indices)
        if self.analysis_mode == '2D':
            if count != 1:
                print(f'Для 2D анализа нужен ровно 1 архив (выбрано: {count})')
                return
        else:
            if count < 4:
                print(f'Нужно минимум 4 архива (выбрано: {count})')
                return
            if count > 7:
                print(f'Максимум 7 архивов (выбрано: {count})')
                return
        # Блокировка UI
        self.is_loading = True
        self.process_btn.label.set_text('Обработка...')
        self.process_btn.color = '#FF9800'
        self.process_btn.ax.patch.set_facecolor('#FF9800')
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        
        self.use_archives = True
        print(f'Processing {count} archives...')
        if self.load_spectra(self.current_sensor, 'HIGH'):
            self._has_data = True
            n = len(self.spectra_data)
            if self.analysis_mode == '2D':
                title = f'Sensor {self.current_sensor} (HIGH) - 2D, {n} record'
            else:
                title = f'Sensor {self.current_sensor} (HIGH) - {n} records'
            self.plot_cascade(title)
            print(f'Обработано {count} архивов')
        else:
            self._has_data = True
            self._show_sensor_missing(self.current_sensor)
            print(f'Датчик {self.current_sensor}: записей нет')
        
        # Разблокировка UI
        self.is_loading = False
        self._update_process_btn()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    # ─── СПРАВКА ───

    def _show_help(self, event):
        if self.is_loading: return
        win = tk.Tk()
        win.title(f'{APP_NAME} — Справка')
        win.geometry('750x650')
        win.configure(bg='#2B2B2B')
        text = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=('Consolas', 10),
                                        bg='#2B2B2B', fg='#E0E0E0', insertbackground='white')
        text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        text.insert(tk.END, self._get_help_text())
        text.config(state=tk.DISABLED)
        win.mainloop()

    def _get_help_text(self):
        return f"""══════════════════════════════════════════════════════════
    {APP_NAME} — CASCADE SPECTRUM VIEWER v{APP_VERSION}
    2D/3D визуализация спектров вибрации ВЭУ
══════════════════════════════════════════════════════════

    ОПИСАНИЕ
    --------
    Модуль для 2D/3D визуализации спектров вибрации
    ветрогенераторов. Анализирует данные вибродиагностики
    по стандарту ISO 10816-21:2015 / ГОСТ 10816-21:2021.

    АЛГОРИТМ РАБОТЫ
    ---------------
    1. Нажмите «Выбрать архивы» и выберите ZIP-архивы ВЭУ
    2. Архивы распарсятся (извлекаются данные 8 датчиков)
    3. В списке «Архивы» отметьте чек-боксами нужные записи:
       - 1 запись для 2D анализа;
       - от 4 до 7 записей для 3D анализа.
       Формат: «ДД.ММ.ГГГГ (WTGxx) xxxxrpm/xxxxkW #yyyy»
    4. Кнопка «2D анализ (N/1)» / «3D анализ (N/7)» переключает
       режим; она подсвечивается зелёным, когда условие выполнено
    5. Нажмите «Обработать» — построится 2D или 3D график
    6. Кнопками 1-8 переключайте датчики
    7. Кнопками Low/Med/High — трендовые линии по диапазонам

    АЛГОРИТМЫ АНАЛИЗА
    -----------------

    FFT (БЫСТРОЕ ПРЕОБРАЗОВАНИЕ ФУРЬЕ)
    Переводит временной сигнал в частотный спектр:
    1. rfft — для вещественного сигнала (быстрее в 2 раза)
    2. rfftfreq — вычисление частот
    3. Нормализация: |FFT| * 2 / N
    4. Удаление DC-компоненты (0 Гц)

    RMS (СРЕДНЕКВАДРАТИЧНОЕ ЗНАЧЕНИЕ)
    RMS = sqrt(mean(x^2))
    Интегральная оценка уровня вибрации.

    ПОИСК ПИКОВ
    Сортировка по амплитуде, выбор топ-N максимумов
    в каждом частотном диапазоне.

    ЧАСТОТНЫЕ ДИАПАЗОНЫ
    -------------------
    Low  (0-50 Гц)    — дисбаланс, несоосность
    Med  (50-500 Гц)  — редуктор, электромагнетика
    High (500-5000 Гц)— подшипники, кавитация

    СТАНДАРТ ISO 10816-21:2015
    --------------------------
    Зоны состояния по виброскорости (мм/с):

    Zone A: < 2.3   — Хорошо (зелёный)
    Zone B: 2.3-4.5 — Удовлетворительно (жёлтый)
    Zone C: 4.5-7.8 — Неудовлетворительно (оранжевый)
    Zone D: > 7.8   — Критично (красный)

    ТЕОРЕМА Найквиста
    -----------------
    Частота дискретизации должна быть минимум в 2 раза
    выше максимальной частоты сигнала:
    f_sampling >= 2 * f_max

    Для SMP12C: 25600 Гц → f_max = 12800 Гц

    ФОРМАТ ДАННЫХ
    -------------
    Файлы .rd2 (SMP12C):
    - Строки 1-5: метаданные
    - Строки 6+: данные (индекс, время, значение)

    ZIP-архивы содержат 24 файла .rd2:
    8 датчиков × 3 фильтра (FILTER/LOW/HIGH)

    Фильтры:
    FILTER: 0.1-10 Гц (НЧ, ускорение)
    LOW:    10-1000 Гц (ВЧ, скорость)
    HIGH:   0-12000 Гц (широкополосный)

    УПРАВЛЕНИЕ
    ----------
    1-8          — выбор датчика
    Bands        — трендовые линии пиков (Low/Med/High, режим 3D)
    Peaks        — вкл/выкл маркеры пиков по диапазонам
    2D/3D анализ — переключение режима (1 запись / 4-7 записей)
    Обработать   — построение графика в текущем режиме
    ЛКМ+drag     — вращение 3D камеры (только режим 3D)
    Колёсико     — масштабирование

    Если в записи нет выбранного датчика, вместо графика
    выводится сообщение «Запись по этому датчику отсутствует».

    ЛЕГЕНДА
    -------
    «Записи (ISO зоны)» — слева под кнопками Sensor.
    Формат: дата, время записи, WTG, режим, № записи, зона.
    Время записи берётся из метаданных .rd2 (поле record_datetime).

    ПАМЯТЬ ПАПКИ
    ------------
    Диалог «Выбрать архивы» открывается в папке последнего
    выбора (сохраняется в ~/.kubatron_settings.json).

    ПРОИЗВОДИТЕЛЬНОСТЬ
    ------------------
    - Архивы разбираются в фоновом потоке: окно остаётся
      отзывчивым, прогресс виден на кнопке «Выбрать архивы».
    - Спектры кэшируются по (запись, датчик, фильтр), поэтому
      повторное переключение датчиков выполняется мгновенно.

    АВТОРЫ
    ------
    NLP-Core-Team
    Репозиторий: https://github.com/Darckcloudman/minimodul_4-7
══════════════════════════════════════════════════════════
"""

    # ─── ОБРАБОТЧИКИ ───

    def _sensor_click(self, sid):
        if self.is_loading or not self._has_data: return
        print(f'Sensor: {sid}')
        self.current_sensor = sid
        for i, b in enumerate(self.buttons):
            b.color = '#4CAF50' if i+1 == sid else '#E0E0E0'
            b.ax.patch.set_facecolor(b.color)
            b.label.set_color('white' if i+1 == sid else 'black')
        if self.load_spectra(sid, 'HIGH'):
            self._draw_lines()
            self._setup_axes()
            n = len(self.spectra_data)
            if self.analysis_mode == '2D':
                title = f'Sensor {sid} (HIGH) - 2D, {n} record'
            else:
                title = f'Sensor {sid} (HIGH) - {n} records'
            self.fig.suptitle(title, fontsize=14, fontweight='bold', y=0.995)
        else:
            self._show_sensor_missing(sid)
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _show_sensor_missing(self, sid):
        """Показать сообщение вместо графика, если датчика нет в записях."""
        self._stop_animation()
        if self.legend:
            try: self.legend.remove()
            except Exception: pass
            self.legend = None
        self.ax.clear()
        self.spectra_data = {}
        self.lines = []
        self.peak_points = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.band_line_objects = [None, None, None]
        self._remove_empty_text()
        # Оси без данных
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold', labelpad=15)
        if self.analysis_mode == '2D':
            self.ax.set_ylabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
            self.ax.set_xticks([])
            self.ax.set_yticks([])
        else:
            self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold', labelpad=30)
            self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
            self.ax.set_xticks([])
            self.ax.set_yticks([])
            self.ax.set_zticks([])
            self.ax.view_init(elev=25, azim=-60)
        self.ax.grid(False)
        self.empty_text = self.fig.text(
            0.42, 0.55,
            f'Датчик {sid}\n\nЗапись по этому датчику отсутствует',
            fontsize=13, ha='center', va='center', color='#C62828',
            linespacing=1.6, fontweight='bold')
        self.fig.suptitle(f'Sensor {sid} (HIGH) - нет данных',
                          fontsize=14, fontweight='bold', y=0.995)
        print(f'Датчик {sid}: запись отсутствует')

    def _band_click(self, band_idx):
        if self.is_loading or not self._has_data: return
        if self.analysis_mode == '2D': return
        self.show_band_lines[band_idx] = not self.show_band_lines[band_idx]
        name = self.band_names[band_idx]
        col = self.band_colors[band_idx] if self.show_band_lines[band_idx] else '#666666'
        self.band_buttons[band_idx].color = col
        self.band_buttons[band_idx].ax.patch.set_facecolor(col)
        print(f'Band {name}: {"SHOW" if self.show_band_lines[band_idx] else "HIDE"}')
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _peak_click(self, band_idx):
        """Вкл/выкл маркеры пиков выбранного диапазона."""
        if self.is_loading or not self._has_data: return
        self.show_peaks[band_idx] = not self.show_peaks[band_idx]
        name = self.band_names[band_idx]
        col = '#FF9800' if self.show_peaks[band_idx] else '#666666'
        self.peak_buttons[band_idx].color = col
        self.peak_buttons[band_idx].ax.patch.set_facecolor(col)
        for pt in self.peak_points_by_band[band_idx]:
            try:
                pt.set_visible(self.show_peaks[band_idx] and self.blink_state)
            except Exception:
                pass
        print(f'Peaks {name}: {"ON" if self.show_peaks[band_idx] else "OFF"}')
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _get_zone(self, v):
        v = v * 10
        return 'A' if v < 2.3 else 'B' if v < 4.5 else 'C' if v < 7.8 else 'D'


def main():
    print('='*70)
    print(f'{APP_TITLE} - Cascade Spectrum Viewer')
    print('2D/3D визуализация спектров вибрации ВЭУ')
    print('Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021')
    print('='*70)
    print('\nЗапуск... Окно появится через момент.\n')
    viewer = CascadeSpectrumViewer()
    viewer.plot_empty()
    print('Window closed')
    print('\nControls:')
    print('  Выбрать архивы = Загрузка ZIP')
    print('  Обработать = Построение 2D/3D графика')
    print('  2D/3D анализ = Переключение режима')
    print('  1-8 = Выбор датчика (после обработки)')
    print('  Low/Med/High = Трендовые линии (режим 3D)')
    print('  ? = Справка')


if __name__ == '__main__':
    main()
