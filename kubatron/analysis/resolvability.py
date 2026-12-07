# -*- coding: utf-8 -*-
"""
M2: разрешимость и коллизии характерных частот.

Три разных вопроса, которые нельзя смешивать
--------------------------------------------
1. **Разрешимость (df).** Можно ли вообще отличить эту линию от соседней
   при данном шаге спектра. ``Δ ≥ 3·df`` — ``RESOLVED``, ``2·df ≤ Δ < 3·df`` —
   ``AMBIGUOUS``, иначе ``NOT_RESOLVABLE``.
2. **Полоса канала.** Частота выше Найквиста — это ``OUT_OF_BAND``,
   а не «пика нет».
3. **Неопределённость геометрии.** Два подшипника одной серии могут быть
   неразличимы даже при идеальном ``df`` (например, 32038 и 32238 по BPFO).
   Это отдельный признак ``inseparable_with``.
4. **Подтверждённость геометрии.** Если габариты подшипника не сверены
   с чертежом/каталогом (``verified = false``), частота считается только
   для оценки и в выводы не попадает.

В выводы (``conclusions``) попадают только ``RESOLVED``/``AMBIGUOUS``
признаки с нормальной наблюдаемостью, подтверждённой геометрией
и без неразличимости.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from .frequency_model import Feature, FeatureKind, FrequencyModel, Observability

if TYPE_CHECKING:  # pragma: no cover - только для типов
    from ..parsers.channel_data import ChannelData, RecordData


class ResolutionStatus(str, Enum):
    """Статус разрешимости признака при данном ``df``."""

    RESOLVED = 'RESOLVED'
    AMBIGUOUS = 'AMBIGUOUS'
    NOT_RESOLVABLE = 'NOT_RESOLVABLE'
    OUT_OF_BAND = 'OUT_OF_BAND'


@dataclass(frozen=True)
class Collision:
    """Коллизия признака с ближайшей линией при данном ``df``."""

    feature_a: str
    feature_b: str
    delta_hz: float
    delta_bins: float
    status: ResolutionStatus
    blocks_conclusion: bool
    is_reference: bool = False
    note: str = ''

    def to_dict(self) -> Dict[str, Any]:
        return {
            'feature_a': self.feature_a,
            'feature_b': self.feature_b,
            'delta_hz': round(self.delta_hz, 6),
            'delta_bins': round(self.delta_bins, 6),
            'status': self.status.value,
            'blocks_conclusion': self.blocks_conclusion,
            'is_reference': self.is_reference,
            'note': self.note,
        }


@dataclass(frozen=True)
class FeatureResolution:
    """Разрешимость одного признака в одном канале."""

    feature: Feature
    status: ResolutionStatus
    df_hz: float
    rayleigh_hz: float
    sensor_id: Optional[int] = None
    channel: str = ''
    nearest: Optional[Collision] = None
    inseparable_with: Tuple[str, ...] = ()
    reason: str = ''

    @property
    def observability(self) -> Observability:
        return self.feature.observability

    @property
    def reportable(self) -> bool:
        """Признак можно упомянуть в отчёте."""
        return self.status != ResolutionStatus.OUT_OF_BAND

    @property
    def conclusion_allowed(self) -> bool:
        """Признак можно использовать как вывод."""
        if self.status not in (ResolutionStatus.RESOLVED, ResolutionStatus.AMBIGUOUS):
            return False
        if self.observability != Observability.NORMAL:
            return False
        if self.inseparable_with:
            return False
        if self.feature.kind == FeatureKind.BEARING and not self.feature.verified:
            return False
        if self.nearest is not None and self.nearest.blocks_conclusion:
            return False
        return True

    def to_row(self) -> Dict[str, Any]:
        """Строка таблицы отчёта."""
        return {
            'feature': self.feature.key,
            'label': self.feature.label,
            'frequency_hz': round(self.feature.frequency_hz, 4),
            'status': self.status.value,
            'df_hz': round(self.df_hz, 8),
            'delta_hz': round(self.nearest.delta_hz, 6) if self.nearest else None,
            'delta_bins': round(self.nearest.delta_bins, 3) if self.nearest else None,
            'nearest': self.nearest.feature_b if self.nearest else None,
            'observability': self.observability.value,
            'source': self.feature.source,
            'uncertainty_hz': round(self.feature.uncertainty_hz, 6),
            'inseparable_with': list(self.inseparable_with),
            'reason': self.reason,
        }


@dataclass
class ChannelResolution:
    """Разрешимость всех признаков одного канала."""

    sensor_id: Optional[int]
    channel: str
    fs: float
    n: int
    df: float
    rayleigh_hz: float
    nyquist_hz: float
    band_low_hz: float
    band_high_hz: float
    features: List[FeatureResolution] = field(default_factory=list)
    collisions: List[Collision] = field(default_factory=list)

    def reportable(self) -> List[FeatureResolution]:
        return [item for item in self.features if item.reportable]

    def conclusions(self) -> List[FeatureResolution]:
        return [item for item in self.features if item.conclusion_allowed]

    def not_resolvable(self) -> List[FeatureResolution]:
        return [item for item in self.features if item.status == ResolutionStatus.NOT_RESOLVABLE]

    def out_of_band(self) -> List[FeatureResolution]:
        return [item for item in self.features if item.status == ResolutionStatus.OUT_OF_BAND]

    def summary(self) -> Dict[str, Any]:
        counts = {status.value: 0 for status in ResolutionStatus}
        for item in self.features:
            counts[item.status.value] += 1
        return {
            'sensor_id': self.sensor_id,
            'channel': self.channel,
            'fs_hz': self.fs,
            'n': self.n,
            'df_hz': self.df,
            'rayleigh_hz': self.rayleigh_hz,
            'nyquist_hz': self.nyquist_hz,
            'band_hz': [self.band_low_hz, self.band_high_hz],
            'counts': counts,
            'conclusions': len(self.conclusions()),
        }

    def to_rows(self) -> List[Dict[str, Any]]:
        return [item.to_row() for item in self.features]


@dataclass
class RecordResolution:
    """Разрешимость всех каналов записи."""

    rpm: float
    record_id: Optional[str] = None
    wtg: Optional[str] = None
    channels: List[ChannelResolution] = field(default_factory=list)
    skipped_bearings: List[Dict[str, Any]] = field(default_factory=list)
    unverified_bearings: List[Dict[str, Any]] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def all_features(self) -> List[FeatureResolution]:
        return [item for channel in self.channels for item in channel.features]

    def reportable(self) -> List[FeatureResolution]:
        return [item for item in self.all_features() if item.reportable]

    def conclusions(self) -> List[FeatureResolution]:
        return [item for item in self.all_features() if item.conclusion_allowed]

    def restrictions(self) -> List[FeatureResolution]:
        """Признаки, которые нельзя использовать как вывод."""
        return [item for item in self.all_features() if not item.conclusion_allowed]

    def not_resolvable(self) -> List[FeatureResolution]:
        return [item for item in self.all_features() if item.status == ResolutionStatus.NOT_RESOLVABLE]

    def out_of_band(self) -> List[FeatureResolution]:
        return [item for item in self.all_features() if item.status == ResolutionStatus.OUT_OF_BAND]

    def summary(self) -> Dict[str, Any]:
        counts = {status.value: 0 for status in ResolutionStatus}
        for item in self.all_features():
            counts[item.status.value] += 1
        return {
            'record_id': self.record_id,
            'wtg': self.wtg,
            'rpm': self.rpm,
            'channels': len(self.channels),
            'counts': counts,
            'reportable': len(self.reportable()),
            'conclusions': len(self.conclusions()),
            'not_resolvable': len(self.not_resolvable()),
            'out_of_band': len(self.out_of_band()),
            'skipped_bearings': [item['model'] for item in self.skipped_bearings],
            'unverified_bearings': [item['model'] for item in self.unverified_bearings],
            'notes': list(self.notes),
        }

    def to_markdown(self, max_rows: Optional[int] = None) -> str:
        """Раздел отчёта в виде Markdown-таблиц."""
        lines = [
            '## M2. Разрешимость и коллизии',
            '',
            (
                f'RPM: {self.rpm:g} · каналов: {len(self.channels)} · '
                f'выводов: {len(self.conclusions())} · '
                f'NOT_RESOLVABLE: {len(self.not_resolvable())} · '
                f'OUT_OF_BAND: {len(self.out_of_band())}'
            ),
            '',
            '### Выводы (разрешены)',
            '',
            '| Канал | Признак | f, Гц | Статус | df, Гц | Δ, Гц | Δ, бинов | Ближайшая |',
            '| --- | --- | --- | --- | --- | --- | --- | --- |',
        ]
        conclusions = self.conclusions()
        if max_rows is not None:
            conclusions = conclusions[:max_rows]
        if conclusions:
            lines.extend(_row(item) for item in conclusions)
        else:
            lines.append('| — | выводов нет | — | — | — | — | — | — |')

        lines.extend([
            '',
            '### Ограничения',
            '',
            '| Канал | Признак | f, Гц | Статус | df, Гц | Δ, Гц | Δ, бинов | Ближайшая | Причина |',
            '| --- | --- | --- | --- | --- | --- | --- | --- | --- |',
        ])
        restrictions = self.restrictions()
        if max_rows is not None:
            restrictions = restrictions[:max_rows]
        if restrictions:
            lines.extend(_row(item, with_reason=True) for item in restrictions)
        else:
            lines.append('| — | ограничений нет | — | — | — | — | — | — | — |')

        if self.notes:
            lines.extend(['', '### Примечания'])
            lines.extend(f'- {note}' for note in self.notes)

        return '\n'.join(lines)


def _row(item: FeatureResolution, with_reason: bool = False) -> str:
    """Строка Markdown-таблицы для одного признака."""
    target = f'{item.sensor_id:02d}' if item.sensor_id is not None else '??'
    nearest = item.nearest.feature_b if item.nearest else ''
    delta_hz = f'{item.nearest.delta_hz:.4f}' if item.nearest else ''
    delta_bins = f'{item.nearest.delta_bins:.2f}' if item.nearest else ''
    cells = [
        f'{target}/{item.channel}',
        item.feature.label,
        f'{item.feature.frequency_hz:.4f}',
        item.status.value,
        f'{item.df_hz:.6f}',
        delta_hz,
        delta_bins,
        nearest,
    ]
    if with_reason:
        cells.append(item.reason.replace('|', '/'))
    return '| ' + ' | '.join(cells) + ' |'


def channel_band(channel: 'ChannelData', model: FrequencyModel) -> Tuple[float, float]:
    """Полоса канала: из конфига, ограниченная Найквистом."""
    name = channel.channel.value if channel.channel else ''
    band = model.channel_bands.get(name, {})
    low = float(band.get('low', 0.0))
    high = band.get('high')
    nyquist = channel.nyquist
    high = nyquist if high is None else min(float(high), nyquist)
    return low, high


def _collision_status(
    delta_hz: float,
    df: float,
    tolerances: Dict[str, Any],
) -> Tuple[ResolutionStatus, str]:
    """Статус по одному df: без учёта неопределённости геометрии."""
    if df <= 0:
        return ResolutionStatus.NOT_RESOLVABLE, 'df не определён'

    delta_bins = delta_hz / df
    resolved = float(tolerances['resolved_df'])
    ambiguous = float(tolerances['ambiguous_df'])

    if delta_bins >= resolved:
        return ResolutionStatus.RESOLVED, f'Δ={delta_bins:.2f}·df ≥ {resolved:g}·df'
    if delta_bins >= ambiguous:
        return ResolutionStatus.AMBIGUOUS, f'Δ={delta_bins:.2f}·df ({ambiguous:g}–{resolved:g}·df)'
    return (
        ResolutionStatus.NOT_RESOLVABLE,
        f'Δ={delta_bins:.2f}·df < {ambiguous:g}·df',
    )


def _apply_override(
    model: FrequencyModel,
    feature: Feature,
    other: Feature,
    status: ResolutionStatus,
    note: str,
) -> Tuple[ResolutionStatus, bool, str]:
    """Учесть ручное правило из ``collision_overrides``."""
    override = model.collision_overrides.get(f'{feature.key}->{other.key}')
    if not override:
        return status, status == ResolutionStatus.NOT_RESOLVABLE, note

    new_status = ResolutionStatus(str(override.get('status', status.value)))
    blocks = bool(override.get('blocks', new_status == ResolutionStatus.NOT_RESOLVABLE))
    return new_status, blocks, str(override.get('note', note))


def _mark_inseparable(resolutions: List[FeatureResolution]) -> List[FeatureResolution]:
    """
    Пометить признаки, неразличимые по неопределённости геометрии.

    Сравниваются только подшипниковые признаки разных моделей в одном
    канале: если окна ``±uncertainty`` перекрываются, отличить подшипник
    нельзя, даже когда ``df`` формально позволяет.
    """
    bearings = [
        item for item in resolutions
        if item.feature.kind == FeatureKind.BEARING and item.feature.uncertainty_hz > 0
    ]
    inseparable: Dict[str, set] = {item.feature.key: set() for item in bearings}

    for index, first in enumerate(bearings):
        for second in bearings[index + 1:]:
            if first.feature.key.split('_')[0] == second.feature.key.split('_')[0]:
                continue
            delta = abs(first.feature.frequency_hz - second.feature.frequency_hz)
            window = first.feature.uncertainty_hz + second.feature.uncertainty_hz
            if delta < window:
                inseparable[first.feature.key].add(second.feature.key)
                inseparable[second.feature.key].add(first.feature.key)

    updated: List[FeatureResolution] = []
    for item in resolutions:
        keys = inseparable.get(item.feature.key) or set()
        if not keys:
            updated.append(item)
            continue
        note = 'не разводится по геометрии с ' + ', '.join(sorted(keys))
        updated.append(FeatureResolution(
            feature=item.feature,
            status=item.status,
            df_hz=item.df_hz,
            rayleigh_hz=item.rayleigh_hz,
            sensor_id=item.sensor_id,
            channel=item.channel,
            nearest=item.nearest,
            inseparable_with=tuple(sorted(keys)),
            reason=f'{item.reason}; {note}' if item.reason else note,
        ))
    return updated


def _annotate_unverified(resolutions: List[FeatureResolution]) -> List[FeatureResolution]:
    """Пометить подшипниковые признаки с неподтверждённой геометрией."""
    updated: List[FeatureResolution] = []
    for item in resolutions:
        if item.feature.kind == FeatureKind.BEARING and not item.feature.verified:
            note = 'геометрия не подтверждена — вывод запрещён'
            updated.append(replace(
                item,
                reason=f'{item.reason}; {note}' if item.reason else note,
            ))
        else:
            updated.append(item)
    return updated


def resolve_channel(
    channel: 'ChannelData',
    model: Optional[FrequencyModel] = None,
    rpm: Optional[float] = None,
) -> ChannelResolution:
    """
    Проверить разрешимость всех признаков одного канала.

    Args:
        channel: канал из M0 (``ChannelData``).
        model: частотная модель; по умолчанию — из конфига.
        rpm: RPM записи; по умолчанию ``channel.rpm``.

    Raises:
        ValueError: если нет RPM или ``df`` не определён.
    """
    model = model or FrequencyModel()
    rpm_value = rpm if rpm is not None else channel.rpm
    if rpm_value is None or float(rpm_value) <= 0:
        raise ValueError('RPM записи отсутствует — разрешимость не считается')

    df = channel.df if channel.df > 0 else (channel.fs / channel.n if channel.n else 0.0)
    if df <= 0:
        raise ValueError(f'Канал {channel.sensor_id}/{channel.channel}: df не определён')

    rayleigh = 1.0 / channel.duration if channel.duration > 0 else df
    low, high = channel_band(channel, model)
    features = model.features(float(rpm_value), sensor_id=channel.sensor_id)
    in_band = [feature for feature in features if low <= feature.frequency_hz <= high]
    references = model.references(
        float(rpm_value),
        exclude=[feature.frequency_hz for feature in in_band],
    )
    references = [item for item in references if low <= item.frequency_hz <= high]

    resolutions: List[FeatureResolution] = []
    collisions: List[Collision] = []
    seen_pairs = set()
    channel_name = channel.channel.value if channel.channel else ''

    for feature in features:
        if not (low <= feature.frequency_hz <= high):
            resolutions.append(FeatureResolution(
                feature=feature,
                status=ResolutionStatus.OUT_OF_BAND,
                df_hz=df,
                rayleigh_hz=rayleigh,
                sensor_id=channel.sensor_id,
                channel=channel_name,
                reason=(
                    f'вне полосы канала {low:g}…{high:g} Гц '
                    f'(Nyquist {channel.nyquist:g} Гц)'
                ),
            ))
            continue

        candidates = [
            other for other in in_band
            if other.family != feature.family and other.key != feature.key
        ]
        candidates.extend(references)

        if not candidates:
            resolutions.append(FeatureResolution(
                feature=feature,
                status=ResolutionStatus.RESOLVED,
                df_hz=df,
                rayleigh_hz=rayleigh,
                sensor_id=channel.sensor_id,
                channel=channel_name,
                reason='коллизий нет',
            ))
            continue

        other = min(
            candidates,
            key=lambda item: abs(item.frequency_hz - feature.frequency_hz),
        )
        delta_hz = abs(other.frequency_hz - feature.frequency_hz)
        status, note = _collision_status(delta_hz, df, model.tolerances)
        status, blocks, note = _apply_override(model, feature, other, status, note)

        collision = Collision(
            feature_a=feature.key,
            feature_b=other.key,
            delta_hz=delta_hz,
            delta_bins=delta_hz / df,
            status=status,
            blocks_conclusion=blocks,
            is_reference=other.reference,
            note=note,
        )
        pair = tuple(sorted((feature.key, other.key)))
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            collisions.append(collision)

        resolutions.append(FeatureResolution(
            feature=feature,
            status=status,
            df_hz=df,
            rayleigh_hz=rayleigh,
            sensor_id=channel.sensor_id,
            channel=channel_name,
            nearest=collision,
            reason=note,
        ))

    resolutions = _mark_inseparable(resolutions)
    resolutions = _annotate_unverified(resolutions)

    return ChannelResolution(
        sensor_id=channel.sensor_id,
        channel=channel_name,
        fs=channel.fs,
        n=channel.n,
        df=df,
        rayleigh_hz=rayleigh,
        nyquist_hz=channel.nyquist,
        band_low_hz=low,
        band_high_hz=high,
        features=resolutions,
        collisions=collisions,
    )


def _record_rpm(record: 'RecordData') -> Optional[float]:
    """RPM записи: первое положительное значение среди каналов."""
    for channel in record.channels:
        if channel.rpm is not None and float(channel.rpm) > 0:
            return float(channel.rpm)
    return None


def resolve_record(
    record: 'RecordData',
    model: Optional[FrequencyModel] = None,
) -> RecordResolution:
    """
    Проверить разрешимость всех каналов записи.

    Raises:
        ValueError: если в записи нет Generator Speed.
    """
    model = model or FrequencyModel()
    rpm = _record_rpm(record)
    if rpm is None:
        raise ValueError('В записи нет Generator Speed — разрешимость не считается')

    channels = [resolve_channel(channel, model, rpm) for channel in record.channels]
    all_features = [item for channel in channels for item in channel.features]
    notes: List[str] = []

    trb = [
        item for item in all_features
        if item.feature.key.startswith(('32038_', '32238_'))
    ]
    if any(item.inseparable_with for item in trb):
        notes.append(
            'TRB 32038/32238 не разводятся по BPFO/FTF: допустим только '
            'вывод TRB_DEFECT (32038/32238 not separable); разделитель — BSF/2·BSF.'
        )

    lss_bearings = [
        item for item in all_features
        if item.feature.key.startswith(('230_980_E3N1_', '231_630_E3N1_'))
    ]
    if any(item.inseparable_with for item in lss_bearings):
        notes.append(
            'SRB 230/980 и 231/630 имеют одинаковое отношение d_b/d_p = 0.1, '
            'поэтому BSF/2·BSF у них совпадают и не разводятся.'
        )

    if any(item.observability == Observability.LOW for item in all_features):
        notes.append(
            '1X LSS помечен LOW_OBSERVABILITY: наблюдается 7/100 записей; '
            'в выводы не включается.'
        )

    skipped = model.skipped_bearings()
    if skipped:
        models = ', '.join(item['model'] for item in skipped)
        notes.append(
            f'Геометрия {models} не подтверждена — частоты DGBB/CRB не рассчитаны.'
        )

    unverified = model.unverified_bearings()
    if unverified:
        models = ', '.join(item['model'] for item in unverified)
        notes.append(
            f'Геометрия {models} расчётная (±5 %): частоты считаются для оценки, '
            'но вывод по подшипнику требует подтверждения габаритов.'
        )

    return RecordResolution(
        rpm=rpm,
        record_id=record.record_id,
        wtg=record.wtg,
        channels=channels,
        skipped_bearings=skipped,
        unverified_bearings=unverified,
        notes=notes,
    )


__all__ = [
    'ChannelResolution',
    'Collision',
    'FeatureResolution',
    'RecordResolution',
    'ResolutionStatus',
    'channel_band',
    'resolve_channel',
    'resolve_record',
]
