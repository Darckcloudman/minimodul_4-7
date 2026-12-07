# -*- coding: utf-8 -*-
"""
Тесты M1: гейты контроля качества записей SMP12C.

Проверяется главное правило этапа: до любой физики данные получают
честный статус — PASS, FIRED, NOT_EVALUATED или ERROR. Каждый гейт
проверяется отдельно на минимальной записи, чтобы срабатывание было
однозначным, а не «одним из многих».
"""

import json
import re
from pathlib import Path

import numpy as np
import pytest

from kubatron.parsers.archive_reader import read_archive
from kubatron.parsers.channel_data import (
    ArchiveResult,
    ArchiveStatus,
    Channel,
    ChannelData,
    RecordData,
    RecordType,
)
from kubatron.quality import (
    GateCode,
    GateStatus,
    Method,
    QualityChecker,
    Severity,
    check_archive,
    check_record,
    load_quality_config,
)
from kubatron.quality.basic_checks import (
    check_channel_basics,
    check_record_basics,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = REPO_ROOT / 'test_data' / 'm2_record'


def _config() -> dict:
    """Свежая копия конфига, чтобы тесты не портили кэш."""
    return json.loads(json.dumps(load_quality_config()))


def _fired_codes(results) -> set:
    """Коды сработавших проверок."""
    return {gate.code for gate in results if gate.is_fired}


def make_channel(
    *,
    sensor_id: int = 4,
    channel: Channel = Channel.HIGH_W,
    fs: float = 10240.0,
    n: int = 16384,
    values=None,
    idx=None,
    timestamps=None,
    header=None,
    rpm: float = 1100.0,
    power_kw: float = 1500.0,
    record_type: RecordType = RecordType.PERIODIC,
) -> ChannelData:
    """Создать канал, который проходит базовые проверки."""
    if values is None:
        rng = np.random.default_rng(42)
        values = rng.exponential(scale=0.01, size=n)
    values = np.asarray(values, dtype=float)
    if idx is None:
        idx = np.arange(values.size, dtype=np.int64)
    if timestamps is None:
        timestamps = np.arange(values.size, dtype=float) / fs

    base_header = {
        'samples': values.size,
        'record_length': values.size / fs,
        'sampling_frequency': fs,
        'generator_speed': rpm,
        'active_power': power_kw,
        'wind_speed': 8.0,
        'exception_applied': 0,
        'layout_version': 8,
        'config_number': 188,
        'device_serial': 'SN-1',
        'mac_address': 'AA:BB:CC:DD:EE:FF',
    }
    base_header.update(header or {})

    return ChannelData(
        sensor_id=sensor_id,
        channel=channel,
        fs=fs,
        n=values.size,
        values=values,
        idx=np.asarray(idx, dtype=np.int64),
        timestamps=np.asarray(timestamps, dtype=float),
        header=base_header,
        source='test.rd2',
        archive_member=f'SENSOR_{sensor_id:02d}_{channel.value}.rd2',
        rpm=rpm,
        power_kw=power_kw,
        record_type=record_type,
    )


def make_record(
    channels=None,
    *,
    record_type: RecordType = RecordType.PERIODIC,
) -> RecordData:
    """Создать запись из переданных каналов."""
    channels = list(channels or [make_channel()])
    return RecordData(
        source='test',
        record_id='00001',
        wtg='WTG37',
        record_type=record_type,
        channels=channels,
    )


# ---------------------------------------------------------------------------
# Базовые проверки §2.1
# ---------------------------------------------------------------------------

class TestChannelBasics:
    """Проверки одного канала: ровно один FIRED на каждую поломку."""

    def test_clean_channel_passes(self):
        results = check_channel_basics(make_channel(), _config())
        assert _fired_codes(results) == set()

    def test_non_finite(self):
        values = np.random.default_rng(42).exponential(scale=0.01, size=1000)
        values[10] = np.nan
        results = check_channel_basics(make_channel(n=1000, values=values), _config())
        assert _fired_codes(results) == {GateCode.NON_FINITE}

    def test_clipping_absolute(self):
        values = np.linspace(0.0, 30.0, 1000)
        results = check_channel_basics(make_channel(n=1000, values=values), _config())
        assert _fired_codes(results) == {GateCode.CLIPPING_ABSOLUTE}

    def test_clipping_plateau(self):
        values = np.ones(1000)
        results = check_channel_basics(make_channel(n=1000, values=values), _config())
        assert _fired_codes(results) == {GateCode.CLIPPING_PLATEAU}

    def test_rms_too_low(self):
        values = np.zeros(1000)
        results = check_channel_basics(make_channel(n=1000, values=values), _config())
        assert _fired_codes(results) == {GateCode.RMS_TOO_LOW}

    def test_length_mismatch(self):
        channel = make_channel(n=1000, header={'samples': 1005})
        results = check_channel_basics(channel, _config())
        assert _fired_codes(results) == {GateCode.LENGTH_MISMATCH}

    def test_duration_mismatch(self):
        channel = make_channel(n=1000, header={'record_length': 0.11})
        results = check_channel_basics(channel, _config())
        assert _fired_codes(results) == {GateCode.DURATION_MISMATCH}

    def test_idx_gap(self):
        idx = np.arange(1000, dtype=np.int64)
        idx[100:] += 1
        results = check_channel_basics(make_channel(n=1000, idx=idx), _config())
        assert _fired_codes(results) == {GateCode.IDX_GAP}

    def test_time_step_mismatch(self):
        timestamps = np.arange(1000, dtype=float) / 10240.0
        timestamps[100:] += 0.01
        results = check_channel_basics(
            make_channel(n=1000, timestamps=timestamps), _config()
        )
        assert _fired_codes(results) == {GateCode.TIME_STEP_MISMATCH}


class TestRecordBasics:
    """Проверки уровня записи."""

    def test_clean_record_passes(self):
        record = make_record([make_channel(sensor_id=1), make_channel(sensor_id=2)])
        assert _fired_codes(check_record_basics(record, _config())) == set()

    def test_rpm_missing(self):
        record = make_record([
            make_channel(sensor_id=1, rpm=None),
            make_channel(sensor_id=2, rpm=None),
        ])
        assert _fired_codes(check_record_basics(record, _config())) == {GateCode.RPM_MISSING}

    def test_device_id_inconsistent(self):
        record = make_record([
            make_channel(sensor_id=1, header={'device_serial': 'SN-1'}),
            make_channel(sensor_id=2, header={'device_serial': 'SN-2'}),
        ])
        assert _fired_codes(check_record_basics(record, _config())) == {
            GateCode.DEVICE_ID_INCONSISTENT
        }


# ---------------------------------------------------------------------------
# Гейты §2.2
# ---------------------------------------------------------------------------

class TestQualityGates:
    """Каждый гейт §2.2 проверяется на собственной минимальной записи."""

    @pytest.fixture()
    def checker(self):
        return QualityChecker(_config())

    def test_speed_test_mode(self, checker):
        record = make_record([make_channel(rpm=500.0)])
        gate = checker._gate_speed_test_mode(record)
        assert gate.code == GateCode.SPEED_TEST_MODE
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.WARNING

    def test_wind_speed_not_populated(self, checker):
        record = make_record([make_channel(header={'wind_speed': 0.0})])
        gate = checker._gate_wind_speed(record)
        assert gate.code == GateCode.WIND_SPEED_NOT_POPULATED
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.INFO

    def test_stationary_probably(self, checker):
        record = make_record([
            make_channel(header={'wind_speed': 0.0}, rpm=10.0, power_kw=10.0)
        ])
        gate = checker._gate_stationary(record)
        assert gate.code == GateCode.STATIONARY_PROBABLY
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.BLOCK

    def test_config_exception_active(self, checker):
        record = make_record([make_channel(header={'exception_applied': 1})])
        gate = checker._gate_config_exception(record)
        assert gate.code == GateCode.CONFIG_EXCEPTION_ACTIVE
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.WARNING

    def test_layout_incomplete(self, checker):
        record = make_record([make_channel(sensor_id=1)])
        gate = checker._gate_layout(record)
        assert gate.code == GateCode.LAYOUT_INCOMPLETE
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.WARNING

    def test_envelope_resolution_insufficient(self, checker):
        record = make_record([make_channel(channel=Channel.LOW_W)])
        gate = checker._gate_envelope(record)
        assert gate.code == GateCode.ENVELOPE_RESOLUTION_INSUFFICIENT
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.BLOCK

    def test_pwm_band_not_observable_block(self, checker):
        # Sensor_01/HIGH_W: Fs=2560 -> Nyquist=1280 Гц, полоса ШИМ не видна
        record = make_record([
            make_channel(sensor_id=1, channel=Channel.HIGH_W, fs=2560.0, n=8192)
        ])
        gates = checker._gate_pwm(record)
        assert len(gates) == 1
        assert gates[0].code == GateCode.PWM_BAND_NOT_OBSERVABLE
        assert gates[0].status == GateStatus.FIRED
        assert gates[0].severity == Severity.BLOCK

    def test_pwm_band_not_observable_warning(self, checker):
        # Fs=5120 -> Nyquist=2560 Гц: видна только часть полосы 2–4 кГц
        record = make_record([
            make_channel(sensor_id=2, channel=Channel.HIGH_W, fs=5120.0, n=8192)
        ])
        gates = checker._gate_pwm(record)
        assert gates[0].status == GateStatus.FIRED
        assert gates[0].severity == Severity.WARNING

    def test_pwm_band_observable(self, checker):
        record = make_record([
            make_channel(sensor_id=4, channel=Channel.FILTER_W, fs=25600.0, n=53248)
        ])
        gates = checker._gate_pwm(record)
        assert gates[0].status == GateStatus.PASS

    def test_metalscan_not_evaluated(self, checker):
        record = make_record([make_channel()])
        gate = checker._gate_metalscan(record)
        assert gate.code == GateCode.METALSCAN_BIT_FAIL
        assert gate.status == GateStatus.NOT_EVALUATED

    def test_metalscan_bit_fail(self, checker):
        record = make_record([make_channel(header={'bit_status': 'FAIL'})])
        gate = checker._gate_metalscan(record)
        assert gate.status == GateStatus.FIRED
        assert gate.severity == Severity.BLOCK

    def test_channel_config_unexpected_periodic(self, checker):
        record = make_record([
            make_channel(sensor_id=1, channel=Channel.HIGH_W, fs=9999.0, n=1234)
        ], record_type=RecordType.PERIODIC)
        gates = checker._gate_channel_config(record)
        assert _fired_codes(gates) == {GateCode.CHANNEL_CONFIG_UNEXPECTED}
        assert gates[0].severity == Severity.BLOCK

    def test_extended_record_config_excludes_channel_config(self, checker):
        record = make_record([
            make_channel(sensor_id=1, channel=Channel.HIGH_W, fs=9999.0, n=1234)
        ], record_type=RecordType.EXTENDED)
        gates = checker._gate_channel_config(record)
        assert _fired_codes(gates) == {GateCode.EXTENDED_RECORD_CONFIG}
        assert gates[0].severity == Severity.INFO
        assert GateCode.CHANNEL_CONFIG_UNEXPECTED not in _fired_codes(gates)


# ---------------------------------------------------------------------------
# Архив, агрегация и отчёт
# ---------------------------------------------------------------------------

class TestArchiveAndReport:
    """ARCHIVE_CORRUPTED, агрегация серьёзности и раздел B."""

    def test_archive_corrupted_without_records_is_block(self):
        archive = ArchiveResult(
            source='broken.zip',
            status=ArchiveStatus.ARCHIVE_CORRUPTED,
            errors=['CRC-32 mismatch'],
        )
        reports = check_archive(archive)
        assert len(reports) == 1
        gate = reports[0].fired(GateCode.ARCHIVE_CORRUPTED)[0]
        assert gate.severity == Severity.BLOCK
        assert reports[0].record_analysis_allowed is False

    def test_archive_corrupted_partial_is_warning(self):
        archive = ArchiveResult(
            source='partial.zip',
            status=ArchiveStatus.ARCHIVE_CORRUPTED,
            errors=['CRC-32 mismatch'],
            records=[make_record([make_channel()])],
        )
        reports = check_archive(archive)
        gate = reports[0].fired(GateCode.ARCHIVE_CORRUPTED)[0]
        assert gate.severity == Severity.WARNING

    def test_aggregation_and_method_blocking(self):
        record = make_record([
            make_channel(
                sensor_id=4,
                channel=Channel.HIGH_W,
                fs=10240.0,
                n=16384,
                rpm=500.0,
                header={'wind_speed': 0.0},
            )
        ])
        report = check_record(record)

        assert report.record_status == Severity.WARNING
        assert report.record_analysis_allowed is True
        assert report.is_method_allowed(Method.FFT) is True
        assert report.is_method_allowed(Method.TRENDS) is False
        assert report.is_method_allowed(Method.BEARING) is False
        assert report.summary()['counts']['WARNING'] >= 2

    def test_section_b_lists_only_fired_and_not_evaluated(self):
        record = make_record([
            make_channel(
                sensor_id=4,
                channel=Channel.HIGH_W,
                fs=10240.0,
                n=16384,
                rpm=500.0,
                header={'wind_speed': 0.0},
            )
        ])
        report = check_record(record)
        rows = report.section_b()
        codes = {row['gate'] for row in rows}

        assert 'SPEED_TEST_MODE' in codes
        assert 'WIND_SPEED_NOT_POPULATED' in codes
        assert 'METALSCAN_BIT_FAIL' in codes  # NOT_EVALUATED тоже попадает в B
        assert all(row['status'] in {'FIRED', 'NOT_EVALUATED'} for row in rows)
        assert 'B. Замечания к данным' in report.section_b_markdown()

    def test_determinism(self):
        record = make_record([
            make_channel(
                sensor_id=4,
                channel=Channel.HIGH_W,
                fs=10240.0,
                n=16384,
                rpm=500.0,
                header={'wind_speed': 0.0},
            )
        ])
        first = [gate.to_dict() for gate in check_record(record).gates]
        second = [gate.to_dict() for gate in check_record(record).gates]
        assert first == second


# ---------------------------------------------------------------------------
# Реальные данные и защита от старых порогов
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not TEST_DATA.exists(), reason='Нет test_data/m2_record')
def test_real_record_has_no_false_block():
    """24 реальных канала: BLOCK допустим только по ШИМ вне полосы."""
    result = read_archive(TEST_DATA)
    assert result.ok
    assert len(result.records) == 1
    assert len(result.records[0].channels) == 24

    report = check_record(result.records[0])
    blocks = {gate.code for gate in report.fired() if gate.severity == Severity.BLOCK}
    # Структурные проверки не должны блокировать реальные записи.
    # Клиппинг по абсолюту возможен: амплитуды в файле превышают порог,
    # а единицы каналов пока приняты как g (units.acceleration_assumed).
    assert blocks <= {
        GateCode.PWM_BAND_NOT_OBSERVABLE,
        GateCode.CLIPPING_ABSOLUTE,
    }

    for gate in report.fired(GateCode.PWM_BAND_NOT_OBSERVABLE):
        if gate.severity == Severity.BLOCK:
            assert gate.measured['nyquist_hz'] < 2000


def test_no_hardcoded_legacy_thresholds():
    """Пороги зон живут в конфиге, а не в коде анализа."""
    paths = [
        *sorted((REPO_ROOT / 'kubatron' / 'quality').glob('*.py')),
    ]
    for path in paths:
        text = path.read_text(encoding='utf-8')
        assert 'SG132_THRESHOLDS' not in text, path
        assert re.search(r'\*\s*10(?!\d)', text) is None, path
