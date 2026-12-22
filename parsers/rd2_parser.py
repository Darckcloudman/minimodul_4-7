# -*- coding: utf-8 -*-
"""
Парсер файлов .rd2/.rw2 SMP12C и ZIP-архивов

Формат файла: текстовый CSV-подобный
Система вибродиагностики Siemens Gamesa Renewable Energy

Структура файла:
- Строки 1-5: Метаданные (датчик, частота дискретизации, турбина)
- Строки 6+: Данные вибрации (индекс, время, значение)
"""

import numpy as np
from typing import Dict, Tuple, Optional, List
import os
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from kubatron.parsers.channel_data import (
    MAX_PARSE_WORKERS,
    PARALLEL_MIN_CHANNELS,
    parse_numeric_rows,
)
from kubatron.parsers.header_parser import HeaderParserMixin
from kubatron.analysis.analysis_stat_spectrum import (
    G_TO_MS2,
    accel_spectrum_to_velocity as _accel_to_velocity,
    compute_spectrum,
    to_g as _to_g,
    velocity_rms,
)


def _parse_data_rows(data_lines: list):
    """Разобрать строки данных .rd2: быстрый путь numpy, иначе построчно."""
    fast = parse_numeric_rows(data_lines)
    if fast is not None:
        _, timestamps, values = fast
        return timestamps, values
    timestamps, values = [], []
    for line in data_lines:
        if not line.strip(): continue
        parts = line.strip().rstrip(',').split(', ')
        if len(parts) >= 3:
            try:
                timestamps.append(float(parts[1]))
                values.append(float(parts[2]))
            except (ValueError, IndexError): continue
    return np.array(timestamps), np.array(values)


def extract_number(value: str) -> float:
    """Извлечь число из строки с единицами (например, '25600 Hz' -> 25600.0)"""
    match = re.match(r'([\d.]+)', str(value).strip())
    return float(match.group(1)) if match else 0.0


def _parse_key_value_line(metadata: dict, line: str, mapping: dict):
    """Универсальный парсер строки формата Key, Value, Unit, Key, Value..."""
    parts = [p.strip() for p in line.split(',')]
    for i, part in enumerate(parts):
        if part in mapping and i + 1 < len(parts):
            metadata[mapping[part]] = parts[i + 1]


class RD2Parser(HeaderParserMixin):
    """Парсер файлов .rd2/.rw2 SMP12C"""

    def __init__(self, filepath: str):
        self.filepath = filepath
        self.metadata: Dict = {}
        self.data: Optional[np.ndarray] = None
        self.timestamps: Optional[np.ndarray] = None

    def parse(self) -> Dict:
        if not Path(self.filepath).exists():
            raise FileNotFoundError(f"Файл не найден: {self.filepath}")
        with open(self.filepath, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        self._parse_header(lines[:5])
        self._parse_data(lines[5:])
        return {'metadata': self.metadata, 'timestamps': self.timestamps, 'values': self.data}

    def _parse_data(self, data_lines: list):
        self.timestamps, self.data = _parse_data_rows(data_lines)


class RD2ParserFromContent(HeaderParserMixin):
    """Парсер для чтения .rd2 из строкового содержимого (для ZIP)."""

    def __init__(self, content: str):
        self.content = content
        self.metadata: Dict = {}
        self.data: Optional[np.ndarray] = None
        self.timestamps: Optional[np.ndarray] = None

    def parse(self) -> Dict:
        lines = self.content.split('\n')
        lines = [l for l in lines if l.strip()]
        if len(lines) < 5:
            raise ValueError("Недостаточно строк в файле")
        self._parse_header(lines[:5])
        self._parse_data(lines[5:])
        return {'metadata': self.metadata, 'timestamps': self.timestamps, 'values': self.data}

    def _parse_data(self, data_lines: list):
        self.timestamps, self.data = _parse_data_rows(data_lines)


def _parse_zip_member(archive_path: str, rd2_file: str) -> Dict:
    """Воркер потока: прочитать и разобрать один .rd2 из ZIP-архива."""
    with zipfile.ZipFile(archive_path, 'r') as zf:
        with zf.open(rd2_file) as f:
            content = f.read().decode('utf-8', errors='ignore')
    return RD2ParserFromContent(content).parse()


class MultiSensorRD2Parser:
    """Парсер ZIP-архивов с данными нескольких датчиков (1-8, 3 фильтра)."""

    def __init__(self, archive_path: str):
        self.archive_path = Path(archive_path)
        self.turbine_metadata: Dict = {}
        self.sensor_data: Dict[int, Dict] = {i: {} for i in range(1, 9)}
        self._parsed = False

    def parse(self) -> bool:
        try:
            if not self.archive_path.exists():
                raise FileNotFoundError(f"Файл не найден: {self.archive_path}")
            if self.archive_path.suffix.lower() == '.zip':
                return self._parse_zip()
            elif self.archive_path.suffix.lower() == '.rd2':
                return self._parse_single_rd2()
            else:
                raise ValueError(f"Неподдерживаемый формат: {self.archive_path.suffix}")
        except Exception as e:
            print(f"Ошибка парсинга: {e}")
            return False

    def _parse_zip(self) -> bool:
        with zipfile.ZipFile(self.archive_path, 'r') as zf:
            rd2_files = [f for f in zf.namelist() if f.endswith('.rd2')]
        if not rd2_files:
            raise ValueError("В архиве не найдено файлов .rd2")

        tasks = []
        for rd2_file in rd2_files:
            sensor_id = self._extract_sensor_id(rd2_file)
            filter_type = self._extract_filter_type(rd2_file)
            if sensor_id and filter_type:
                tasks.append((rd2_file, sensor_id, filter_type))

        if len(tasks) >= PARALLEL_MIN_CHANNELS and (os.cpu_count() or 1) > 1:
            workers = min(MAX_PARSE_WORKERS, len(tasks))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(_parse_zip_member, str(self.archive_path), rd2_file)
                    for rd2_file, _, _ in tasks
                ]
                parsed = [future.result() for future in futures]
            for (_, sensor_id, filter_type), data in zip(tasks, parsed):
                self._apply_member_data(sensor_id, filter_type, data)
        else:
            with zipfile.ZipFile(self.archive_path, 'r') as zf:
                for rd2_file, sensor_id, filter_type in tasks:
                    with zf.open(rd2_file) as f:
                        content = f.read().decode('utf-8', errors='ignore')
                    data = RD2ParserFromContent(content).parse()
                    self._apply_member_data(sensor_id, filter_type, data)

        self._parsed = True
        return True

    def _apply_member_data(
        self, sensor_id: int, filter_type: str, data: Dict
    ) -> None:
        """Применить разобранный канал в исходном порядке файлов архива."""
        if not self.turbine_metadata:
            self.turbine_metadata = data['metadata']
        if filter_type not in self.sensor_data[sensor_id]:
            self.sensor_data[sensor_id][filter_type] = {
                'timestamps': data['timestamps'],
                'values': data['values'],
                'metadata': data['metadata']
            }

    def _parse_single_rd2(self) -> bool:
        parser = RD2Parser(str(self.archive_path))
        data = parser.parse()
        self.turbine_metadata = data['metadata']
        filter_type = self._extract_filter_type(self.archive_path.name)
        sensor_id = self._extract_sensor_id(self.archive_path.name)
        if sensor_id and filter_type:
            self.sensor_data[sensor_id][filter_type] = {
                'timestamps': data['timestamps'],
                'values': data['values'],
                'metadata': data['metadata']
            }
        self._parsed = True
        return True

    def _extract_sensor_id(self, filename: str) -> Optional[int]:
        match = re.search(r'SENSOR_(\d{2})', filename, re.IGNORECASE)
        return int(match.group(1)) if match else None

    def _extract_filter_type(self, filename: str) -> Optional[str]:
        filename_upper = filename.upper()
        if '_FILTER_' in filename_upper:
            return 'FILTER'
        elif '_LOW_' in filename_upper:
            return 'LOW'
        elif '_HIGH_' in filename_upper:
            return 'HIGH'
        return None

    def get_turbine_metrics(self) -> Dict:
        if not self.turbine_metadata:
            return {'power_kw': 0.0, 'generator_speed_rpm': 0.0, 'wind_speed_ms': 0.0,
                    'cumulative_power_kwh': 0.0, 'turbine_id': '', 'wtg_id': '', 'record_datetime': None}
        return {
            'power_kw': float(self.turbine_metadata.get('active_power', 0)),
            'generator_speed_rpm': float(self.turbine_metadata.get('generator_speed', 0)),
            'wind_speed_ms': float(self.turbine_metadata.get('wind_speed', 0)),
            'cumulative_power_kwh': float(self.turbine_metadata.get('cumulative_power', 0)),
            'turbine_id': self.turbine_metadata.get('turbine_id', ''),
            'wtg_id': self.turbine_metadata.get('wtg_id', ''),
            'record_datetime': self.turbine_metadata.get('record_datetime', None)
        }

    def get_sensor_data(self, sensor_id: int) -> Optional[Dict]:
        if not (1 <= sensor_id <= 8):
            return None
        sensor = self.sensor_data.get(sensor_id, {})
        result = {'sensor_id': sensor_id, 'acceleration': None, 'acceleration_time': None,
                  'acceleration_fs': None, 'velocity': None, 'velocity_time': None,
                  'velocity_fs': None, 'high_freq': None, 'high_freq_time': None, 'high_freq_fs': None}
        if 'FILTER' in sensor:
            result['acceleration'] = sensor['FILTER']['values']
            result['acceleration_time'] = sensor['FILTER']['timestamps']
            result['acceleration_fs'] = sensor['FILTER']['metadata'].get('sampling_frequency', 25600)
        if 'LOW' in sensor:
            result['velocity'] = sensor['LOW']['values']
            result['velocity_time'] = sensor['LOW']['timestamps']
            result['velocity_fs'] = sensor['LOW']['metadata'].get('sampling_frequency', 25600)
        if 'HIGH' in sensor:
            result['high_freq'] = sensor['HIGH']['values']
            result['high_freq_time'] = sensor['HIGH']['timestamps']
            result['high_freq_fs'] = sensor['HIGH']['metadata'].get('sampling_frequency', 25600)
        return result

    def get_available_sensors(self) -> List[int]:
        return [sid for sid in range(1, 9) if self.sensor_data[sid]]


class VibrationAnalyzer:
    """Анализатор вибрационных данных — фасад над ядром M3.

    Расчёт спектра, виброскорости, зон ISO и переводов единиц выполняется
    в ``kubatron.analysis.analysis_stat_spectrum`` (M3) и ``kubatron.store.scales``;
    класс сохранён для обратной совместимости тестов и внешнего API.
    ``calculate_rms`` и ``find_spectrum_peaks`` — исторические методы,
    в интерфейсе не используются.
    """

    # Ускорение свободного падения, м/с² (для перевода g -> м/с²)
    G = G_TO_MS2
    # Единицы сырых данных .rd2 (измерено, см. docs/ALGORITHMS.md §4):
    # 'm/s2' — акселерометры SMP12C пишут в м/с², не в g.
    INPUT_UNITS = 'm/s2'
    # Legacy-атрибуты: значения берутся из config/quality_gates.json
    # и config/kubatron_frequencies.json; в интерфейсе не используются.
    ISO_BOUNDS = (2.3, 4.5, 7.8)
    ISO_BAND = (10.0, 1000.0)

    @staticmethod
    def calculate_rms(values: np.ndarray, window_size: int = 1024) -> Dict:
        """Исторический расчёт RMS по окнам (в UI не используется)."""
        rms_values = []
        step = window_size // 2
        for i in range(0, len(values) - window_size, step):
            window = values[i:i + window_size]
            rms = np.sqrt(np.mean(window ** 2))
            rms_values.append({'index': i, 'rms': rms})
        total_rms = np.sqrt(np.mean(values ** 2))
        return {'rms_values': rms_values, 'total_rms': total_rms,
                'peak': np.max(np.abs(values)), 'peak_to_peak': np.max(values) - np.min(values)}

    @staticmethod
    def calculate_spectrum(values: np.ndarray, sampling_freq: float) -> Tuple[np.ndarray, np.ndarray]:
        """FFT: временной сигнал -> частотный спектр (M3, прямоугольное окно).

        Эквивалентен прежнему расчёту: амплитудный спектр без постоянной
        составляющей (нулевой бин отброшен), кроме последнего бина (Nyquist),
        который M3 не удваивает.
        """
        spectrum = compute_spectrum(values, sampling_freq, window='none', detrend=False)
        return spectrum.frequencies[1:], spectrum.amplitudes[1:]

    @staticmethod
    def determine_zone(rms_value: float) -> str:
        """Зона ISO 10816-21 по виброскорости (пороги из конфига, границы ≤)."""
        from kubatron.store.scales import zone_for_velocity
        return zone_for_velocity(rms_value)

    @classmethod
    def accel_spectrum_to_velocity(cls, frequencies: np.ndarray,
                                   amplitudes: np.ndarray) -> np.ndarray:
        """Спектр ускорения -> спектр виброскорости (мм/с, амплитуда), M3."""
        unit_scale = cls.G if cls.INPUT_UNITS == 'g' else 1.0
        return _accel_to_velocity(frequencies, amplitudes, unit_scale=unit_scale)

    @classmethod
    def iso_velocity_rms(cls, frequencies: np.ndarray, amplitudes: np.ndarray,
                         band: Tuple[float, float] = None) -> float:
        """СКЗ виброскорости в полосе 10-1000 Гц, мм/с (M3, полоса из конфига)."""
        unit_scale = cls.G if cls.INPUT_UNITS == 'g' else 1.0
        try:
            result = velocity_rms(
                frequencies, amplitudes,
                unit_scale=unit_scale,
                band=band,
                enbw=1.0,
            )
        except ValueError:
            return 0.0
        return float(result.rms_mm_s)

    @classmethod
    def to_g(cls, values: np.ndarray) -> np.ndarray:
        """Пересчитать ускорение из единиц INPUT_UNITS в g (для отображения)."""
        if cls.INPUT_UNITS == 'm/s2':
            return _to_g(values)
        return np.asarray(values, dtype=float)

    @staticmethod
    def find_spectrum_peaks(frequencies: np.ndarray, amplitudes: np.ndarray, top_n: int = 10) -> List[Dict]:
        """Исторический топ-N пиков по амплитуде (в UI не используется)."""
        indices = np.argsort(amplitudes)[::-1][:top_n]
        return [{'frequency': frequencies[idx], 'amplitude': amplitudes[idx]} for idx in indices]
