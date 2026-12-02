# -*- coding: utf-8 -*-
"""Тесты парсеров .rd2 / ZIP (SMP12C)."""

from pathlib import Path

import numpy as np
import pytest

from conftest import FS, SAMPLES, rd2_content
from parsers.rd2_parser import (
    MultiSensorRD2Parser,
    RD2Parser,
    RD2ParserFromContent,
    extract_number,
)


def test_extract_number():
    assert extract_number('25600 Hz') == 25600.0
    assert extract_number('0.00039063') == pytest.approx(0.00039063)
    assert extract_number('abc') == 0.0


def test_rd2_parser_reads_header_and_data(tmp_path):
    path = tmp_path / 'W1436 WTG35 SMP_20251003_36106_SENSOR_01_HIGH_W.rd2'
    path.write_text(rd2_content(), encoding='utf-8')

    parser = RD2Parser(str(path))
    result = parser.parse()

    meta = result['metadata']
    assert meta['record_number'] == '36106'
    assert meta['record_datetime'] == '03/10/2025 00:43:39'
    assert meta['wtg_id'] == 'WTG35'
    assert meta['turbine_id'] == 'W1436'
    assert meta['generator_speed'] == 1120
    assert meta['active_power'] == 3416
    assert meta['sampling_frequency'] == FS
    assert meta['samples'] == SAMPLES

    assert len(result['values']) == SAMPLES
    assert len(result['timestamps']) == SAMPLES
    assert result['values'][0] == pytest.approx(0.0, abs=1e-6)
    assert result['timestamps'][1] == pytest.approx(1 / FS, abs=1e-6)


def test_rd2_parser_missing_file():
    with pytest.raises(FileNotFoundError):
        RD2Parser('no_such_file.rd2').parse()


def test_rd2_parser_from_content():
    parser = RD2ParserFromContent(rd2_content(sensor_id=3, record='777'))
    result = parser.parse()
    assert result['metadata']['record_number'] == '777'
    assert result['metadata']['sensor_name'] == 'Sensor_03'
    assert len(result['values']) == SAMPLES


def test_rd2_parser_from_content_too_short():
    with pytest.raises(ValueError):
        RD2ParserFromContent('one\ntwo\n').parse()


def test_multisensor_zip(sample_zip):
    parser = MultiSensorRD2Parser(str(sample_zip))
    assert parser.parse() is True

    assert parser.get_available_sensors() == [1, 2, 3, 4, 5, 6, 7, 8]

    metrics = parser.get_turbine_metrics()
    assert metrics['wtg_id'] == 'WTG35'
    assert metrics['generator_speed_rpm'] == 1120.0
    assert metrics['power_kw'] == 3416.0
    assert metrics['record_datetime'] == '03/10/2025 00:43:39'

    sensor = parser.get_sensor_data(2)
    assert sensor is not None
    assert sensor['high_freq'] is not None
    assert len(sensor['high_freq']) == SAMPLES
    assert sensor['high_freq_fs'] == FS
    assert sensor['velocity'] is not None
    assert sensor['acceleration'] is not None


def test_multisensor_partial_zip(partial_zip):
    parser = MultiSensorRD2Parser(str(partial_zip))
    assert parser.parse() is True
    assert parser.get_available_sensors() == [1, 2]

    missing = parser.get_sensor_data(8)
    assert missing is not None          # словарь есть
    assert missing['high_freq'] is None  # но данных нет


def test_multisensor_single_rd2(tmp_path):
    path = tmp_path / 'W1436 WTG35 SMP_20251003_36106_SENSOR_05_HIGH_W.rd2'
    path.write_text(rd2_content(sensor_id=5), encoding='utf-8')

    parser = MultiSensorRD2Parser(str(path))
    assert parser.parse() is True
    assert parser.get_available_sensors() == [5]
    data = parser.get_sensor_data(5)
    assert len(data['high_freq']) == SAMPLES


def test_multisensor_unsupported_format(tmp_path):
    path = tmp_path / 'data.txt'
    path.write_text('test', encoding='utf-8')
    assert MultiSensorRD2Parser(str(path)).parse() is False
