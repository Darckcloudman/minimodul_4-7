# -*- coding: utf-8 -*-
"""Методы анализа вибрации KUBATRON.

Пакет не зависит от UI: чистые функции над массивами numpy.
"""

from .methods import (
    envelope_spectrum,
    cepstrum,
    band_rms,
    crest_factor,
    kurtosis,
    bandpass_fft,
)
from .diagnosis import (
    RATIO,
    Z_GMF3,
    characteristic_freqs,
    classify_peaks,
    detect_signatures,
    linear_prognosis,
    channel_limitations,
)
from .sensor_map import (
    SG3X_BASE_RPM,
    SENSOR_GROUPS,
    GROUP_COLORS,
    GROUP_NAMES,
    HF_SENSORS,
    FAMILY_ORDER,
    FAMILY_LABELS,
    sensor_group,
    sensor_color,
    sensor_frequencies,
    hss_bearing_freqs,
)
from .report import build_conclusion, conclusion_to_markdown

__all__ = [
    'envelope_spectrum',
    'cepstrum',
    'band_rms',
    'crest_factor',
    'kurtosis',
    'bandpass_fft',
    'RATIO',
    'Z_GMF3',
    'characteristic_freqs',
    'classify_peaks',
    'detect_signatures',
    'linear_prognosis',
    'channel_limitations',
    'SG3X_BASE_RPM',
    'SENSOR_GROUPS',
    'GROUP_COLORS',
    'GROUP_NAMES',
    'HF_SENSORS',
    'FAMILY_ORDER',
    'FAMILY_LABELS',
    'sensor_group',
    'sensor_color',
    'sensor_frequencies',
    'hss_bearing_freqs',
    'build_conclusion',
    'conclusion_to_markdown',
]
