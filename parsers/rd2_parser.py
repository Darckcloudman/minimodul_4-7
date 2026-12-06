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
import re
import zipfile
from pathlib import Path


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


class RD2Parser:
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

    def _parse_header(self, header_lines: list):
        line1 = header_lines[0].strip().split(', ')
        self.metadata['record_number'] = line1[0]
        self.metadata['sensor_serial'] = line1[0]
        self.metadata['record_datetime'] = line1[1]
        self.metadata['turbine_id'] = line1[2]
        self.metadata['wtg_id'] = line1[3]
        self.metadata['sensor_name'] = line1[4]

        line2_mapping = {'Sampling Time': 'sampling_time', 'Sampling Frequency': 'sampling_frequency',
                         'Samples': 'samples', 'Duration': 'record_length'}
        _parse_key_value_line(self.metadata, header_lines[1], line2_mapping)
        if 'sampling_time' not in self.metadata:
            line2 = header_lines[1].strip().split(', ')
            self.metadata['sampling_time'] = extract_number(line2[0])
            self.metadata['sampling_frequency'] = extract_number(line2[1])
            self.metadata['samples'] = int(extract_number(line2[2]))
            self.metadata['record_length'] = extract_number(line2[4]) if len(line2) > 4 else 0.0
        else:
            self.metadata['sampling_time'] = float(extract_number(self.metadata['sampling_time']))
            self.metadata['sampling_frequency'] = float(extract_number(self.metadata['sampling_frequency']))
            self.metadata['samples'] = int(extract_number(self.metadata['samples']))
            self.metadata['record_length'] = float(extract_number(self.metadata['record_length']))

        line3_mapping = {'Generator Speed': 'generator_speed', 'Active Power': 'active_power',
                         'Wind Speed': 'wind_speed', 'Cumulative Power': 'cumulative_power'}
        _parse_key_value_line(self.metadata, header_lines[2], line3_mapping)
        if 'generator_speed' not in self.metadata:
            line3 = header_lines[2].strip().split(', ')
            self.metadata['generator_speed'] = int(extract_number(line3[0]))
            self.metadata['active_power'] = int(extract_number(line3[1]))
            self.metadata['wind_speed'] = extract_number(line3[2])
            self.metadata['cumulative_power'] = extract_number(line3[4]) if len(line3) > 4 else 0.0
        else:
            self.metadata['generator_speed'] = int(extract_number(self.metadata['generator_speed']))
            self.metadata['active_power'] = int(extract_number(self.metadata['active_power']))
            self.metadata['wind_speed'] = extract_number(self.metadata['wind_speed'])
            self.metadata['cumulative_power'] = extract_number(self.metadata['cumulative_power'])

        line4_mapping = {'Device': 'device', 'Serial Number': 'device_serial',
                         'MAC': 'mac_address', 'IP': 'ip_address', 'FW version': 'firmware_version'}
        _parse_key_value_line(self.metadata, header_lines[3], line4_mapping)
        if 'device' not in self.metadata:
            line4 = header_lines[3].strip().split(', ')
            self.metadata['device'] = line4[0].replace('Device: ', '')
            if len(line4) > 1: self.metadata['device_serial'] = line4[1].replace('SN: ', '')
            if len(line4) > 2: self.metadata['mac_address'] = line4[2].replace('MAC: ', '')
            if len(line4) > 3: self.metadata['ip_address'] = line4[3].replace('IP: ', '')
            if len(line4) > 4: self.metadata['firmware_version'] = line4[4].replace('FW: ', '')

        line5_mapping = {'Number of Configuration': 'config_number',
                         'Configuration Table Version': 'config_table_version',
                         'Layout Version': 'layout_version', 'Exception Applied': 'exception_applied',
                         'PLC IP Address': 'plc_ip'}
        _parse_key_value_line(self.metadata, header_lines[4], line5_mapping)
        if 'config_number' not in self.metadata:
            line5 = header_lines[4].strip().split(', ')
            self.metadata['config_number'] = int(extract_number(line5[0].replace('Config: ', '')))
            if len(line5) > 1: self.metadata['config_table_version'] = int(extract_number(line5[1].replace('Table: ', '')))
            if len(line5) > 2: self.metadata['layout_version'] = int(extract_number(line5[2].replace('Layout: ', '')))
            if len(line5) > 3: self.metadata['exception_applied'] = int(extract_number(line5[3].replace('Exception: ', '')))
            if len(line5) > 4: self.metadata['plc_ip'] = line5[4].replace('PLC: ', '')
        else:
            self.metadata['config_number'] = int(extract_number(self.metadata['config_number']))
            self.metadata['config_table_version'] = int(extract_number(self.metadata['config_table_version']))
            self.metadata['layout_version'] = int(extract_number(self.metadata['layout_version']))
            self.metadata['exception_applied'] = int(extract_number(self.metadata['exception_applied']))

    def _parse_data(self, data_lines: list):
        timestamps, values = [], []
        for line in data_lines:
            if not line.strip(): continue
            parts = line.strip().rstrip(',').split(', ')
            if len(parts) >= 3:
                try:
                    timestamps.append(float(parts[1]))
                    values.append(float(parts[2]))
                except (ValueError, IndexError): continue
        self.timestamps = np.array(timestamps)
        self.data = np.array(values)


class RD2ParserFromContent:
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

    def _parse_header(self, header_lines: list):
        line1 = header_lines[0].strip().split(', ')
        self.metadata['record_number'] = line1[0]
        self.metadata['sensor_serial'] = line1[0]
        self.metadata['record_datetime'] = line1[1]
        self.metadata['turbine_id'] = line1[2]
        self.metadata['wtg_id'] = line1[3]
        self.metadata['sensor_name'] = line1[4]

        line2_mapping = {'Sampling Time': 'sampling_time', 'Sampling Frequency': 'sampling_frequency',
                         'Samples': 'samples', 'Duration': 'record_length'}
        _parse_key_value_line(self.metadata, header_lines[1], line2_mapping)
        if 'sampling_time' not in self.metadata:
            line2 = header_lines[1].strip().split(', ')
            self.metadata['sampling_time'] = extract_number(line2[0])
            self.metadata['sampling_frequency'] = extract_number(line2[1])
            self.metadata['samples'] = int(extract_number(line2[2]))
            self.metadata['record_length'] = extract_number(line2[4]) if len(line2) > 4 else 0.0
        else:
            self.metadata['sampling_time'] = float(extract_number(self.metadata['sampling_time']))
            self.metadata['sampling_frequency'] = float(extract_number(self.metadata['sampling_frequency']))
            self.metadata['samples'] = int(extract_number(self.metadata['samples']))
            self.metadata['record_length'] = float(extract_number(self.metadata['record_length']))

        line3_mapping = {'Generator Speed': 'generator_speed', 'Active Power': 'active_power',
                         'Wind Speed': 'wind_speed', 'Cumulative Power': 'cumulative_power'}
        _parse_key_value_line(self.metadata, header_lines[2], line3_mapping)
        if 'generator_speed' not in self.metadata:
            line3 = header_lines[2].strip().split(', ')
            self.metadata['generator_speed'] = int(extract_number(line3[0]))
            self.metadata['active_power'] = int(extract_number(line3[1]))
            self.metadata['wind_speed'] = extract_number(line3[2])
            self.metadata['cumulative_power'] = extract_number(line3[4]) if len(line3) > 4 else 0.0
        else:
            self.metadata['generator_speed'] = int(extract_number(self.metadata['generator_speed']))
            self.metadata['active_power'] = int(extract_number(self.metadata['active_power']))
            self.metadata['wind_speed'] = extract_number(self.metadata['wind_speed'])
            self.metadata['cumulative_power'] = extract_number(self.metadata['cumulative_power'])

        line4_mapping = {'Device': 'device', 'Serial Number': 'device_serial',
                         'MAC': 'mac_address', 'IP': 'ip_address', 'FW version': 'firmware_version'}
        _parse_key_value_line(self.metadata, header_lines[3], line4_mapping)
        if 'device' not in self.metadata:
            line4 = header_lines[3].strip().split(', ')
            self.metadata['device'] = line4[0].replace('Device: ', '')
            if len(line4) > 1: self.metadata['device_serial'] = line4[1].replace('SN: ', '')
            if len(line4) > 2: self.metadata['mac_address'] = line4[2].replace('MAC: ', '')
            if len(line4) > 3: self.metadata['ip_address'] = line4[3].replace('IP: ', '')
            if len(line4) > 4: self.metadata['firmware_version'] = line4[4].replace('FW: ', '')

        line5_mapping = {'Number of Configuration': 'config_number',
                         'Configuration Table Version': 'config_table_version',
                         'Layout Version': 'layout_version', 'Exception Applied': 'exception_applied',
                         'PLC IP Address': 'plc_ip'}
        _parse_key_value_line(self.metadata, header_lines[4], line5_mapping)
        if 'config_number' not in self.metadata:
            line5 = header_lines[4].strip().split(', ')
            self.metadata['config_number'] = int(extract_number(line5[0].replace('Config: ', '')))
            if len(line5) > 1: self.metadata['config_table_version'] = int(extract_number(line5[1].replace('Table: ', '')))
            if len(line5) > 2: self.metadata['layout_version'] = int(extract_number(line5[2].replace('Layout: ', '')))
            if len(line5) > 3: self.metadata['exception_applied'] = int(extract_number(line5[3].replace('Exception: ', '')))
            if len(line5) > 4: self.metadata['plc_ip'] = line5[4].replace('PLC: ', '')
        else:
            self.metadata['config_number'] = int(extract_number(self.metadata['config_number']))
            self.metadata['config_table_version'] = int(extract_number(self.metadata['config_table_version']))
            self.metadata['layout_version'] = int(extract_number(self.metadata['layout_version']))
            self.metadata['exception_applied'] = int(extract_number(self.metadata['exception_applied']))

    def _parse_data(self, data_lines: list):
        timestamps, values = [], []
        for line in data_lines:
            if not line.strip(): continue
            parts = line.strip().rstrip(',').split(', ')
            if len(parts) >= 3:
                try:
                    timestamps.append(float(parts[1]))
                    values.append(float(parts[2]))
                except (ValueError, IndexError): continue
        self.timestamps = np.array(timestamps)
        self.data = np.array(values)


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
            for rd2_file in rd2_files:
                sensor_id = self._extract_sensor_id(rd2_file)
                filter_type = self._extract_filter_type(rd2_file)
                if sensor_id and filter_type:
                    with zf.open(rd2_file) as f:
                        content = f.read().decode('utf-8', errors='ignore')
                        parser = RD2ParserFromContent(content)
                        data = parser.parse()
                        if not self.turbine_metadata:
                            self.turbine_metadata = data['metadata']
                        if filter_type not in self.sensor_data[sensor_id]:
                            self.sensor_data[sensor_id][filter_type] = {
                                'timestamps': data['timestamps'],
                                'values': data['values'],
                                'metadata': data['metadata']
                            }
            self._parsed = True
            return True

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
    """Анализатор вибрационных данных."""

    # Ускорение свободного падения, м/с² (для перевода g -> м/с²)
    G = 9.80665
    # Единицы сырых данных .rd2 (измерено, см. docs/ALGORITHMS.md §4):
    # 'm/s2' — акселерометры SMP12C пишут в м/с², не в g.
    INPUT_UNITS = 'm/s2'
    # Границы зон ISO 10816-21 по виброскорости, мм/с
    ISO_BOUNDS = (2.3, 4.5, 7.8)
    # Полоса оценки виброскорости по ГОСТ Р ИСО 10816-21, Гц
    ISO_BAND = (10.0, 1000.0)

    @staticmethod
    def calculate_rms(values: np.ndarray, window_size: int = 1024) -> Dict:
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
        """FFT: временной сигнал -> частотный спектр."""
        n = len(values)
        fft_result = np.fft.rfft(values)
        frequencies = np.fft.rfftfreq(n, d=1/sampling_freq)
        amplitudes = np.abs(fft_result) * 2 / n
        frequencies = frequencies[1:]
        amplitudes = amplitudes[1:]
        return frequencies, amplitudes

    @staticmethod
    def determine_zone(rms_value: float) -> str:
        if rms_value < 2.3: return 'A'
        elif rms_value < 4.5: return 'B'
        elif rms_value < 7.8: return 'C'
        else: return 'D'

    @classmethod
    def accel_spectrum_to_velocity(cls, frequencies: np.ndarray,
                                   amplitudes: np.ndarray) -> np.ndarray:
        """Спектр ускорения -> спектр виброскорости (мм/с, амплитуда).

        Интегрирование в частотной области: v = a / (2*pi*f).
        Вход — в единицах INPUT_UNITS ('m/s2' или 'g'), выход — мм/с.
        Нулевая и отрицательные частоты дают 0.
        """
        freq = np.asarray(frequencies, dtype=float)
        amp = np.asarray(amplitudes, dtype=float)
        accel_ms2 = amp * cls.G if cls.INPUT_UNITS == 'g' else amp
        velocity = np.zeros_like(accel_ms2)
        mask = freq > 0
        velocity[mask] = accel_ms2[mask] / (2 * np.pi * freq[mask]) * 1000.0
        return velocity

    @classmethod
    def iso_velocity_rms(cls, frequencies: np.ndarray, amplitudes: np.ndarray,
                         band: Tuple[float, float] = None) -> float:
        """СКЗ виброскорости в полосе 10-1000 Гц, мм/с (для зон ISO 10816-21).

        Для амплитудного спектра (пиковые значения) СКЗ бина = amp / sqrt(2),
        суммарное СКЗ — корень из суммы квадратов по бинам полосы.
        """
        f_min, f_max = band or cls.ISO_BAND
        freq = np.asarray(frequencies, dtype=float)
        velocity = cls.accel_spectrum_to_velocity(freq, amplitudes)
        mask = (freq >= f_min) & (freq <= f_max)
        if not np.any(mask):
            return 0.0
        return float(np.sqrt(0.5 * np.sum(velocity[mask] ** 2)))

    @classmethod
    def to_g(cls, values: np.ndarray) -> np.ndarray:
        """Пересчитать ускорение из единиц INPUT_UNITS в g (для отображения)."""
        arr = np.asarray(values, dtype=float)
        return arr / cls.G if cls.INPUT_UNITS == 'm/s2' else arr

    @staticmethod
    def find_spectrum_peaks(frequencies: np.ndarray, amplitudes: np.ndarray, top_n: int = 10) -> List[Dict]:
        indices = np.argsort(amplitudes)[::-1][:top_n]
        return [{'frequency': frequencies[idx], 'amplitude': amplitudes[idx]} for idx in indices]
