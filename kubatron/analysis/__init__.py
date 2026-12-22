# -*- coding: utf-8 -*-
"""M2–M5: частотная модель, разрешимость и методы анализа.

``FrequencyModel`` считает характерные частоты под RPM конкретной записи,
``resolve_record`` / ``resolve_channel`` проверяют, какие из них вообще
можно использовать как вывод, а ``envelope`` / ``cepstrum`` / ``pwm``
привязывают методы анализа к той же модели частот.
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
    accel_spectrum_to_velocity,
    analyze_channel,
    band_ratios,
    bandpass_fft,
    classify_peaks,
    compute_band_statistics,
    compute_spectrum,
    compute_statistics,
    default_bands,
    find_peaks,
    to_g,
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
from .envelope import (
    DEFAULT_ENVELOPE,
    EnvelopeBand,
    EnvelopeResult,
    compute_envelope,
    envelope_features,
    match_envelope_peaks,
    select_envelope_band,
)
from .cepstrum import (
    CepstrumPeak,
    CepstrumResult,
    cepstrum_peaks,
    compute_cepstrum,
)
from .pwm import (
    DEFAULT_PWM_BAND,
    PwmObservability,
    pwm_band,
    pwm_observability,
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
    'accel_spectrum_to_velocity',
    'analyze_channel',
    'band_ratios',
    'bandpass_fft',
    'classify_peaks',
    'compute_band_statistics',
    'compute_spectrum',
    'compute_statistics',
    'default_bands',
    'find_peaks',
    'to_g',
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
    # методы анализа (M5)
    'DEFAULT_ENVELOPE',
    'EnvelopeBand',
    'EnvelopeResult',
    'compute_envelope',
    'envelope_features',
    'match_envelope_peaks',
    'select_envelope_band',
    'CepstrumPeak',
    'CepstrumResult',
    'cepstrum_peaks',
    'compute_cepstrum',
    'DEFAULT_PWM_BAND',
    'PwmObservability',
    'pwm_band',
    'pwm_observability',
]
