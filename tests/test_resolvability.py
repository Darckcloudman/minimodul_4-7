# -*- coding: utf-8 -*-
"""
Тесты M2: частотная модель и разрешимость характерных частот.

Проверяем:
- конфиг загружается и содержит только ожидаемые параметры;
- пересчёт частот под RPM записи (без констант в коде);
- воспроизведение чисел отчёта SP по габаритам подшипников;
- статусы RESOLVED / AMBIGUOUS / NOT_RESOLVABLE / OUT_OF_BAND;
- неразличимость подшипников по неопределённости геометрии;
- что NOT_RESOLVABLE не попадает в выводы;
- отчёт по реальной записи test_data/m2_record и его детерминизм.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kubatron.analysis import (
    FeatureKind,
    FrequencyConfigError,
    FrequencyModel,
    Observability,
    ResolutionStatus,
    bearing_frequencies,
    find_frequency_config,
    load_frequency_config,
    resolve_channel,
    resolve_record,
)
from kubatron.parsers.archive_reader import ArchiveReader
from kubatron.parsers.channel_data import Channel, ChannelData, RecordData

REPO_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA_DIR = REPO_ROOT / 'test_data' / 'm2_record'
MODEL_SOURCES = (
    REPO_ROOT / 'kubatron' / 'analysis' / 'frequency_model.py',
    REPO_ROOT / 'kubatron' / 'analysis' / 'resolvability.py',
)

RPM = 1123.0


def make_channel(
    *,
    sensor_id: int = 4,
    channel: Channel = Channel.HIGH_W,
    fs: float = 10240.0,
    n: int = 16384,
    rpm: float = RPM,
) -> ChannelData:
    """Синтетический канал с заданными fs/n/RPM (без чтения файлов)."""
    return ChannelData(
        sensor_id=sensor_id,
        channel=channel,
        fs=fs,
        n=n,
        values=None,
        rpm=rpm,
    )


@pytest.fixture(scope='module')
def model() -> FrequencyModel:
    return FrequencyModel()


@pytest.fixture(scope='module')
def real_record():
    if not TEST_DATA_DIR.exists():
        pytest.skip(f'Нет тестовых данных: {TEST_DATA_DIR}')
    result = ArchiveReader().read(TEST_DATA_DIR)
    assert result.ok
    assert result.records
    return result.records[0]


@pytest.fixture(scope='module')
def real_resolution(real_record, model):
    return resolve_record(real_record, model)


# --- конфиг -------------------------------------------------------------

def test_config_file_found():
    path = find_frequency_config()
    assert path.name == 'kubatron_frequencies.json'
    assert path.exists()


def test_config_sections(model):
    assert model.grid_hz == 50.0
    assert model.gearbox_ratio == pytest.approx(106.404)
    assert model.zp3 == 29
    assert model.tolerances['resolved_df'] == 3.0
    assert model.tolerances['ambiguous_df'] == 2.0


def test_config_missing_section(tmp_path):
    broken = tmp_path / 'broken.json'
    broken.write_text('{"grid_hz": 50}', encoding='utf-8')
    with pytest.raises(FrequencyConfigError):
        load_frequency_config(broken)


def test_skipped_bearings_have_no_geometry(model):
    skipped = {item['model'] for item in model.skipped_bearings()}
    assert {'6036', 'NU236'} <= skipped
    for name in ('6036', 'NU236'):
        assert model.bearing_frequencies(name, RPM) is None


# --- частоты ------------------------------------------------------------

def test_shaft_frequencies(model):
    f_hss = model.shaft_frequency(RPM, 'HSS')
    f_lss = model.shaft_frequency(RPM, 'LSS')
    assert f_hss == pytest.approx(RPM / 60.0, rel=1e-9)
    assert f_lss == pytest.approx(f_hss / 106.404, rel=1e-9)


def test_gmf3_is_zp_times_hss(model):
    features = {item.key: item for item in model.features(RPM)}
    assert features['GMF3'].frequency_hz == pytest.approx(29 * RPM / 60.0, rel=1e-9)
    assert features['GMF3'].kind == FeatureKind.GEAR
    assert features['2xGMF3'].frequency_hz == pytest.approx(2 * features['GMF3'].frequency_hz)


def test_features_reject_non_positive_rpm(model):
    with pytest.raises(ValueError):
        model.features(0)
    with pytest.raises(ValueError):
        model.features(-1)


def test_pwm_features_have_uncertainty(model):
    features = {item.key: item for item in model.features(RPM)}
    assert features['PWM_LOW'].frequency_hz == 2000.0
    assert features['PWM_HIGH'].frequency_hz == 4000.0
    assert features['PWM_LOW'].uncertainty_hz == pytest.approx(300.0)


def test_service_report_bearing_numbers():
    """Числа отчёта SP при f_r = 0.175 Гц (проверка формул)."""
    config = load_frequency_config()

    big = bearing_frequencies(config['bearings']['230_980_E3N1'], 0.175)
    assert big['FTF'] == pytest.approx(0.0789, abs=1e-4)
    assert big['BPFO'] == pytest.approx(1.7354, abs=1e-4)
    assert big['BPFI'] == pytest.approx(2.1146, abs=1e-4)
    assert big['BSF'] == pytest.approx(0.8655, abs=2e-3)

    gearbox = bearing_frequencies(config['bearings']['231_630_E3N1'], 0.175)
    assert gearbox['FTF'] == pytest.approx(0.0789, abs=1e-4)
    assert gearbox['BPFO'] == pytest.approx(2.3665, abs=1e-4)
    assert gearbox['BPFI'] == pytest.approx(2.8835, abs=1e-4)


def test_unverified_bearings_are_marked(model):
    unverified = {item['model'] for item in model.unverified_bearings()}
    assert {'230_980_E3N1', '231_630_E3N1'} <= unverified
    bearing = next(item for item in model.features(RPM) if item.key == '230_980_E3N1_BPFO')
    assert bearing.verified is False
    assert bearing.uncertainty_hz > 0


# --- разрешимость -------------------------------------------------------

def test_gmf3_resolved_in_high_window(real_record, model):
    channel = real_record.channel(4, Channel.HIGH_W)
    resolution = resolve_channel(channel, model)
    assert resolution.df == pytest.approx(0.625)
    gmf3 = next(item for item in resolution.features if item.feature.key == 'GMF3')
    assert gmf3.status == ResolutionStatus.RESOLVED
    assert gmf3.conclusion_allowed is True


def test_gmf3_out_of_band_in_low_window(real_record, model):
    channel = real_record.channel(1, Channel.LOW_W)
    resolution = resolve_channel(channel, model)
    assert resolution.nyquist_hz == 32.0
    gmf3 = next(item for item in resolution.features if item.feature.key == 'GMF3')
    assert gmf3.status == ResolutionStatus.OUT_OF_BAND
    assert gmf3.reportable is False


def test_low_observability_blocks_conclusion(real_record, model):
    channel = real_record.channel(1, Channel.LOW_W)
    resolution = resolve_channel(channel, model)
    lss = next(item for item in resolution.features if item.feature.key == '1X_LSS')
    assert lss.status == ResolutionStatus.RESOLVED
    assert lss.observability == Observability.LOW
    assert lss.conclusion_allowed is False


def test_trb_bearings_are_inseparable(real_record, model):
    channel = real_record.channel(4, Channel.HIGH_W)
    resolution = resolve_channel(channel, model)
    bpfo = next(item for item in resolution.features if item.feature.key == '32038_BPFO')
    assert bpfo.status == ResolutionStatus.RESOLVED
    assert '32238_BPFO' in bpfo.inseparable_with
    assert bpfo.conclusion_allowed is False


def test_collision_override_marks_ambiguous_without_block(real_record, model):
    channel = real_record.channel(4, Channel.HIGH_W)
    resolution = resolve_channel(channel, model)
    bpfo = next(item for item in resolution.features if item.feature.key == '32238_BPFO')
    assert bpfo.status == ResolutionStatus.AMBIGUOUS
    assert bpfo.nearest is not None
    assert bpfo.nearest.feature_b == '3x_line'
    assert bpfo.nearest.blocks_conclusion is False


def test_srb_same_ratio_bsf_inseparable(real_record, model):
    channel = real_record.channel(2, Channel.FILTER_W)
    resolution = resolve_channel(channel, model)
    bsf = next(
        item for item in resolution.features if item.feature.key == '230_980_E3N1_BSF'
    )
    assert '231_630_E3N1_BSF' in bsf.inseparable_with


def test_unverified_bearing_not_concluded(real_record, model):
    """Геометрия ±5 % — только оценка: в выводы подшипник не попадает."""
    channel = real_record.channel(1, Channel.LOW_W)
    resolution = resolve_channel(channel, model)
    bpfo = next(
        item for item in resolution.features if item.feature.key == '231_630_E3N1_BPFO'
    )
    assert bpfo.status == ResolutionStatus.RESOLVED
    assert bpfo.conclusion_allowed is False
    assert 'геометрия не подтверждена' in bpfo.reason

    for item in resolution.conclusions():
        assert not (item.feature.kind == FeatureKind.BEARING and not item.feature.verified)


def test_not_resolvable_never_concluded(real_resolution):
    for item in real_resolution.conclusions():
        assert item.status in (ResolutionStatus.RESOLVED, ResolutionStatus.AMBIGUOUS)
        assert item.status != ResolutionStatus.NOT_RESOLVABLE
        assert item.observability == Observability.NORMAL
        assert item.inseparable_with == ()
        assert not (
            item.feature.kind == FeatureKind.BEARING and not item.feature.verified
        )


def test_channel_without_rpm_raises(model):
    channel = make_channel(rpm=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        resolve_channel(channel, model)


def test_channel_band_limited_by_nyquist(model):
    channel = make_channel(sensor_id=4, channel=Channel.HIGH_W, fs=2560.0, n=8192)
    resolution = resolve_channel(channel, model)
    assert resolution.band_low_hz == 10.0
    assert resolution.band_high_hz == pytest.approx(1280.0)


# --- отчёт по реальной записи ------------------------------------------

def test_real_record_summary(real_resolution):
    summary = real_resolution.summary()
    assert summary['record_id'] == '38408'
    assert summary['wtg'] == 'WTG37'
    assert summary['rpm'] == pytest.approx(RPM)
    assert summary['channels'] == 24
    assert summary['conclusions'] > 0
    assert '6036' in summary['skipped_bearings']
    assert '230_980_E3N1' in summary['unverified_bearings']


def test_real_record_notes(real_resolution):
    text = ' '.join(real_resolution.notes)
    assert '32038' in text and '32238' in text
    assert '230/980' in text and '231/630' in text
    assert '6036' in text
    assert '1X LSS' in text


def test_real_record_counts_consistent(real_resolution):
    summary = real_resolution.summary()
    total = sum(summary['counts'].values())
    assert total == len(real_resolution.all_features())
    assert summary['counts']['NOT_RESOLVABLE'] == len(real_resolution.not_resolvable())
    assert summary['counts']['OUT_OF_BAND'] == len(real_resolution.out_of_band())


def test_markdown_is_deterministic(real_resolution):
    first = real_resolution.to_markdown(max_rows=5)
    second = real_resolution.to_markdown(max_rows=5)
    assert first == second
    assert first.startswith('## M2. Разрешимость и коллизии')
    assert '| --- |' in first


def test_record_without_rpm_raises(model, real_record):
    record = RecordData(source=real_record.source, channels=[])
    with pytest.raises(ValueError):
        resolve_record(record, model)


def test_no_hardcoded_frequency_constants():
    """Числа живут в конфиге, а не в коде анализа."""
    forbidden = ('106.404', '1120', '1123', '541')
    for path in MODEL_SOURCES:
        text = path.read_text(encoding='utf-8')
        for token in forbidden:
            assert token not in text, f'{path.name}: найдена константа {token}'
