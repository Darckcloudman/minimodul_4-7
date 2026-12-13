# -*- coding: utf-8 -*-
"""Тесты M4: режим работы ВЭУ и гейт MODE_UNKNOWN."""

import numpy as np
import pytest

from kubatron.parsers.channel_data import (
    Channel,
    ChannelData,
    RecordData,
    RecordType,
)
from kubatron.quality import (
    GateCode,
    GateStatus,
    Method,
    OperatingMode,
    QualityChecker,
    Severity,
    classify_operating_mode,
)


def _config():
    return QualityChecker().config


# --- классификация -------------------------------------------------------

@pytest.mark.parametrize('rpm, expected', [
    (1125.0, OperatingMode.WORKING),
    (600.0, OperatingMode.WORKING),
    (1400.0, OperatingMode.WORKING),
    (500.0, OperatingMode.TEST),
    (450.0, OperatingMode.TEST),
    (30.0, OperatingMode.STANDSTILL),
    (0.0, OperatingMode.STANDSTILL),
    (400.0, OperatingMode.UNKNOWN),
    (600.0001, OperatingMode.WORKING),
    (1401.0, OperatingMode.UNKNOWN),
    (None, OperatingMode.UNKNOWN),
    ('n/a', OperatingMode.UNKNOWN),
    (float('nan'), OperatingMode.UNKNOWN),
])
def test_classify_operating_mode(rpm, expected):
    result = classify_operating_mode(rpm, config=_config())
    assert result.mode is expected
    assert result.known is (expected is not OperatingMode.UNKNOWN)


def test_mode_keeps_power_and_wind_for_report():
    result = classify_operating_mode(1125.0, 1500.0, 8.5, config=_config())
    assert result.power_kw == 1500.0
    assert result.wind_speed_ms == 8.5
    assert result.as_dict()['mode'] == 'WORKING'


# --- гейт MODE_UNKNOWN ---------------------------------------------------

def _make_channel(rpm=1125.0, power_kw=1500.0, wind_speed=8.0):
    fs, n = 10240.0, 16384
    values = np.random.default_rng(42).exponential(scale=0.01, size=n)
    header = {
        'samples': n,
        'record_length': n / fs,
        'sampling_frequency': fs,
        'generator_speed': rpm,
        'active_power': power_kw,
        'wind_speed': wind_speed,
        'exception_applied': 0,
        'layout_version': 8,
        'config_number': 188,
        'device_serial': 'SN-1',
        'mac_address': 'AA:BB:CC:DD:EE:FF',
    }
    return ChannelData(
        sensor_id=4,
        channel=Channel.HIGH_W,
        fs=fs,
        n=n,
        values=values,
        idx=np.arange(n, dtype=np.int64),
        timestamps=np.arange(n, dtype=float) / fs,
        header=header,
        source='test.rd2',
        archive_member='SENSOR_04_HIGH_W.rd2',
        rpm=rpm,
        power_kw=power_kw,
        record_type=RecordType.PERIODIC,
    )


def _make_record(**kwargs):
    return RecordData(
        source='test',
        record_id='00001',
        wtg='WTG37',
        record_type=RecordType.PERIODIC,
        channels=[_make_channel(**kwargs)],
    )


def test_gate_passes_for_working_mode():
    checker = QualityChecker()
    gate = checker._gate_operating_mode(_make_record())
    assert gate.code == GateCode.MODE_UNKNOWN
    assert gate.status == GateStatus.PASS
    assert 'WORKING' in gate.reason


def test_gate_fires_when_rpm_missing():
    checker = QualityChecker()
    gate = checker._gate_operating_mode(_make_record(rpm=None))
    assert gate.status == GateStatus.FIRED
    assert gate.severity == Severity.WARNING
    assert Method.TRENDS in gate.blocked_methods
    assert 'отсутствует' in gate.reason


def test_gate_fires_for_rpm_outside_ranges():
    checker = QualityChecker()
    gate = checker._gate_operating_mode(_make_record(rpm=200.0))
    assert gate.status == GateStatus.FIRED
    assert 'вне тестового' in gate.reason


def test_report_exposes_operating_mode():
    report = QualityChecker().check_record(_make_record())
    assert report.operating_mode == 'WORKING'
    assert report.summary()['operating_mode'] == 'WORKING'
    assert report.is_method_allowed(Method.TRENDS) is True


def test_report_blocks_trends_without_mode():
    report = QualityChecker().check_record(_make_record(rpm=None))
    assert report.operating_mode == 'UNKNOWN'
    assert report.fired(GateCode.MODE_UNKNOWN)
    assert report.is_method_allowed(Method.TRENDS) is False
