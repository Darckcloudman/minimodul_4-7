# -*- coding: utf-8 -*-
"""
MINIMODUL 4-7 v1.2 - Cascade Spectrum Viewer
3D визуализация спектров вибрации ветрогенераторов

Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021
Данные: файлы .rd2 (SMP12C), ZIP-архивы

Запуск: python main.py
"""

import matplotlib; matplotlib.use('TkAgg')
import sys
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
        self.help_btn = None
        self.use_archives = False
        self._in_callback = False
        self._has_data = False
        self._buttons_created = False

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
                        self.spectra_data[dt.strftime('%d.%m.%Y')] = list(zip(freq, amp))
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
                if len(freq) > 0 and len(amp) > 0:
                    label = arch['label']
                    self.spectra_data[label] = list(zip(freq, amp))
                    print(f'  OK: {label}')
            except Exception as e:
                print(f'  Error: {e}')
        self.is_loading = False
        return len(self.spectra_data) > 0

    # ─── ОТРИСОВКА ───

    def plot_empty(self):
        """Показать пустое окно с интерфейсом."""
        self.fig = plt.figure(figsize=(16, 10))
        self.fig.suptitle('MINIMODUL 4-7 — Выберите архивы для анализа', fontsize=16, fontweight='bold')
        plt.subplots_adjust(top=0.88, right=0.70, left=0.15, bottom=0.05)
        self.ax = self.fig.add_subplot(111, projection='3d')
        self._setup_empty_axes()
        self._add_buttons()
        self._add_right_panel()
        self._buttons_created = True
        plt.savefig(Path(__file__).parent / 'cascade_spectrum.png', dpi=150, bbox_inches='tight')
        print('Saved: cascade_spectrum.png')
        plt.show()

    def _setup_empty_axes(self):
        """Настройка пустых осей."""
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold', labelpad=15)
        self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold', labelpad=27)
        self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
        self.ax.set_xticks([])
        self.ax.set_yticks([])
        self.ax.set_zticks([])
        self.ax.view_init(elev=25, azim=-60)
        self.ax.text(0, 0, 0, 'Нет данных\n\n1. Нажмите «Выбрать архивы»\n2. Отметьте 4-7 записей\n3. Нажмите «Обработать»',
                    fontsize=11, ha='center', va='center', color='#666')
        self.ax.grid(False)

    def plot_cascade(self, title):
        """Построить 3D каскад спектров."""
        if not self.fig or not self.ax:
            self.fig = plt.figure(figsize=(16, 10))
            plt.subplots_adjust(top=0.88, right=0.70, left=0.15, bottom=0.05)
            self.ax = self.fig.add_subplot(111, projection='3d')
            if not self._buttons_created:
                self._add_buttons()
                self._add_right_panel()
                self._buttons_created = True
        self.fig.suptitle(title, fontsize=16, fontweight='bold')
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        plt.savefig(Path(__file__).parent / 'cascade_spectrum.png', dpi=150, bbox_inches='tight')
        print('Saved: cascade_spectrum.png')

    def _draw_lines(self):
        colors = {'A': '#2E7D32', 'B': '#F9A825', 'C': '#EF6C00', 'D': '#C62828'}
        self._stop_animation()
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
        self.band_line_objects = [None, None, None]
        dates_sorted = sorted(self.spectra_data.keys())
        band_peaks = {0: [], 1: [], 2: []}
        for i, date in enumerate(dates_sorted):
            pts = self.spectra_data[date]
            freq = np.array([p[0] for p in pts])
            amp = np.array([p[1] for p in pts])
            zone = self._get_zone(np.max(amp))
            line, = self.ax.plot(freq, [i]*len(freq), amp, color=colors[zone],
                               linewidth=1.2, label=f'{date} ({zone})', alpha=0.9)
            self.lines.append(line)
            for band_idx, (f_min, f_max) in enumerate(self.peak_bands):
                mask = (freq >= f_min) & (freq < f_max)
                if np.any(mask):
                    band_freq = freq[mask]
                    band_amp = amp[mask]
                    max_idx = np.argmax(band_amp)
                    peak_f, peak_a = band_freq[max_idx], band_amp[max_idx]
                    band_peaks[band_idx].append((i, peak_f, peak_a))
                    pt = self.ax.scatter([peak_f], [i], [peak_a],
                                       color=self.band_colors[band_idx], s=10, depthshade=True, zorder=10)
                    self.peak_points.append(pt)
        for band_idx in range(3):
            if self.show_band_lines[band_idx] and len(band_peaks[band_idx]) > 1:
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
            for pt in self.peak_points:
                pt.set_visible(self.blink_state)
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
            return 500
        timer = self.fig.canvas.new_timer(interval=500)
        timer.add_callback(toggle_blink)
        timer.start()
        self.animation_timers.append(timer)

    def _setup_axes(self):
        dates = sorted(self.spectra_data.keys())
        short_labels = []
        for d in dates:
            m = re.match(r'(\d{2}\.\d{2}\.\d{4}) \((WTG\d+)\)', d)
            if m:
                date_str, wtg = m.group(1), m.group(2)
                rec_m = re.search(r'#(\d+)', d)
                rec_num = f"#{rec_m.group(1)}" if rec_m else ""
                short_labels.append(f"{date_str} ({wtg}) {rec_num}")
            else:
                short_labels.append(d[:16] if len(d) > 16 else d)
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold', labelpad=15)
        self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold', labelpad=27)
        self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
        self.ax.set_yticks(range(len(dates)))
        self.ax.set_yticklabels(short_labels, fontsize=8)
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
        plt.figtext(0.01, 0.965, 'Sensor:', fontsize=11, fontweight='bold')

        # Компактные кнопки диапазонов справа от датчиков
        plt.figtext(0.30, 0.965, 'Bands:', fontsize=11, fontweight='bold')
        for i, name in enumerate(self.band_names):
            rect = [0.33 + i*0.037, 0.92, 0.032, btn_h]
            col = self.band_colors[i] if self.show_band_lines[i] else '#666666'
            btn = self._make_button(rect, name, col, self.band_colors[i], fontsize=8)
            btn.label.set_color('white')
            btn.label.set_weight('bold')
            btn.on_clicked(lambda e, idx=i: self._band_click(idx))
            self.band_buttons.append(btn)

    # ─── ПРАВАЯ ПАНЕЛЬ ───

    def _add_right_panel(self):
        # Компактная панель справа
        self.select_btn = self._make_button([0.72, 0.90, 0.26, 0.03], 'Выбрать архивы', '#2196F3', '#64B5F6', fontsize=9)
        self.select_btn.label.set_color('white')
        self.select_btn.label.set_weight('bold')
        self.select_btn.on_clicked(self._select_archives)

        self.clear_btn = self._make_button([0.72, 0.86, 0.26, 0.03], 'Очистить список', '#F44336', '#EF9A9A', fontsize=9)
        self.clear_btn.label.set_color('white')
        self.clear_btn.label.set_weight('bold')
        self.clear_btn.on_clicked(self._clear_archives)

        plt.figtext(0.72, 0.83, 'Архивы:', fontsize=11, fontweight='bold')

        self.check_axes = plt.axes([0.72, 0.40, 0.26, 0.41])
        self.check_axes.set_facecolor('#F5F5F5')
        self.check_axes.set_xticks([])
        self.check_axes.set_yticks([])
        self.check_axes.set_xlim(0, 1)
        self.check_axes.set_ylim(0, 7)
        self.check_axes.set_title('Нет данных', fontsize=9, color='#999')

        self.process_btn = self._make_button([0.72, 0.36, 0.26, 0.03], 'Обработать (0%)', '#666666', '#8BC34A', fontsize=10)
        self.process_btn.label.set_color('white')
        self.process_btn.label.set_weight('bold')
        self.process_btn.on_clicked(self._process_archives)

        self.help_btn = self._make_button([0.955, 0.955, 0.03, 0.028], '?', '#FF9800', '#FFB74D', fontsize=12)
        self.help_btn.label.set_color('white')
        self.help_btn.label.set_weight('bold')
        self.help_btn.on_clicked(self._show_help)

    # ─── АРХИВЫ ───

    def _select_archives(self, event):
        if self.is_loading: return
        root = tk.Tk()
        root.withdraw()
        root.attributes('-topmost', True)
        file_paths = filedialog.askopenfilenames(
            title='Выберите архивы ВЭУ (ZIP)',
            filetypes=[('ZIP архивы', '*.zip'), ('RD2 файлы', '*.rd2'), ('Все файлы', '*.*')],
            initialdir=str(Path.home())
        )
        root.destroy()
        if not file_paths:
            return
        print(f'Selected {len(file_paths)} archives')
        self.archives = []
        for fp in file_paths:
            try:
                parser = MultiSensorRD2Parser(fp)
                if parser.parse():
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
                    label = f"{date_formatted} ({wtg}) {int(gen_speed)}rpm/{int(active_power)}kW #{record_num}"
                    self.archives.append({
                        'label': label, 'wtg': wtg, 'date': date_formatted,
                        'record_num': record_num,
                        'generator_speed': gen_speed,
                        'active_power': active_power,
                        'path': fp, 'parsed': parser
                    })
                    print(f'  Parsed: {label}')
            except Exception as e:
                print(f'  Error parsing {fp}: {e}')
        self._update_checkboxes()

    def _update_checkboxes(self):
        if self.check_buttons is not None:
            self.check_axes.clear()
        self.check_axes.set_facecolor('#F5F5F5')
        self.check_axes.set_xticks([])
        self.check_axes.set_yticks([])
        self.check_axes.set_xlim(0, 1)
        self.check_axes.set_ylim(0, max(7, len(self.archives)))
        if not self.archives:
            self.check_axes.set_title('Нет данных', fontsize=9, color='#999')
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
        if idx is not None:
            if idx in self.selected_indices:
                self.selected_indices.discard(idx)
            else:
                if len(self.selected_indices) >= 7:
                    self.check_buttons.set_active(idx)
                    print('Максимум 7 архивов!')
                else:
                    self.selected_indices.add(idx)
        count = len(self.selected_indices)
        print(f'Выбрано: {count} архивов')
        self._update_process_btn()
        self.fig.canvas.draw_idle()
        self._in_callback = False

    def _update_process_btn(self):
        count = len(self.selected_indices)
        pct = min(int(count / 4 * 100), 100)
        if count < 4:
            self.process_btn.color = '#666666'
            self.process_btn.label.set_text(f'Обработать ({pct}%)')
        else:
            self.process_btn.color = '#4CAF50'
            self.process_btn.label.set_text(f'Обработать ({pct}% ✓)')
        # Обновляем цвет фона кнопки
        self.process_btn.ax.patch.set_facecolor(self.process_btn.color)

    def _clear_archives(self, event):
        if self.is_loading: return
        self.archives = []
        self.selected_indices = set()
        self.use_archives = False
        self._has_data = False
        self._update_checkboxes()
        print('Список архивов очищен')

    def _process_archives(self, event):
        count = len(self.selected_indices)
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
            title = f'Sensor {self.current_sensor} (HIGH) - {len(self.spectra_data)} records'
            self.plot_cascade(title)
            print(f'Обработано {count} архивов')
        else:
            print('Ошибка загрузки данных!')
        
        # Разблокировка UI
        self.is_loading = False
        self._update_process_btn()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    # ─── СПРАВКА ───

    def _show_help(self, event):
        if self.is_loading: return
        win = tk.Tk()
        win.title('MINIMODUL 4-7 — Справка')
        win.geometry('750x650')
        win.configure(bg='#2B2B2B')
        text = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=('Consolas', 10),
                                        bg='#2B2B2B', fg='#E0E0E0', insertbackground='white')
        text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        text.insert(tk.END, self._get_help_text())
        text.config(state=tk.DISABLED)
        win.mainloop()

    def _get_help_text(self):
        return """══════════════════════════════════════════════════════════
    MINIMODUL 4-7 — CASCADE SPECTRUM VIEWER v1.2
    3D визуализация спектров вибрации ВЭУ
══════════════════════════════════════════════════════════

    ОПИСАНИЕ
    --------
    Модуль для 3D визуализации каскада спектров вибрации
    ветрогенераторов. Анализирует данные вибродиагностики
    по стандарту ISO 10816-21:2015 / ГОСТ 10816-21:2021.

    АЛГОРИТМ РАБОТЫ
    ---------------
    1. Нажмите «Выбрать архивы» и выберите ZIP-архивы ВЭУ
    2. Архивы распарсятся (извлекаются данные 8 датчиков)
    3. В списке «Архивы» отметьте чек-боксами нужные записи
       (от 4 до 7 архивов). Формат: «ДД.ММ.ГГГГ (WTGxx) xxxxrpm/xxxxkW #yyyy»
    4. Нажмите «Обработать» — построится 3D каскад спектров
    5. Кнопками 1-8 переключайте датчики
    6. Кнопками Low/Med/High — трендовые линии по диапазонам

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
    Low/Med/High — трендовые линии пиков
    ЛКМ+drag     — вращение 3D камеры
    Колёсико     — масштабирование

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
            self.fig.suptitle(f'Sensor {sid} (HIGH) - {len(self.spectra_data)} records',
                            fontsize=16, fontweight='bold')
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()

    def _band_click(self, band_idx):
        if self.is_loading or not self._has_data: return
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

    def _get_zone(self, v):
        v = v * 10
        return 'A' if v < 2.3 else 'B' if v < 4.5 else 'C' if v < 7.8 else 'D'


def main():
    print('='*70)
    print('MINIMODUL 4-7 v1.2 - Cascade Spectrum Viewer')
    print('3D визуализация спектров вибрации ВЭУ')
    print('Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021')
    print('='*70)
    print('\nЗапуск... Окно появится через момент.\n')
    viewer = CascadeSpectrumViewer()
    viewer.plot_empty()
    print('Window closed')
    print('\nControls:')
    print('  Выбрать архивы = Загрузка ZIP')
    print('  Обработать = Построение 3D графика')
    print('  1-8 = Выбор датчика (после обработки)')
    print('  Low/Med/High = Трендовые линии')
    print('  ? = Справка')


if __name__ == '__main__':
    main()
