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


@pytest.mark.skipif(
    not REAL_CORRUPTED_ARCHIVE.exists(),
    reason=f'Нет повреждённого архива: {REAL_CORRUPTED_ARCHIVE}',
)
def test_real_corrupted_archive():
    result = ArchiveReader().read(REAL_CORRUPTED_ARCHIVE)

    assert result.status == ArchiveStatus.ARCHIVE_CORRUPTED
    assert any('CRC' in error or 'поврежд' in error for error in result.errors)
