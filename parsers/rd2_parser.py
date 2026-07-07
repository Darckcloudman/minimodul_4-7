# -*- coding: utf-8 -*-
"""
Парсер файлов .rd2/.rw2 SMP12C

Формат файла: текстовый CSV-подобный
Система вибродиагностики Siemens Gamesa Renewable Energy

Структура файла:
- Строки 1-5: Метаданные (датчик, частота дискретизации, турбина)
- Строки 6+: Данные вибрации (индекс, время, значение)
"""

import numpy as np
from typing import Dict, Tuple, Optional, List
import re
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
        """
        Инициализация парсера
        
        Args:
            filepath: путь к файлу .rd2 или .rw2
        """
        self.filepath = filepath
        self.metadata: Dict = {}
        self.data: Optional[np.ndarray] = None
        self.timestamps: Optional[np.ndarray] = None

    def parse(self) -> Dict:
        """
        Основная функция парсинга
        
        Returns:
            словарь с ключами:
            - metadata: dict с метаданными
            - timestamps: numpy array временных меток
            - values: numpy array значений виброскорости
        """
        if not Path(self.filepath).exists():
            raise FileNotFoundError(f"Файл не найден: {self.filepath}")

        with open(self.filepath, 'r', encoding='utf-8') as f:
            lines = f.readlines()

        # Парсинг заголовка (первые 5 строк)
        self._parse_header(lines[:5])

        # Парсинг данных (остальные строки)
        self._parse_data(lines[5:])

        return {
            'metadata': self.metadata,
            'timestamps': self.timestamps,
            'values': self.data
        }

    def _parse_header(self, header_lines: list):
        """Парсинг заголовка файла."""
        # Строка 1: Основная информация
        line1 = header_lines[0].strip().split(', ')
        self.metadata['record_number'] = line1[0]
        self.metadata['sensor_serial'] = line1[0]
        self.metadata['record_datetime'] = line1[1]
        self.metadata['turbine_id'] = line1[2]
        self.metadata['wtg_id'] = line1[3]
        self.metadata['sensor_name'] = line1[4]

        # Строка 2: Параметры дискретизации
        line2_mapping = {
            'Sampling Time': 'sampling_time',
            'Sampling Frequency': 'sampling_frequency',
            'Samples': 'samples',
            'Duration': 'record_length',
        }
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

        # Строка 3: Параметры турбины
        line3_mapping = {
            'Generator Speed': 'generator_speed',
            'Active Power': 'active_power',
            'Wind Speed': 'wind_speed',
            'Cumulative Power': 'cumulative_power',
        }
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

        # Строка 4: Информация об устройстве
        line4_mapping = {
            'Device': 'device',
            'Serial Number': 'device_serial',
            'MAC': 'mac_address',
            'IP': 'ip_address',
            'FW version': 'firmware_version',
        }
        _parse_key_value_line(self.metadata, header_lines[3], line4_mapping)
        if 'device' not in self.metadata:
            line4 = header_lines[3].strip().split(', ')
            self.metadata['device'] = line4[0].replace('Device: ', '')
            if len(line4) > 1:
                self.metadata['device_serial'] = line4[1].replace('SN: ', '')
            if len(line4) > 2:
                self.metadata['mac_address'] = line4[2].replace('MAC: ', '')
            if len(line4) > 3:
                self.metadata['ip_address'] = line4[3].replace('IP: ', '')
            if len(line4) > 4:
                self.metadata['firmware_version'] = line4[4].replace('FW: ', '')

        # Строка 5: Конфигурация
        line5_mapping = {
            'Number of Configuration': 'config_number',
            'Configuration Table Version': 'config_table_version',
            'Layout Version': 'layout_version',
            'Exception Applied': 'exception_applied',
            'PLC IP Address': 'plc_ip',
        }
        _parse_key_value_line(self.metadata, header_lines[4], line5_mapping)
        if 'config_number' not in self.metadata:
            line5 = header_lines[4].strip().split(', ')
            self.metadata['config_number'] = int(extract_number(line5[0].replace('Config: ', '')))
            if len(line5) > 1:
                self.metadata['config_table_version'] = int(extract_number(line5[1].replace('Table: ', '')))
            if len(line5) > 2:
                self.metadata['layout_version'] = int(extract_number(line5[2].replace('Layout: ', '')))
            if len(line5) > 3:
                self.metadata['exception_applied'] = int(extract_number(line5[3].replace('Exception: ', '')))
            if len(line5) > 4:
                self.metadata['plc_ip'] = line5[4].replace('PLC: ', '')
        else:
            self.metadata['config_number'] = int(extract_number(self.metadata['config_number']))
            self.metadata['config_table_version'] = int(extract_number(self.metadata['config_table_version']))
            self.metadata['layout_version'] = int(extract_number(self.metadata['layout_version']))
            self.metadata['exception_applied'] = int(extract_number(self.metadata['exception_applied']))

    def _parse_data(self, data_lines: list):
        """Парсинг данных вибрации"""
        timestamps = []
        values = []

        for line in data_lines:
            if not line.strip():
                continue

            parts = line.strip().rstrip(',').split(', ')
            if len(parts) >= 3:
                try:
                    timestamps.append(float(parts[1]))
                    values.append(float(parts[2]))
                except (ValueError, IndexError):
                    continue

        self.timestamps = np.array(timestamps)
        self.data = np.array(values)


class VibrationAnalyzer:
    """
    Анализатор вибрационных данных.
    
    Методы:
    - calculate_rms: расчёт среднеквадратичного значения
    - calculate_spectrum: FFT анализ спектра
    - determine_zone: определение зоны по ISO 10816
    - find_spectrum_peaks: поиск пиков в спектре
    """

    @staticmethod
    def calculate_rms(values: np.ndarray, window_size: int = 1024) -> Dict:
        """
        Вычисление скользящего СКЗ (среднеквадратичное значение)
        
        Args:
            values: массив значений виброскорости
            window_size: размер окна для расчета СКЗ
        
        Returns:
            словарь с результатами:
            - rms_values: список словарей с временными метками и СКЗ
            - total_rms: общее СКЗ для всего сигнала
            - peak: пиковое значение
            - peak_to_peak: размах
        """
        rms_values = []
        step = window_size // 2  # Перекрытие 50%

        for i in range(0, len(values) - window_size, step):
            window = values[i:i + window_size]
            rms = np.sqrt(np.mean(window ** 2))
            rms_values.append({
                'index': i,
                'rms': rms
            })

        total_rms = np.sqrt(np.mean(values ** 2))

        return {
            'rms_values': rms_values,
            'total_rms': total_rms,
            'peak': np.max(np.abs(values)),
            'peak_to_peak': np.max(values) - np.min(values)
        }

    @staticmethod
    def calculate_spectrum(values: np.ndarray, sampling_freq: float) -> Tuple[np.ndarray, np.ndarray]:
        """
        Вычисление спектра через FFT (быстрое преобразование Фурье)
        
        Алгоритм:
        1. Применяется rfft (real FFT) для вещественного сигнала
        2. Вычисляются частоты через rfftfreq
        3. Амплитуды нормализуются: |FFT| * 2 / N
        4. DC компонента (0 Гц) удаляется
        
        Args:
            values: массив значений виброскорости
            sampling_freq: частота дискретизации (Гц)
        
        Returns:
            (frequencies, amplitudes) - частоты и амплитуды
        """
        n = len(values)

        # FFT для вещественного сигнала
        fft_result = np.fft.rfft(values)

        # Частоты
        frequencies = np.fft.rfftfreq(n, d=1/sampling_freq)

        # Амплитуды (нормализация)
        amplitudes = np.abs(fft_result) * 2 / n

        # Удаление DC компоненты (0 Гц)
        frequencies = frequencies[1:]
        amplitudes = amplitudes[1:]

        return frequencies, amplitudes

    @staticmethod
    def determine_zone(rms_value: float) -> str:
        """
        Определение зоны состояния по ISO 10816-21:2015
        
        Зоны для виброскорости (мм/с):
        - Zone A: < 2.3 мм/с (Хорошо) - новое оборудование
        - Zone B: 2.3 - 4.5 мм/с (Удовлетворительно) - длительная работа
        - Zone C: 4.5 - 7.8 мм/с (Неудовлетворительно) - ограничная работа
        - Zone D: > 7.8 мм/с (Критично) - требуется остановка
        
        Args:
            rms_value: значение СКЗ виброскорости
        
        Returns:
            'A', 'B', 'C' или 'D'
        """
        if rms_value < 2.3:
            return 'A'
        elif rms_value < 4.5:
            return 'B'
        elif rms_value < 7.8:
            return 'C'
        else:
            return 'D'

    @staticmethod
    def find_spectrum_peaks(frequencies: np.ndarray, amplitudes: np.ndarray,
                           top_n: int = 10) -> List[Dict]:
        """
        Поиск пиков в спектре
        
        Args:
            frequencies: массив частот
            amplitudes: массив амплитуд
            top_n: количество пиков для возврата
        
        Returns:
            список пиков с частотой и амплитудой
        """
        indices = np.argsort(amplitudes)[::-1][:top_n]

        peaks = []
        for idx in indices:
            peaks.append({
                'frequency': frequencies[idx],
                'amplitude': amplitudes[idx]
            })

        return peaks
