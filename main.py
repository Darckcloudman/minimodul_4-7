# -*- coding: utf-8 -*-
"""
KUBATRON v1.15.0 - Cascade Spectrum Viewer
2D/3D визуализация спектров вибрации ветрогенераторов

Стандарт: ISO 10816-21:2015 / ГОСТ 10816-21:2021
Данные: файлы .rd2 (SMP12C), ZIP-архивы
Каналы: HIGH / FILTER / BOTH, диагностика и заключение (analysis/)

Запуск: python main.py
"""

import matplotlib; matplotlib.use('TkAgg')
import os
import sys
import json
import math
import queue
import threading
import time
from pathlib import Path
from datetime import datetime
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.widgets import CheckButtons
from matplotlib.colors import to_rgb
from matplotlib.patches import Rectangle, Polygon
from matplotlib.lines import Line2D
from mpl_toolkits.mplot3d import proj3d
import re

import tkinter as tk
from tkinter import filedialog, scrolledtext

sys.path.insert(0, str(Path(__file__).parent))
from progress_window import (
    ParseProgressWindow,
    SCROLL_THUMB,
    SCROLL_THUMB_HOVER,
    SCROLL_ARROW,
    SCROLL_ARROW_HOVER,
    SCROLL_ARROW_DIM,
    SCROLL_THUMB_W,
    SCROLL_ARROW_H,
)
from ui_buttons import FlatButton, style_flat_button
from parsers.rd2_parser import RD2Parser, MultiSensorRD2Parser
from analysis import (
    envelope_spectrum,
    cepstrum,
    band_rms,
    crest_factor,
    kurtosis,
    classify_peaks,
    detect_signatures,
    linear_prognosis,
    channel_limitations,
    build_conclusion,
    conclusion_to_markdown,
    sensor_frequencies,
    sensor_color,
    SG3X_BASE_RPM,
    HF_SENSORS,
    hss_bearing_freqs,
    FAMILY_LABELS,
    FAMILY_ORDER,
)
from kubatron.analysis.envelope import (
    compute_envelope,
    envelope_features,
    select_envelope_band,
)
from kubatron.analysis.cepstrum import compute_cepstrum, cepstrum_peaks
from kubatron.analysis.pwm import pwm_observability
from kubatron.analysis.frequency_model import FrequencyModel
from kubatron.analysis.analysis_stat_spectrum import (
    accel_spectrum_to_velocity,
    compute_spectrum,
    to_g,
    velocity_band,
    velocity_rms,
)
from kubatron.store.scales import zone_for_velocity, zone_thresholds
from kubatron import __version__ as KUBATRON_VERSION

# Название и версия приложения (версия — из kubatron/__init__.py, единый источник)
APP_NAME = 'KUBATRON'
APP_VERSION = KUBATRON_VERSION
APP_TITLE = f'{APP_NAME} v{APP_VERSION}'

# Каналы: HIGH — роторная/редукторная диагностика, FILTER — ВЧ,
# BOTH — наложение. Зона ISO всегда считается по HIGH.
CHANNELS = ('HIGH', 'FILTER', 'BOTH')

# Методы анализа в окне «Заключение»: код -> подпись
METHODS = [
    ('FFT', 'FFT (пики)'),
    ('ENVELOPE', 'Огибающая'),
    ('CEPSTRUM', 'Кепстр'),
    ('BAND_RMS', 'Полосные СКЗ'),
    ('STATS', 'Пик-фактор / эксцесс'),
    ('TREND', 'Тренд и прогноз'),
]
DEFAULT_METHODS = ('FFT', 'BAND_RMS', 'STATS', 'TREND')

# Характерные частоты: карта «датчик SG3.X -> частоты» в analysis/sensor_map.py
# Опорный уровень для логарифмической шкалы: 1 mg (0.001 g) = 0 dB
DB_REF = 1e-3

# Верхняя частота графика огибающей (диагностика подшипников HSS)
ENVELOPE_X_MAX_HZ = 500.0

# Верхняя кефренция графика кепстра, мс (периоды повторения импульсов)
CEPSTRUM_X_MAX_MS = 50.0

# Список архивов: сколько строк помещается в окне панели
ARCHIVE_ROWS = 11

# Геометрия окна списка архивов: ширина = ширине кнопки «Обработать» (0.26)
ARCHIVE_LIST_RECT = (0.72, 0.45, 0.26, 0.275)
ARCHIVE_SCROLL_W = 0.008      # желоб скроллбара внутри списка (fig)
ARCHIVE_SCROLL_GAP = 0.004    # отступ скроллбара от правого края списка

# Чекбоксы списка архивов: крупнее (~x2 по стороне), чтобы удобно попадать
# мышью. Площадь маркера в pt^2 (сторона 8 pt против 3 pt при шрифте 6).
CHECKBOX_FONT_SIZE = 8.0
CHECKBOX_MARKER_SIZE = 68.0
CHECKBOX_FRAME_LINE_WIDTH = 1.8
CHECKBOX_CHECK_LINE_WIDTH = 2.4

# Чекбоксы семейств частот (2D): как в списке архивов — крупные
FREQ_CHECK_FONT_SIZE = 8.5
FREQ_CHECK_MARKER_SIZE = 56.0
FREQ_CHECK_FRAME_LINE_WIDTH = 1.6
FREQ_CHECK_CHECK_LINE_WIDTH = 2.2

# Лимит принятых архивов: 0 — без ограничения (в заголовке «Архивов: N»)
ARCHIVE_LIMIT = 60

# Пакетный коммит при разборе архивов: одна транзакция на N записей
_PARSE_COMMIT_BATCH = 20

# M9: переменная окружения для аварийного возврата на старый парсер
# (KUBATRON_LEGACY_PARSER=1 — сначала пробовать MultiSensorRD2Parser).
LEGACY_PARSER_ENV = 'KUBATRON_LEGACY_PARSER'

# Светло-серая тема главного окна — в стиле окон Monitor и Retrospective
UI = {
    'bg': '#3C4043',            # фон окна и полотна графика
    'panel': '#2F3337',         # правая панель, поля списков
    'header': '#4A565E',        # шапки и выделенные элементы
    'row_hover': '#454B50',     # строка списка под курсором
    'selected': '#4C5A63',      # выбранная строка списка
    'fg': '#ECEFF1',            # основной текст
    'muted': '#B0BEC5',         # подписи секций, оси, сетка
    'dim': '#90A4AE',           # второстепенный текст, линии
    'accent': '#90CAF9',        # заголовки секций
    'btn': '#465056',           # кнопка/сегмент в покое
    'btn_hover': '#56636A',
    'btn_on': '#00897B',        # включённый переключатель / основное действие
    'btn_on_hover': '#4DB6AC',
    'btn_ghost': '#56636A',     # второстепенная кнопка
    'btn_ghost_hover': '#71838F',
    'btn_danger': '#B5544A',    # деструктивное действие («Очистить список»)
    'btn_danger_hover': '#C6685D',  # на тон светлее при наведении
    'btn_disabled': '#3A4045',  # недоступная кнопка
    'btn_disabled_hover': '#464C52',
    'border': '#5A6065',        # волосяные разделители
    'grid': '#565C61',          # сетка графика (тёмная тема: легенда, индикатор)
    'plot_bg': '#FFFFFF',       # фон 2D-графика — как у куба и графика Retrospective
    'plot_grid': '#CFD8DC',     # сетка 2D-графика (светло-серая на белом)
    'plot_fg': '#455A64',       # подписи осей и тиков 2D на белом фоне
    'plot_axis': '#90A4AE',     # рамка осей 2D на белом фоне
    'pane': '#FFFFFF',          # плоскости 3D-куба (как фон графика Retrospective)
    'pane_fg': '#1F2326',       # текст инструкции на светлой плоскости
    'pane_grid': '#CFD8DC',     # разметка 3D-куба: сетка и рёбра (светло-серая)
    'pane_tick': '#FFFFFF',     # подписи тиков 3D снаружи куба (на тёмном фоне)
}

# Статусные цвета (плашки, строки состояния)
STATUS_COLORS = {'ok': '#81C784', 'warn': '#FFB74D', 'err': '#EF5350'}

# Цвета маркера качества записи (M1) в списке архивов
QUALITY_SEVERITY_COLORS = {'BLOCK': STATUS_COLORS['err'],
                           'WARNING': STATUS_COLORS['warn']}

# Цвета зон ISO на тёмном фоне (как ZONE_TEXT_COLORS в Monitor)
ZONE_COLORS = {'A': STATUS_COLORS['ok'], 'B': '#FFD54F',
               'C': STATUS_COLORS['warn'], 'D': STATUS_COLORS['err']}

# Цвета подписей зон ISO на белом фоне 2D-графика (читаемые оттенки)
ISO_ZONE_TEXT_COLORS = {'A': '#2E7D32', 'B': '#B26A00',
                        'C': '#E65100', 'D': '#C62828'}

# Линии 3D-каскада: единый ярко-зелёный цвет на светлой плоскости
CASCADE_3D_COLOR = '#00FF66'
CASCADE_3D_LINEWIDTH = 0.9
CASCADE_3D_ALPHA = 0.95
# Масштаб 3D-сцены: куб крупнее и по центру области графика
CASCADE_3D_ZOOM = 1.10
# Сдвиг 3D-куба вправо к панели навигации (списку архивов), px фигуры
CASCADE_3D_SHIFT_PX = 112
# Маркер отсутствующей записи в 3D-каскаде: медленное мерцание красным
# (период 2 с) от #ff4b4b к цвету плоскости куба — видно, что запись
# по текущему датчику отсутствует, а её позиция на оси Records сохранена.
MISSING_3D_COLOR = '#ff4b4b'
MISSING_3D_PERIOD_S = 2.0
MISSING_3D_INTERVAL_MS = 50

# Файл настроек пользователя (запоминает последнюю папку выбора архивов)
SETTINGS_PATH = Path.home() / '.kubatron_settings.json'
LEGACY_SETTINGS_PATH = Path.home() / '.minimodul_4-7_settings.json'


class CascadeSpectrumViewer:
    """Просмотрщик каскадных спектров вибрации с поддержкой архивов."""

    def __init__(self):
        self.data_path = None
        self.spectra_data = {}
        self.all_dates = []
        self.current_sensor = 2
        self.fig = None
        self.ax = None
        self.buttons = []
        self.lines = []
        self.missing_lines = []      # маркеры отсутствующих записей в 3D
        self.is_loading = False
        self.peak_points = []
        self.band_line_objects = []
        self.peak_bands = [(0, 50), (50, 500), (500, 5000)]
        self.band_colors = ['#BA68C8', '#F06292', '#FF8A65']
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

        # Отображение: величина оси Y, логарифм, характерные частоты
        self.y_mode = 'accel'        # 'accel' (g) | 'velocity' (мм/с)
        self.db_scale = False        # логарифмическая шкала (dB re 1 mg)
        self.show_char_freqs = True  # линии характерных частот (2D) — вкл. по умолчанию
        self.iso_levels = {}         # label -> СКВ виброскорости 10-1000 Гц, мм/с
        self.zone_spans = []         # заливка зон ISO на графике
        self.threshold_lines = []    # линии порогов 2.3 / 4.5 / 7.8 мм/с
        self.char_lines = []         # линии характерных частот
        self.char_bands = []         # полупрозрачные полосы вокруг частот
        # Чекбоксы семейств частот (GMF1/GMF3/BPFO/...): family -> вкл/выкл
        self.freq_family_state = {}
        self.freq_check_axes = []
        self.freq_check_widgets = []
        self._freq_label_family = {}
        self.freq_checks_title = None
        self.current_rpm = 0.0       # RPM загруженных записей (0 — нет данных)

        # Спектр огибающей (2D, датчики 4/7/8 — полоса 5–10 кГц)
        self.show_envelope = False
        self.envelope_data = {}      # label -> (freq, amp) в g
        self.envelope_band = None    # (low, high) Гц полосы демодуляции
        self.envelope_note = ''      # предупреждение о росте ВЧ 5–10 кГц
        # Кепстр (2D): периоды повторения импульсов, мс
        self.show_cepstrum = False
        self.cepstrum_data = {}      # label -> (quefrency_ms, amp)
        self._hf_cache = {}          # (label, sensor) -> HF/ref (или None)
        self._freq_model = None      # FrequencyModel (M2) — создаётся по требованию

        self.legend_ax = None
        self.gauge_ax = None
        self.snapshot_btn = None
        self.retrospective_btn = None
        self.monitor_btn = None
        self.y_btn = None
        self.db_btn = None
        self.freq_btn = None
        self.env_btn = None
        self.cep_btn = None
        self.pwm_note = None
        self.quality_note = None
        # Скрытые инструменты (Огиб., Кепстр, Заключение и прогноз):
        # по умолчанию скрыты, показываются по Ctrl+Alt+Shift+Home
        self._tools_visible = False
        self._hidden_tool_buttons = []
        self._hotkey_bound = False

        # Каналы HIGH / FILTER / BOTH. Зона ISO всегда считается по HIGH.
        self.channel_mode = 'HIGH'
        self.channel_buttons = {}
        self.spectra_high = {}   # label -> [(freq, amp)] — всегда HIGH, для ISO
        self.spectra_alt = {}    # label -> [(freq, amp)] — FILTER в режиме BOTH
        self.raw_values = {}     # label -> (values, fs) текущего канала — для методов
        # Заключение и методы
        self.methods_enabled = set(DEFAULT_METHODS)
        self.conclusion_btn = None
        self.conclusion_win = None
        self.last_conclusion = ''
        # Панель архивов
        self.archive_scroll = 0
        self.archive_sort = 'date'   # 'date' | 'zone'
        self.archives_header = None
        self.sort_btn = None
        self.archive_iso = {}        # (label, sensor_id) -> (level, zone)

        # Архивы
        self.archives = []
        self.selected_indices = set()
        self.check_buttons = None
        self.check_axes = None
        self.select_btn = None
        self.clear_btn = None
        self.process_btn = None
        self.mode_2d_btn = None
        self.mode_3d_btn = None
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
        self._parse_cancel = False
        self._progress_total = 0
        self._progress_done = 0
        self._progress_log = []
        self._progress_queue = queue.Queue()
        self._progress_window = None
        # Полосы зон под кнопками датчиков (только режим 2D)
        self.sensor_zone_strips = {}
        # Список архивов: геометрия строк, подсветка выбора и наведения
        self._row_ys = {}
        self._row_step = 1.0 / ARCHIVE_ROWS
        self._row_highlights = []
        self._hover_rect = None
        self._hover_label = None
        # Скролл-лента списка архивов
        self.scroll_ax = None
        self.scroll_thumb = None
        self.scroll_arrow_up = None
        self.scroll_arrow_down = None
        self._scroll_drag = False
        self._scroll_hover = False
        self._scroll_scrollable = False
        self._scroll_thumb_range = (0.0, 1.0)
        # 3D-тултип при наведении на линию каскада
        self._line_meta = {}
        self._cube_tooltip = None
        self._cube_tip_text = ''
        self._cube_proj_cache = None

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
        self.spectra_high = {}
        self.spectra_alt = {}
        self.raw_values = {}
        self.current_rpm = 0.0
        for date_str in selected:
            files = [f for f in rd2_files if date_str in f.name]
            if not files: continue
            try:
                parser = RD2Parser(str(files[0]))
                res = parser.parse()
                if not res or 'values' not in res: continue
                dt = datetime.strptime(date_str, '%Y%m%d')
                values = res['values']
                fs = res['metadata'].get('sampling_frequency') or 25600
                if len(values) > 0:
                    points = self._spectrum_points(values, fs)
                    if points:
                        label = dt.strftime('%d.%m.%Y')
                        self.spectra_data[label] = points
                        self.spectra_high[label] = self.spectra_data[label]
                        self.raw_values[label] = (values, fs)
                        rpm = res['metadata'].get('generator_speed')
                        if rpm and not self.current_rpm:
                            self.current_rpm = float(rpm)
                        t = self._extract_time_str(res['metadata'].get('record_datetime'))
                        if t:
                            self.record_times[label] = t
            except Exception as e:
                print(f'  Error loading {date_str}: {e}')
        self.is_loading = False
        return len(self.spectra_data) > 0

    def _channel_values(self, arch, sensor_id, filter_type):
        """Сырые отсчёты и Fs выбранного канала записи."""
        try:
            sd = arch['parsed'].get_sensor_data(sensor_id)
        except Exception:
            return None, None
        if not sd:
            return None, None
        if filter_type == 'HIGH':
            return sd.get('high_freq'), sd.get('high_freq_fs')
        if filter_type == 'FILTER':
            return sd.get('acceleration'), sd.get('acceleration_fs')
        if filter_type == 'LOW':
            return sd.get('low_freq'), sd.get('low_freq_fs')
        return None, None

    @staticmethod
    def _spectrum_points(values, fs):
        """Амплитудный спектр M3 (прямоугольное окно, без DC) списком точек."""
        if values is None or len(values) == 0:
            return None
        spectrum = compute_spectrum(values, fs, window='none', detrend=False)
        frequencies = spectrum.frequencies[1:]
        amplitudes = spectrum.amplitudes[1:]
        if frequencies.size == 0 or amplitudes.size == 0:
            return None
        return list(zip(frequencies, amplitudes))

    def _spectrum_for(self, arch, sensor_id, filter_type):
        """Спектр записи по каналу, с кэшем (label, sensor, channel)."""
        label = arch['label']
        key = (label, sensor_id, filter_type)
        cached = self.spectrum_cache.get(key)
        if cached is not None:
            return cached
        values, fs = self._channel_values(arch, sensor_id, filter_type)
        if values is None or len(values) == 0:
            return None
        points = self._spectrum_points(values, fs or 25600)
        if points is None:
            return None
        self.spectrum_cache[key] = points
        return points

    def _load_from_archives(self, sensor_id=2, filter_type='HIGH'):
        self.is_loading = True
        self.spectra_data = {}
        self.spectra_high = {}
        self.spectra_alt = {}
        self.raw_values = {}
        selected = [self.archives[i] for i in sorted(self.selected_indices)]
        self.current_rpm = float(selected[0].get('generator_speed') or 0.0) if selected else 0.0
        # Время записи — для всех выбранных архивов, включая отсутствующие
        # у датчика: по нему сортируются позиции 3D-каскада.
        self.record_times = {}
        for arch in selected:
            t = arch.get('time', '')
            if t:
                self.record_times[arch['label']] = t
        print(f'Loading {len(selected)} archives for sensor {sensor_id}, {filter_type}')
        for arch in selected:
            try:
                label = arch['label']
                # HIGH грузим всегда: по нему считаются зона и индикатор запаса
                pts_high = self._spectrum_for(arch, sensor_id, 'HIGH')
                if pts_high is None:
                    continue
                self.spectra_high[label] = pts_high
                if filter_type == 'BOTH':
                    self.spectra_data[label] = pts_high
                    pts_f = self._spectrum_for(arch, sensor_id, 'FILTER')
                    if pts_f is not None:
                        self.spectra_alt[label] = pts_f
                        values, fs = self._channel_values(arch, sensor_id, 'FILTER')
                    else:
                        values, fs = self._channel_values(arch, sensor_id, 'HIGH')
                elif filter_type == 'HIGH':
                    self.spectra_data[label] = pts_high
                    values, fs = self._channel_values(arch, sensor_id, 'HIGH')
                else:
                    pts = self._spectrum_for(arch, sensor_id, filter_type)
                    if pts is None:
                        continue
                    self.spectra_data[label] = pts
                    values, fs = self._channel_values(arch, sensor_id, filter_type)
                self.raw_values[label] = (values, fs)
                t = arch.get('time', '')
                if t:
                    self.record_times[label] = t
            except Exception as e:
                print(f'  Error: {e}')
        self.is_loading = False
        return len(self.spectra_data) > 0

    @staticmethod
    def _iso_from_points(points):
        """ISO-уровень (мм/с) и зона по точкам спектра (M3); None, если пусто."""
        if not points:
            return None
        freq = np.array([p[0] for p in points], dtype=float)
        amp = np.array([p[1] for p in points], dtype=float)
        level = velocity_rms(freq, amp, unit_scale=1.0, enbw=1.0).rms_mm_s
        return level, zone_for_velocity(level)

    def _iso_for(self, label, sensor_id=None):
        """ISO-уровень (мм/с) и зона. Всегда по каналу HIGH, с кэшем.

        Возвращает ``None``, если у записи нет данных выбранного датчика:
        отсутствие не подменяется фиктивной зоной «A» и не кэшируется.
        """
        sensor_id = sensor_id or self.current_sensor
        key = (label, sensor_id)
        cached = self.archive_iso.get(key)
        if cached is not None:
            return cached
        pts = self.spectra_high.get(label) or self.spectra_data.get(label)
        result = self._iso_from_points(pts)
        if result is None:
            return None
        self.archive_iso[key] = result
        return result

    # ─── ОТРИСОВКА ───

    def plot_empty(self):
        """Показать пустое окно с интерфейсом."""
        self.fig = plt.figure(figsize=(16, 10), facecolor=UI['bg'])
        try:
            self.fig.canvas.manager.set_window_title(APP_TITLE)
        except Exception:
            pass
        self.fig.suptitle('Выберите архивы для анализа',
                          fontsize=14, fontweight='bold', y=0.995,
                          color=UI['fg'])
        self.ax = self.fig.add_subplot(111, projection='3d')
        self._setup_empty_axes()
        self._add_buttons()
        self._add_right_panel()
        self._setup_hidden_tools()
        self._buttons_created = True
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
        # Подписи осей вынесены за белую область 2D (и за куб 3D) на
        # тёмный фон окна — приглушённо-светлые.
        axis_color = UI['muted']
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold',
                           labelpad=15, color=axis_color)
        if self.analysis_mode == '2D':
            self.ax.set_ylabel('Amplitude', fontsize=12, fontweight='bold',
                               labelpad=15, color=axis_color)
            self.ax.set_facecolor(UI['plot_bg'])
            for spine in self.ax.spines.values():
                spine.set_color(UI['plot_axis'])
            self.ax.set_xticks([])
            self.ax.set_yticks([])
        else:
            self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold',
                               labelpad=30, color=UI['muted'])
            self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold',
                               labelpad=15, color=UI['muted'])
            self.ax.set_xticks([])
            self.ax.set_yticks([])
            self.ax.set_zticks([])
            self.ax.view_init(elev=25, azim=-60)
            self._style_3d_axes()
        # Инструкция поверх figure — не перекрывается плоскостью 3D.
        # В 3D плоскости белые, поэтому текст тёмный (pane_fg).
        need = '1 запись' if self.analysis_mode == '2D' else '4-7 записей'
        hint_color = UI['plot_fg'] if self.analysis_mode == '2D' else UI['pane_fg']
        self.empty_text = self.fig.text(0.42, 0.55,
                      'Нет данных\n\n'
                      '1. Нажмите «Выбрать архивы»\n'
                      f'2. Отметьте {need}\n'
                      '3. Нажмите «Обработать»',
                      fontsize=12, ha='center', va='center', color=hint_color,
                      linespacing=1.6)
        self.ax.grid(False)
        self._apply_layout()

    def _style_3d_axes(self):
        """Белые грани 3D-куба, светло-серая разметка, белые подписи тиков.

        Грани куба — как фон графика Retrospective (``UI['plot_bg']``),
        сетка и рёбра — светло-серые (``UI['pane_grid']``). Засечки и
        подписи осей вынесены за куб на тёмный фон окна, поэтому светлые.
        """
        try:
            pane = tuple(int(UI['pane'][i:i + 2], 16) / 255.0
                         for i in (1, 3, 5)) + (1.0,)
            for axis in (self.ax.xaxis, self.ax.yaxis, self.ax.zaxis):
                axis.set_pane_color(pane)
                # Рёбра куба — светло-серые, как разметка
                try:
                    axis.line.set_color(UI['pane_grid'])
                except Exception:
                    pass
                # Тики (Records, Frequency, Amplitude) вынесены за куб на
                # тёмный фон окна — подписи белые; подписи осей светлые.
                axis.label.set_color(UI['fg'])
                grid = axis._axinfo.get('grid')
                if isinstance(grid, dict):
                    grid['color'] = UI['pane_grid']
                    grid['linewidth'] = 0.6
            # Засечки на тёмном фоне окна — приглушённые светлые,
            # подписи тиков — белые
            self.ax.tick_params(colors=UI['muted'],
                                labelcolor=UI['pane_tick'])
            self.ax.set_facecolor(UI['bg'])
        except Exception:
            pass

    def plot_cascade(self, title):
        """Построить каскад спектров (2D или 3D по текущему режиму)."""
        if not self.fig or not self.ax:
            self.fig = plt.figure(figsize=(16, 10), facecolor=UI['bg'])
            if self.analysis_mode == '2D':
                self.ax = self.fig.add_subplot(111)
            else:
                self.ax = self.fig.add_subplot(111, projection='3d')
            self._apply_layout()
            if not self._buttons_created:
                self._add_buttons()
                self._add_right_panel()
                self._setup_hidden_tools()
                self._buttons_created = True
        self._remove_empty_text()
        self.fig.suptitle(title, fontsize=14, fontweight='bold', y=0.995,
                          color=UI['fg'])
        self._draw_lines()
        self._setup_axes()
        self._update_freq_checks_visibility()
        self._update_pwm_note()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _peak_bands(self):
        """Диапазоны маркеров. В FILTER/BOTH полоса High расширена до 12.8 кГц."""
        if self.channel_mode in ('FILTER', 'BOTH'):
            return [(0, 50), (50, 500), (500, 12800)]
        return self.peak_bands

    def _channel_label(self):
        """Подпись канала для заголовка: HIGH (0.1–5120 Hz)."""
        if self.channel_mode == 'BOTH':
            return 'HIGH + FILTER'
        nyq = 0.0
        for pts in self.spectra_data.values():
            if pts:
                nyq = max(nyq, float(pts[-1][0]))
        return f'{self.channel_mode} (0.1–{nyq:.0f} Hz)' if nyq else self.channel_mode

    def _display_series(self, label):
        """Список (points, tag) для отрисовки в текущем режиме канала."""
        out = []
        main = self.spectra_data.get(label)
        if main:
            tag = 'HIGH' if self.channel_mode == 'BOTH' else self.channel_mode
            out.append((main, tag))
        if self.channel_mode == 'BOTH':
            alt = self.spectra_alt.get(label)
            if alt:
                out.append((alt, 'FILTER'))
        return out

    def _record_display_label(self, label):
        """Метка записи для легенды/оси: дата с временем, если оно известно."""
        t = self.record_times.get(label, '')
        if t:
            return re.sub(r'^(\d{2}\.\d{2}\.\d{4})',
                          lambda m: f'{m.group(1)} {t}', label)
        return label

    def _draw_missing_records(self, positions, dates_sorted, all_freq):
        """Маркеры отсутствующих записей в 3D-каскаде.

        Красная линия (#ff4b4b) на нулевой амплитуде по всей полосе частот
        на позиции записи; мерцает с периодом 2 с к цвету плоскости куба.
        """
        x_lo = float(min(np.min(np.asarray(f, dtype=float)) for f in all_freq))
        x_hi = float(max(np.max(np.asarray(f, dtype=float)) for f in all_freq))
        for idx in positions:
            disp = self._record_display_label(dates_sorted[idx])
            line, = self.ax.plot(
                [x_lo, x_hi], [idx, idx], [0.0, 0.0],
                color=MISSING_3D_COLOR, linewidth=2.0,
                label=f'{disp} · нет данных',
            )
            self.missing_lines.append(line)

    def _draw_lines(self):
        colors = ZONE_COLORS
        self._stop_animation()
        self._remove_empty_text()
        self._hide_cube_tooltip()
        self._line_meta = {}
        self._cube_proj_cache = None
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
        self.missing_lines = []
        self.peak_points = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.band_line_objects = [None, None, None]
        self.iso_levels = {}
        self.zone_spans = []
        self.threshold_lines = []
        self.char_lines = []
        self.char_bands = []
        if self.show_envelope and self.analysis_mode == '2D' and self.envelope_data:
            self._draw_envelope_series()
            self._draw_char_freqs()
            self._start_blink_animation()
            return
        if self.show_cepstrum and self.analysis_mode == '2D' and self.cepstrum_data:
            self._draw_cepstrum_series()
            self._draw_char_freqs()
            self._start_blink_animation()
            return
        # Позиции на оси Records — для ВСЕХ выбранных записей, включая
        # отсутствующие у датчика: пропуск данных не сдвигает соседние.
        dates_sorted = self._ordered_record_labels()
        missing_positions = []
        band_peaks = {0: [], 1: [], 2: []}
        all_amp = []
        all_freq = []
        bands = self._peak_bands()
        for i, date in enumerate(dates_sorted):
            series = self._display_series(date)
            if not series:
                if self.analysis_mode == '3D':
                    missing_positions.append(i)
                continue
            # ISO всегда по HIGH — независимо от отображаемого канала
            info = self._iso_for(date)
            level, zone = info if info is not None else (0.0, 'A')
            self.iso_levels[date] = level
            disp = self._record_display_label(date)
            for k, (pts, tag) in enumerate(series):
                freq = np.array([p[0] for p in pts])
                amp_raw = np.array([p[1] for p in pts])
                if self.y_mode == 'velocity':
                    amp = accel_spectrum_to_velocity(freq, amp_raw, unit_scale=1.0)
                else:
                    # Сырые данные в м/с² — для подписи «g» пересчитываем
                    amp = to_g(amp_raw)
                if self.db_scale:
                    amp = self._to_db(amp)
                all_amp.append(amp)
                all_freq.append(freq)
                is_main = (k == 0)
                if is_main:
                    if self.analysis_mode == '3D':
                        # 3D-каскад: цвет зоны ISO (A/B/C/D), тоньше 2D-линий
                        color = colors[zone]
                        alpha = CASCADE_3D_ALPHA
                        width = CASCADE_3D_LINEWIDTH
                    else:
                        color, alpha, width = colors[zone], 0.9, 1.2
                    style = '-'
                    suffix = f' ({zone})'
                else:
                    if self.analysis_mode == '3D':
                        # Вторая линия (FILTER в режиме BOTH) — тоже цвет зоны
                        color, style, alpha, width = (colors[zone], '--',
                                                      CASCADE_3D_ALPHA,
                                                      CASCADE_3D_LINEWIDTH)
                    else:
                        color, style, alpha, width = UI['dim'], '--', 0.75, 0.9
                    suffix = ' · FILTER'
                label_text = f'{disp}{suffix}' if is_main or self.analysis_mode == '2D' else None
                if self.analysis_mode == '2D':
                    line, = self.ax.plot(freq, amp, color=color, linestyle=style,
                                         linewidth=width, label=label_text, alpha=alpha)
                else:
                    line, = self.ax.plot(freq, [i] * len(freq), amp, color=color,
                                         linestyle=style, linewidth=width,
                                         label=label_text, alpha=alpha)
                self.lines.append(line)
                self._line_meta[line] = {
                    'zone': zone,
                    'is_main': is_main,
                }
                if not is_main:
                    continue
                for band_idx, (f_min, f_max) in enumerate(bands):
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
                                               color=self.band_colors[band_idx], s=10,
                                               depthshade=True, zorder=10)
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
                line, = self.ax.plot(freqs, ys, amps, color=CASCADE_3D_COLOR,
                                   linestyle='--', linewidth=1, alpha=0.7,
                                   label=f'{self.band_names[band_idx]} trend')
                self.band_line_objects[band_idx] = line
        if self.analysis_mode == '3D' and missing_positions and all_freq:
            self._draw_missing_records(missing_positions, dates_sorted, all_freq)
        self._apply_auto_ylim(all_amp, all_freq)
        self._draw_iso_zones()
        self._draw_hf_badge()
        self._draw_char_freqs()
        self._start_blink_animation()

    @staticmethod
    def _to_db(amp):
        """Амплитуда -> дБ относительно 1 mg (0.001 g)."""
        return 20.0 * np.log10(np.maximum(np.asarray(amp, dtype=float), 1e-9) / DB_REF)

    def _draw_iso_zones(self):
        """Заливка зон ISO и линии порогов (только 2D в режиме мм/с).

        Фон 2D-графика белый (как в Retrospective), поэтому заливка зон
        прозрачная (alpha 0.10, как у axhspan в Retrospective), линии
        порогов серые, подписи — тёмные (``UI['plot_fg']``).
        """
        if self.analysis_mode != '2D' or self.y_mode != 'velocity':
            return
        if self.show_envelope or self.show_cepstrum:
            # Огибающая и кепстр — не виброскорость: зоны ISO к ним не относятся
            return
        a, b, c = zone_thresholds()
        unit = 'dB' if self.db_scale else 'мм/с'
        if self.db_scale:
            # В логарифме заливка зон нечитаема — только линии порогов
            for value in (a, b, c):
                x = float(self._to_db(value))
                line = self.ax.axhline(x, color='#90A4AE', linestyle='--',
                                       linewidth=0.8, alpha=0.7, zorder=1)
                self.threshold_lines.append(line)
                self.ax.text(0.005, x, f' {value:g} {unit}', transform=self.ax.get_yaxis_transform(),
                             fontsize=7, color=UI['plot_fg'], va='bottom', zorder=1)
            return
        bounds = [0.0, a, b, c]
        zone_colors = [ZONE_COLORS['A'], ZONE_COLORS['B'], ZONE_COLORS['C'], ZONE_COLORS['D']]
        zone_names = ['A', 'B', 'C', 'D']
        y_lo, y_hi = self.ax.get_ylim()
        edges = bounds + [max(y_hi, bounds[-1] * 1.05)]
        for i in range(4):
            if edges[i + 1] <= y_lo:
                continue
            span = self.ax.axhspan(max(edges[i], y_lo), edges[i + 1], color=zone_colors[i],
                                   alpha=0.10, zorder=0)
            self.zone_spans.append(span)
            y_mid = (max(edges[i], y_lo) + edges[i + 1]) / 2
            self.ax.text(0.995, y_mid, f'Зона {zone_names[i]}', transform=self.ax.get_yaxis_transform(),
                         fontsize=7, color=ISO_ZONE_TEXT_COLORS[zone_names[i]],
                         ha='right', va='center', alpha=0.95, zorder=1)
        for x in bounds[1:]:
            if not (y_lo <= x <= y_hi):
                continue
            line = self.ax.axhline(x, color='#666666', linestyle='--', linewidth=0.8, alpha=0.7, zorder=1)
            self.threshold_lines.append(line)
            self.ax.text(0.005, x, f' {x:g} {unit}', transform=self.ax.get_yaxis_transform(),
                         fontsize=7, color=UI['plot_fg'], va='bottom', zorder=1)


    def _draw_char_freqs(self):
        """Вертикальные линии и полосы характерных частот текущего датчика (2D).

        Частоты берутся из карты SG3.X и пересчитываются от RPM записи.
        Показываются только семейства, отмеченные в чекбоксах
        (GMF1/GMF2/GMF3, BPFO/BPFI, 1X/2X, электрика, боковые).
        Вокруг каждой частоты — полупрозрачная полоса ±2 % (±0.4 Гц минимум).
        """
        if self.analysis_mode != '2D' or not self.show_char_freqs:
            return
        if self.show_envelope:
            # В огибающей показываем линии подшипников из модели M2
            self._draw_bearing_lines()
            return
        if self.show_cepstrum:
            # В кепстре показываем периоды повторения (мс)
            self._draw_cepstrum_lines()
            return
        rpm = self.current_rpm or SG3X_BASE_RPM
        entries = sensor_frequencies(self.current_sensor, rpm)
        x_lo, x_hi = self.ax.get_xlim()
        x_hi = float(x_hi) or 1.0
        selected = []
        for item in entries:
            if not self.freq_family_state.get(item['family'], True):
                continue
            f_hz = item['freq']
            if f_hz <= 0 or f_hz > x_hi or f_hz < x_lo:
                continue
            selected.append(item)
            half = max(0.02 * f_hz, 0.4)
            band = self.ax.axvspan(f_hz - half, f_hz + half, color=item['color'],
                                   alpha=0.07, linewidth=0, zorder=0)
            self.char_bands.append(band)
            line = self.ax.axvline(f_hz, color=item['color'], linestyle=':',
                                   linewidth=0.9, alpha=0.75, zorder=1)
            self.char_lines.append(line)
        # Подпись — одна на кластер близких частот (2 % полосы)
        gap = 0.02 * x_hi
        clusters = []
        placed = []
        for item in sorted((e for e in selected if e['main']),
                           key=lambda e: e['freq']):
            if clusters and item['freq'] - clusters[-1][-1]['freq'] < gap:
                clusters[-1].append(item)
            else:
                clusters.append([item])
        has_hf_badge = any(str(t.get_text()).startswith('ВЧ 5–10')
                           for t in self.ax.texts)
        for cluster in clusters:
            names = ' · '.join(dict.fromkeys(i['label'] for i in cluster))
            f_hz = cluster[0]['freq']
            # Подпись у верхней кромки графика: внизу её перекрывает спектр.
            # Близкие подписи опускаем ступенями, чтобы не перекрывались.
            # Справа сверху может быть плашка ВЧ — её обходим ниже.
            y_level = 0.985
            if has_hf_badge and f_hz > 0.55 * x_hi:
                y_level = 0.91
            while (any(abs(f_hz - x) < 0.05 * x_hi and abs(y_level - y) < 0.06
                       for x, y in placed) and y_level > 0.35):
                y_level -= 0.07
            placed.append((f_hz, y_level))
            self.ax.text(f_hz, y_level, f' {names}',
                         transform=self.ax.get_xaxis_transform(),
                         fontsize=7.5, color=cluster[0]['color'], ha='left',
                         va='top', rotation=90, zorder=11,
                         bbox=dict(boxstyle='square,pad=0.08', fc=UI['plot_bg'],
                                   ec='none', alpha=0.72))

    def _apply_auto_ylim(self, amp_arrays, freq_arrays=None):
        """Автомасштаб: одиночный выброс не должен сжимать шумовую дорожку."""
        if not amp_arrays:
            return
        amp = np.concatenate([np.asarray(a, dtype=float) for a in amp_arrays if len(a)])
        if len(amp) == 0:
            return
        if self.analysis_mode != '2D':
            return
        if self.show_envelope:
            # Огибающая: 0–500 Гц, шкала по максимуму видимой полосы
            f_max = float(max(f.max() for f in freq_arrays)) if freq_arrays else ENVELOPE_X_MAX_HZ
            x_hi = min(ENVELOPE_X_MAX_HZ, f_max)
            self.ax.set_xlim(0, max(x_hi, 1.0))
            freq = np.concatenate([np.asarray(f, dtype=float) for f in freq_arrays]) if freq_arrays else None
            mask = (freq <= x_hi) if freq is not None else np.ones(len(amp), dtype=bool)
            band_max = float(np.max(amp[mask])) if np.any(mask) else 0.0
            if self.db_scale:
                top = band_max + 6.0
                self.ax.set_ylim(top - 100.0, top)
            else:
                self.ax.set_ylim(0, max(band_max * 1.05, 1e-6))
            return
        if self.show_cepstrum:
            # Кепстр: 0–50 мс, амплитуда знакопеременная — шкала от min до max
            self.ax.set_xlim(0.0, CEPSTRUM_X_MAX_MS)
            low = float(np.min(amp))
            high = float(np.max(amp))
            span = high - low
            pad = span * 0.08 if span > 0 else 0.01
            self.ax.set_ylim(low - pad, high + pad)
            return
        if self.y_mode == 'velocity':
            # Виброскорость показываем в полосе ISO 10-1000 Гц: ниже 10 Гц
            # интегрирование ускорения даёт нефизический рост 1/f и сжимает график
            band_lo, band_hi = velocity_band()
            f_max = float(np.max([f.max() for f in freq_arrays])) if freq_arrays else band_hi * 1.1
            x_hi = min(band_hi * 1.1, f_max)
            self.ax.set_xlim(band_lo, x_hi)
            mask = np.zeros(len(amp), dtype=bool)
            if freq_arrays:
                freq = np.concatenate([np.asarray(f, dtype=float) for f in freq_arrays])
                mask = (freq >= band_lo) & (freq <= x_hi)
            band_max = float(np.max(amp[mask])) if np.any(mask) else 0.0
            if self.db_scale:
                # Логарифм в мм/с: 0 dB = 1e-3 мм/с; виден порог зоны D
                top = max(band_max + 6.0,
                          float(self._to_db(zone_thresholds()[2])) + 6.0)
                self.ax.set_ylim(top - 100.0, top)
                return
            top = max(band_max * 1.05, zone_thresholds()[2] * 1.1)
            self.ax.set_ylim(0, top)
            return
        max_amp = float(np.max(amp))
        if freq_arrays:
            self.ax.set_xlim(0, float(np.max([f.max() for f in freq_arrays])))
        if self.db_scale:
            top = max_amp + 6.0
            self.ax.set_ylim(top - 100.0, top)
            return
        p995 = float(np.percentile(amp, 99.5))
        # Клиппинг только для действительно одиночного выброса (x10 над полом):
        # у реальных спектров пиков много, и жесткое ограничение их обрезает
        if max_amp > 10 * max(p995, 1e-12):
            top = max(p995 * 2.0, max_amp * 0.15)
            self.ax.set_ylim(0, top)
            self.ax.text(0.995, 0.975, f'▲ пик {max_amp:.3g} вне шкалы',
                         transform=self.ax.transAxes, fontsize=7, color=UI['plot_fg'],
                         ha='right', va='top')
        else:
            self.ax.set_ylim(0, max_amp * 1.05 if max_amp > 0 else 1.0)

    # ─── ТУЛТИП 3D-КАСКАДА ───

    def _hide_cube_tooltip(self):
        """Скрыть тултип 3D-каскада."""
        if self._cube_tooltip is not None:
            try:
                self._cube_tooltip.set_visible(False)
            except Exception:
                pass
        self._cube_tip_text = ''

    def _ensure_cube_tooltip(self):
        """Создать (один раз) текст-тултип на figure для 3D-каскада."""
        if self._cube_tooltip is not None:
            try:
                if self._cube_tooltip.figure is self.fig:
                    return self._cube_tooltip
            except Exception:
                pass
        self._cube_tooltip = self.fig.text(
            0.0, 0.0, '', fontsize=8, color=UI['fg'], zorder=1000,
            visible=False, ha='left', va='bottom',
            bbox=dict(boxstyle='round,pad=0.35', fc=UI['panel'],
                      ec=UI['accent'], lw=0.9, alpha=0.96))
        return self._cube_tooltip

    def _project_3d_lines(self):
        """Спроецировать линии 3D-каскада в пиксели (кэш по матрице проекции)."""
        if self.ax is None or self.analysis_mode != '3D' or not self.lines:
            return []
        try:
            proj = self.ax.get_proj()
        except Exception:
            return []
        key = np.asarray(proj, dtype=float).tobytes()
        cache = self._cube_proj_cache
        if cache is not None and cache[0] == key:
            return cache[1]
        entries = []
        try:
            transform = self.ax.transData
            for line in self.lines:
                meta = self._line_meta.get(line)
                if meta is None:
                    continue
                try:
                    xs, ys, zs = line.get_data_3d()
                except Exception:
                    continue
                xs = np.asarray(xs, dtype=float)
                ys = np.asarray(ys, dtype=float)
                zs = np.asarray(zs, dtype=float)
                if xs.size == 0:
                    continue
                x2, y2, _ = proj3d.proj_transform(xs, ys, zs, proj)
                pts = transform.transform(np.column_stack([x2, y2]))
                entries.append((pts, xs, zs, meta))
        except Exception:
            entries = []
        self._cube_proj_cache = (key, entries)
        return entries

    def _format_cube_tooltip(self, meta, freq, value):
        """Текст тултипа 3D: частота (Hz), значение с единицей и зона ISO.

        Запись (дата/WTG/номер) в тултип не дублируется — она есть на оси
        Records; в тултипе только измерение и зона.
        """
        if self.db_scale:
            value_text = f'{value:.1f} dB'
        elif self.y_mode == 'velocity':
            value_text = f'{value:.3f} мм/с'
        else:
            value_text = f'{value:.4g} g'
        parts = [f'{freq:.1f} Hz', value_text]
        if meta.get('zone'):
            parts.append(f'зона {meta["zone"]}')
        return ' · '.join(parts)

    def _on_3d_motion(self, event):
        """Тултип 3D-каскада: ближайшая точка линии под курсором."""
        if (self.analysis_mode != '3D' or self.ax is None
                or getattr(self.ax, 'name', '') != '3d'):
            self._hide_cube_tooltip()
            return
        was_visible = bool(self._cube_tooltip is not None
                           and self._cube_tooltip.get_visible())
        if event.inaxes is not self.ax or not self.lines:
            if was_visible:
                self._hide_cube_tooltip()
                self.fig.canvas.draw_idle()
            return
        try:
            mx, my = float(event.x), float(event.y)
        except Exception:
            return
        best = None
        best_d2 = 25.0 ** 2
        for pts, xs, zs, meta in self._project_3d_lines():
            if len(pts) == 0:
                continue
            d2 = (pts[:, 0] - mx) ** 2 + (pts[:, 1] - my) ** 2
            idx = int(np.argmin(d2))
            if d2[idx] < best_d2:
                best_d2 = float(d2[idx])
                best = (float(xs[idx]), float(zs[idx]), meta)
        if best is None:
            if was_visible:
                self._hide_cube_tooltip()
                self.fig.canvas.draw_idle()
            return
        freq, value, meta = best
        text = self._format_cube_tooltip(meta, freq, value)
        tip = self._ensure_cube_tooltip()
        if text == self._cube_tip_text and tip.get_visible():
            return
        self._cube_tip_text = text
        tip.set_text(text)
        try:
            inv = self.fig.transFigure.inverted()
            fx, fy = inv.transform((mx, my))
            fig_w = max(1.0, self.fig.get_figwidth() * self.fig.dpi)
            fig_h = max(1.0, self.fig.get_figheight() * self.fig.dpi)
            dx = 14.0 / fig_w
            dy = 16.0 / fig_h
            tx, ty = fx + dx, fy + dy
            try:
                renderer = self.fig.canvas.get_renderer()
                w = tip.get_window_extent(renderer).width / fig_w
            except Exception:
                w = 0.35
            if tx + w > 0.985:
                tx = max(0.01, fx - dx - w)
            if ty > 0.97:
                ty = max(0.02, fy - dy)
            tip.set_position((tx, ty))
        except Exception:
            pass
        tip.set_visible(True)
        self.fig.canvas.draw_idle()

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
        if self.missing_lines:
            self._start_missing_blink_animation()

    def _start_missing_blink_animation(self):
        """Медленное мерцание маркеров отсутствующих записей (период 2 с)."""
        def tick_missing():
            phase = (time.monotonic() % MISSING_3D_PERIOD_S) / MISSING_3D_PERIOD_S
            k = 0.5 * (1.0 + math.cos(2.0 * math.pi * phase))
            color = self._blend_color(MISSING_3D_COLOR, UI['pane'], k)
            for line in self.missing_lines:
                try:
                    line.set_color(color)
                except Exception:
                    pass
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
            return MISSING_3D_INTERVAL_MS
        timer = self.fig.canvas.new_timer(interval=MISSING_3D_INTERVAL_MS)
        timer.add_callback(tick_missing)
        timer.start()
        self.animation_timers.append(timer)

    @staticmethod
    def _blend_color(color_a, color_b, t):
        """Линейная интерполяция RGB: t=0 → color_a, t=1 → color_b."""
        a = to_rgb(color_a)
        b = to_rgb(color_b)
        return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))

    def _record_sort_key(self, lbl):
        """Ключ хронологии записей: дата → время → номер записи."""
        m = re.match(r'^(\d{2})\.(\d{2})\.(\d{4})', lbl)
        date_key = (m.group(3), m.group(2), m.group(1)) if m else ('', '', '')
        t = self.record_times.get(lbl, '')
        rec = re.search(r'#(\d+)', lbl)
        rec_key = int(rec.group(1)) if rec else 0
        return (date_key, t, rec_key)

    def _sorted_labels(self):
        """Хронологический порядок записей, по которым есть спектры."""
        return sorted(self.spectra_data.keys(), key=self._record_sort_key)

    def _ordered_record_labels(self):
        """Все записи текущей выборки в хронологическом порядке.

        Включает записи, у которых нет данных текущего датчика: каждая
        выбранная запись сохраняет свою позицию на оси Records 3D-куба.
        """
        labels = (set(self.spectra_data) | set(self.spectra_high)
                  | set(self.spectra_alt))
        if self.use_archives and self.archives and self.selected_indices:
            for idx in self.selected_indices:
                if 0 <= idx < len(self.archives):
                    labels.add(self.archives[idx]['label'])
        return sorted(labels, key=self._record_sort_key)

    def _setup_axes(self):
        dates = self._ordered_record_labels()
        envelope = self.analysis_mode == '2D' and self.show_envelope
        cepstrum = self.analysis_mode == '2D' and self.show_cepstrum
        if cepstrum:
            xlabel = 'Quefrency (ms)'
        elif envelope:
            xlabel = 'Envelope frequency (Hz)'
        else:
            xlabel = 'Frequency (Hz)'
        # Подписи осей вынесены за белую область 2D (и за куб 3D) на
        # тёмный фон окна — приглушённо-светлые; внутри белой области
        # подписи зон/порогов тёмные (UI['plot_fg']).
        axis_color = UI['muted']
        self.ax.set_xlabel(xlabel, fontsize=12, fontweight='bold', labelpad=15,
                           color=axis_color)
        if cepstrum:
            ylabel = 'Cepstrum'
        elif envelope:
            ylabel = 'Envelope (dB re 1 mg)' if self.db_scale else 'Envelope (g)'
        elif self.db_scale:
            ylabel = 'Amplitude (dB re 1 mg)' if self.y_mode == 'accel' else 'Velocity (dB re 0.001 mm/s)'
        else:
            ylabel = 'Acceleration (g)' if self.y_mode == 'accel' else 'Velocity (mm/s)'
        if self.analysis_mode == '2D':
            self.ax.set_ylabel(ylabel, fontsize=12, fontweight='bold', labelpad=15,
                               color=UI['muted'])
            self.ax.set_facecolor(UI['plot_bg'])
            self.ax.grid(True, color=UI['plot_grid'], alpha=0.8)
            # Тики и подписи осей вынесены за белую область на тёмный фон
            # окна — светлые; внутри белой области подписи тёмные (plot_fg).
            self.ax.tick_params(colors=UI['muted'], labelcolor=UI['muted'])
            for spine in self.ax.spines.values():
                spine.set_color(UI['plot_axis'])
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
            self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold',
                               labelpad=30, color=UI['muted'])
            self.ax.set_zlabel(ylabel, fontsize=12, fontweight='bold', labelpad=15,
                               color=UI['muted'])
            self.ax.set_yticks(range(len(dates)))
            self.ax.set_yticklabels(short_labels, fontsize=7)
            self.ax.view_init(elev=25, azim=-60)
            self.ax.grid(True, color=UI['grid'], alpha=0.6)
            self._style_3d_axes()
        self._update_legend()
        self._draw_iso_gauge()
        self._apply_layout()

    def _update_legend(self):
        """Легенда записей — в правой панели, вне области графика."""
        if self.legend_ax is None:
            return
        self.legend_ax.clear()
        self.legend_ax.set_xticks([])
        self.legend_ax.set_yticks([])
        self.legend_ax.set_facecolor(UI['panel'])
        # Светло-серая рамка, как у поля списка архивов (не чёрная)
        for spine in self.legend_ax.spines.values():
            spine.set_visible(True)
            spine.set_color(UI['border'])
            spine.set_linewidth(0.8)
        handles, labels = self.ax.get_legend_handles_labels()
        if not handles:
            self.legend_ax.set_title('Нет данных', fontsize=9, color=UI['dim'])
            return
        self.legend = self.legend_ax.legend(handles, labels, loc='upper left',
                                            fontsize=8.5, frameon=False,
                                            title='Записи (ISO зоны)',
                                            borderpad=0.3, labelspacing=0.4,
                                            handlelength=1.6, handletextpad=0.5,
                                            labelcolor=UI['fg'])
        self.legend.get_title().set_fontsize(9.5)
        self.legend.get_title().set_fontweight('bold')
        self.legend.get_title().set_color(UI['fg'])

    def _draw_iso_gauge(self):
        """Индикатор ISO 10816-21: уровень виброскорости и запас до зоны D."""
        if self.gauge_ax is None:
            return
        ax = self.gauge_ax
        ax.clear()
        ax.set_facecolor(UI['panel'])
        ax.set_xlim(0, 10)
        # Нижний предел 0.14: убираем пустое поле под подписями порогов,
        # чтобы нижняя рамка индикатора не была слишком большой.
        ax.set_ylim(0.14, 1.02)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(True)
            spine.set_color(UI['border'])
            spine.set_linewidth(0.8)
        a, b, c = zone_thresholds()
        segments = [(0.0, a, ZONE_COLORS['A']), (a, b, ZONE_COLORS['B']),
                    (b, c, ZONE_COLORS['C']), (c, 10.0, ZONE_COLORS['D'])]
        # Полоса зон — выше, подписи порогов — отдельной строкой под ней,
        # чтобы цветная полоса не перекрывала цифры.
        for x0, x1, col in segments:
            ax.barh(0.68, x1 - x0, height=0.26, left=x0, color=col,
                    alpha=0.95, zorder=2)
        for x in (a, b, c):
            ax.text(x, 0.28, f'{x:g}', fontsize=8.5, fontweight='bold',
                    ha='center', va='center', color=UI['fg'], zorder=3)
        level = self._current_iso_level()
        if level is None:
            ax.set_title('ISO 10816-21: нет данных', fontsize=9.5, color=UI['dim'])
            return
        zone = zone_for_velocity(level)
        x = min(level, 9.9)
        ax.plot([x, x], [0.42, 0.92], color=UI['fg'], linewidth=2.0, zorder=4)
        ax.plot(x, 0.95, marker='v', color=UI['fg'], markersize=8, zorder=4)
        if level > c:
            text = f'{level:.1f} мм/с · зона D (критично)'
        else:
            margin = c - level
            ratio = c / level if level > 0 else float('inf')
            text = (f'{level:.1f} мм/с · зона {zone} · запас до D: ×{ratio:.1f}'
                    f' ({margin:.1f} мм/с)')
        if self.channel_mode != 'HIGH':
            text += ' · по HIGH'
        ax.set_title(text, fontsize=9.5, color=UI['fg'], pad=4)

    def _current_iso_level(self):
        """Худший (максимальный) ISO-уровень среди отображаемых записей."""
        levels = [self.iso_levels.get(lbl) for lbl in self.spectra_data]
        levels = [v for v in levels if v is not None]
        return max(levels) if levels else None

    def _apply_layout(self):
        """Единая компоновка: легенда внутри осей, поля минимальные.

        В 3D куб крупнее и сдвинут вправо, к панели навигации со списком
        архивов: правый край области остаётся на границе панели (0.71),
        левый отодвигается на ``2 × CASCADE_3D_SHIFT_PX`` (центр — на
        ``CASCADE_3D_SHIFT_PX``), а масштаб сцены компенсирует сужение
        области через ``set_box_aspect(zoom=...)``.
        """
        if getattr(self.ax, 'name', '') == '3d':
            left0, right0 = 0.03, 0.71
            shift = 0.0
            try:
                width_px = float(self.fig.get_figwidth()) * float(self.fig.dpi)
                if width_px > 0:
                    shift = CASCADE_3D_SHIFT_PX / width_px
            except Exception:
                shift = 0.0
            # Сдвиг не может «съесть» больше 45 % ширины области
            shift = max(0.0, min(shift, (right0 - left0) * 0.45))
            left = left0 + 2.0 * shift
            self.fig.subplots_adjust(top=0.89, right=right0, left=left,
                                     bottom=0.08)
            try:
                # Равные рёбра куба (1:1:1) — основание не выглядит
                # вытянутым прямоугольником; масштаб сцены — CASCADE_3D_ZOOM.
                # При сдвиге куб не увеличиваем: он просто смещается вправо
                # вместе с областью (иначе вылезает за верх/низ окна).
                self.ax.set_box_aspect((1, 1, 1), zoom=CASCADE_3D_ZOOM)
            except Exception:
                pass
        else:
            self.fig.subplots_adjust(top=0.872, right=0.71, left=0.08,
                                     bottom=0.11)

    def _make_button(self, rect, label, color, hovercolor, fontsize=9):
        """Плоская кнопка в серой теме: без скруглений и без рамки (border 0).

        ``FlatButton`` — подкласс ``matplotlib.widgets.Button`` с общим для
        приложения press-эффектом: при нажатии фон темнеет, при отпускании
        возвращается hover/базовый цвет.
        """
        ax = plt.axes(rect)
        btn = FlatButton(ax, label, color=color, hovercolor=hovercolor)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.patch.set_facecolor(color)
        # Безрамочные кнопки: border 0 px (и в 2D, и в 3D, и в правой панели)
        ax.patch.set_edgecolor('none')
        ax.patch.set_linewidth(0.0)
        if fontsize:
            btn.label.set_fontsize(fontsize)
        btn.label.set_color(UI['fg'])
        return btn

    def _add_buttons(self):
        btn_h = 0.032
        btn_y = 0.894
        label_y = btn_y + btn_h / 2.0   # надписи по центру кнопок
        self.buttons = []
        # Компактные кнопки датчиков 1-8 (слитная полоса сегментов).
        # Надписи Sensor/Bands/Peaks/Y — на одной линии с кнопками,
        # кнопки идут сразу справа от своей надписи; ряд вместе со
        # скрытыми «Огиб.» и «Кепстр» умещается до правой панели (0.712).
        sensor_x = 0.055
        sensor_w = 0.0255
        for sid in range(1, 9):
            rect = [sensor_x + (sid - 1) * sensor_w, btn_y, sensor_w, btn_h]
            active = (sid == self.current_sensor)
            col = UI['btn_on'] if active else UI['btn']
            hover = UI['btn_on_hover'] if active else UI['btn_hover']
            btn = self._make_button(rect, f'{sid}', col, hover, fontsize=9)
            btn.label.set_color('white' if active else UI['fg'])
            btn.on_clicked(lambda e, s=sid: self._sensor_click(s))
            self.buttons.append(btn)
        plt.figtext(0.010, label_y, 'Sensor:', fontsize=10, fontweight='bold',
                    color=UI['accent'], va='center')

        # Компактные кнопки диапазонов справа от датчиков
        bands_x = 0.307
        self.bands_label = plt.figtext(0.267, label_y, 'Bands:', fontsize=10,
                                       fontweight='bold', color=UI['accent'],
                                       va='center')
        for i, name in enumerate(self.band_names):
            rect = [bands_x + i * 0.029, btn_y, 0.029, btn_h]
            active = self.show_band_lines[i]
            col = UI['btn_on'] if active else UI['btn']
            hover = UI['btn_on_hover'] if active else UI['btn_hover']
            btn = self._make_button(rect, name, col, hover, fontsize=8)
            btn.label.set_color('white' if active else UI['fg'])
            btn.on_clicked(lambda e, idx=i: self._band_click(idx))
            self.band_buttons.append(btn)
        self._update_band_visibility()

        # Кнопки выделения пиков (маркеров) по диапазонам
        peaks_x = 0.441
        plt.figtext(0.402, label_y, 'Peaks:', fontsize=10, fontweight='bold',
                    color=UI['accent'], va='center')
        for i, name in enumerate(self.band_names):
            rect = [peaks_x + i * 0.029, btn_y, 0.029, btn_h]
            active = self.show_peaks[i]
            col = UI['btn_on'] if active else UI['btn']
            hover = UI['btn_on_hover'] if active else UI['btn_hover']
            btn = self._make_button(rect, name, col, hover, fontsize=8)
            btn.label.set_color('white' if active else UI['fg'])
            btn.on_clicked(lambda e, idx=i: self._peak_click(idx))
            self.peak_buttons.append(btn)

        # Отображение оси Y: ускорение (g) / виброскорость (мм/с)
        y_x = 0.552
        plt.figtext(0.536, label_y, 'Y:', fontsize=10, fontweight='bold',
                    color=UI['accent'], va='center')
        self.y_btn = self._make_button([y_x, btn_y, 0.027, btn_h], 'g',
                                       UI['btn'], UI['btn_hover'], fontsize=8)
        self.y_btn.on_clicked(self._y_mode_click)

        # Логарифмическая шкала
        self.db_btn = self._make_button([y_x + 0.027, btn_y, 0.025, btn_h], 'dB',
                                        UI['btn'], UI['btn_hover'], fontsize=7.5)
        self.db_btn.on_clicked(self._db_click)

        # Характерные частоты парка
        freq_on = self.show_char_freqs
        self.freq_btn = self._make_button([y_x + 0.052, btn_y, 0.025, btn_h], 'Hz',
                                          UI['btn_on'] if freq_on else UI['btn'],
                                          UI['btn_on_hover'] if freq_on else UI['btn_hover'],
                                          fontsize=7.5)
        self.freq_btn.label.set_color('white' if freq_on else UI['fg'])
        self.freq_btn.on_clicked(self._char_freq_click)

        # Спектр огибающей (2D; для датчиков 4/7/8 — полоса 5–10 кГц)
        self.env_btn = self._make_button([0.635, btn_y, 0.028, btn_h], 'Огиб.',
                                         UI['btn_ghost'], UI['btn_ghost_hover'], fontsize=6.5)
        self.env_btn.on_clicked(self._envelope_click)

        # Кепстр (2D): периоды повторения импульсов, 0–50 мс
        self.cep_btn = self._make_button([0.665, btn_y, 0.032, btn_h], 'Кепстр',
                                         UI['btn_ghost'], UI['btn_ghost_hover'], fontsize=6)
        self.cep_btn.on_clicked(self._cepstrum_click)

        # Начальная раскраска датчиков: в 3D — нейтральная
        self._update_sensor_buttons()

    def _sensor_zone(self, arch, sensor_id):
        """Зона ISO датчика по записи (канал HIGH), с кэшем."""
        key = (arch['label'], sensor_id)
        cached = self.archive_iso.get(key)
        if cached is not None:
            return cached[1]
        result = self._iso_from_points(self._spectrum_for(arch, sensor_id, 'HIGH'))
        if result is None:
            return None
        self.archive_iso[key] = result
        return result[1]

    def _update_sensor_strip(self, btn, sensor_id, record):
        """Цветная полоса зоны A/B/C/D внизу кнопки датчика."""
        strip = self.sensor_zone_strips.get(sensor_id)
        zone = self._sensor_zone(record, sensor_id) if record is not None else None
        if zone is None:
            if strip is not None:
                strip.set_visible(False)
            return
        color = ZONE_COLORS.get(zone, '#9E9E9E')
        if strip is None:
            strip = Rectangle((0.0, 0.0), 1.0, 0.15, transform=btn.ax.transAxes,
                              facecolor=color, edgecolor='none', zorder=6,
                              clip_on=True)
            btn.ax.add_patch(strip)
            self.sensor_zone_strips[sensor_id] = strip
        strip.set_facecolor(color)
        strip.set_visible(True)

    def _update_sensor_buttons(self):
        """Кнопки датчиков: 2D — бирюзовый активный + полоса зоны, 3D — нейтральные серые."""
        record = None
        if self.analysis_mode == '2D' and len(self.selected_indices) == 1:
            index = next(iter(self.selected_indices))
            if 0 <= index < len(self.archives):
                record = self.archives[index]
        for i, btn in enumerate(self.buttons):
            sid = i + 1
            active = (sid == self.current_sensor)
            if self.analysis_mode == '2D':
                color = UI['btn_on'] if active else UI['btn']
                hover = UI['btn_on_hover'] if active else UI['btn_hover']
            else:
                color = UI['btn_ghost'] if active else UI['btn']
                hover = UI['btn_ghost_hover'] if active else UI['btn_hover']
            btn.color = color
            btn.hovercolor = hover
            btn.ax.patch.set_facecolor(color)
            btn.label.set_color('white' if active else UI['fg'])
            self._update_sensor_strip(btn, sid, record)

    # ─── ПРАВАЯ ПАНЕЛЬ ───

    def _add_right_panel(self):
        # Фон правой панели и волосяной разделитель с графиком
        self.panel_bg = Rectangle((0.712, 0.0), 0.288, 1.0,
                                  transform=self.fig.transFigure,
                                  facecolor=UI['panel'], edgecolor='none',
                                  zorder=-10)
        self.fig.add_artist(self.panel_bg)
        self.panel_divider = plt.Line2D([0.712, 0.712], [0.02, 0.98],
                                        transform=self.fig.transFigure,
                                        color=UI['border'], linewidth=1.0,
                                        zorder=-9)
        self.fig.add_artist(self.panel_divider)

        # Верхняя строка панели: 3 равные по ширине кнопки
        # «Выбрать архивы» | «Retrospective» | «Monitor»
        gap = 0.004
        btn_w = (0.26 - 2 * gap) / 3.0
        top_y, top_h = 0.90, 0.03
        # Единый шрифт всех кнопок правой панели (размер и насыщенность)
        rp_font = 8
        self.select_btn = self._make_button([0.72, top_y, btn_w, top_h], 'Выбрать архивы',
                                            UI['btn_on'], UI['btn_on_hover'], fontsize=rp_font)
        self.select_btn.on_clicked(self._select_archives)

        # Retrospective — ретроспектива виброскорости по ВЭУ из локальной БД
        self.retrospective_btn = self._make_button([0.72 + btn_w + gap, top_y, btn_w, top_h],
                                                   'Retrospective', UI['btn_ghost'],
                                                   UI['btn_ghost_hover'], fontsize=rp_font)
        self.retrospective_btn.on_clicked(self._show_retrospective)

        # Monitor — оперативный мониторинг 57 ВЭУ (дежурный персонал 24/7)
        self.monitor_btn = self._make_button([0.72 + 2 * (btn_w + gap), top_y, btn_w, top_h],
                                             'Monitor', UI['btn_ghost'],
                                             UI['btn_ghost_hover'], fontsize=rp_font)
        self.monitor_btn.on_clicked(self._show_monitor)

        # Две кнопки режима анализа 50/50: 2D (1 запись) / 3D (4-7 записей)
        self.mode_2d_btn = self._make_button([0.72, 0.86, 0.13, 0.03],
                                             '2D анализ (0/1)', UI['btn'], UI['btn_hover'],
                                             fontsize=rp_font)
        self.mode_2d_btn.on_clicked(lambda e: self._set_mode('2D'))

        self.mode_3d_btn = self._make_button([0.85, 0.86, 0.13, 0.03],
                                             '3D анализ (0/7)', UI['btn_on'], UI['btn_on_hover'],
                                             fontsize=rp_font)
        self.mode_3d_btn.on_clicked(lambda e: self._set_mode('3D'))

        self.clear_btn = self._make_button([0.72, 0.82, 0.26, 0.03], 'Очистить список',
                                           UI['btn_danger'], UI['btn_danger_hover'], fontsize=rp_font)
        self.clear_btn.on_clicked(self._clear_archives)

        # Канал: HIGH / FILTER / BOTH
        plt.figtext(0.72, 0.782, 'Канал:', fontsize=10, fontweight='bold',
                    color=UI['accent'])
        self.channel_buttons = {}
        channel_rects = {
            'HIGH': [0.775, 0.772, 0.057, 0.026],
            'FILTER': [0.832, 0.772, 0.062, 0.026],
            'BOTH': [0.894, 0.772, 0.056, 0.026],
        }
        for mode in CHANNELS:
            btn = self._make_button(channel_rects[mode], mode, UI['btn_ghost'],
                                    UI['btn_ghost_hover'], fontsize=rp_font)
            btn.on_clicked(lambda e, m=mode: self._channel_click(m))
            self.channel_buttons[mode] = btn
        self._update_channel_buttons()

        # Наблюдаемость ШИМ 2–4 кГц (датчики генератора 6–8)
        self.pwm_note = plt.figtext(0.72, 0.800, '', fontsize=6.5, color=UI['muted'])
        self._update_pwm_note()

        # Качество данных выбранной записи (M1): режим, гейты, запреты.
        # Внизу правой панели, под легендой, в две строки: длинный текст
        # (гейты + запрещённые методы) не помещается в строку над «Канал:».
        self.quality_note = plt.figtext(0.72, 0.030, '', fontsize=6.0,
                                        color=UI['muted'], va='top',
                                        linespacing=1.15)
        self._update_quality_note()

        # Заголовок списка архивов + сортировка; прокрутка — колесом мыши
        self.archives_header = plt.figtext(0.72, 0.740, 'Архивы:',
                                           fontsize=9, fontweight='bold',
                                           color=UI['fg'])
        self.sort_btn = self._make_button([0.895, 0.733, 0.085, 0.024],
                                          'дата', UI['btn'], UI['btn_hover'], fontsize=rp_font)
        self.sort_btn.on_clicked(self._sort_click)
        self._scroll_cid = self.fig.canvas.mpl_connect(
            'scroll_event', self._on_archive_scroll)

        self.check_axes = plt.axes(list(ARCHIVE_LIST_RECT))
        self.check_axes.set_facecolor(UI['panel'])
        self.check_axes.set_xticks([])
        self.check_axes.set_yticks([])
        self.check_axes.set_xlim(0, 1)
        self.check_axes.set_ylim(0, 1)
        for spine in self.check_axes.spines.values():
            spine.set_color(UI['border'])
            spine.set_linewidth(0.8)

        # Скроллбар списка архивов внутри поля (как в окне прогресса):
        # стрелки ▲/▼ и серый ползунок-«пилюля» на прозрачном треке
        sx = ARCHIVE_LIST_RECT[0] + ARCHIVE_LIST_RECT[2] - ARCHIVE_SCROLL_GAP - ARCHIVE_SCROLL_W
        sy = ARCHIVE_LIST_RECT[1] + 0.006
        sh = ARCHIVE_LIST_RECT[3] - 0.012
        self.scroll_ax = plt.axes([sx, sy, ARCHIVE_SCROLL_W, sh])
        self.scroll_ax.set_facecolor(UI['panel'])
        self.scroll_ax.set_xticks([])
        self.scroll_ax.set_yticks([])
        self.scroll_ax.set_xlim(0, 1)
        self.scroll_ax.set_ylim(0, 1)
        for spine in self.scroll_ax.spines.values():
            spine.set_visible(False)
        # Геометрия ползунка (доля окна) хранится в Rectangle — её читают
        # тесты; видимая «пилюля» со скруглёнными концами рисуется Line2D.
        self.scroll_thumb = Rectangle((0.0, 0.0), 1.0, 1.0,
                                      transform=self.scroll_ax.transAxes,
                                      facecolor=SCROLL_THUMB,
                                      edgecolor='none', visible=False)
        self.scroll_ax.add_patch(self.scroll_thumb)
        self.scroll_thumb_pill = Line2D(
            [0.5, 0.5], [0.0, 0.0], transform=self.scroll_ax.transAxes,
            color=SCROLL_THUMB, solid_capstyle='round',
            zorder=3, visible=False)
        self.scroll_ax.add_line(self.scroll_thumb_pill)
        self.scroll_arrow_up = Polygon(
            [[0.2, 0.9], [0.8, 0.9], [0.5, 0.98]], closed=True,
            transform=self.scroll_ax.transAxes,
            facecolor=SCROLL_ARROW_DIM, edgecolor='none', zorder=3)
        self.scroll_arrow_down = Polygon(
            [[0.2, 0.1], [0.8, 0.1], [0.5, 0.02]], closed=True,
            transform=self.scroll_ax.transAxes,
            facecolor=SCROLL_ARROW_DIM, edgecolor='none', zorder=3)
        self.scroll_ax.add_patch(self.scroll_arrow_up)
        self.scroll_ax.add_patch(self.scroll_arrow_down)
        # Пока списка нет — скроллбар скрыт; покажется при переполнении
        self._update_scrollbar(0, ARCHIVE_ROWS)
        self.fig.canvas.mpl_connect('button_press_event', self._on_scroll_press)
        self.fig.canvas.mpl_connect('motion_notify_event', self._on_scroll_motion)
        self.fig.canvas.mpl_connect('button_release_event', self._on_scroll_release)
        self.fig.canvas.mpl_connect('motion_notify_event', self._on_archive_hover)
        self.fig.canvas.mpl_connect('motion_notify_event', self._on_3d_motion)

        self.process_btn = self._make_button([0.72, 0.41, 0.26, 0.03], 'Обработать (0%)',
                                             UI['btn_disabled'], UI['btn_disabled_hover'],
                                             fontsize=rp_font)
        self.process_btn.on_clicked(self._process_archives)

        # Заключение: методы, сигнатуры, прогноз
        self.conclusion_btn = self._make_button([0.72, 0.37, 0.26, 0.03],
                                                'Заключение и прогноз', UI['btn_ghost'],
                                                UI['btn_ghost_hover'], fontsize=rp_font)
        self.conclusion_btn.on_clicked(self._show_conclusion)

        # Индикатор ISO: уровень виброскорости и запас до зоны D
        # (высота 0.088 — нижняя рамка поджата, без пустого поля)
        self.gauge_ax = plt.axes([0.72, 0.25, 0.26, 0.088])
        self.gauge_ax.set_xticks([])
        self.gauge_ax.set_yticks([])
        self._draw_iso_gauge()

        # Легенда записей — в правой панели (не перекрывает спектр)
        self.legend_ax = plt.axes([0.72, 0.035, 0.26, 0.11])
        self.legend_ax.set_xticks([])
        self.legend_ax.set_yticks([])
        self.legend_ax.set_facecolor(UI['panel'])
        for spine in self.legend_ax.spines.values():
            spine.set_color(UI['border'])
            spine.set_linewidth(0.8)

        # Чекбоксы семейств частот: что рисовать поверх 2D-спектра
        self._rebuild_freq_checks()

        self.help_btn = self._make_button([0.955, 0.955, 0.03, 0.028], '?',
                                          UI['btn_ghost'], UI['btn_ghost_hover'], fontsize=12)
        self.help_btn.on_clicked(self._show_help)

        # Начальные hover-цвета: серые, пока условия не выполнены
        self._update_process_btn()
        self._update_mode_btn()

    # ─── СКРЫТЫЕ ИНСТРУМЕНТЫ (Ctrl+Alt+Shift+Home) ───

    @staticmethod
    def _is_hidden_tools_hotkey(key):
        """Проверить комбинацию Ctrl+Alt+Shift+Home (порядок модификаторов любой)."""
        text = str(key or '').strip().lower()
        if not text:
            return False
        tokens = {part.strip() for part in text.replace('control', 'ctrl').split('+')}
        if 'home' not in tokens:
            return False
        return {'ctrl', 'alt', 'shift'} <= tokens

    def _setup_hidden_tools(self):
        """Скрыть Огиб., Кепстр, Заключение и прогноз и повесить горячую клавишу."""
        if self._hidden_tool_buttons:
            return
        buttons = [btn for btn in (self.env_btn, self.cep_btn,
                                   self.conclusion_btn) if btn is not None]
        self._hidden_tool_buttons = buttons
        self._tools_visible = False
        for btn in buttons:
            try:
                btn.ax.set_visible(False)
            except Exception:
                pass
        self._bind_hidden_tools_hotkey()

    def _bind_hidden_tools_hotkey(self):
        """Привязать Ctrl+Alt+Shift+Home: Tk bind_all + резерв mpl key_press."""
        if self._hotkey_bound:
            return
        widget = None
        try:
            widget = self.fig.canvas.get_tk_widget()
        except Exception:
            widget = None
        if widget is not None:
            try:
                widget.bind_all('<Control-Alt-Shift-Home>',
                                self._on_hidden_tools_hotkey)
                widget.bind_all('<Control-Alt-Shift-KP_Home>',
                                self._on_hidden_tools_hotkey)
                self._hotkey_bound = True
            except Exception:
                self._hotkey_bound = False
        try:
            self.fig.canvas.mpl_connect('key_press_event', self._on_key_press)
        except Exception:
            pass

    def _on_key_press(self, event):
        """mpl-событие клавиатуры: горячая клавиша, если Tk-привязки нет."""
        if self._hotkey_bound:
            return
        if self._is_hidden_tools_hotkey(getattr(event, 'key', '')):
            self._toggle_hidden_tools()

    def _on_hidden_tools_hotkey(self, event=None):
        """Tk-обработчик Ctrl+Alt+Shift+Home: показать/скрыть инструменты."""
        self._toggle_hidden_tools()
        return 'break'

    def _toggle_hidden_tools(self):
        """Переключить видимость скрытых инструментов."""
        self._set_tools_visible(not self._tools_visible)

    def _set_tools_visible(self, visible):
        """Показать/скрыть кнопки Огиб., Кепстр, Заключение и прогноз."""
        visible = bool(visible)
        self._tools_visible = visible
        for btn in self._hidden_tool_buttons:
            try:
                btn.ax.set_visible(visible)
            except Exception:
                pass
        try:
            self.fig.canvas.draw_idle()
        except Exception:
            pass
        print(f'Инструменты: {"показаны" if visible else "скрыты"}')

    def _rebuild_freq_checks(self):
        """Чекбоксы семейств частот текущего датчика (правая панель, 2D)."""
        for ax in self.freq_check_axes:
            try:
                ax.remove()
            except Exception:
                pass
        self.freq_check_axes = []
        self.freq_check_widgets = []
        self._freq_label_family = {}
        if self.freq_checks_title is not None:
            try:
                self.freq_checks_title.remove()
            except Exception:
                pass
            self.freq_checks_title = None
        families = []
        for item in sensor_frequencies(self.current_sensor, SG3X_BASE_RPM):
            fam = item['family']
            if fam and fam not in families:
                families.append(fam)
        families.sort(key=lambda f: FAMILY_ORDER.index(f)
                      if f in FAMILY_ORDER else len(FAMILY_ORDER))
        if not families:
            return
        self.freq_checks_title = self.fig.text(0.72, 0.244, 'Частоты (2D):',
                                               fontsize=9, fontweight='bold', va='top',
                                               color=UI['accent'])
        half = (len(families) + 1) // 2
        cols = [families[:half], families[half:]]
        rows = max(len(c) for c in cols)
        # Крупные маркеры (как в списке архивов) требуют больше места по
        # высоте: шаг строки ~0.028 фигуры, потолок — до заголовка.
        height = min(0.082, 0.028 * rows + 0.004)
        rects = [[0.72, 0.148, 0.125, height], [0.85, 0.148, 0.125, height]]
        for fams, rect in zip(cols, rects):
            if not fams:
                continue
            ax = plt.axes(rect)
            ax.set_facecolor(UI['panel'])
            # Светло-серая рамка, как у поля списка архивов (не чёрная)
            for spine in ax.spines.values():
                spine.set_color(UI['border'])
                spine.set_linewidth(0.8)
            labels = [FAMILY_LABELS.get(f, f) for f in fams]
            actives = [self.freq_family_state.get(f, True) for f in fams]
            chk = CheckButtons(
                ax, labels, actives,
                label_props={'fontsize': [FREQ_CHECK_FONT_SIZE],
                             'color': [UI['fg']]},
                frame_props={'s': FREQ_CHECK_MARKER_SIZE,
                             'linewidth': FREQ_CHECK_FRAME_LINE_WIDTH,
                             'edgecolor': UI['muted']},
                check_props={'s': FREQ_CHECK_MARKER_SIZE,
                             'linewidth': FREQ_CHECK_CHECK_LINE_WIDTH,
                             'facecolor': UI['btn_on']},
            )
            for lbl in chk.labels:
                lbl.set_fontsize(FREQ_CHECK_FONT_SIZE)
                lbl.set_color(UI['fg'])
            for fam, lbl in zip(fams, labels):
                self._freq_label_family[lbl] = fam
            chk.on_clicked(self._freq_family_click)
            self.freq_check_axes.append(ax)
            self.freq_check_widgets.append(chk)
        self._update_freq_checks_visibility()

    def _freq_family_click(self, label):
        """Вкл/выкл семейство частот по чекбоксу и перерисовать 2D-спектр."""
        fam = self._freq_label_family.get(label)
        if not fam:
            return
        self.freq_family_state[fam] = not self.freq_family_state.get(fam, True)
        state = 'ON' if self.freq_family_state[fam] else 'OFF'
        print(f'Частоты {label}: {state}')
        if self._has_data and self.show_char_freqs and self.analysis_mode == '2D':
            self._draw_lines()
            self._setup_axes()
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()

    def _update_freq_checks_visibility(self):
        """Чекбоксы семейств видны только в 2D вне огибающей и кепстра."""
        visible = (self.analysis_mode == '2D'
                   and not self.show_envelope and not self.show_cepstrum)
        for ax in self.freq_check_axes:
            ax.set_visible(visible)
        # Оси CheckButtons иногда продолжают рисовать маркеры/подписи,
        # если их просто скрыть: дополнительно гасим сами artists.
        # Маркеры в matplotlib 3.11 — PathCollection (scatter), не список.
        def _artists(obj):
            if obj is None:
                return []
            if hasattr(obj, 'set_visible'):
                return [obj]
            try:
                return list(obj)
            except TypeError:
                return []

        for chk in self.freq_check_widgets:
            labels = list(getattr(chk, 'labels', []) or [])
            frames = _artists(getattr(chk, '_frames', None))
            marks = _artists(getattr(chk, '_buttons', None)
                             or getattr(chk, '_checks', None))
            if not visible:
                for artist in labels + frames + marks:
                    try:
                        artist.set_visible(False)
                    except Exception:
                        pass
                continue
            # При показе галочки снова рисует сам CheckButtons (их состояние
            # хранится в цветах PathCollection), поэтому коллекцию маркеров
            # просто включаем, а не трогаем по индексам.
            for artist in labels + frames + marks:
                try:
                    artist.set_visible(True)
                except Exception:
                    pass
        if self.freq_checks_title is not None:
            self.freq_checks_title.set_visible(visible)
        # Когда чекбоксы частот скрыты (3D, огибающая, кепстр), легенде
        # доступна вся высота панели до индикатора ISO — крупный шрифт.
        if self.legend_ax is not None:
            height = 0.11 if visible else 0.14
            self.legend_ax.set_position([0.72, 0.035, 0.26, height])

    def _update_channel_buttons(self):
        """Подсветить активный канал."""
        for mode, btn in self.channel_buttons.items():
            active = (mode == self.channel_mode)
            col = UI['btn_on'] if active else UI['btn_ghost']
            hover = UI['btn_on_hover'] if active else UI['btn_ghost_hover']
            btn.color = col
            btn.hovercolor = hover
            btn.ax.patch.set_facecolor(col)
            btn.label.set_color('white' if active else UI['fg'])

    def _current_fs(self):
        """Fs текущего загруженного канала (None — данных нет)."""
        label = next(iter(self.spectra_data), None)
        values_fs = self.raw_values.get(label) if label else None
        return float(values_fs[1]) if values_fs else None

    def _update_pwm_note(self):
        """Строка наблюдаемости ШИМ 2–4 кГц (только датчики генератора)."""
        if self.pwm_note is None:
            return
        if self.current_sensor not in (6, 7, 8):
            self.pwm_note.set_text('')
            return
        fs = self._current_fs()
        if fs is None:
            self.pwm_note.set_text('ШИМ 2–4 кГц: нет данных')
            self.pwm_note.set_color(UI['dim'])
            return
        try:
            config = self._frequency_model().config
        except Exception:
            config = None
        result = pwm_observability(fs, config)
        low, high = result.band_hz
        if result.observable:
            text = f'ШИМ {low / 1000:g}–{high / 1000:g} кГц: видна целиком'
            color = STATUS_COLORS['ok']
        elif result.overlap_fraction > 0:
            text = (f'ШИМ {low / 1000:g}–{high / 1000:g} кГц: частично '
                    f'{result.overlap_fraction * 100:.0f} % (Nyq {result.nyquist_hz / 1000:g} кГц)')
            color = STATUS_COLORS['warn']
        else:
            text = (f'ШИМ {low / 1000:g}–{high / 1000:g} кГц: не видна '
                    f'(Nyq {result.nyquist_hz / 1000:g} кГц)')
            color = STATUS_COLORS['err']
        self.pwm_note.set_text(text)
        self.pwm_note.set_color(color)

    def _channel_click(self, mode):
        """Переключить канал отображения: HIGH / FILTER / BOTH."""
        if self.is_loading:
            return
        if mode == self.channel_mode:
            return
        self.channel_mode = mode
        self._update_channel_buttons()
        self.archive_iso = {}
        print(f'Канал: {mode}')
        if not self._has_data:
            self.fig.canvas.draw_idle()
            return
        if self.load_spectra(self.current_sensor, mode):
            if self.show_envelope and not self._compute_envelope():
                self._set_envelope_off()
            if self.show_cepstrum and not self._compute_cepstrum():
                self._set_cepstrum_off()
            self._redraw_current()
        else:
            self._show_sensor_missing(self.current_sensor)
        self._update_pwm_note()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _redraw_current(self):
        """Перерисовать график с текущим заголовком (канал/датчик/режим)."""
        n = len(self.spectra_data)
        if self.analysis_mode == '2D':
            title = f'Sensor {self.current_sensor} · {self._channel_label()} — 2D, {n} record'
            if self.show_envelope and self.envelope_band:
                lo, hi = self.envelope_band
                title = (f'Sensor {self.current_sensor} · {self._channel_label()} — '
                         f'огибающая {lo / 1000:g}–{hi / 1000:g} кГц, 0–{ENVELOPE_X_MAX_HZ:g} Гц')
            elif self.show_cepstrum and self.cepstrum_data:
                title = (f'Sensor {self.current_sensor} · {self._channel_label()} — '
                         f'кепстр, 0–{CEPSTRUM_X_MAX_MS:g} мс')
        else:
            title = f'Sensor {self.current_sensor} · {self._channel_label()} — {n} records'
            missing = len(self._ordered_record_labels()) - n
            if missing > 0:
                title += f' · нет данных: {missing}'
        self.plot_cascade(title)

    def _scroll_archives(self, delta):
        """Прокрутка списка архивов (окно ARCHIVE_ROWS строк)."""
        if self.is_loading or not self.archives:
            return
        max_offset = max(0, len(self.archives) - ARCHIVE_ROWS)
        self.archive_scroll = min(max(0, self.archive_scroll + delta), max_offset)
        self._update_checkboxes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _on_archive_scroll(self, event):
        """Прокрутка списка архивов колесом мыши над его областью."""
        if self.is_loading or not self.archives:
            return
        if event.inaxes not in (self.check_axes, self.scroll_ax):
            return
        if event.button == 'up':
            self._scroll_archives(-1)
        elif event.button == 'down':
            self._scroll_archives(1)

    def _sort_click(self, event):
        """Переключить сортировку списка архивов: дата ⇄ зона."""
        if self.is_loading:
            return
        self.archive_sort = 'zone' if self.archive_sort == 'date' else 'date'
        self.sort_btn.label.set_text('зона' if self.archive_sort == 'zone' else 'дата')
        self.archive_scroll = 0
        self._update_checkboxes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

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
        """Запомнить папку выбора архивов между запусками (не затирая прочие ключи)."""
        try:
            data = {}
            if SETTINGS_PATH.exists():
                try:
                    loaded = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
                    if isinstance(loaded, dict):
                        data = loaded
                except Exception:
                    data = {}
            data['last_dir'] = str(directory)
            SETTINGS_PATH.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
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

    def _apply_archive_limit(self, file_paths):
        """Ограничить число архивов за один разбор (буфер и время)."""
        paths = list(file_paths)
        if ARCHIVE_LIMIT and len(paths) > ARCHIVE_LIMIT:
            print(f'Лимит архивов: {ARCHIVE_LIMIT} — отброшено {len(paths) - ARCHIVE_LIMIT}')
            paths = paths[:ARCHIVE_LIMIT]
        return paths

    def _start_parsing(self, file_paths):
        """Запустить разбор архивов в фоновом потоке."""
        file_paths = self._apply_archive_limit(file_paths)
        self.is_loading = True
        self.spectrum_cache = {}
        self.archives = []
        self.selected_indices = set()
        self.archive_iso = {}
        self._parse_total = len(file_paths)
        self._parse_done = 0
        self._parse_results = []
        self._parse_finished = False
        self._parse_cancel = False
        self._progress_queue = queue.Queue()
        self._progress_log = []
        self._progress_done = 0
        self._set_ui_blocked(True)
        self._show_progress(len(file_paths))
        self._update_checkboxes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        thread = threading.Thread(target=self._parse_worker, args=(file_paths,), daemon=True)
        thread.start()
        self._poll_parsing()

    def _iter_buttons(self):
        """Все кнопки главного окна (для блокировки на время разбора)."""
        buttons = list(self.buttons) + list(self.band_buttons) + list(self.peak_buttons)
        buttons += list(getattr(self, 'channel_buttons', {}).values())
        for name in ('select_btn', 'retrospective_btn', 'monitor_btn',
                     'mode_2d_btn', 'mode_3d_btn',
                     'clear_btn', 'process_btn', 'conclusion_btn', 'help_btn',
                     'y_btn', 'db_btn', 'freq_btn', 'sort_btn',
                     'env_btn', 'cep_btn'):
            btn = getattr(self, name, None)
            if btn is not None:
                buttons.append(btn)
        return buttons

    def _set_ui_blocked(self, blocked):
        """Погасить и отключить кнопки главного окна на время разбора."""
        for btn in self._iter_buttons():
            try:
                btn.eventson = not blocked
                btn.ax.patch.set_alpha(0.35 if blocked else 1.0)
                btn.label.set_alpha(0.35 if blocked else 1.0)
            except Exception:
                pass

    def _progress_master(self):
        """Tk-окно главного приложения (None в безголовом режиме Agg)."""
        try:
            widget = self.fig.canvas.get_tk_widget()
            return widget.winfo_toplevel()
        except Exception:
            return None

    def _show_progress(self, total):
        """Открыть окно прогресса разбора архивов."""
        total = max(1, int(total))
        self._progress_total = total
        self._progress_done = 0
        self._progress_log = []
        if self._progress_window is not None:
            try:
                self._progress_window.close()
            except Exception:
                pass
            self._progress_window = None
        master = self._progress_master()
        if master is None:
            return
        try:
            self._progress_window = ParseProgressWindow(
                master, on_cancel=self._cancel_parsing,
            )
            self._progress_window.set_total(total)
        except Exception as e:
            print(f'Progress window error: {e}')
            self._progress_window = None

    def _hide_progress(self):
        """Закрыть окно прогресса разбора архивов."""
        if self._progress_window is not None:
            try:
                self._progress_window.close()
            except Exception:
                pass
            self._progress_window = None

    def _update_progress(self, done, total):
        """Обновить полосу и счётчик «N из M (P%)» в окне прогресса."""
        total = max(1, int(total))
        done = max(0, min(int(done), total))
        self._progress_total = total
        self._progress_done = done
        if self._progress_window is not None:
            try:
                self._progress_window.update_progress(done, total)
            except Exception:
                pass

    def _emit_progress(self, kind, *payload):
        """Положить событие прогресса в очередь (вызывается из воркера)."""
        self._progress_queue.put((kind,) + payload)

    def _drain_progress_events(self):
        """Забрать события воркера в главном потоке и обновить окно/журнал."""
        while True:
            try:
                event = self._progress_queue.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == 'log':
                text = event[1]
                tag = event[2] if len(event) > 2 else None
                self._progress_log.append(text)
                if self._progress_window is not None:
                    try:
                        self._progress_window.log(text, tag)
                    except Exception:
                        pass
            elif kind == 'progress' and len(event) >= 2:
                self._progress_done = int(event[1])

    def _cancel_parsing(self, event=None):
        """Отмена разбора: список остаётся пустым, выбор архивов доступен заново."""
        if self._parse_finished:
            return
        self._parse_cancel = True
        if self._progress_window is not None:
            try:
                self._progress_window.mark_cancelled()
            except Exception:
                pass

    @staticmethod
    def _legacy_parser_first():
        """True, если задан аварийный возврат на старый парсер (env)."""
        return os.environ.get(LEGACY_PARSER_ENV, '').strip().lower() in (
            '1', 'true', 'yes', 'on')

    @staticmethod
    def _legacy_parse(fp):
        """Старый путь разбора: ``MultiSensorRD2Parser`` (ZIP/.rd2)."""
        try:
            parser = MultiSensorRD2Parser(fp)
            if parser.parse():
                return [parser]
        except Exception as exc:
            print(f'  Legacy parser error: {exc}')
        return []

    @staticmethod
    def _read_m0(fp):
        """Прочитать архив через M0 ``ArchiveReader`` + адаптер к API UI."""
        from kubatron.parsers.archive_reader import ArchiveReader
        from parsers.archive_adapter import adapt_archive_result

        try:
            result = ArchiveReader().read(fp)
        except Exception as exc:
            print(f'  M0 reader error: {exc}')
            return [], None
        records = adapt_archive_result(result) if result is not None else []
        return records, result

    @staticmethod
    def _read_records(fp):
        """Прочитать архив: M0 ``ArchiveReader`` первым, старый парсер — fallback.

        Возвращает ``(records, legacy, archive_result)``: список объектов с
        API ``get_sensor_data``/``get_turbine_metrics`` (адаптеры M0 или
        ``MultiSensorRD2Parser``), флаг использования старого парсера и
        ``ArchiveResult`` (``None``, если M0 не вызывался).

        Порядок можно развернуть переменной окружения
        ``KUBATRON_LEGACY_PARSER=1`` — аварийный возврат на старый парсер
        без правок кода.
        """
        cls = CascadeSpectrumViewer
        if cls._legacy_parser_first():
            legacy = cls._legacy_parse(fp)
            if legacy:
                return legacy, True, None
            records, result = cls._read_m0(fp)
            return records, False, result

        records, result = cls._read_m0(fp)
        if records:
            return records, False, result
        # M0 не прочитал (нестандартная раскладка/старый формат) — fallback
        legacy = cls._legacy_parse(fp)
        if legacy:
            return legacy, True, result
        return [], False, result

    @staticmethod
    def _archive_db_key(archive, parser):
        """Ключ сверки с БД ``(WTG, № записи, дата ISO)`` или ``None``."""
        try:
            from kubatron.monitor import normalize_wtg_id, parse_recorded_at
            from kubatron.store import record_metadata

            meta = record_metadata(parser, archive)
            if (not meta.get('wtg_id') or not meta.get('record_number')
                    or not meta.get('recorded_at')):
                return None
            wtg = normalize_wtg_id(meta['wtg_id'])
            dt = parse_recorded_at(meta['recorded_at'])
            if not wtg or dt is None:
                return None
            return wtg, str(meta['record_number']).lstrip('#'), dt.date().isoformat()
        except Exception:
            return None

    def _parse_worker(self, file_paths):
        """Фоновый разбор ZIP-архивов (без обращения к UI).

        Всё, что должно попасть в окно прогресса, кладётся в очередь
        ``_progress_queue``; главный поток забирает события в ``_poll_parsing``.
        На весь пакет открывается один ``Store`` и одно соединение SQLite;
        запись в БД идёт пакетными коммитами (раз в ``_PARSE_COMMIT_BATCH``
        записей, ошибка одной записи откатывается до savepoint); sha256
        файла считается один раз и не считается вовсе, если запись с таким
        ключом уже есть в БД.
        """
        results = []
        total = len(file_paths)
        store = None
        conn = None
        sha256 = None
        known_keys = set()
        pending = 0
        quality_checker = None
        try:
            from kubatron.store import Store, file_sha256
            from kubatron.monitor.scanner import existing_record_keys
            sha256 = file_sha256
            store = Store.open()
            conn = store.connect()
            try:
                known_keys, _paths = existing_record_keys(store, conn=conn)
            except Exception:
                known_keys = set()
        except Exception:
            store = None
            conn = None
        try:
            for i, fp in enumerate(file_paths, 1):
                if self._parse_cancel:
                    break
                name = Path(fp).name
                file_hash = None
                hash_ready = False
                hash_used = False
                try:
                    # M9: единый путь M0 ArchiveReader первым, старый
                    # MultiSensorRD2Parser — fallback (KUBATRON_LEGACY_PARSER=1
                    # разворачивает порядок).
                    parsers, legacy, archive_result = self._read_records(fp)
                    if parsers:
                        try:
                            from kubatron.parsers.archive_reader import (
                                detect_archive_format,
                            )
                            if detect_archive_format(fp) in ('rwd', 'mixed'):
                                self._emit_progress('log', f'RWD → {name}', 'rwd')
                        except Exception:
                            pass
                    if not parsers:
                        status = getattr(
                            getattr(archive_result, 'status', None), 'value', '')
                        reason = ('архив повреждён (CRC/структура)'
                                  if status == 'ARCHIVE_CORRUPTED'
                                  else 'формат не распознан')
                        self._emit_progress(
                            'log', f'✗ {name}: {reason}', 'error')
                        print(f'  Error parsing {fp}: {reason}')
                    for parser in parsers:
                        archive = self._build_archive(fp, parser)
                        if archive:
                            # M1: QualityReport считается в фоновом потоке,
                            # UI только показывает готовую сводку.
                            if not legacy and hasattr(parser, 'check_quality'):
                                try:
                                    if quality_checker is None:
                                        from kubatron.quality import QualityChecker
                                        quality_checker = QualityChecker()
                                    archive['quality'] = parser.check_quality(
                                        quality_checker)
                                except Exception as exc:
                                    print(f'  Quality error: {exc}')
                            results.append(archive)
                            self._emit_progress(
                                'log',
                                f"✓ {archive['label']} ({archive['time']})",
                                'ok',
                            )
                            print(f"  Parsed: {archive['label']} ({archive['time']})")
                            if not self._parse_cancel:
                                record_key = self._archive_db_key(archive, parser)
                                if not hash_ready:
                                    if (record_key is not None
                                            and record_key in known_keys):
                                        # запись уже в БД — sha256 не нужен
                                        file_hash = ''
                                    elif sha256 is not None:
                                        try:
                                            file_hash = sha256(fp)
                                        except Exception:
                                            file_hash = None
                                    hash_ready = True
                                # хэш файла — только первой записи из него
                                record_hash = '' if hash_used else file_hash
                                hash_used = True
                                report = self._store_archive(
                                    archive, store=store, conn=conn,
                                    file_hash=record_hash,
                                    commit=conn is None)
                                if (report and report.get('inserted')
                                        and record_key is not None):
                                    known_keys.add(record_key)
                                pending += 1
                                if conn is not None and pending >= _PARSE_COMMIT_BATCH:
                                    conn.commit()
                                    pending = 0
                                text = self._store_report_text(report)
                                if text:
                                    tag = ('error' if report and report.get('error')
                                           else 'sqlite')
                                    self._emit_progress('log', text, tag)
                except Exception as e:
                    self._emit_progress('log', f'✗ {name}: {e}', 'error')
                    print(f'  Error parsing {fp}: {e}')
                self._parse_done = i
                self._emit_progress('progress', i, total)
        finally:
            if conn is not None:
                try:
                    if pending:
                        conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                try:
                    conn.close()
                except Exception:
                    pass
            self._parse_results = results
            self._parse_finished = True

    def _build_archive(self, fp, parser):
        """Собрать словарь архива из разобранного парсера.

        Метаданные берутся из шапки записи (M0 ``RecordData`` / старый
        парсер); имя файла ``SMP_YYYYMMDD_NNNNN`` и время изменения файла —
        только fallback, если в шапке данных нет.
        """
        from kubatron.parsers.header_parser import parse_datetime

        fname = Path(fp).name
        m = re.search(r'SMP_(\d{8})_(\d+)', fname)
        metrics = parser.get_turbine_metrics()
        raw_meta = getattr(parser, 'turbine_metadata', {}) or {}
        record_num = str(raw_meta.get('record_number') or '').strip()
        if not record_num or record_num == '------':
            record_num = m.group(2) if m else '------'

        record_datetime = (metrics.get('record_datetime')
                           or raw_meta.get('record_datetime'))
        dt = parse_datetime(record_datetime)
        if dt is None and m:
            try:
                dt = datetime.strptime(m.group(1), '%Y%m%d')
            except ValueError:
                dt = None
        if dt is None:
            try:
                dt = datetime.fromtimestamp(Path(fp).stat().st_mtime)
            except OSError:
                dt = datetime(1970, 1, 1)
        date_formatted = dt.strftime('%d.%m.%Y')
        wtg = metrics.get('wtg_id', 'WTG??')
        gen_speed = metrics.get('generator_speed_rpm', 0)
        active_power = metrics.get('power_kw', 0)
        time_str = self._extract_time_str(record_datetime)
        label = f"{date_formatted} ({wtg}) {int(gen_speed)}rpm/{int(active_power)}kW #{record_num}"
        return {
            'label': label, 'wtg': wtg, 'date': date_formatted,
            'time': time_str,
            'record_num': record_num,
            'generator_speed': gen_speed,
            'active_power': active_power,
            'path': fp, 'parsed': parser,
            'quality': None,
        }

    def _poll_parsing(self):
        """Опрос прогресса фонового парсинга (главный поток)."""
        def poll():
            self._drain_progress_events()
            total = self._parse_total or 1
            done = min(self._parse_done, total)
            self._update_progress(done, total)
            if not self._parse_finished:
                return True
            self._drain_progress_events()
            # Финализация в главном потоке: чек-боксы и разблокировка UI
            canceled = self._parse_cancel
            self.archives = [] if canceled else self._parse_results
            self._hide_progress()
            self.is_loading = False
            self._set_ui_blocked(False)
            self._update_checkboxes()
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()
            if canceled:
                print('Разбор архивов отменён')
            else:
                print(f'Parsed {len(self.archives)} archives')
            return False
        timer = self.fig.canvas.new_timer(interval=150)
        timer.add_callback(poll)
        timer.start()
        self._parse_timer = timer

    def _sorted_archives(self):
        """Архивы в порядке отображения: дата или зона ISO."""
        if self.archive_sort == 'zone':
            def zone_key(arch):
                info = self._iso_for(arch['label'])
                # Записи без данных датчика — в конец списка
                level = info[0] if info is not None else -1.0
                return (-level, arch['label'])
            return sorted(self.archives, key=zone_key)
        return list(self.archives)

    def _archive_display_label(self, arch):
        """Метка архива с бейджем зоны и уровнем ISO (по HIGH)."""
        info = self._iso_for(arch['label'])
        if info is None and self._sensor_zone(arch, self.current_sensor) is not None:
            info = self.archive_iso.get((arch['label'], self.current_sensor))
        if info is None:
            return f'{arch["label"]} · нет данных'
        level, zone = info
        return f'{arch["label"]} · {zone} {level:.1f} мм/с'

    def _archive_row_label(self, arch):
        """Метка строки: дата, время, WTG, режим (номер — отдельной колонкой)."""
        label = arch.get('label', '')
        record_num = str(arch.get('record_num') or '')
        if record_num and label.endswith(f'#{record_num}'):
            label = label[:-len(record_num) - 1].rstrip()
        time_str = arch.get('time') or ''
        if time_str and len(label) > 10 and label[2] == '.' and label[5] == '.':
            return f'{label[:10]} {time_str}{label[10:]}'
        return label

    def _archive_list_label(self, arch):
        """Короткая метка строки списка (без rpm/kW) под крупный шрифт."""
        label = self._archive_row_label(arch)
        return re.sub(r'\s+\d+rpm/\d+kW$', '', label)

    def _archives_header_text(self, total):
        """Заголовок списка: «Архивов: N» либо «Архивы [limit: M]: N»."""
        if ARCHIVE_LIMIT:
            return f'Архивы [limit: {ARCHIVE_LIMIT}]: {total}'
        return f'Архивов: {total}'

    # ─── КАЧЕСТВО ДАННЫХ (M1) В СПИСКЕ АРХИВОВ ───

    @staticmethod
    def _quality_info(arch):
        """Сводка M1 по архиву или ``None``.

        Возвращает словарь ``severity`` (WARNING/BLOCK/INFO/None), ``codes``
        (сработавшие гейты), ``mode`` (режим работы M4) и ``blocked``
        (запрещённые методы).
        """
        report = arch.get('quality') if isinstance(arch, dict) else None
        if report is None:
            return None
        try:
            fired = list(report.fired()) if hasattr(report, 'fired') else []
        except Exception:
            fired = []
        severity = None
        codes = []
        for gate in fired:
            sev = getattr(gate, 'severity', None)
            if severity is None or (getattr(sev, 'rank', 0) or 0) > (
                    getattr(severity, 'rank', 0) or 0):
                severity = sev
            code = getattr(gate, 'code', None)
            value = getattr(code, 'value', str(code))
            if value not in codes:
                codes.append(value)
        blocked = sorted({
            getattr(method, 'value', str(method))
            for method in (getattr(report, 'blocked_methods', {}) or {})
        })
        return {
            'severity': (getattr(severity, 'value', None)
                         if severity is not None else None),
            'codes': codes,
            'mode': str(getattr(report, 'operating_mode', '') or ''),
            'blocked': blocked,
        }

    @staticmethod
    def _quality_marker(arch):
        """Маркер строки списка: ``'⚠'`` при WARNING/BLOCK, иначе ``''``."""
        info = CascadeSpectrumViewer._quality_info(arch)
        if info and info['severity'] in QUALITY_SEVERITY_COLORS:
            return '⚠'
        return ''

    @staticmethod
    def _quality_note_text(arch):
        """Строка «Качество: …» для выбранной записи (или ``''``).

        Две строки: уровень/режим/гейты (до 2 + ``+N``) и запрещённые
        методы (до 3 + ``+N``) — чтобы длинный список влезал в правую панель.
        """
        info = CascadeSpectrumViewer._quality_info(arch)
        if not info:
            return ''
        parts = [f"Качество: {info['severity'] or 'OK'}"]
        if info['mode']:
            parts.append(f"режим {info['mode']}")
        if info['codes']:
            shown = ', '.join(info['codes'][:2])
            if len(info['codes']) > 2:
                shown += f' +{len(info["codes"]) - 2}'
            parts.append(f'гейты: {shown}')
        lines = [' · '.join(parts)]
        if info['blocked']:
            shown = ', '.join(info['blocked'][:3])
            if len(info['blocked']) > 3:
                shown += f' +{len(info["blocked"]) - 3}'
            lines.append('запрещено: ' + shown)
        return '\n'.join(lines)

    def _update_quality_note(self):
        """Обновить строку качества по первой выбранной записи."""
        if self.quality_note is None:
            return
        text = ''
        for idx in sorted(self.selected_indices):
            if 0 <= idx < len(self.archives):
                text = self._quality_note_text(self.archives[idx])
                if text:
                    break
        self.quality_note.set_text(text)

    def _selected_labels(self):
        """Метки выбранных архивов (для подсветки строк)."""
        return {self.archives[i]['label'] for i in self.selected_indices
                if 0 <= i < len(self.archives)}

    def _refresh_row_highlights(self):
        """Бледная подсветка выбранных строк списка."""
        for rect in self._row_highlights:
            try:
                rect.remove()
            except Exception:
                pass
        self._row_highlights = []
        selected = self._selected_labels()
        step = self._row_step
        for label, y in self._row_ys.items():
            if label not in selected:
                continue
            rect = Rectangle((0.0, y - step / 2.0), 1.0, step,
                             transform=self.check_axes.transAxes,
                             facecolor=UI['selected'], edgecolor='none',
                             zorder=0.5, clip_on=True)
            self.check_axes.add_patch(rect)
            self._row_highlights.append(rect)

    def _on_archive_hover(self, event):
        """Подсветка строки под курсором: видно, куда нажимаешь."""
        if event.inaxes is not self.check_axes or not self._row_ys:
            if self._hover_rect is not None:
                self._hover_rect.set_visible(False)
                self._hover_label = None
                self.fig.canvas.draw_idle()
            return
        y = event.ydata
        if y is None:
            return
        step = self._row_step
        label = None
        row_y = 0.0
        for candidate, candidate_y in self._row_ys.items():
            if abs(y - candidate_y) <= step / 2.0:
                label, row_y = candidate, candidate_y
                break
        if label is None:
            if self._hover_rect is not None:
                self._hover_rect.set_visible(False)
                self._hover_label = None
                self.fig.canvas.draw_idle()
            return
        if label == self._hover_label:
            return
        self._hover_label = label
        if self._hover_rect is None:
            self._hover_rect = Rectangle((0.0, row_y - step / 2.0), 1.0, step,
                                         transform=self.check_axes.transAxes,
                                         facecolor=UI['row_hover'], edgecolor='none',
                                         zorder=0.4, clip_on=True)
            self.check_axes.add_patch(self._hover_rect)
        else:
            self._hover_rect.set_visible(True)
            self._hover_rect.set_y(row_y - step / 2.0)
            self._hover_rect.set_height(step)
        self.fig.canvas.draw_idle()

    # ─── СКРОЛЛ-ЛЕНТА СПИСКА ───

    def _scroll_axes_metrics(self):
        """Пиксельная геометрия желоба скроллбара списка архивов."""
        try:
            rect = self.scroll_ax.get_position()
            fig_w = max(1.0, self.fig.get_figwidth() * self.fig.dpi)
            fig_h = max(1.0, self.fig.get_figheight() * self.fig.dpi)
            w_px = max(1.0, rect.width * fig_w)
            h_px = max(1.0, rect.height * fig_h)
        except Exception:
            w_px, h_px = 12.8, 263.0
        return w_px, h_px

    def _draw_archive_scrollbar(self):
        """Нарисовать скроллбар списка: стрелки ▲/▼ и ползунок-«пилюля»."""
        if self.scroll_ax is None or self.scroll_thumb_pill is None:
            return
        w_px, h_px = self._scroll_axes_metrics()
        half_w = min(0.45, 4.0 / w_px)
        arrow_color = (SCROLL_ARROW_HOVER if self._scroll_hover
                       else SCROLL_ARROW)
        if not self._scroll_scrollable:
            arrow_color = SCROLL_ARROW_DIM
        # ▲ вверху, ▼ внизу — как в журнале окна прогресса
        up_y_base = 1.0 - (SCROLL_ARROW_H - 3) / h_px
        up_y_apex = 1.0 - 2.0 / h_px
        down_y_base = (SCROLL_ARROW_H - 3) / h_px
        down_y_apex = 2.0 / h_px
        if self.scroll_arrow_up is not None:
            self.scroll_arrow_up.set_xy([
                [0.5 - half_w, up_y_base], [0.5 + half_w, up_y_base],
                [0.5, up_y_apex]])
            self.scroll_arrow_up.set_facecolor(arrow_color)
            self.scroll_arrow_up.set_visible(True)
        if self.scroll_arrow_down is not None:
            self.scroll_arrow_down.set_xy([
                [0.5 - half_w, down_y_base], [0.5 + half_w, down_y_base],
                [0.5, down_y_apex]])
            self.scroll_arrow_down.set_facecolor(arrow_color)
            self.scroll_arrow_down.set_visible(True)
        if not self._scroll_scrollable:
            self.scroll_thumb_pill.set_visible(False)
            return
        top = (SCROLL_ARROW_H + 1) / h_px
        track_h = max(1.0 / h_px, 1.0 - 2.0 * top)
        first, last = self._scroll_thumb_range
        y_top = (1.0 - top) - first * track_h
        y_bottom = (1.0 - top) - last * track_h
        min_h = (SCROLL_THUMB_W + 4.0) / h_px
        if y_top - y_bottom < min_h:
            y_top = min(1.0 - top, y_bottom + min_h)
            y_bottom = max(top, y_top - min_h)
        lw_pt = SCROLL_THUMB_W * 72.0 / max(1.0, self.fig.dpi)
        radius = (SCROLL_THUMB_W / 2.0) / h_px
        self.scroll_thumb_pill.set_linewidth(lw_pt)
        self.scroll_thumb_pill.set_color(
            SCROLL_THUMB_HOVER if self._scroll_hover else SCROLL_THUMB)
        self.scroll_thumb_pill.set_data([0.5, 0.5],
                                        [y_bottom + radius, y_top - radius])
        self.scroll_thumb_pill.set_visible(True)

    def _update_scrollbar(self, total, visible):
        """Обновить скроллбар списка: стрелки и ползунок пропорционально окну."""
        if self.scroll_ax is None:
            return
        self._scroll_scrollable = bool(total > visible and total > 0)
        if not self._scroll_scrollable:
            self.scroll_ax.set_visible(False)
            self.scroll_thumb.set_visible(False)
            if self.scroll_thumb_pill is not None:
                self.scroll_thumb_pill.set_visible(False)
            return
        self.scroll_ax.set_visible(True)
        fraction = visible / float(total)
        offset = self.archive_scroll / float(total)
        # Геометрия ползунка в координатах осей (1/20 окна и т.п.)
        self.scroll_thumb.set_y(1.0 - offset - fraction)
        self.scroll_thumb.set_height(fraction)
        self.scroll_thumb.set_visible(False)
        self._scroll_thumb_range = (offset, min(1.0, offset + fraction))
        self._draw_archive_scrollbar()

    def _scroll_to_y(self, y):
        """Перейти к позиции списка по координате Y внутри ленты."""
        total = len(self.archives)
        visible = min(ARCHIVE_ROWS, total)
        max_offset = max(0, total - visible)
        if max_offset <= 0 or y is None:
            return
        _w_px, h_px = self._scroll_axes_metrics()
        top = (SCROLL_ARROW_H + 1) / h_px
        track_h = max(1e-6, 1.0 - 2.0 * top)
        fraction = ((1.0 - top) - float(y)) / track_h
        fraction = min(1.0, max(0.0, fraction))
        offset = int(round(fraction * total - visible / 2.0))
        offset = min(max(0, offset), max_offset)
        if offset != self.archive_scroll:
            self.archive_scroll = offset
            self._update_checkboxes()
            self.fig.canvas.draw_idle()
            self.fig.canvas.flush_events()

    def _on_scroll_press(self, event):
        if event.inaxes is not self.scroll_ax or not self.archives:
            return
        if getattr(event, 'button', 1) != 1:
            return
        if not self._scroll_scrollable:
            return
        _w_px, h_px = self._scroll_axes_metrics()
        y = getattr(event, 'ydata', None)
        if y is not None:
            arrow_zone = SCROLL_ARROW_H / h_px
            if y >= 1.0 - arrow_zone:
                self._scroll_archives(-1)
                return
            if y <= arrow_zone:
                self._scroll_archives(1)
                return
        self._scroll_drag = True
        self._scroll_to_y(y)

    def _on_scroll_motion(self, event):
        if self._scroll_drag:
            self._scroll_to_y(getattr(event, 'ydata', None))
            return
        hover = bool(self.scroll_ax is not None
                     and getattr(event, 'inaxes', None) is self.scroll_ax
                     and self.archives)
        if hover != self._scroll_hover:
            self._scroll_hover = hover
            self._draw_archive_scrollbar()
            self.fig.canvas.draw_idle()

    def _on_scroll_release(self, event):
        self._scroll_drag = False

    def _layout_archive_rows(self, window):
        """Строки списка: метка, 8 зон по датчикам, номер записи, мм/с."""
        count = len(window)
        if count == 0:
            return
        step = 1.0 / ARCHIVE_ROWS
        self._row_step = step
        ys = [1.0 - (index + 0.5) * step for index in range(count)]
        self._row_ys = {arch['label']: y for arch, y in zip(window, ys)}
        for label, y in zip(self.check_buttons.labels, ys):
            label.set_position((0.045, y))
            label.set_ha('left')
            label.set_va('center')
        offsets = np.column_stack([np.full(count, 0.018), ys])
        self.check_buttons._frames.set_offsets(offsets)
        # matplotlib 3.11 переименовал _checks -> _buttons
        checks = getattr(self.check_buttons, '_checks', None)
        if checks is None:
            checks = getattr(self.check_buttons, '_buttons', None)
        if checks is not None:
            checks.set_offsets(offsets)
        for arch, y in zip(window, ys):
            info = self._quality_info(arch)
            if info and info['severity'] in QUALITY_SEVERITY_COLORS:
                # Маркер между меткой записи (до ~0.40) и зонами (с 0.46)
                self.check_axes.text(
                    0.435, y, '⚠',
                    transform=self.check_axes.transAxes,
                    fontsize=8.5, fontweight='bold',
                    color=QUALITY_SEVERITY_COLORS[info['severity']],
                    ha='center', va='center', zorder=3)
            for sid in range(1, 9):
                zone = self._sensor_zone(arch, sid)
                x = 0.47 + (sid - 1) * 0.024
                self.check_axes.text(x, y, zone or '·',
                                     transform=self.check_axes.transAxes,
                                     fontsize=8.0, fontweight='bold',
                                     color=ZONE_COLORS.get(zone, UI['dim']),
                                     ha='center', va='center', zorder=3)
            record_num = str(arch.get('record_num') or '')
            if record_num:
                self.check_axes.text(0.665, y, f'#{record_num}',
                                     transform=self.check_axes.transAxes,
                                     fontsize=7.0, color=UI['muted'],
                                     ha='left', va='center', zorder=3)
            info = self._iso_for(arch['label'])
            if info is None:
                level_text, level_color = '—', UI['dim']
            else:
                level_text, level_color = f'{info[0]:.1f} мм/с', UI['fg']
            self.check_axes.text(0.945, y, level_text,
                                 transform=self.check_axes.transAxes,
                                 fontsize=7.0, color=level_color,
                                 ha='right', va='center', zorder=3)
        self._refresh_row_highlights()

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
        self._hover_rect = None
        self._hover_label = None
        self._row_highlights = []
        self._row_ys = {}
        self.check_axes.set_facecolor(UI['panel'])
        self.check_axes.set_xticks([])
        self.check_axes.set_yticks([])
        self.check_axes.set_xlim(0, 1)
        self.check_axes.set_ylim(0, 1)
        for spine in self.check_axes.spines.values():
            spine.set_color(UI['border'])
            spine.set_linewidth(0.8)
        if not self.archives:
            self.archives_header.set_text(self._archives_header_text(0))
            self.check_axes.text(0.5, 0.5, 'Нет данных', transform=self.check_axes.transAxes,
                                 fontsize=9, color=UI['dim'], ha='center', va='center')
            self._update_scrollbar(0, ARCHIVE_ROWS)
            self._update_process_btn()
            self._update_mode_btn()
            self._update_sensor_buttons()
            self._update_quality_note()
            self.fig.canvas.draw_idle()
            return
        ordered = self._sorted_archives()
        total = len(ordered)
        visible = min(ARCHIVE_ROWS, total)
        max_offset = max(0, total - visible)
        self.archive_scroll = min(max(0, self.archive_scroll), max_offset)
        window = ordered[self.archive_scroll:self.archive_scroll + visible]
        self.archives_header.set_text(self._archives_header_text(total))
        labels = [self._archive_list_label(a) for a in window]
        active = [a['label'] in self._selected_labels() for a in window]
        self.check_buttons = CheckButtons(
            self.check_axes, labels, active,
            label_props={'fontsize': [CHECKBOX_FONT_SIZE],
                         'color': [UI['fg']]},
            frame_props={'s': CHECKBOX_MARKER_SIZE,
                         'linewidth': CHECKBOX_FRAME_LINE_WIDTH,
                         'edgecolor': UI['muted']},
            check_props={'s': CHECKBOX_MARKER_SIZE,
                         'linewidth': CHECKBOX_CHECK_LINE_WIDTH,
                         'facecolor': UI['btn_on']},
        )
        self.check_buttons.on_clicked(self._on_checkbox_change)
        self._layout_archive_rows(window)
        self._update_scrollbar(total, visible)
        # Отображаемая метка -> исходная метка архива
        self._checkbox_labels = {disp: arch['label'] for disp, arch in zip(labels, window)}
        self._update_process_btn()
        self._update_mode_btn()
        self._update_sensor_buttons()
        self._update_quality_note()
        self.fig.canvas.draw_idle()

    def _on_checkbox_change(self, label):
        if self._in_callback or self.is_loading:
            return
        self._in_callback = True
        # Метка в чекбоксе содержит бейдж зоны — приводим к метке архива
        arch_label = getattr(self, '_checkbox_labels', {}).get(label, label)
        idx = None
        for i, a in enumerate(self.archives):
            if a['label'] == arch_label:
                idx = i
                break
        max_sel = 1 if self.analysis_mode == '2D' else 7
        if idx is not None:
            if idx in self.selected_indices:
                self.selected_indices.discard(idx)
            else:
                if len(self.selected_indices) >= max_sel:
                    # Откатить отметку: ищем позицию в текущем окне
                    for pos, lbl in enumerate(self.check_buttons.labels):
                        if lbl.get_text() == label:
                            self.check_buttons.set_active(pos)
                            break
                    print(f'Максимум {max_sel} архивов!')
                else:
                    self.selected_indices.add(idx)
        count = len(self.selected_indices)
        print(f'Выбрано: {count} архивов')
        self._refresh_row_highlights()
        if self.analysis_mode == '2D':
            # В 2D выбранная запись сразу строится, без кнопки «Обработать»
            if count == 1:
                self._load_selected()
            else:
                self._show_empty_state()
                self._update_sensor_buttons()
                self._update_quality_note()
        self._update_process_btn()
        self._update_mode_btn()
        self._update_sensor_buttons()
        self._update_quality_note()
        self.fig.canvas.draw_idle()
        self._in_callback = False

    def _update_process_btn(self):
        count = len(self.selected_indices)
        if self.analysis_mode == '2D':
            # В 2D график строится автоматически при выборе одной записи
            self.process_btn.eventson = False
            self.process_btn.color = UI['btn_disabled']
            self.process_btn.hovercolor = UI['btn_disabled_hover']
            self.process_btn.label.set_text('Обработать (не требуется в 2D)')
            self.process_btn.ax.patch.set_facecolor(self.process_btn.color)
            self.process_btn.label.set_color(UI['dim'])
            return
        self.process_btn.eventson = True
        pct = min(int(count / 4 * 100), 100)
        ready = 4 <= count <= 7
        if ready:
            self.process_btn.color = UI['btn_on']
            self.process_btn.hovercolor = UI['btn_on_hover']
            self.process_btn.label.set_text(f'Обработать ({pct}% ✓)')
        else:
            self.process_btn.color = UI['btn_disabled']
            self.process_btn.hovercolor = UI['btn_disabled_hover']
            self.process_btn.label.set_text(f'Обработать ({pct}%)')
        # Обновляем цвет фона кнопки
        self.process_btn.ax.patch.set_facecolor(self.process_btn.color)
        self.process_btn.label.set_color(UI['fg'] if not ready else 'white')

    def _update_mode_btn(self):
        """Подсветить активный режим и показать число выбранных записей."""
        count = len(self.selected_indices)
        for mode, btn, limit in (('2D', self.mode_2d_btn, 1),
                                 ('3D', self.mode_3d_btn, 7)):
            if btn is None:
                continue
            active = (self.analysis_mode == mode)
            col = UI['btn_on'] if active else UI['btn']
            btn.color = col
            btn.hovercolor = UI['btn_on_hover'] if active else UI['btn_hover']
            btn.ax.patch.set_facecolor(col)
            btn.label.set_color('white' if active else UI['fg'])
            btn.label.set_text(f'{mode} анализ ({count}/{limit})')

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
        """Совместимость: переключить режим анализа 2D ⇄ 3D."""
        target = '3D' if self.analysis_mode == '2D' else '2D'
        self._set_mode(target)

    def _apply_2d_defaults(self):
        """Стартовая конфигурация 2D: ось Y в мм/с, dB выкл., частоты (Hz) вкл."""
        self.y_mode = 'velocity'
        self.db_scale = False
        self.show_char_freqs = True
        if self.y_btn is not None:
            self.y_btn.label.set_text('мм/с')
            self.y_btn.label.set_fontsize(7)
        if self.db_btn is not None:
            self.db_btn.color = UI['btn']
            self.db_btn.hovercolor = UI['btn_hover']
            self.db_btn.ax.patch.set_facecolor(UI['btn'])
            self.db_btn.label.set_color(UI['fg'])
        if self.freq_btn is not None:
            self.freq_btn.color = UI['btn_on']
            self.freq_btn.hovercolor = UI['btn_on_hover']
            self.freq_btn.ax.patch.set_facecolor(UI['btn_on'])
            self.freq_btn.label.set_color('white')

    def _set_mode(self, target):
        """Включить режим 2D или 3D по нажатию кнопки режима."""
        if self.is_loading:
            return
        if target not in ('2D', '3D') or target == self.analysis_mode:
            return
        count = len(self.selected_indices)
        if target == '2D' and count != 1:
            print(f'Для 2D анализа выберите ровно 1 архив (выбрано: {count})')
            return
        self.analysis_mode = target
        if target == '3D':
            self._set_envelope_off()
            self._set_cepstrum_off()
        else:
            # При переходе в 2D первым открывается мм/с и Hz
            self._apply_2d_defaults()
        self._rebuild_axes(target)
        self._show_empty_state()
        if target == '2D' and count == 1:
            # В 2D график строится сразу после выбора одной записи
            self._load_selected()
        self._update_band_visibility()
        self._update_sensor_buttons()
        self._update_freq_checks_visibility()
        self._update_envelope_button()
        self._update_cepstrum_button()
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
        else:
            self.ax = self.fig.add_subplot(111, projection='3d')
        self._apply_layout()

    def _show_empty_state(self):
        """Сбросить график и показать инструкцию для текущего режима."""
        self._stop_animation()
        self._hide_cube_tooltip()
        self._line_meta = {}
        self._cube_proj_cache = None
        self._set_envelope_off()
        self._set_cepstrum_off()
        if self.legend:
            try:
                self.legend.remove()
            except Exception:
                pass
            self.legend = None
        self.ax.clear()
        self.spectra_data = {}
        self.spectra_high = {}
        self.spectra_alt = {}
        self.raw_values = {}
        self.record_times = {}
        self.iso_levels = {}
        self.archive_iso = {}
        self._has_data = False
        self.lines = []
        self.missing_lines = []
        self.peak_points = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.band_line_objects = [None, None, None]
        self._setup_empty_axes()
        self._update_legend()
        self._draw_iso_gauge()
        self._update_freq_checks_visibility()
        self.fig.suptitle('Выберите архивы для анализа',
                          fontsize=14, fontweight='bold', y=0.995,
                          color=UI['fg'])

    def _clear_archives(self, event):
        if self.is_loading: return
        self.archives = []
        self.selected_indices = set()
        self.record_times = {}
        self.spectrum_cache = {}
        self.use_archives = False
        self._has_data = False
        self.iso_levels = {}
        self.archive_iso = {}
        self.spectra_high = {}
        self.spectra_alt = {}
        self.raw_values = {}
        self.archive_scroll = 0
        self._update_checkboxes()
        self._update_legend()
        self._draw_iso_gauge()
        self.fig.canvas.draw_idle()
        print('Список архивов очищен')

    def _load_selected(self):
        """Загрузить спектры выбранных записей и построить график."""
        count = len(self.selected_indices)
        self.use_archives = True
        self._set_envelope_off()
        self._set_cepstrum_off()
        self._hf_cache.clear()
        if self.load_spectra(self.current_sensor, self.channel_mode):
            self._has_data = True
            self._redraw_current()
            print(f'Обработано {count} архивов')
        else:
            self._has_data = True
            self._show_sensor_missing(self.current_sensor)
            print(f'Датчик {self.current_sensor}: записей нет')
        self._update_sensor_buttons()
        self._update_quality_note()

    def _process_archives(self, event):
        if self.analysis_mode == '2D':
            # В 2D график строится автоматически при выборе одной записи
            return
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
        self.process_btn.color = '#EF6C00'
        self.process_btn.ax.patch.set_facecolor('#EF6C00')
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()
        print(f'Processing {count} archives...')
        self._load_selected()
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
        win.configure(bg=UI['bg'])
        text = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=('Consolas', 10),
                                        bg=UI['panel'], fg=UI['fg'],
                                        insertbackground=UI['fg'])
        text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        text.insert(tk.END, self._get_help_text())
        text.config(state=tk.DISABLED)
        win.mainloop()

    # ─── ЗАКЛЮЧЕНИЕ И МЕТОДЫ ───

    def _record_days(self, labels):
        """Дни от первой записи для тренда. None, если даты не разобрать."""
        dates = []
        for lbl in labels:
            m = re.match(r'^(\d{2})\.(\d{2})\.(\d{4})', lbl)
            if not m:
                return None
            try:
                dates.append(datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))))
            except ValueError:
                return None
        if not dates:
            return None
        base = min(dates)
        return [(d - base).days for d in dates]

    def _compute_record_analysis(self, label):
        """Анализ одной записи включёнными методами."""
        rec = {'label': label, 'rpm': 1120.0, 'power': 0.0}
        for arch in self.archives:
            if arch['label'] == label:
                rec['rpm'] = float(arch.get('generator_speed') or 1120.0)
                rec['power'] = float(arch.get('active_power') or 0.0)
                break
        info = self._iso_for(label)
        if info is not None:
            rec['iso_level'], rec['zone'] = info

        pts = self.spectra_data.get(label)
        if not pts:
            return rec
        freq = np.array([p[0] for p in pts], dtype=float)
        amp = np.array([p[1] for p in pts], dtype=float)
        df = float(freq[1] - freq[0]) if len(freq) > 1 else 1.0

        if 'FFT' in self.methods_enabled:
            rec['peaks'] = classify_peaks(freq, amp, rec['rpm'], top_n=5, df=df)

        values, fs = self.raw_values.get(label, (None, None))
        if values is None or len(values) == 0:
            return rec
        fs = float(fs or 0)
        nyq = fs / 2.0

        if 'STATS' in self.methods_enabled:
            rec['crest_factor'] = crest_factor(values)
            rec['kurtosis'] = kurtosis(values)

        if 'BAND_RMS' in self.methods_enabled and nyq > 100:
            stats = {}
            for name, band in (('10-50', (10, 50)), ('50-500', (50, 500)),
                               ('0.5-2k', (500, 2000))):
                if band[1] < nyq:
                    stats[name] = band_rms(values, fs, band)
            if nyq > 5000:
                stats['5-10k'] = band_rms(values, fs, (5000, 10000))
            if nyq > 12000:
                stats['10-12.5k'] = band_rms(values, fs, (10000, 12500))
            rec['band_stats'] = stats

        if 'ENVELOPE' in self.methods_enabled and nyq > 1000:
            hi = min(5000.0, nyq * 0.95)
            ef, ea = envelope_spectrum(values, fs, (500.0, hi))
            edf = float(ef[1] - ef[0]) if len(ef) > 1 else 1.0
            rec['envelope_peaks'] = classify_peaks(ef, ea, rec['rpm'], top_n=3, df=edf)

        if 'CEPSTRUM' in self.methods_enabled:
            q, cep = cepstrum(values, fs)
            mask = (q > 0.001) & (q < 0.05)
            if np.any(mask):
                qm = q[mask]
                cm = cep[mask]
                idx = np.argsort(cm)[::-1][:3]
                rec['cepstrum_peaks'] = [(float(qm[i]), float(cm[i])) for i in idx]

        rec['signatures'] = detect_signatures(freq, amp, values, fs,
                                              rec['rpm'], self.current_sensor)
        return rec

    def _build_conclusion_text(self):
        """Текст заключения по текущим данным и включённым методам."""
        labels = self._sorted_labels()
        records = [self._compute_record_analysis(lbl) for lbl in labels]
        prognosis = None
        if 'TREND' in self.methods_enabled and len(records) >= 3:
            days = self._record_days(labels)
            if days is not None:
                levels = [r.get('iso_level', 0.0) for r in records]
                prognosis = linear_prognosis(days, levels)
        limitations = channel_limitations(self.channel_mode, self.current_sensor)
        methods = [code for code, _ in METHODS if code in self.methods_enabled]
        return build_conclusion(records, self.current_sensor, self._channel_label(),
                                methods, prognosis, limitations)

    def _show_conclusion(self, event):
        """Окно «Заключение»: чекбоксы методов, текст, экспорт."""
        if self.is_loading:
            return
        if not self.spectra_data:
            print('Заключение: сначала обработайте архивы')
            return
        win = tk.Tk()
        win.title(f'{APP_NAME} — Заключение и прогноз')
        win.geometry('920x780')
        win.configure(bg=UI['bg'])
        self.conclusion_win = win

        top = tk.Frame(win, bg=UI['bg'])
        top.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(top, text='Методы:', bg=UI['bg'], fg=UI['fg'],
                 font=('Segoe UI', 10, 'bold')).pack(side=tk.LEFT)

        text = scrolledtext.ScrolledText(win, wrap=tk.WORD, font=('Consolas', 10),
                                         bg=UI['panel'], fg=UI['fg'],
                                         insertbackground=UI['fg'])
        text.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 6))

        vars_ = {}

        def refresh():
            self.methods_enabled = {code for code, var in vars_.items() if var.get()}
            body = self._build_conclusion_text()
            self.last_conclusion = body
            text.config(state=tk.NORMAL)
            text.delete('1.0', tk.END)
            text.insert(tk.END, body)
            text.config(state=tk.DISABLED)

        for code, name in METHODS:
            var = tk.BooleanVar(value=code in self.methods_enabled)
            vars_[code] = var
            tk.Checkbutton(top, text=name, variable=var, command=refresh,
                           bg=UI['bg'], fg=UI['fg'], selectcolor=UI['btn_ghost'],
                           activebackground=UI['bg'], activeforeground=UI['fg'],
                           font=('Segoe UI', 9)).pack(side=tk.LEFT, padx=3)

        bottom = tk.Frame(win, bg=UI['bg'])
        bottom.pack(fill=tk.X, padx=8, pady=(0, 8))
        export_btn = tk.Button(
            bottom, text='Экспорт .md', command=self._export_conclusion,
            bg=UI['btn_on'], fg='white', activebackground=UI['btn_on_hover'],
            activeforeground='white', relief=tk.FLAT,
            font=('Segoe UI', 9, 'bold'))
        style_flat_button(export_btn, hover=UI['btn_on_hover'])
        export_btn.pack(side=tk.LEFT)
        copy_btn = tk.Button(
            bottom, text='Копировать',
            command=lambda: self._copy_conclusion(win),
            bg=UI['btn_ghost'], fg='white',
            activebackground=UI['btn_ghost_hover'],
            activeforeground='white', relief=tk.FLAT,
            font=('Segoe UI', 9))
        style_flat_button(copy_btn, hover=UI['btn_ghost_hover'])
        copy_btn.pack(side=tk.LEFT, padx=6)
        close_btn = tk.Button(
            bottom, text='Закрыть', command=win.destroy,
            bg=UI['btn'], fg='white',
            activebackground=UI['btn_hover'],
            activeforeground='white', relief=tk.FLAT,
            font=('Segoe UI', 9))
        style_flat_button(close_btn, hover=UI['btn_hover'])
        close_btn.pack(side=tk.RIGHT)

        refresh()
        win.mainloop()

    def _export_conclusion(self):
        """Сохранить заключение в Markdown рядом с программой."""
        if not self.last_conclusion:
            self.last_conclusion = self._build_conclusion_text()
        out = Path(__file__).parent / f'kubatron_conclusion_{datetime.now():%Y%m%d_%H%M%S}.md'
        try:
            out.write_text(conclusion_to_markdown(self.last_conclusion), encoding='utf-8')
            print(f'Заключение сохранено: {out.name}')
        except Exception as e:
            print(f'Ошибка экспорта заключения: {e}')

    def _copy_conclusion(self, win):
        """Скопировать заключение в буфер обмена."""
        try:
            win.clipboard_clear()
            win.clipboard_append(self.last_conclusion)
            print('Заключение скопировано в буфер')
        except Exception as e:
            print(f'Копирование не удалось: {e}')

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
       Формат строки: «ДД.ММ.ГГГГ ЧЧ:ММ:СС (WTGxx) xxxxrpm/xxxxkW»,
       отдельной колонкой — номер записи «#yyyy».
       Перед номером — 8 букв зон ISO по датчикам 1-8
       (A зелёная, B жёлтая, C оранжевая, D красная,
       «·» — датчика нет в записи), справа — уровень в мм/с.
       Заголовок списка: «Архивов: N»; если задан лимит —
       «Архивы [limit: M]: N».
       Список показывает 14 строк; прокрутка — колесом мыши
       над списком или перетаскиванием ползунка скролл-ленты
       справа от списка.
       Выбранные строки подсвечиваются бледно-голубым, строка
       под курсором — светлее: видно, куда нажимаешь.
       Кнопка «дата» переключает сортировку «дата ⇄ зона».
    4. Кнопки «2D анализ (N/1)» / «3D анализ (N/7)» переключают
       режим; активная подсвечена синим, в скобках — число
       выбранных записей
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

    Уровень считается корректно: спектр ускорения HIGH
    интегрируется в виброскорость (v = a / 2*pi*f),
    СКЗ берётся в полосе 10-1000 Гц по ГОСТ Р ИСО 10816-21.
    ВНИМАНИЕ: на графике по умолчанию ось Y в g (ускорение),
    поэтому пороги 2.3/4.5/7.8 к ней НЕ применяются. Нажмите
    кнопку «g» (переключится на «мм/с») — тогда на графике
    появятся линии порогов и заливка зон A/B/C/D.

    ИНДИКАТОР ISO (правая панель)
    -----------------------------
    Цветная шкала под кнопкой «Обработать»:
    - чёрный маркер — текущий уровень виброскорости, мм/с;
    - подпись: «X.X мм/с · зона B · до D: Y.Y мм/с (xZ)»;
    - в 3D-режиме показывается худшая (максимальная)
      запись из выбранных;
    - «зона D (критично)» — уровень превысил 7.8 мм/с.

    ОТОБРАЖЕНИЕ ОСИ Y
    -----------------
    Y: g / мм/с — ускорение или виброскорость;
    dB          — логарифмическая шкала (0 dB = 1 mg);
    Hz          — линии характерных частот текущего датчика
                  (GMF1/GMF2/GMF3, BPFO/BPFI, 1X/2X, электрика,
                  боковые ±GMF3; пересчёт от RPM записи);
    Огиб.       — спектр огибающей (только 2D): полоса демодуляции
                  5–10 кГц для датчиков 4/7/8, 1–5 кГц для остальных;
                  по X — 0–500 Гц, пунктиром BPFO/BPFI и 2×гармоники.
                  Если HF/ref > 1, сверху появляется плашка с частотами
                  подшипников для проверки.
    Кепстр      — кепстр (только 2D, вместо огибающей): по X — 0–50 мс,
                  пунктиром ожидаемые периоды 1/BPFO, 1/BPFI, 1/2×BPFO,
                  1/GMF3; пики печатаются в консоль.
                  У датчиков 7/8 линии BPFO/BPFI — допущение по HSS.

    Автомасштаб: если одиночный пик более чем в 4 раза
    превышает 99.5-й перцентиль, шкала ограничивается,
    а сверху появляется подпись «▲ пик … вне шкалы» —
    так видна и шумовая дорожка, и величина выброса.

    КАНАЛЫ HIGH / FILTER / BOTH
    ---------------------------
    Кнопки «HIGH | FILTER | BOTH» под кнопкой «Очистить список».

    HIGH   — Fs 2560/5120/10240 Гц (зависит от датчика),
             Nyquist 1280/2560/5120 Гц. Роторная и редукторная
             диагностика: 1X, GMF3, 3P LSS, электрика 100 Гц.
    FILTER — Fs 25600 Гц, Nyquist 12800 Гц. ВЧ-диагностика:
             резонансы подшипников 3-8 кГц, смазка 5-10 кГц,
             электроэрозия (EDM) 10-12.5 кГц, ШИМ.
    BOTH   — наложение: HIGH сплошной линией, FILTER пунктиром.

    Для датчиков генератора 6-8 под кнопками канала выводится строка
    «ШИМ 2-4 кГц: видна целиком / частично N % / не видна»: при Fs
    25600 Гц полоса видна полностью, при 5120 Гц — частично (28 %),
    при 2560 Гц — не видна.

    ВАЖНО: зона ISO и индикатор запаса всегда считаются по HIGH —
    FILTER имеет более широкую полосу и завышает абсолютный
    уровень виброскорости. Тренды HIGH и FILTER не смешивать.
    В режимах FILTER/BOTH полоса High-маркеров расширяется
    до 12800 Гц; последние 5 % полосы (12.2-12.8 кГц) —
    спад антиалиасинга, не интерпретировать.

    МЕТОДЫ АНАЛИЗА
    --------------
    Кнопка «Заключение и прогноз» открывает окно с чекбоксами:

    FFT (пики)        — топ-5 пиков спектра с привязкой к узлам:
                        1X/2X HSS, GMF3 и гармоники, 3P LSS,
                        100/200 Гц, частоты подшипников 32038/32238.
    Огибающая         — полоса 500-5000 Гц -> Гильберт -> спектр
                        модуляции; выделяет дефекты подшипников,
                        модуляцию зубцовой частоты.
    Кепстр            — IFFT(log|FFT|); пик по квефренси (мс) даёт
                        период повторения импульсов и семейств
                        гармоник (например, 1/GMF3).
    Полосные СКЗ      — СКЗ в полосах 10-50, 50-500, 0.5-2к,
                        5-10к, 10-12.5к Гц (полосы выше Nyquist
                        не считаются).
    Пик-фактор / эксцесс — форма сигнала: синус 1.41/1.5,
                        гаусс ~3/3, удары > 4/> 5.
    Тренд и прогноз    — линейная регрессия ISO-уровня по датам
                        (нужно >= 3 записей); R2 < 0.30 — тренд
                        не значим.

    ЯДРО АНАЛИЗА (M0-M3)
    --------------------
    Пакет kubatron/ — независимое от интерфейса ядро, только
    numpy. Все числа и пороги — в config/, в коде констант нет.

    M0 — ЧТЕНИЕ ЗАПИСЕЙ
    ArchiveReader читает ZIP, RWD, каталог и одиночный .rd2.
    Повреждённый архив получает статус ARCHIVE_CORRUPTED,
    а не пустые данные. Шапка из 5 строк разбирается один раз
    и одинаково для всех слоёв: ID, дата/время, WTG, датчик,
    Fs, Samples, RPM, мощность, Config/Table/Layout/Exception.

    M1 — КОНТРОЛЬ КАЧЕСТВА
    10 базовых проверок: пропуски индексов, шаг времени,
    длина, длительность, NaN/Inf, абсолютный клиппинг,
    клиппинг-«полка», слишком низкий СКЗ, несовпадение ID
    устройства, отсутствие RPM.
    11 гейтов: повреждённый архив, тестовый режим скорости,
    незаполненная скорость ветра, «похоже на стоянку»,
    активное исключение конфигурации, неполный Layout,
    недостаточное разрешение огибающей, ШИМ вне полосы,
    MetalSCAN, неожиданная конфигурация канала,
    расширенная запись.
    Серьёзности INFO / WARNING / BLOCK. Сработавший гейт
    блокирует конкретные методы, а не весь анализ.
    Зона ISO считается только при подтверждённых единицах
    мм/с; иначе NOT_COMPUTED и «—» в интерфейсе.

    M2 — ЧАСТОТНАЯ МОДЕЛЬ
    Частоты считаются от RPM конкретной записи, а не от
    константы: 1X/2X HSS, 3P LSS, GMF3 = 29 × f_HSS,
    боковые GMF3 ± k×f_HSS, 100/150/200 Гц, подшипники.
    Подшипник с неподтверждённой геометрией (verified=false)
    в выводы не попадает; без геометрии — пропускается.
    Разрешимость при данном df: RESOLVED (Δ >= 3·df),
    AMBIGUOUS (2·df <= Δ < 3·df), NOT_RESOLVABLE,
    OUT_OF_BAND (выше Найквиста).
    Вывод разрешён только для RESOLVED/AMBIGUOUS с нормальной
    наблюдаемостью, подтверждённой геометрией и без
    неразличимых двойников.

    M3 — СТАТИСТИКА И СПЕКТР
    Статистики: СКЗ, пик, пик-фактор, эксцесс, асимметрия,
    размах, выбросы > 4/6 СКЗ на 1000 отсчётов, ZCR.
    Спектр: окно Ханна, нормировка |X|/Σw, ENBW = 1.5.
    Пики: локальные максимумы + prominence >= 5 %,
    минимальное расстояние по частоте.
    Привязка пиков к признакам — с допуском
    max(3·df, неопределённость частоты).
    Виброскорость: v = a/(2πf), СКЗ в полосе 10-1000 Гц
    с поправкой ENBW — именно она сравнивается с зонами.

    КОНФИГИ
    config/quality_gates.json — пороги проверок, RPM
    test/working, клиппинг, полосы, зоны.
    config/kubatron_frequencies.json — передаточное число,
    зубья, подшипники, электрика, ШИМ, допуски.
    Изменение чисел — только через эти файлы.

    ЗАКЛЮЧЕНИЕ И ПРОГНОЗ
    --------------------
    Текст заключения содержит блоки:
    - СОСТОЯНИЕ: худшая запись по ISO, запас до зоны D;
    - ПРИЗНАКИ В ЗАПИСИ: пики, огибающая, кепстр, полосные СКЗ,
      пик-фактор/эксцесс по каждой записи;
    - ПРЕДПОЛАГАЕМЫЕ НЕИСПРАВНОСТИ: сигнатуры IMPACT, HF_RISE,
      EDM_SUSPECT, GMF3_SIDEBANDS, ELECTRICAL_100HZ, LSS_3P;
    - ПРОГНОЗ РАЗВИТИЯ: наклон мм/с за неделю и срок до порога D;
    - ОГРАНИЧЕНИЯ: что не видно в выбранном канале.
    Кнопки: «Экспорт .md» (файл kubatron_conclusion_*.md рядом
    с программой) и «Копировать» (в буфер обмена).

    ОГРАНИЧЕНИЯ КАНАЛОВ
    -------------------
    HIGH не видит ВЧ-признаки (смазка 5-10 кГц, EDM 10-12.5 кГц,
    резонансы подшипников) — для них переключите канал на FILTER.
    FILTER завышает абсолютный уровень (полоса шире ISO 10-1000 Гц),
    разрешение df = 0.48 Гц; тренды не смешивать с HIGH.
    LOW (Fs 64/128/256 Гц) для ISO-оценки не используется.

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

    Каналы (Fs — частота дискретизации, Nyq — Найквист):
    HIGH:   Fs 2560/5120/10240 Гц, Nyq 1280/2560/5120 Гц
    FILTER: Fs 25600 Гц, Nyq 12800 Гц (широкополосный)
    LOW:    Fs 64/128/256 Гц, Nyq 32/64/128 Гц (для ISO бесполезен)

    УПРАВЛЕНИЕ
    ----------
    1-8          — выбор датчика
    Bands        — трендовые линии пиков (Low/Med/High, режим 3D)
    Peaks        — вкл/выкл маркеры пиков по диапазонам
    Y: g/мм/с    — величина оси Y и пороги ISO
    dB           — логарифмическая шкала амплитуды
    Hz           — линии характерных частот
    Огиб.        — спектр огибающей (2D; 0–500 Гц, линии BPFO/BPFI)
    Кепстр       — кепстр (2D; 0–50 мс, линии периодов BPFO/BPFI/GMF3)
    HIGH/FILTER/BOTH — канал отображения (зона ISO всегда по HIGH)
    дата/зона    — сортировка списка архивов
    колесо мыши  — прокрутка списка архивов (окно 14 строк)
    скролл-лента — ползунок справа от списка: видно, где окно
                   в длинном списке; перетаскивается мышью
    2D анализ    — режим одной записи (нужна ровно 1)
    3D анализ    — каскад 4-7 записей; активный режим подсвечен
    Заключение и прогноз — окно с методами и текстом заключения
    Обработать   — построение графика в текущем режиме
    Retrospective — ретроспектива виброскорости по ВЭУ из локальной БД SQLite
                   и выбор сетевой папки архивных записей (опрос каждые 30 мин)
    Monitor      — оперативный мониторинг 57 ВЭУ по данным БД (рейтинг)
    ЛКМ+drag     — вращение 3D камеры (только режим 3D)
    Колёсико     — масштабирование

    ЦВЕТА КНОПОК ДАТЧИКОВ
    ---------------------
    3D-режим — нейтральные серые кнопки: датчик 2 (или выбранный)
               тёмный, остальные светло-серые. Цвет ничего не
               означает, чтобы не путать с зонами при каскаде.
    2D-режим — под каждой кнопкой цветная полоса зоны ISO той
               записи, которая выбрана: A зелёная, B жёлтая,
               C оранжевая, D красная. Полоса показывает состояние
               датчика до построения графика — удобно быстро
               переключаться между датчиками.

    РАЗБОР АРХИВОВ
    --------------
    За один раз принимается не более 60 архивов: если выбрано
    больше, лишние файлы отбрасываются — ограничение буфера
    и времени разбора. Лимит показан в заголовке списка:
    «Архивы [limit: 60]: N».
    Пока идёт разбор архивов, вверху главного окна появляется
    полоса «Загрузка архивов» со счётчиком «N из M (P%)»
    и кнопка «Отмена» в едином стиле приложения.
    На это время все кнопки главного окна погашены и
    не нажимаются.
    «Отмена» прерывает разбор: список архивов остаётся пустым,
    после чего можно сразу выбрать другие архивы.

    Если в записи нет выбранного датчика, вместо графика
    выводится сообщение «Запись по этому датчику отсутствует».

    ЛЕГЕНДА
    -------
    «Записи (ISO зоны)» — в правой панели под индикатором ISO.
    Формат: дата, время записи, WTG, режим, № записи, зона.
    Время записи берётся из метаданных .rd2 (поле record_datetime).
    Легенда вынесена из области графика, чтобы не перекрывать пики.

    ПАМЯТЬ ПАПКИ
    ------------
    Диалог «Выбрать архивы» открывается в папке последнего
    выбора (сохраняется в ~/.kubatron_settings.json).

    ПРОИЗВОДИТЕЛЬНОСТЬ
    ------------------
    - Архивы разбираются в фоновом потоке: окно остаётся
      отзывчивым, прогресс — полосой вверху окна с «Отменой».
    - Спектры кэшируются по (запись, датчик, фильтр), поэтому
      повторное переключение датчиков выполняется мгновенно.
    - При открытии архивов запись автоматически попадает в локальную
      БД SQLite (data/kubatron.sqlite3): ВЭУ, № записи, дата/время,
      RPM, кВт и виброскорость/зоны по датчикам 01–08.
    - Кнопка Retrospective открывает ретроспективу виброскорости
      по ВЭУ (график 8 датчиков, таблица, сводка динамики) и панель
      сканирования сетевой папки архива: «Путь к архивным записям»,
      фоновая проверка каждые 30 минут, «Проверить сейчас», статус и журнал.
    - Кнопка Monitor открывает оперативный мониторинг 57 ВЭУ только по БД:
      рейтинг по общему вибросостоянию ВЭУ (средние замеров по датчикам
      01–08 за все записи), средние мм/с и доля % по датчикам, переход
      в Retrospective по выбранной ВЭУ.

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
        self._update_sensor_buttons()
        self._rebuild_freq_checks()
        if self.load_spectra(sid, self.channel_mode):
            if self.show_envelope and not self._compute_envelope():
                self._set_envelope_off()
            if self.show_cepstrum and not self._compute_cepstrum():
                self._set_cepstrum_off()
            self._redraw_current()
        else:
            self._show_sensor_missing(sid)
        self._update_checkboxes()
        self._update_pwm_note()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _show_sensor_missing(self, sid):
        """Показать сообщение вместо графика, если датчика нет в записях."""
        self._stop_animation()
        self._hide_cube_tooltip()
        self._line_meta = {}
        self._cube_proj_cache = None
        self._set_envelope_off()
        self._set_cepstrum_off()
        if self.legend:
            try: self.legend.remove()
            except Exception: pass
            self.legend = None
        self.ax.clear()
        self.spectra_data = {}
        self.spectra_high = {}
        self.spectra_alt = {}
        self.raw_values = {}
        self.iso_levels = {}
        self.lines = []
        self.missing_lines = []
        self.peak_points = []
        self.peak_points_by_band = {0: [], 1: [], 2: []}
        self.band_line_objects = [None, None, None]
        self._remove_empty_text()
        # Оси без данных
        axis_color = UI['muted']
        self.ax.set_xlabel('Frequency (Hz)', fontsize=12, fontweight='bold',
                           labelpad=15, color=axis_color)
        if self.analysis_mode == '2D':
            self.ax.set_ylabel('Amplitude', fontsize=12, fontweight='bold',
                               labelpad=15, color=axis_color)
            self.ax.set_facecolor(UI['plot_bg'])
            for spine in self.ax.spines.values():
                spine.set_color(UI['plot_axis'])
            self.ax.set_xticks([])
            self.ax.set_yticks([])
        else:
            self.ax.set_ylabel('Records (by date)', fontsize=12, fontweight='bold',
                               labelpad=30, color=UI['muted'])
            self.ax.set_zlabel('Amplitude', fontsize=12, fontweight='bold',
                               labelpad=15, color=UI['muted'])
            self.ax.set_xticks([])
            self.ax.set_yticks([])
            self.ax.set_zticks([])
            self.ax.view_init(elev=25, azim=-60)
            self._style_3d_axes()
        self.ax.grid(False)
        self.empty_text = self.fig.text(
            0.42, 0.55,
            f'Датчик {sid}\n\nЗапись по этому датчику отсутствует',
            fontsize=13, ha='center', va='center', color=STATUS_COLORS['err'],
            linespacing=1.6, fontweight='bold')
        self.fig.suptitle(f'Sensor {sid} ({self.channel_mode}) - нет данных',
                          fontsize=14, fontweight='bold', y=0.995,
                          color=UI['fg'])
        self._update_legend()
        self._draw_iso_gauge()
        self._update_freq_checks_visibility()
        print(f'Датчик {sid}: запись отсутствует')

    def _band_click(self, band_idx):
        if self.is_loading or not self._has_data: return
        if self.analysis_mode == '2D': return
        self.show_band_lines[band_idx] = not self.show_band_lines[band_idx]
        name = self.band_names[band_idx]
        active = self.show_band_lines[band_idx]
        col = UI['btn_on'] if active else UI['btn']
        self.band_buttons[band_idx].color = col
        self.band_buttons[band_idx].hovercolor = (UI['btn_on_hover'] if active
                                                  else UI['btn_hover'])
        self.band_buttons[band_idx].ax.patch.set_facecolor(col)
        self.band_buttons[band_idx].label.set_color('white' if active else UI['fg'])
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
        active = self.show_peaks[band_idx]
        col = UI['btn_on'] if active else UI['btn']
        self.peak_buttons[band_idx].color = col
        self.peak_buttons[band_idx].hovercolor = (UI['btn_on_hover'] if active
                                                  else UI['btn_hover'])
        self.peak_buttons[band_idx].ax.patch.set_facecolor(col)
        self.peak_buttons[band_idx].label.set_color('white' if active else UI['fg'])
        for pt in self.peak_points_by_band[band_idx]:
            try:
                pt.set_visible(self.show_peaks[band_idx] and self.blink_state)
            except Exception:
                pass
        print(f'Peaks {name}: {"ON" if self.show_peaks[band_idx] else "OFF"}')
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _y_mode_click(self, event):
        """Переключить величину оси Y: ускорение (g) ⇄ виброскорость (мм/с)."""
        if self.is_loading or not self._has_data: return
        if self.show_envelope:
            print('Огибающая: шкала g/мм/с недоступна — выключите «Огиб.»')
            return
        if self.show_cepstrum:
            print('Кепстр: шкала g/мм/с недоступна — выключите «Кепстр»')
            return
        self.y_mode = 'velocity' if self.y_mode == 'accel' else 'accel'
        self.y_btn.label.set_text('мм/с' if self.y_mode == 'velocity' else 'g')
        self.y_btn.label.set_fontsize(7 if self.y_mode == 'velocity' else 8)
        print(f'Y: {self.y_mode}')
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _db_click(self, event):
        """Вкл/выкл логарифмическую шкалу амплитуды (dB re 1 mg)."""
        if self.is_loading or not self._has_data: return
        if self.show_cepstrum:
            print('Кепстр: шкала dB недоступна — амплитуда знакопеременная')
            return
        self.db_scale = not self.db_scale
        col = UI['btn_on'] if self.db_scale else UI['btn']
        self.db_btn.color = col
        self.db_btn.hovercolor = (UI['btn_on_hover'] if self.db_scale
                                  else UI['btn_hover'])
        self.db_btn.ax.patch.set_facecolor(col)
        self.db_btn.label.set_color('white' if self.db_scale else UI['fg'])
        print(f'dB: {"ON" if self.db_scale else "OFF"}')
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _char_freq_click(self, event):
        """Вкл/выкл линии характерных частот текущего датчика."""
        if self.is_loading or not self._has_data: return
        self.show_char_freqs = not self.show_char_freqs
        col = UI['btn_on'] if self.show_char_freqs else UI['btn']
        self.freq_btn.color = col
        self.freq_btn.hovercolor = (UI['btn_on_hover'] if self.show_char_freqs
                                    else UI['btn_hover'])
        self.freq_btn.ax.patch.set_facecolor(col)
        self.freq_btn.label.set_color('white' if self.show_char_freqs else UI['fg'])
        print(f'Char freqs: {"ON" if self.show_char_freqs else "OFF"}')
        if self.show_char_freqs:
            rpm = self.current_rpm or SG3X_BASE_RPM
            for item in sensor_frequencies(self.current_sensor, rpm):
                print(f'  {item["freq"]:8.2f} Гц  {item["label"]}')
        self._draw_lines()
        self._setup_axes()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _frequency_model(self):
        """Модель частот M2 (создаётся по требованию)."""
        if self._freq_model is None:
            self._freq_model = FrequencyModel()
        return self._freq_model

    def _compute_envelope(self):
        """Рассчитать спектр огибающей текущего канала (2D, один датчик)."""
        self.envelope_data = {}
        self.envelope_band = None
        self.envelope_note = ''
        label = next(iter(self.spectra_data), None)
        values_fs = self.raw_values.get(label) if label else None
        if not label or not values_fs:
            print('Огибающая: нет сырых данных канала')
            return False
        values, fs = values_fs
        try:
            config = self._frequency_model().config
        except Exception as e:
            print(f'Огибающая: конфиг частот недоступен: {e}')
            config = None
        band = select_envelope_band(fs, self.current_sensor, len(values), config)
        if not band.observable:
            print(f'Огибающая недоступна: {band.reason}')
            return False
        try:
            result = compute_envelope(values, fs, band.band_hz)
        except Exception as e:
            print(f'Огибающая: ошибка расчёта: {e}')
            return False
        self.envelope_data = {label: (result.freq, to_g(result.amp))}
        self.envelope_band = band.band_hz
        self.envelope_note = self._hf_note(values, fs)
        print(f'Огибающая: {band.reason}, {result.df_hz:.3g} Гц/бин')
        return True

    def _hf_note(self, values, fs):
        """Предупреждение о росте ВЧ 5–10 кГц для датчиков 4/7/8."""
        if self.current_sensor not in HF_SENSORS:
            return ''
        if fs / 2.0 <= 10000.0:
            return ''
        hf = band_rms(values, fs, (5000.0, 10000.0))
        ref = band_rms(values, fs, (1000.0, 2000.0))
        if ref <= 0:
            return ''
        ratio = hf / ref
        if ratio <= 1.0:
            return ''
        b = hss_bearing_freqs(self.current_rpm or SG3X_BASE_RPM)
        return (f'ВЧ 5–10 кГц: HF/ref = {ratio:.2f} — проверьте BPFO '
                f'{b["BPFO"]:.1f} / BPFI {b["BPFI"]:.1f} Гц')

    def _set_envelope_off(self):
        """Выключить огибающую и очистить её данные."""
        self.show_envelope = False
        self.envelope_data = {}
        self.envelope_band = None
        self.envelope_note = ''
        self._update_envelope_button()

    def _update_envelope_button(self):
        """Подсветить кнопку огибающей."""
        if self.env_btn is None:
            return
        active = self.show_envelope and self.analysis_mode == '2D'
        col = UI['btn_on'] if active else UI['btn_ghost']
        self.env_btn.color = col
        self.env_btn.hovercolor = (UI['btn_on_hover'] if active
                                   else UI['btn_ghost_hover'])
        self.env_btn.ax.patch.set_facecolor(col)
        self.env_btn.label.set_color('white' if active else UI['fg'])
        self._update_freq_checks_visibility()

    def _envelope_click(self, event):
        """Вкл/выкл спектр огибающей текущего канала (только 2D)."""
        if self.is_loading or not self._has_data:
            return
        if self.analysis_mode != '2D':
            print('Огибающая доступна только в 2D')
            return
        if not self.show_envelope:
            if not self._compute_envelope():
                return
            if self.show_cepstrum:
                self._set_cepstrum_off()
            self.show_envelope = True
        else:
            self._set_envelope_off()
        self._update_envelope_button()
        print(f'Огибающая: {"ON" if self.show_envelope else "OFF"}')
        self._redraw_current()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _draw_envelope_series(self):
        """Отрисовать спектр(ы) огибающей с ISO-цветом записи."""
        colors = ZONE_COLORS
        all_amp = []
        all_freq = []
        for label, (freq, amp) in sorted(self.envelope_data.items()):
            level, zone = self._iso_for(label) or (0.0, 'A')
            self.iso_levels[label] = level
            y = self._to_db(amp) if self.db_scale else amp
            line, = self.ax.plot(freq, y, color=colors[zone], linewidth=1.2,
                                 label=f'{label} ({zone})')
            self.lines.append(line)
            all_amp.append(y)
            all_freq.append(freq)
        self._apply_auto_ylim(all_amp, all_freq)
        if self.envelope_note:
            self.ax.text(0.99, 0.905, self.envelope_note,
                         transform=self.ax.transAxes, fontsize=7.5,
                         color=STATUS_COLORS['warn'],
                         ha='right', va='top', zorder=12,
                         bbox=dict(boxstyle='round,pad=0.3', fc=UI['plot_bg'],
                                   ec=STATUS_COLORS['warn'], lw=0.8))

    def _draw_bearing_lines(self):
        """Линии BPFO/BPFI и гармоник из модели M2 в спектре огибающей."""
        if not self.envelope_band:
            return
        rpm = self.current_rpm or SG3X_BASE_RPM
        try:
            features = envelope_features(self._frequency_model(), rpm, self.current_sensor)
        except Exception as e:
            print(f'Огибающая: линии подшипников недоступны: {e}')
            return
        color = sensor_color(self.current_sensor)
        x_hi = float(self.ax.get_xlim()[1]) or ENVELOPE_X_MAX_HZ
        if not features:
            self.ax.text(0.99, 0.965,
                         'подтверждённой геометрии подшипника нет — линии BPFO/BPFI не строятся',
                         transform=self.ax.transAxes, fontsize=7.5, color=UI['plot_fg'],
                         ha='right', va='top', zorder=12,
                         bbox=dict(boxstyle='round,pad=0.3', fc=UI['plot_bg'],
                                   ec=UI['plot_axis'], lw=0.7))
            return
        assumed = self._assumed_bearing_sensors()
        if self.current_sensor in assumed:
            self.ax.text(0.005, 0.03,
                         'BPFO/BPFI — допущение по геометрии HSS '
                         '(геометрия генератора не подтверждена)',
                         transform=self.ax.transAxes, fontsize=7.5,
                         color=STATUS_COLORS['warn'],
                         ha='left', va='bottom', zorder=12,
                         bbox=dict(boxstyle='round,pad=0.3', fc=UI['plot_bg'],
                                   ec=STATUS_COLORS['warn'], lw=0.7))
        placed = []
        for item in features:
            f_hz = item.frequency_hz
            if f_hz <= 0 or f_hz > x_hi:
                continue
            line = self.ax.axvline(f_hz, color=color, linestyle=':', linewidth=0.9,
                                   alpha=0.75, zorder=1)
            self.char_lines.append(line)
            # Горизонтальная подпись у верхней кромки; при конфликте — ниже
            y_level = 0.965
            while any(abs(f_hz - x) < 0.09 * x_hi and abs(y_level - y) < 0.06
                      for x, y in placed):
                y_level -= 0.07
            placed.append((f_hz, y_level))
            name = item.label.split(' ', 1)[-1]
            self.ax.text(f_hz, y_level, f'{name} {f_hz:.1f}', transform=self.ax.get_xaxis_transform(),
                         fontsize=7, color=color, ha='center', va='top', zorder=12,
                         bbox=dict(boxstyle='square,pad=0.15', fc=UI['plot_bg'],
                                   ec='none', alpha=0.85))

    def _assumed_bearing_sensors(self):
        """Датчики, где геометрия подшипника взята по допущению (HSS)."""
        try:
            bearing = self._frequency_model().bearings.get('SG3X_HSS', {})
        except Exception:
            return ()
        return tuple(int(s) for s in bearing.get('assumed_sensors', ()))

    def _hf_ratio(self, label):
        """Отношение HF/ref в полосе 5–10 кГц для записи (с кэшем)."""
        key = (label, self.current_sensor)
        if key in self._hf_cache:
            return self._hf_cache[key]
        values_fs = self.raw_values.get(label)
        ratio = None
        if values_fs:
            values, fs = values_fs
            if fs / 2.0 > 10000.0:
                hf = band_rms(values, fs, (5000.0, 10000.0))
                ref = band_rms(values, fs, (1000.0, 2000.0))
                if ref > 0:
                    ratio = hf / ref
        self._hf_cache[key] = ratio
        return ratio

    def _draw_hf_badge(self):
        """Плашка BEARING_HF в обычном 2D-спектре (датчики 4/7/8)."""
        if self.analysis_mode != '2D' or self.show_envelope or self.show_cepstrum:
            return
        if self.current_sensor not in HF_SENSORS:
            return
        label = next(iter(self.spectra_data), None)
        ratio = self._hf_ratio(label) if label else None
        if ratio is None or ratio <= 1.0:
            return
        self.ax.text(0.99, 0.965,
                     f'ВЧ 5–10 кГц: HF/ref = {ratio:.2f} — включите «Огиб.» '
                     f'для проверки подшипников',
                     transform=self.ax.transAxes, fontsize=7.5,
                     color=STATUS_COLORS['warn'],
                     ha='right', va='top', zorder=12,
                     bbox=dict(boxstyle='round,pad=0.3', fc=UI['plot_bg'],
                               ec=STATUS_COLORS['warn'], lw=0.8))

    # ─── КЕПСТР (2D) ───

    def _compute_cepstrum(self):
        """Рассчитать кепстр текущего канала (2D, один датчик)."""
        self.cepstrum_data = {}
        label = next(iter(self.spectra_data), None)
        values_fs = self.raw_values.get(label) if label else None
        if not label or not values_fs:
            print('Кепстр: нет сырых данных канала')
            return False
        values, fs = values_fs
        try:
            result = compute_cepstrum(values, fs)
        except Exception as e:
            print(f'Кепстр: ошибка расчёта: {e}')
            return False
        quefrency_ms = result.quefrency_s * 1000.0
        self.cepstrum_data = {label: (quefrency_ms, result.amplitude)}
        peaks = cepstrum_peaks(result, top_n=3,
                               min_quefrency_s=0.001,
                               max_quefrency_s=CEPSTRUM_X_MAX_MS / 1000.0)
        if peaks:
            top = ', '.join(f'{p.frequency_hz:.1f} Гц ({p.quefrency_s * 1000:.1f} мс)'
                            for p in peaks)
            print(f'Кепстр: {result.df_hz:.3g} Гц/бин; пики: {top}')
        else:
            print(f'Кепстр: {result.df_hz:.3g} Гц/бин')
        return True

    def _set_cepstrum_off(self):
        """Выключить кепстр и очистить его данные."""
        self.show_cepstrum = False
        self.cepstrum_data = {}
        self._update_cepstrum_button()

    def _update_cepstrum_button(self):
        """Подсветить кнопку кепстра."""
        if self.cep_btn is None:
            return
        active = self.show_cepstrum and self.analysis_mode == '2D'
        col = UI['btn_on'] if active else UI['btn_ghost']
        self.cep_btn.color = col
        self.cep_btn.hovercolor = (UI['btn_on_hover'] if active
                                   else UI['btn_ghost_hover'])
        self.cep_btn.ax.patch.set_facecolor(col)
        self.cep_btn.label.set_color('white' if active else UI['fg'])
        self._update_freq_checks_visibility()

    def _cepstrum_click(self, event):
        """Вкл/выкл кепстр текущего канала (только 2D)."""
        if self.is_loading or not self._has_data:
            return
        if self.analysis_mode != '2D':
            print('Кепстр доступен только в 2D')
            return
        if not self.show_cepstrum:
            if not self._compute_cepstrum():
                return
            if self.show_envelope:
                self._set_envelope_off()
            self.show_cepstrum = True
        else:
            self._set_cepstrum_off()
        self._update_cepstrum_button()
        print(f'Кепстр: {"ON" if self.show_cepstrum else "OFF"}')
        self._redraw_current()
        self.fig.canvas.draw_idle()
        self.fig.canvas.flush_events()

    def _draw_cepstrum_series(self):
        """Отрисовать кепстр(ы) с ISO-цветом записи."""
        colors = ZONE_COLORS
        all_amp = []
        all_quef = []
        for label, (quefrency_ms, amp) in sorted(self.cepstrum_data.items()):
            level, zone = self._iso_for(label) or (0.0, 'A')
            self.iso_levels[label] = level
            line, = self.ax.plot(quefrency_ms, amp, color=colors[zone],
                                 linewidth=1.0, label=f'{label} ({zone})')
            self.lines.append(line)
            all_amp.append(amp)
            all_quef.append(quefrency_ms)
        self._apply_auto_ylim(all_amp, all_quef)

    def _draw_cepstrum_lines(self):
        """Линии ожидаемых периодов повторения (BPFO/BPFI/2×, GMF3) в мс."""
        rpm = self.current_rpm or SG3X_BASE_RPM
        try:
            model = self._frequency_model()
            features = list(envelope_features(model, rpm, self.current_sensor))
            gmf3 = next((item for item in model.features(rpm, self.current_sensor)
                         if item.key == 'GMF3'), None)
        except Exception as e:
            print(f'Кепстр: линии периодов недоступны: {e}')
            return
        if gmf3 is not None:
            features.append(gmf3)
        color = sensor_color(self.current_sensor)
        placed = []
        for item in features:
            if item.frequency_hz <= 0:
                continue
            period_ms = 1000.0 / item.frequency_hz
            if period_ms <= 0 or period_ms > CEPSTRUM_X_MAX_MS:
                continue
            line = self.ax.axvline(period_ms, color=color, linestyle=':', linewidth=0.9,
                                   alpha=0.75, zorder=1)
            self.char_lines.append(line)
            y_level = 0.965
            while any(abs(period_ms - x) < 0.09 * CEPSTRUM_X_MAX_MS
                      and abs(y_level - y) < 0.06 for x, y in placed):
                y_level -= 0.07
            placed.append((period_ms, y_level))
            name = item.label.split(' ', 1)[-1]
            self.ax.text(period_ms, y_level, f'{name} {period_ms:.1f} мс',
                         transform=self.ax.get_xaxis_transform(),
                         fontsize=7, color=color, ha='center', va='top', zorder=12,
                         bbox=dict(boxstyle='square,pad=0.15', fc=UI['plot_bg'],
                                   ec='none', alpha=0.85))

    def _save_snapshot(self, event):
        """Сохранить текущий график в PNG (вызывается вручную/из кода)."""
        if self.fig is None:
            return
        out = Path(__file__).parent / f'kubatron_{datetime.now():%Y%m%d_%H%M%S}.png'
        try:
            self.fig.savefig(out, dpi=150, bbox_inches='tight')
            print(f'Snapshot saved: {out.name}')
        except Exception as e:
            print(f'Snapshot error: {e}')

    # ─── RETROSPECTIVE (M6) ───

    def _store_archive(self, archive, store=None, conn=None, file_hash=None,
                       commit=True):
        """Автоматически записать открытый архив в локальную БД SQLite.

        ``store``/``conn``/``file_hash``/``commit`` можно передать для
        пакетной записи (один Store и соединение на пакет, sha256 считается
        один раз, коммит — в конце батча); без них Store открывается заново
        и запись коммитится сразу.

        Возвращает отчёт ``import_parsed_archive`` (или ``{'error': ...}``);
        текст для журнала формирует ``_store_report_text``.
        """
        try:
            from kubatron.store import Store, import_parsed_archive

            if store is None:
                store = Store.open()
            return import_parsed_archive(
                store, archive.get('path'), archive.get('parsed'), archive,
                conn=conn, file_hash=file_hash, commit=commit,
            )
        except Exception as e:
            print(f'  SQLite error: {e}')
            return {'error': str(e)}

    @staticmethod
    def _store_report_text(report):
        """Строка журнала по отчёту записи архива в SQLite."""
        if not report:
            return None
        if report.get('error'):
            return f'✗ SQLite: {report["error"]}'
        if report.get('inserted'):
            return (f'SQLite: +1 запись #{report.get("record_number")} '
                    f'({report.get("wtg_id")})')
        return (f'SQLite: дубль #{report.get("record_number")} '
                f'({report.get("wtg_id")})')

    def _show_retrospective(self, event=None):
        """Окно Retrospective: виброскорость по ВЭУ из локальной БД SQLite.

        Окно открывается только одно: повторный вызов поднимает уже открытое.
        """
        if self.is_loading:
            return
        try:
            from retrospective_window import open_retrospective_window

            open_retrospective_window(master=self._progress_master())
        except Exception as e:
            print(f'Retrospective error: {e}')

    def _show_monitor(self, event=None):
        if self.is_loading:
            return
        try:
            from kubatron.store import default_db_path
            from retrospective_window import load_db_path
            from monitor_window import open_monitor_window
            # Та же БД, что читает Retrospective: путь, выбранный в окне
            # Retrospective, либо БД по умолчанию (иначе Monitor читал бы
            # другую базу и не видел новых записей).
            db_path = load_db_path() or str(default_db_path())
            open_monitor_window(db_path=db_path, master=self._progress_master())
        except Exception as e:
            print(f'Monitor error: {e}')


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
