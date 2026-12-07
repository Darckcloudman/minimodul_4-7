# -*- coding: utf-8 -*-
"""
Единый разбор 5-строчной шапки записей SMP12C.

Шапка — это первые пять строк каждого файла .rd2/.rw2/.txt:

    1) ID замера, дата/время, парк, WTG, датчик
    2) Sampling Time / Sampling Frequency / Samples / Duration
    3) Generator Speed / Active Power / Wind Speed / Cumulative Power
    4) Device / Serial Number / MAC / IP / FW version
    5) Number of Configuration / Configuration Table Version /
       Layout Version / Exception Applied / PLC IP Address

Модуль не читает отсчёты и не знает про ZIP. Его задача — превратить
шапку в один и тот же словарь метаданных для всех слоёв приложения.
Именно поэтому RD2Parser и RD2ParserFromContent больше не содержат
собственных копий _parse_header.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional


def extract_number(value: Any) -> float:
    """Извлечь число из строки с единицами (например, '25600 Hz' -> 25600.0)."""
    match = re.match(r'([\d.]+)', str(value).strip())
    return float(match.group(1)) if match else 0.0


def parse_key_value_line(metadata: Dict[str, Any], line: str, mapping: Dict[str, str]) -> None:
    """Разобрать строку формата ``Key, Value, Unit, Key, Value...``."""
    parts = [part.strip() for part in line.split(',')]
    for index, part in enumerate(parts):
        if part in mapping and index + 1 < len(parts):
            metadata[mapping[part]] = parts[index + 1]


def _split_fields(line: str) -> List[str]:
    """Разделить строку шапки по запятой, убрав пробелы вокруг полей."""
    return [part.strip() for part in line.split(',')]


def _field(fields: List[str], index: int, default: str = '0') -> str:
    """Безопасно взять поле по индексу."""
    return fields[index] if index < len(fields) else default


def parse_datetime(value: Optional[str]) -> Optional[datetime]:
    """Разобрать дату/время из шапки; вернуть None, если формат неизвестен."""
    if not value:
        return None

    text = str(value).strip()
    for fmt in ('%d/%m/%Y %H:%M:%S', '%Y-%m-%d %H:%M:%S', '%d.%m.%Y %H:%M:%S'):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_header_lines(header_lines: List[str]) -> Dict[str, Any]:
    """
    Разобрать первые пять строк записи SMP12C.

    Поддерживаются оба встречающихся варианта шапки:
    - именованные поля (``Sampling Frequency, 25600, Hz``);
    - старый позиционный формат (``0.001 s, 25600 Hz, ...``).

    Args:
        header_lines: первые пять непустых строк файла.

    Returns:
        Словарь метаданных с ключами, которые уже используются приложением:
        ``record_number``, ``record_datetime``, ``turbine_id``, ``wtg_id``,
        ``sensor_name``, ``sampling_frequency``, ``samples``, ``generator_speed``,
        ``active_power``, ``config_number``, ``layout_version`` и т.д.

    Raises:
        ValueError: если строк меньше пяти или первая строка неполная.
    """
    if len(header_lines) < 5:
        raise ValueError(
            f"Шапка записи SMP12C должна содержать 5 строк, получено {len(header_lines)}"
        )

    metadata: Dict[str, Any] = {}

    # Строка 1: основная информация.
    line1 = _split_fields(header_lines[0])
    if len(line1) < 5:
        raise ValueError(
            "Первая строка шапки должна содержать 5 полей: "
            "ID, дата/время, парк, WTG, датчик"
        )

    metadata['record_number'] = line1[0]
    metadata['sensor_serial'] = line1[0]
    metadata['record_datetime'] = line1[1]
    metadata['turbine_id'] = line1[2]
    metadata['wtg_id'] = line1[3]
    metadata['sensor_name'] = line1[4]

    # Строка 2: параметры дискретизации.
    line2_mapping = {
        'Sampling Time': 'sampling_time',
        'Sampling Frequency': 'sampling_frequency',
        'Samples': 'samples',
        'Duration': 'record_length',
    }
    parse_key_value_line(metadata, header_lines[1], line2_mapping)
    if 'sampling_time' not in metadata:
        # Fallback: старый формат без названий полей.
        line2 = _split_fields(header_lines[1])
        metadata['sampling_time'] = extract_number(_field(line2, 0))
        metadata['sampling_frequency'] = extract_number(_field(line2, 1))
        metadata['samples'] = int(extract_number(_field(line2, 2)))
        metadata['record_length'] = extract_number(_field(line2, 4))
    else:
        metadata['sampling_time'] = float(extract_number(metadata['sampling_time']))
        metadata['sampling_frequency'] = float(extract_number(metadata['sampling_frequency']))
        metadata['samples'] = int(extract_number(metadata['samples']))
        metadata['record_length'] = float(extract_number(metadata['record_length']))

    # Строка 3: параметры турбины.
    line3_mapping = {
        'Generator Speed': 'generator_speed',
        'Active Power': 'active_power',
        'Wind Speed': 'wind_speed',
        'Cumulative Power': 'cumulative_power',
    }
    parse_key_value_line(metadata, header_lines[2], line3_mapping)
    if 'generator_speed' not in metadata:
        # Fallback: старый формат без названий полей.
        line3 = _split_fields(header_lines[2])
        metadata['generator_speed'] = int(extract_number(_field(line3, 0)))
        metadata['active_power'] = int(extract_number(_field(line3, 1)))
        metadata['wind_speed'] = extract_number(_field(line3, 2))
        metadata['cumulative_power'] = extract_number(_field(line3, 4))
    else:
        metadata['generator_speed'] = int(extract_number(metadata['generator_speed']))
        metadata['active_power'] = int(extract_number(metadata['active_power']))
        metadata['wind_speed'] = extract_number(metadata['wind_speed'])
        metadata['cumulative_power'] = extract_number(metadata['cumulative_power'])

    # Строка 4: информация об устройстве.
    line4_mapping = {
        'Device': 'device',
        'Serial Number': 'device_serial',
        'MAC': 'mac_address',
        'IP': 'ip_address',
        'FW version': 'firmware_version',
    }
    parse_key_value_line(metadata, header_lines[3], line4_mapping)
    if 'device' not in metadata:
        # Fallback: старый формат без названий полей.
        line4 = _split_fields(header_lines[3])
        metadata['device'] = _field(line4, 0).replace('Device: ', '')
        if len(line4) > 1:
            metadata['device_serial'] = line4[1].replace('SN: ', '')
        if len(line4) > 2:
            metadata['mac_address'] = line4[2].replace('MAC: ', '')
        if len(line4) > 3:
            metadata['ip_address'] = line4[3].replace('IP: ', '')
        if len(line4) > 4:
            metadata['firmware_version'] = line4[4].replace('FW: ', '')

    # Строка 5: конфигурация.
    line5_mapping = {
        'Number of Configuration': 'config_number',
        'Configuration Table Version': 'config_table_version',
        'Layout Version': 'layout_version',
        'Exception Applied': 'exception_applied',
        'PLC IP Address': 'plc_ip',
    }
    parse_key_value_line(metadata, header_lines[4], line5_mapping)
    if 'config_number' not in metadata:
        # Fallback: старый формат без названий полей.
        line5 = _split_fields(header_lines[4])
        metadata['config_number'] = int(extract_number(_field(line5, 0).replace('Config: ', '')))
        if len(line5) > 1:
            metadata['config_table_version'] = int(
                extract_number(line5[1].replace('Table: ', ''))
            )
        if len(line5) > 2:
            metadata['layout_version'] = int(extract_number(line5[2].replace('Layout: ', '')))
        if len(line5) > 3:
            metadata['exception_applied'] = int(
                extract_number(line5[3].replace('Exception: ', ''))
            )
        if len(line5) > 4:
            metadata['plc_ip'] = line5[4].replace('PLC: ', '')
    else:
        metadata['config_number'] = int(extract_number(metadata['config_number']))
        metadata['config_table_version'] = int(
            extract_number(metadata['config_table_version'])
        )
        metadata['layout_version'] = int(extract_number(metadata['layout_version']))
        metadata['exception_applied'] = int(extract_number(metadata['exception_applied']))

    return metadata


class HeaderParserMixin:
    """
    Миксин для классов, читающих записи SMP12C.

    Класс-наследник должен создать ``self.metadata = {}`` в ``__init__``
    и вызвать ``self._parse_header(lines[:5])``. Реализация одна на весь
    проект — дублирование между RD2Parser и RD2ParserFromContent убрано.
    """

    metadata: Dict[str, Any]

    def _parse_header(self, header_lines: List[str]) -> None:
        """Разобрать шапку и заменить ``self.metadata`` результатом."""
        self.metadata = parse_header_lines(header_lines)
