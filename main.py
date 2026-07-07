# -*- coding: utf-8 -*-
"""
MINIMODUL 4-7 v1.0 - Cascade Spectrum Viewer
3D визуализация спектров вибрации ветрогенераторов

Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021
Данные: файлы .rd2 (SMP12C)

Запуск: python main.py
        или CascadeSpectrumTest.bat
"""

import matplotlib; matplotlib.use('TkAgg')
import sys
from pathlib import Path
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.widgets import Button
import re

sys.path.insert(0, str(Path(__file__).parent))
from parsers.rd2_parser import RD2Parser, VibrationAnalyzer


class CascadeSpectrumViewer:
    """
    Просмотрщик каскадных спектров вибрации.
    
    Функции:
    - Загрузка данных из .rd2 файлов (SMP12C)
    - FFT анализ спектра
    - 3D визуализация каскада спектров
    - Зонирование по ISO 10816 (A/B/C/D)
    - Интерактивное переключение датчиков (1-8)
    - Трендовые линии по частотным диапазонам (Low/Med/High)
    """
    
    def __init__(self, data_path):
        self.data_path = Path(data_path)
        self.spectra_data = {}
        self.all_dates = []
        self.analyzer = VibrationAnalyzer()
        self.current_sensor = 2
        self.show_7 = False
        self.fig = None
        self.ax = None
        self.buttons = []
        self.lines = []
        self.is_loading = False
        self.toggle_btn = None
        self.peak_points = []
        self.band_line_objects = []
        self.peak_bands = [(0, 50), (50, 500), (500, 5000)]  # Low, Medium, High Hz
        self.band_colors = ['#9C27B0', '#E91E63', '#FF5722']  # Фиолетовый, розовый, оранжевый
        self.band_names = ['Low', 'Med', 'High']
        self.show_band_lines = [False, False, False]
        self.band_buttons = []
        self.animation_timers = []
    
    def load_spectra(self, sensor_id=2, filter_type='HIGH'):
        """
        Загрузить спектры для датчика.
        
        Args:
            sensor_id: Номер датчика (1-8)
            filter_type: Тип фильтра (FILTER, LOW, HIGH)
        
        Returns:
            bool: True если данные загружены успешно
        """
        self.is_loading = True
        print(f'Data: sensor {sensor_id}, {filter_type}')
        
        pattern = f'*SENSOR_{sensor_id:02d}_{filter_type}_*.rd2'
        rd2_files = list(self.data_path.glob(pattern))
        
        # Извлекаем даты из имён файлов
        dates = set()
        for f in rd2_files:
            m = re.search(r'SMP_(\d{8})', f.name)
            if m:
                dates.add(m.group(1))
        
        self.all_dates = sorted(list(dates))
        if not self.all_dates:
            self.is_loading = False
            return False
        
        # Хронологический порядок (первые 4 или 7 дат)
        n = 7 if self.show_7 else 4
        selected = self.all_dates[:n]
        print(f'Dates ({len(selected)}, chronological): {selected}')
        
        self.spectra_data = {}
        for date_str in selected:
            files = [f for f in rd2_files if date_str in f.name]
            if not files:
                continue
            
            try:
                parser = RD2Parser(str(files[0]))
                res = parser.parse()
                if not res or 'values' not in res:
                    continue
                
                dt = datetime.strptime(date_str, '%Y%m%d')
                values = res['values']
                fs = res['metadata'].get('sampling_frequency', 25600)
                
                if len(values) > 0:
                    freq, amp = self.analyzer.calculate_spectrum(values, fs)
                    if len(freq) > 0 and len(amp) > 0:
                        self.spectra_data[dt.strftime('%d.%m.%Y')] = list(zip(freq, amp))
            except Exception as e:
                print(f'  Error loading {date_str}: {e}')
                continue
        
        self.is_loading = False
        return len(self.spectra_data) > 0
    
    def plot_cascade(self, title):
        """
        Построить 3D каскад спектров.
        
        Args:
            title: Заголовок графика
        """
        self.fig = plt.figure(figsize=(14, 10))
        self.fig.suptitle(title, fontsize=16, fontweight='bold')
        plt.subplots_adjust(top=0.88, right=0.75, left=0.15)
        
        self.ax = self.fig.add_subplot(111, projection='3d')
        self._draw_lines()
        self._setup_axes()
        self._add_buttons()
        
        # Сохранение скриншота
        plt.savefig(Path(__file__).parent / 'cascade_spectrum.png', dpi=150, bbox_inches='tight')
        print('Saved: cascade_spectrum.png')
        
        plt.show()
    
    def _draw_lines(self):
        """Отрисовка спектров и трендовых линий."""
        colors = {'A': '#2E7D32', 'B': '#F9A825', 'C': '#EF6C00', 'D': '#C62828'}
        
        # Очистка старых элементов
        for line in self.lines:
            line.remove()
        for pt in self.peak_points:
            pt.remove()
        for bl in self.band_line_objects:
            if bl:
                bl.remove()
        
        self.lines = []
        self.peak_points = []
        self.band_line_objects = [None, None, None]
        dates_sorted = sorted(self.spectra_data.keys())
        
        # Сбор пиков по диапазонам
        band_peaks = {0: [], 1: [], 2: []}
        
        for i, date in enumerate(dates_sorted):
            pts = self.spectra_data[date]
            freq = np.array([p[0] for p in pts])
            amp = np.array([p[1] for p in pts])
            zone = self._get_zone(np.max(amp))
            
            # Линия спектра
            line, = self.ax.plot(freq, [i]*len(freq), amp, 
                               color=colors[zone], linewidth=1.2, 
                               label=f'{date} ({zone})', alpha=0.9)
            self.lines.append(line)
            
            # 3 диапазона с маркерами
            for band_idx, (f_min, f_max) in enumerate(self.peak_bands):
                mask = (freq >= f_min) & (freq < f_max)
                if np.any(mask):
                    band_freq = freq[mask]
                    band_amp = amp[mask]
                    max_idx = np.argmax(band_amp)
                    peak_f, peak_a = band_freq[max_idx], band_amp[max_idx]
                    band_peaks[band_idx].append((i, peak_f, peak_a))
                    
                    pt = self.ax.scatter([peak_f], [i], [peak_a], 
                                       color=self.band_colors[band_idx], 
                                       s=10, depthshade=True, zorder=10)
                    self.peak_points.append(pt)
        
        # Линии трендов для активных диапазонов
        for band_idx in range(3):
            if self.show_band_lines[band_idx] and len(band_peaks[band_idx]) > 1:
                peaks = band_peaks[band_idx]
                ys = [p[0] for p in peaks]
                freqs = [p[1] for p in peaks]
                amps = [p[2] for p in peaks]
                line, = self.ax.plot(freqs, ys, amps, 
                                   color=self.band_colors[band_idx], 
                                   linestyle='--', linewidth=1, alpha=0.8,
                                   label=f'{self.band_names[band_idx]} trend')
                self.band_line_objects[band_idx] = line
        
        # Анимация мигания
        self._start_blink_animation()
    
    def _start_blink_animation(self):
        """Запуск анимации мигания маркеров."""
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
        """Настройка осей графика."""
        dates = sorted(self.spectra_data.keys())
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold', labelpad=15)
        self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold', labelpad=27)
        self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold', labelpad=15)
        self.ax.set_yticks(range(len(dates)))
        self.ax.set_yticklabels(dates, fontsize=10)
        self.ax.view_init(elev=25, azim=-60)
        self.ax.legend(loc='upper left', bbox_to_anchor=(1.05, 1), fontsize=8)
        self.ax.grid(True, alpha=0.3)
    
    def _add_buttons(self):
        """Добавить кнопки управления."""
        btn_w, btn_h = 0.04, 0.035
        self.buttons = []
        
        # Кнопки датчиков 1-8
        for sid in range(1, 9):
            ax_btn = plt.axes([0.08+(sid-1)*0.05, 0.92, btn_w, btn_h])
            col = '#4CAF50' if sid == self.current_sensor else '#E0E0E0'
            btn = Button(ax_btn, f'{sid}', color=col, hovercolor='#8BC34A')
            btn.label.set_color('white' if sid == self.current_sensor else 'black')
            btn.label.set_weight('bold')
            btn.on_clicked(lambda e, s=sid: self._sensor_click(s))
            self.buttons.append(btn)
        
        plt.figtext(0.02, 0.96, 'Sensor:', fontsize=11, fontweight='bold')
        
        # Тумблер 4/7 графиков
        ax_tog = plt.axes([0.55, 0.92, 0.12, btn_h])
        tog_col = '#FF5722' if self.show_7 else '#4CAF50'
        tog_lbl = '7 graphs' if self.show_7 else '4 graphs'
        self.toggle_btn = Button(ax_tog, tog_lbl, color=tog_col, hovercolor='#FF8A65')
        self.toggle_btn.label.set_color('white')
        self.toggle_btn.label.set_weight('bold')
        self.toggle_btn.on_clicked(self._toggle_click)
        plt.figtext(0.55, 0.96, 'Show:', fontsize=11, fontweight='bold')
        
        # Кнопки диапазонов (Low, Med, High)
        plt.figtext(0.70, 0.96, 'Bands:', fontsize=11, fontweight='bold')
        for i, name in enumerate(self.band_names):
            ax_btn = plt.axes([0.70 + i*0.10, 0.92, 0.09, btn_h])
            col = self.band_colors[i] if self.show_band_lines[i] else '#666666'
            lbl = f'Show {name}' if not self.show_band_lines[i] else f'Hide {name}'
            btn = Button(ax_btn, lbl, color=col, hovercolor=self.band_colors[i])
            btn.label.set_color('white')
            btn.label.set_weight('bold')
            btn.label.set_fontsize(8)
            btn.on_clicked(lambda e, idx=i: self._band_click(idx))
            self.band_buttons.append(btn)
    
    def _sensor_click(self, sid):
        """Выбор датчика."""
        if self.is_loading:
            return
        print(f'Sensor: {sid}')
        self.current_sensor = sid
        
        for i, b in enumerate(self.buttons):
            b.color = '#4CAF50' if i+1 == sid else '#E0E0E0'
            b.label.set_color('white' if i+1 == sid else 'black')
        
        if self.load_spectra(sid, 'HIGH'):
            self._draw_lines()
            self._setup_axes()
            self.fig.suptitle(f'Sensor {sid} (HIGH) - {len(self.spectra_data)} records', 
                            fontsize=16, fontweight='bold')
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
    
    def _toggle_click(self, e):
        """Переключить 4/7 графиков."""
        if self.is_loading:
            return
        self.show_7 = not self.show_7
        print(f'Show: {"7" if self.show_7 else "4"} chronological dates')
        self.toggle_btn.color = '#FF5722' if self.show_7 else '#4CAF50'
        self.toggle_btn.label.set_text('7 graphs' if self.show_7 else '4 graphs')
        
        if self.load_spectra(self.current_sensor, 'HIGH'):
            self._draw_lines()
            self._setup_axes()
            self.fig.suptitle(f'Sensor {self.current_sensor} (HIGH) - {len(self.spectra_data)} records', 
                            fontsize=16, fontweight='bold')
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
    
    def _band_click(self, band_idx):
        """Переключить отображение тренда диапазона."""
        if self.is_loading:
            return
        self.show_band_lines[band_idx] = not self.show_band_lines[band_idx]
        name = self.band_names[band_idx]
        col = self.band_colors[band_idx]
        lbl = f'Hide {name}' if self.show_band_lines[band_idx] else f'Show {name}'
        self.band_buttons[band_idx].color = col if self.show_band_lines[band_idx] else '#666666'
        self.band_buttons[band_idx].label.set_text(lbl)
        print(f'Band {name}: {"SHOW" if self.show_band_lines[band_idx] else "HIDE"} trend line')
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
    
    def _get_zone(self, v):
        """
        Определение зоны по ISO 10816-21:2015.
        
        Для виброскорости (мм/с):
        - Zone A: < 2.3 мм/с (Хорошо)
        - Zone B: 2.3 - 4.5 мм/с (Удовлетворительно)
        - Zone C: 4.5 - 7.8 мм/с (Неудовлетворительно)
        - Zone D: > 7.8 мм/с (Критично)
        """
        v = v * 10
        return 'A' if v < 2.3 else 'B' if v < 4.5 else 'C' if v < 7.8 else 'D'


def main():
    """Основная функция."""
    print('='*70)
    print('MINIMODUL 4-7 v1.0 - Cascade Spectrum Viewer')
    print('3D визуализация спектров вибрации ВЭУ')
    print('Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021')
    print('='*70)
    
    data_path = Path(__file__).parent / 'test_data' / 'cascade_extracted'
    if not data_path.exists():
        print('Folder not found!')
        return
    
    viewer = CascadeSpectrumViewer(data_path)
    if viewer.load_spectra(2, 'HIGH'):
        viewer.plot_cascade(f'Sensor 2 (HIGH) - {len(viewer.spectra_data)} records')
        print('Window closed')
    
    print('\nControls:')
    print('  1-8 = Выбор датчика')
    print('  4/7 graphs = Хронологические даты')
    print('  Low/Med/High = Трендовые линии по диапазонам')
    print('\nMarkers: Purple=Low(0-50Hz), Pink=Med(50-500Hz), Orange=High(500-5000Hz)')


if __name__ == '__main__':
    main()
