# -*- coding: utf-8 -*-
"""
Тесты M0: единый слой чтения записей SMP12C.

Проверяем:
- разбор шапки и отсчётов;
- сохранение idx и подсчёт отброшенных строк;
- отсутствие переноса Fs/N/T/RPM/Power между файлами;
- определение rwd/rd2 по содержимому;
- CRC-32 -> ARCHIVE_CORRUPTED без исключения;
- реальные 24 файла из test_data/m2_record и внешние .txt;
- совпадение с текущим RD2Parser на контрольных файлах.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from kubatron.parsers.archive_reader import (
    ArchiveReader,
    decode_bytes,
    detect_archive_format,
)
from kubatron.parsers.channel_data import (
    ArchiveStatus,
    Channel,
    RecordType,
    classify_record_type,
    parse_channel_text,
    parse_numeric_rows,
)
from kubatron.parsers.header_parser import HeaderParserMixin, parse_header_lines
from parsers.rd2_parser import RD2Parser, RD2ParserFromContent

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA_DIR = REPO_ROOT / 'test_data' / 'm2_record'
EXTERNAL_TXT_DIR = Path(r'C:\Users\79537\Downloads\W1436 WTG36 SMP_20250901_38331_W')
REAL_CORRUPTED_ARCHIVE = Path(r'D:\RAW_DATA\202509\17\W1436 WTG35 SMP_RWD_20250917.zip')
REAL_FLAT_ARCHIVE = Path(r'D:\RAW_DATA\202509\01\W1436 WTG37 SMP_20250901_38408_W.zip')
REAL_RWD_ARCHIVE = Path(r'D:\RAW_DATA\202509\02\W1436 WTG1 SMP_RWD_20250902.zip')


def make_channel_text(
    *,
    record_id: str = '38408',
    wtg: str = 'WTG37',
    sensor: str = 'Sensor_04',
    fs: float = 25600.0,
    n: int = 100,
    rpm: int = 1123,
    power: int = 2334,
    values=None,
    dropped_after: int | None = None,
) -> str:
    """Собрать синтетический файл канала в формате SMP12C."""
    if values is None:
        values = np.sin(np.arange(n) * 0.1)

    header = (
        f"{record_id}, 01/09/2025 23:45:29, W1436, {wtg}, {sensor}\n"
        f"Sampling Time, {1.0 / fs:.8f}, s, Sampling Frequency, {fs:g}, Hz, "
        f"Samples, {n}, sp,  Duration, {n / fs:.6f}, s\n"
        f"Generator Speed, {rpm}, RPM, Active Power, {power}, KW, "
        f"Wind Speed, 0, m/s, Cumulative Power, 22516386, KWh\n"
        f"Device, 12C, Serial Number, IK2020900086, MAC, 00:0c:f2:00:7c:c0, "
        f"IP, 192.168.1.37, FW version, 6.0\n"
        f"Number of Configuration, 188, Configuration Table Version, 1802, "
        f"Layout Version, 8, Exception Applied, 0, PLC IP Address, 192.168.20.37 \n"
    )

    rows = []
    for index, value in enumerate(values):
        rows.append(f"{index}, {index / fs:.12f}, {value:.12f},\n")
        if dropped_after is not None and index == dropped_after:
            rows.append(f"999, {(index + 1) / fs:.12f}, ,\n")

    return header + ''.join(rows)


def make_record_zip_bytes(
    sensor_ids=(1, 2),
    fs: float = 2560.0,
    n: int = 32,
) -> bytes:
    """Собрать ZIP записи с указанными датчиками (по три канала)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for sensor_id in sensor_ids:
            for channel in ('LOW_W', 'HIGH_W', 'FILTER_W'):
                archive.writestr(
                    f'SENSOR_{sensor_id:02d}_{channel}.rd2',
                    make_channel_text(
                        sensor=f'Sensor_{sensor_id:02d}',
                        fs=fs,
                        n=n,
                    ),
                )
    return buffer.getvalue()


def flip_first_data_byte(zip_path: Path, member_name: str) -> None:
    """Испортить первый байт данных члена ZIP, чтобы CRC-32 не сошёлся."""
    data = bytearray(zip_path.read_bytes())
    with zipfile.ZipFile(zip_path) as archive:
        info = archive.getinfo(member_name)

    name_len = int.from_bytes(data[info.header_offset + 26:info.header_offset + 28], 'little')
    extra_len = int.from_bytes(data[info.header_offset + 28:info.header_offset + 30], 'little')
    data_start = info.header_offset + 30 + name_len + extra_len
    data[data_start] ^= 0xFF
    zip_path.write_bytes(data)


def test_parse_channel_text_fields():
    text = make_channel_text(fs=2560, n=64, rpm=1123, power=2334)

    channel = parse_channel_text(
        text,
        source='record.zip',
        archive_member='SENSOR_04_FILTER_W.rd2',
    )

    assert channel.sensor_id == 4
    assert channel.channel == Channel.FILTER_W
    assert channel.fs == 2560
    assert channel.n == 64
    assert channel.declared_n == 64
    assert channel.df == pytest.approx(2560 / 64)
    assert channel.duration == pytest.approx(64 / 2560)
    assert channel.record_id == '38408'
    assert channel.wtg == 'WTG37'
    assert channel.rpm == 1123
    assert channel.power_kw == 2334
    assert channel.timestamp == datetime(2025, 9, 1, 23, 45, 29)
    assert np.array_equal(channel.idx, np.arange(64))
    assert channel.header['layout_version'] == 8
    assert channel.header['config_number'] == 188
    assert channel.record_type == RecordType.UNKNOWN


def test_dropped_and_invalid_rows_are_counted():
    text = make_channel_text(n=10, dropped_after=2)
    lines = text.splitlines()
    lines.append('x, y, z')  # три поля, но значения не числа

    channel = parse_channel_text('\n'.join(lines), source='SENSOR_01_LOW_W.rd2')

    assert channel.dropped_rows == 1
    assert channel.invalid_rows == 1
    assert channel.n == 10
    assert channel.summary()['dropped_rows'] == 1


def test_truncated_file_uses_actual_length_and_flags_it():
    text = make_channel_text(n=100)
    lines = text.splitlines()
    truncated = '\n'.join(lines[:5 + 90]) + '\n'

    channel = parse_channel_text(truncated, source='SENSOR_04_HIGH_W.rd2')

    assert channel.n == 90
    assert channel.declared_n == 100
    assert channel.is_truncated is True
    assert channel.df == pytest.approx(channel.fs / 90)


def test_parameters_are_not_carried_between_files():
    first = parse_channel_text(
        make_channel_text(fs=25600, n=64, rpm=1123),
        source='SENSOR_04_FILTER_W.rd2',
    )
    second = parse_channel_text(
        make_channel_text(fs=256, n=64, rpm=1114),
        source='SENSOR_04_LOW_W.rd2',
    )

    assert first.fs == 25600
    assert second.fs == 256
    assert first.rpm == 1123
    assert second.rpm == 1114
    assert first.n == second.n == 64


@pytest.mark.parametrize(
    'path, expected',
    [
        (
            r'D:\RAW_DATA\smp12c\202612\01\WTG11\PERIODIC RAWDATA\record.zip',
            RecordType.PERIODIC,
        ),
        (
            r'D:\RAW_DATA\smp12c\202612\01\WTG11\WARNING RAWDATA\record.zip',
            RecordType.WARNING,
        ),
        (r'D:\RAW_DATA\SMP_RWD_20250917.zip', RecordType.UNKNOWN),
        (
            r'D:\RAW_DATA\W1436 WTG35 SMP_20250917_12345_W.zip',
            RecordType.UNKNOWN,
        ),
        (r'D:\RAW_DATA\masks\Ext_Raw_Data\record.zip', RecordType.EXTENDED),
        (
            r'D:\RAW_DATA\masks\Ext_SecondWindow\record.zip',
            RecordType.EXTENDED_SECOND_WINDOW,
        ),
        (r'D:\RAW_DATA\masks\ExtendedRW\record.zip', RecordType.EXTENDED),
    ],
)
def test_record_type_classification(path, expected):
    assert classify_record_type(path) == expected


def test_record_type_hint_has_priority():
    assert (
        classify_record_type(
            'record.zip',
            hint='ExtendedSecondWindow',
        )
        == RecordType.EXTENDED_SECOND_WINDOW
    )
    assert classify_record_type('record.zip', hint='Warning') == RecordType.WARNING


def test_header_parser_mixin_is_shared():
    assert issubclass(RD2Parser, HeaderParserMixin)
    assert issubclass(RD2ParserFromContent, HeaderParserMixin)


def test_header_parser_legacy_positional_format():
    header = [
        '00001, 2024-01-15 10:30:45, WTG06, SMP12C-001, SENSOR_01_LOW_W',
        '0.001 s, 25600 Hz, 131072 samples, 00001, 5.120 s',
        '1500 RPM, 2500 KW, 12.5 m/s, 00001234, 50000.0 kWh',
        'Device: SMP12C, SN: 12345678, MAC: 00:1A:2B:3C:4D:5E, IP: 192.168.1.100, FW: 2.5.1',
        'Config: 00001, Table: 00002, Layout: 00003, Exception: 0, PLC: 192.168.1.10',
    ]

    metadata = parse_header_lines(header)

    assert metadata['turbine_id'] == 'WTG06'
    assert metadata['sensor_name'] == 'SENSOR_01_LOW_W'
    assert metadata['sampling_frequency'] == 25600
    assert metadata['samples'] == 131072
    assert metadata['generator_speed'] == 1500
    assert metadata['layout_version'] == 3


def test_flat_zip_is_detected_and_read(tmp_path):
    archive_path = tmp_path / 'record.zip'
    archive_path.write_bytes(make_record_zip_bytes())

    assert detect_archive_format(archive_path) == 'rd2'

    result = ArchiveReader().read(archive_path)

    assert result.status == ArchiveStatus.OK, result.errors
    assert result.files_total == 6
    assert result.files_read == 6
    assert len(result.records) == 1

    record = result.records[0]
    assert record.channel_count == 6
    assert record.sensors() == [1, 2]
    assert record.channel(1, 'FILTER_W').fs == 2560


def test_rwd_container_is_detected_and_read(tmp_path):
    container_path = tmp_path / 'SMP_RWD_20250917.zip'
    with zipfile.ZipFile(container_path, 'w') as container:
        container.writestr(
            'W1436 WTG35 SMP_20250917_12345_W.zip',
            make_record_zip_bytes(),
        )

    assert detect_archive_format(container_path) == 'rwd'

    result = ArchiveReader().read(container_path)

    assert result.status == ArchiveStatus.OK, result.errors
    assert result.files_read == 6
    assert len(result.records) == 1
    assert result.records[0].channel_count == 6


def test_crc_error_returns_archive_corrupted(tmp_path):
    archive_path = tmp_path / 'corrupt.zip'
    with zipfile.ZipFile(archive_path, 'w', compression=zipfile.ZIP_STORED) as archive:
        archive.writestr('SENSOR_01_LOW_W.rd2', make_channel_text(n=10))

    flip_first_data_byte(archive_path, 'SENSOR_01_LOW_W.rd2')

    result = ArchiveReader().read(archive_path)

    assert result.status == ArchiveStatus.ARCHIVE_CORRUPTED
    assert result.errors
    assert result.records == []


@pytest.mark.skipif(
    not TEST_DATA_DIR.exists(),
    reason=f'Нет тестовых данных: {TEST_DATA_DIR}',
)
def test_real_record_directory():
    result = ArchiveReader().read(TEST_DATA_DIR)

    assert result.status == ArchiveStatus.OK, result.errors
    assert result.files_total == 24
    assert result.files_read == 24
    assert len(result.records) == 1

    record = result.records[0]
    assert record.record_id == '38408'
    assert record.wtg == 'WTG37'
    assert record.channel_count == 24
    assert record.sensors() == list(range(1, 9))
    assert record.missing_channels() == []
    assert record.errors == []

    for channel in record.channels:
        assert channel.is_truncated is False
        assert channel.n == channel.declared_n
        assert channel.df == pytest.approx(channel.fs / channel.n)


@pytest.mark.skipif(
    not TEST_DATA_DIR.exists(),
    reason=f'Нет тестовых данных: {TEST_DATA_DIR}',
)
def test_real_files_match_legacy_parser():
    files = sorted(TEST_DATA_DIR.glob('*.rd2'))[:10]
    assert len(files) == 10

    for path in files:
        legacy = RD2Parser(str(path)).parse()
        new = parse_channel_text(
            decode_bytes(path.read_bytes()),
            source=str(path),
            archive_member=path.name,
        )

        assert new.n == len(legacy['values'])
        np.testing.assert_allclose(new.values, legacy['values'], rtol=0, atol=0)
        assert new.rms == pytest.approx(np.sqrt(np.mean(legacy['values'] ** 2)))
        assert new.fs == legacy['metadata']['sampling_frequency']
        assert new.declared_n == legacy['metadata']['samples']
        assert np.array_equal(new.idx, np.arange(new.n))


@pytest.mark.skipif(
    not EXTERNAL_TXT_DIR.exists(),
    reason=f'Нет внешних .txt данных: {EXTERNAL_TXT_DIR}',
)
def test_external_txt_directory():
    result = ArchiveReader().read(EXTERNAL_TXT_DIR)

    assert result.status == ArchiveStatus.OK, result.errors
    assert result.files_total == 24
    assert result.files_read == 24
    assert len(result.records) == 1

    record = result.records[0]
    assert record.record_id == '38331'
    assert record.wtg == 'WTG36'
    assert record.channel_count == 24


@pytest.mark.skipif(
    not REAL_FLAT_ARCHIVE.exists(),
    reason=f'Нет реального rd2-архива: {REAL_FLAT_ARCHIVE}',
)
def test_real_flat_zip_archive():
    result = ArchiveReader().read(REAL_FLAT_ARCHIVE)

    assert result.status == ArchiveStatus.OK, result.errors
    assert result.files_read == 24
    assert len(result.records) == 1
    assert result.records[0].channel_count == 24


@pytest.mark.slow
@pytest.mark.skipif(
    not REAL_RWD_ARCHIVE.exists(),
    reason=f'Нет реального RWD-контейнера: {REAL_RWD_ARCHIVE}',
)
def test_real_rwd_container():
    result = ArchiveReader().read(REAL_RWD_ARCHIVE)

    assert result.status == ArchiveStatus.OK, result.errors
    assert result.records
    assert all(record.channel_count == 24 for record in result.records)
    assert result.files_read == 24 * len(result.records)


@pytest.mark.slow
@pytest.mark.skipif(
    not REAL_CORRUPTED_ARCHIVE.exists(),
    reason=f'Нет повреждённого архива: {REAL_CORRUPTED_ARCHIVE}',
)
def test_real_corrupted_archive():
    result = ArchiveReader().read(REAL_CORRUPTED_ARCHIVE)

    assert result.status == ArchiveStatus.ARCHIVE_CORRUPTED
    assert any('CRC' in error or 'поврежд' in error for error in result.errors)


def _slow_parse_rows(lines):
    """Эталонный построчный разбор (прежняя логика parse_channel_text)."""
    indices, timestamps, values = [], [], []
    dropped = invalid = 0
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.rstrip(',').split(',')]
        if len(parts) < 3:
            dropped += 1
            continue
        if parts[2] == '':
            dropped += 1
            continue
        try:
            index = int(float(parts[0]))
            timestamp = float(parts[1]) if parts[1] else float('nan')
            value = float(parts[2])
        except (ValueError, OverflowError):
            invalid += 1
            continue
        indices.append(index)
        timestamps.append(timestamp)
        values.append(value)
    return (
        np.asarray(indices, dtype=np.int64),
        np.asarray(timestamps, dtype=float),
        np.asarray(values, dtype=float),
        dropped,
        invalid,
    )


def test_fast_numeric_rows_match_slow_path():
    lines = [
        '0, 0.0000, 0.281342,',
        '1.0, 3.90625e-05, -0.5',
        '2, 7.8125E-05, 1e-3',
        '3, 0.0001171875, 0',
        '  4 ,  0.00015625 ,  0.75 , ',
        '5, 0.0001953125, 1.25, 9.9',   # лишнее 4-е поле — берём первые 3
        '',
    ]
    fast = parse_numeric_rows(lines)
    assert fast is not None
    expected = _slow_parse_rows(lines)
    np.testing.assert_array_equal(fast[0], expected[0])
    np.testing.assert_array_equal(fast[1], expected[1])
    np.testing.assert_array_equal(fast[2], expected[2])


@pytest.mark.parametrize(
    'rows',
    [
        ['0, 0.0, 1.0', '1, 0.1, ', '2, 0.2, 3.0'],      # пустое третье поле
        ['0, 0.0, 1.0', '1, 0.1,', '2, 0.2, 3.0'],       # третье поле пустое
        ['0, 0.0, 1.0', 'x, y, z', '2, 0.2, 3.0'],       # нечисловая строка
        ['0, 0.0, 1.0', '1, , 2.0', '2, 0.2, 3.0'],      # пустое время
        ['0, 0.0, 1.0', '1, 0.1', '2, 0.2, 3.0'],        # меньше трёх полей
        ['0, 0.0, 1.0', '   ', '2, 0.2, 3.0'],           # строка из пробелов
        ['0, 0.0, 1.0', '1, nan, 2.0'],                  # nan во времени
    ],
)
def test_fast_path_falls_back_on_nonstandard_rows(rows):
    assert parse_numeric_rows(rows) is None

    header = make_channel_text(n=3).splitlines()[:5]
    channel = parse_channel_text(
        '\n'.join(header + rows), source='SENSOR_01_LOW_W.rd2')
    expected = _slow_parse_rows(rows)

    np.testing.assert_array_equal(channel.idx, expected[0])
    np.testing.assert_array_equal(channel.timestamps, expected[1])
    np.testing.assert_array_equal(channel.values, expected[2])
    assert channel.dropped_rows == expected[3]
    assert channel.invalid_rows == expected[4]


def test_fast_path_parses_clean_channel_and_counts_zero_rows():
    values = np.sin(np.arange(500) * 0.05)
    text = make_channel_text(n=500, values=values)
    channel = parse_channel_text(text, source='SENSOR_04_FILTER_W.rd2')

    assert channel.n == 500
    assert channel.dropped_rows == 0
    assert channel.invalid_rows == 0
    np.testing.assert_array_equal(channel.idx, np.arange(500))
    np.testing.assert_allclose(channel.values, values, rtol=0, atol=1e-12)


def test_rd2_parser_fast_path_and_fallback():
    header = make_channel_text(n=3).splitlines()[:5]
    clean = RD2ParserFromContent(
        '\n'.join(header + ['0, 0.0, 1.5', '1, 0.1, 2.5', '2, 0.2, 3.5'])
    ).parse()
    np.testing.assert_array_equal(clean['timestamps'], [0.0, 0.1, 0.2])
    np.testing.assert_array_equal(clean['values'], [1.5, 2.5, 3.5])

    fallback = RD2ParserFromContent(
        '\n'.join(header + ['0, 0.0, 1.5', 'bad line', '1, 0.1, 2.5'])
    ).parse()
    np.testing.assert_array_equal(fallback['timestamps'], [0.0, 0.1])
    np.testing.assert_array_equal(fallback['values'], [1.5, 2.5])


def test_parallel_archive_reader_matches_sequential(tmp_path, monkeypatch):
    import kubatron.parsers.archive_reader as reader_mod

    archive_path = tmp_path / 'record.zip'
    archive_path.write_bytes(make_record_zip_bytes(sensor_ids=(1, 2, 3)))
    parallel = ArchiveReader().read(archive_path)

    monkeypatch.setattr(reader_mod, 'PARALLEL_MIN_CHANNELS', 10 ** 6)
    sequential = ArchiveReader().read(archive_path)

    assert parallel.status == sequential.status == ArchiveStatus.OK
    assert parallel.files_total == sequential.files_total == 9
    assert parallel.files_read == sequential.files_read == 9
    assert parallel.dropped_rows_total == sequential.dropped_rows_total
    assert parallel.errors == sequential.errors == []
    p_channels = parallel.records[0].channels
    s_channels = sequential.records[0].channels
    assert [(c.sensor_id, c.channel) for c in p_channels] == \
        [(c.sensor_id, c.channel) for c in s_channels]
    for a, b in zip(p_channels, s_channels):
        assert a.n == b.n and a.fs == b.fs and a.dropped_rows == b.dropped_rows
        np.testing.assert_array_equal(a.values, b.values)
        np.testing.assert_array_equal(a.idx, b.idx)
        np.testing.assert_array_equal(a.timestamps, b.timestamps)


def test_parallel_archive_reader_preserves_error_order(tmp_path, monkeypatch):
    import kubatron.parsers.archive_reader as reader_mod

    archive_path = tmp_path / 'record.zip'
    with zipfile.ZipFile(archive_path, 'w') as archive:
        for sensor_id in (1, 2, 3):
            for channel in ('HIGH_W', 'FILTER_W'):
                archive.writestr(
                    f'SENSOR_{sensor_id:02d}_{channel}.rd2',
                    make_channel_text(sensor=f'Sensor_{sensor_id:02d}', n=32),
                )
        archive.writestr('SENSOR_04_HIGH_W.rd2', 'too short')

    parallel = ArchiveReader().read(archive_path)
    monkeypatch.setattr(reader_mod, 'PARALLEL_MIN_CHANNELS', 10 ** 6)
    sequential = ArchiveReader().read(archive_path)

    assert parallel.status == sequential.status == ArchiveStatus.PARSE_ERROR
    assert parallel.errors == sequential.errors
    assert len(parallel.errors) == 1
    assert 'SENSOR_04_HIGH_W.rd2' in parallel.errors[0]
    assert parallel.files_read == sequential.files_read == 6


def test_parallel_multisensor_parser_matches_sequential(tmp_path, monkeypatch):
    import parsers.rd2_parser as rd2_mod

    archive_path = tmp_path / 'record.zip'
    with zipfile.ZipFile(archive_path, 'w') as archive:
        for sensor_id in range(1, 9):
            for flt in ('HIGH', 'FILTER'):
                name = (f'W1436 WTG37 SMP_20250901_38408_SENSOR_{sensor_id:02d}'
                        f'_{flt}_W.rd2')
                archive.writestr(name, make_channel_text(
                    sensor=f'Sensor_{sensor_id:02d}', n=40))

    parallel = rd2_mod.MultiSensorRD2Parser(str(archive_path))
    assert parallel.parse() is True
    monkeypatch.setattr(rd2_mod, 'PARALLEL_MIN_CHANNELS', 10 ** 6)
    sequential = rd2_mod.MultiSensorRD2Parser(str(archive_path))
    assert sequential.parse() is True

    assert parallel.get_turbine_metrics() == sequential.get_turbine_metrics()
    assert parallel.get_available_sensors() == \
        sequential.get_available_sensors() == list(range(1, 9))
    for sensor_id in range(1, 9):
        p_data = parallel.get_sensor_data(sensor_id)
        s_data = sequential.get_sensor_data(sensor_id)
        for key in ('high_freq', 'acceleration', 'high_freq_fs', 'acceleration_fs'):
            if s_data[key] is None:
                assert p_data[key] is None
            elif isinstance(s_data[key], np.ndarray):
                np.testing.assert_array_equal(p_data[key], s_data[key])
            else:
                assert p_data[key] == s_data[key]
