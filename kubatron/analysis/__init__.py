# -*- coding: utf-8 -*-
"""M2: частотная модель и разрешимость линий.

``FrequencyModel`` считает характерные частоты под RPM конкретной записи,
``resolve_record`` / ``resolve_channel`` проверяют, какие из них вообще
можно использовать как вывод.
"""

from .frequency_model import (
    Feature,
    FeatureKind,
    FrequencyConfigError,
    FrequencyModel,
    Observability,
    bearing_frequencies,
    find_frequency_config,
    load_frequency_config,
    reload_frequency_config,
)
from .analysis_stat_spectrum import (
    AnalysisConfigError,
    BandStatistics,
    ChannelAnalysis,
    ChannelStatistics,
    SpectrumPeak,
    SpectrumResult,
    VelocityResult,
    analyze_channel,
    band_ratios,
    bandpass_fft,
    classify_peaks,
    compute_band_statistics,
    compute_spectrum,
    compute_statistics,
    default_bands,
    find_peaks,
    velocity_band,
    velocity_rms,
)
from .resolvability import (
    ChannelResolution,
    Collision,
    FeatureResolution,
    RecordResolution,
    ResolutionStatus,
    channel_band,
    resolve_channel,
    resolve_record,
)

__all__ = [
    # частотная модель
    'Feature',
    'FeatureKind',
    'FrequencyConfigError',
    'FrequencyModel',
    'Observability',
    'bearing_frequencies',
    'find_frequency_config',
    'load_frequency_config',
    'reload_frequency_config',
    # статистики и спектры (M3)
    'AnalysisConfigError',
    'BandStatistics',
    'ChannelAnalysis',
    'ChannelStatistics',
    'SpectrumPeak',
    'SpectrumResult',
    'VelocityResult',
    'analyze_channel',
    'band_ratios',
    'bandpass_fft',
    'classify_peaks',
    'compute_band_statistics',
    'compute_spectrum',
    'compute_statistics',
    'default_bands',
    'find_peaks',
    'velocity_band',
    'velocity_rms',
    # разрешимость
    'ChannelResolution',
    'Collision',
    'FeatureResolution',
    'RecordResolution',
    'ResolutionStatus',
    'channel_band',
    'resolve_channel',
    'resolve_record',
]
