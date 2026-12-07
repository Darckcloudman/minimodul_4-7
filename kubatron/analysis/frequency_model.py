# -*- coding: utf-8 -*-
"""
Частотная модель KUBATRON (M2).

Все числа живут в ``config/kubatron_frequencies.json``. RPM берётся из
конкретной записи (``Generator Speed``), а не из константы. В коде нет
ни передаточного числа, ни оборотов, ни зубцовой частоты: это данные конфига.

Модель отвечает на вопрос «какие частоты вообще искать в этой записи».
Разрешимость этих частот при конкретном ``df`` считает
``resolvability.py``.
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class FrequencyConfigError(RuntimeError):
    """Конфигурация частотной модели отсутствует или неполная."""


class FeatureKind(str, Enum):
    """Тип признака: от него зависит смысл вывода."""

    ROTOR = 'ROTOR'
    GEAR = 'GEAR'
    BEARING = 'BEARING'
    ELECTRICAL = 'ELECTRICAL'
    PWM = 'PWM'


class Observability(str, Enum):
    """Наблюдаемость признака на измеренных данных парка."""

    NORMAL = 'NORMAL'
    LOW = 'LOW_OBSERVABILITY'
    NOT_OBSERVABLE = 'NOT_OBSERVABLE'


@dataclass(frozen=True)
class Feature:
    """Одна характерная частота, пересчитанная под RPM записи."""

    key: str
    label: str
    family: str
    kind: FeatureKind
    frequency_hz: float
    source: str
    uncertainty_hz: float = 0.0
    observability: Observability = Observability.NORMAL
    note: str = ''
    verified: bool = False
    reference: bool = False

    @property
    def uncertainty_pct(self) -> float:
        """Неопределённость частоты в процентах (0, если не задана)."""
        if self.frequency_hz <= 0:
            return 0.0
        return self.uncertainty_hz / self.frequency_hz * 100.0


def find_frequency_config(explicit: Optional[Path] = None) -> Path:
    """
    Найти ``kubatron_frequencies.json``.

    Порядок: явный путь → ``KUBATRON_FREQUENCY_CONFIG`` → ``<repo>/config`` →
    ``<package>/config``.
    """
    if explicit is not None:
        return Path(explicit)

    env_path = os.environ.get('KUBATRON_FREQUENCY_CONFIG')
    if env_path:
        return Path(env_path)

    repo_candidate = Path(__file__).resolve().parents[2] / 'config' / 'kubatron_frequencies.json'
    if repo_candidate.exists():
        return repo_candidate

    package_candidate = Path(__file__).resolve().parents[1] / 'config' / 'kubatron_frequencies.json'
    if package_candidate.exists():
        return package_candidate

    raise FrequencyConfigError(
        'Не найден config/kubatron_frequencies.json. '
        'Задайте путь через KUBATRON_FREQUENCY_CONFIG.'
    )


@lru_cache(maxsize=8)
def _load_cached(path_str: str) -> Dict[str, Any]:
    path = Path(path_str)
    try:
        with path.open('r', encoding='utf-8') as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise FrequencyConfigError(f'{path}: файл не найден') from exc

    if not isinstance(data, dict):
        raise FrequencyConfigError(f'{path}: ожидался JSON-объект')

    required = (
        'grid_hz', 'gearbox', 'generator', 'electrical', 'bearings',
        'channel_bands_hz', 'tolerances', 'reference_orders',
    )
    missing = [key for key in required if key not in data]
    if missing:
        raise FrequencyConfigError(
            f'{path}: отсутствуют обязательные разделы: {", ".join(missing)}'
        )

    tolerances = data['tolerances']
    missing_tolerances = [
        key for key in ('resolved_df', 'ambiguous_df', 'bearing_window_pct')
        if key not in tolerances
    ]
    if missing_tolerances:
        raise FrequencyConfigError(
            f'{path}: в tolerances нет: {", ".join(missing_tolerances)}'
        )

    if not data['gearbox'].get('ratio'):
        raise FrequencyConfigError(f'{path}: gearbox.ratio не задан')

    return data


def load_frequency_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """Загрузить и провалидировать конфиг (кэшируется по пути)."""
    return _load_cached(str(find_frequency_config(path)))


def reload_frequency_config() -> None:
    """Сбросить кэш — полезно в тестах при подмене конфига."""
    _load_cached.cache_clear()


def bearing_frequencies(bearing: Dict[str, Any], fr_hz: float) -> Dict[str, float]:
    """
    BPFO/BPFI/FTF/BSF подшипника с известной геометрией.

    Формулы стандартные для подшипника качения:
    ``r = d_b/d_p · cos α``, ``BPFO = n/2·f_r·(1−r)``,
    ``BPFI = n/2·f_r·(1+r)``, ``FTF = 0.5·f_r·(1−r)``,
    ``BSF = d_p/(2·d_b)·f_r·(1−r²)``.

    Args:
        bearing: запись из ``bearings`` конфига (n, d_mm, D_mm, alpha_deg).
        fr_hz: частота вращения вала подшипника, Гц.
    """
    n = float(bearing['n'])
    d_b = float(bearing['d_mm'])
    d_p = float(bearing['D_mm'])
    alpha = math.radians(float(bearing.get('alpha_deg', 0.0)))
    ratio = d_b / d_p * math.cos(alpha)

    return {
        'BPFO': n / 2.0 * fr_hz * (1.0 - ratio),
        'BPFI': n / 2.0 * fr_hz * (1.0 + ratio),
        'FTF': 0.5 * fr_hz * (1.0 - ratio),
        'BSF': d_p / (2.0 * d_b) * fr_hz * (1.0 - ratio ** 2),
    }


class FrequencyModel:
    """Частотная модель, привязанная к RPM конкретной записи."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config if config is not None else load_frequency_config()

    @classmethod
    def from_config(cls, path: Optional[Path] = None) -> 'FrequencyModel':
        """Создать модель с конфигом из явного пути."""
        return cls(load_frequency_config(path))

    # --- параметры конфига ----------------------------------------------
    @property
    def grid_hz(self) -> float:
        return float(self.config['grid_hz'])

    @property
    def gearbox_ratio(self) -> float:
        return float(self.config['gearbox']['ratio'])

    @property
    def zp3(self) -> int:
        return int(self.config['gearbox']['stages']['3']['zp'])

    @property
    def tolerances(self) -> Dict[str, Any]:
        return self.config['tolerances']

    @property
    def channel_bands(self) -> Dict[str, Dict[str, Any]]:
        return self.config['channel_bands_hz']

    @property
    def collision_overrides(self) -> Dict[str, Dict[str, Any]]:
        return self.config.get('collision_overrides', {})

    @property
    def bearings(self) -> Dict[str, Dict[str, Any]]:
        return self.config['bearings']

    # --- служебное -------------------------------------------------------
    def _observability(self, key: str) -> Observability:
        item = self.config.get('observability', {}).get(key, {})
        level = str(item.get('level', 'NORMAL')).upper()
        if level == 'LOW':
            return Observability.LOW
        if level == 'NOT_OBSERVABLE':
            return Observability.NOT_OBSERVABLE
        return Observability.NORMAL

    def _bearing_uncertainty(self, bearing: Dict[str, Any], value: float) -> float:
        """Неопределённость частоты подшипника в Гц."""
        if bearing.get('verified'):
            return 0.0

        explicit = bearing.get('uncertainty_pct')
        if explicit is not None:
            pct = float(explicit)
        else:
            bearing_type = str(bearing.get('type', 'TRB'))
            pct = float(self.tolerances['bearing_window_pct'].get(bearing_type, 0.0))
        return abs(value) * pct / 100.0

    def shaft_frequency(self, rpm: float, shaft: str) -> float:
        """Частота вращения вала: ``LSS`` или ``HSS``."""
        f_hss = float(rpm) / 60.0
        if str(shaft).upper() == 'LSS':
            return f_hss / self.gearbox_ratio
        return f_hss

    def bearing_frequencies(
        self,
        model_name: str,
        rpm: float,
    ) -> Optional[Dict[str, float]]:
        """Частоты конкретного подшипника под RPM записи (None, если геометрии нет)."""
        bearing = self.bearings.get(model_name)
        if not bearing:
            return None
        if bearing.get('source') == 'unknown':
            return None
        if not all(key in bearing for key in ('n', 'd_mm', 'D_mm')):
            return None

        fr = self.shaft_frequency(rpm, bearing.get('shaft', 'HSS'))
        return bearing_frequencies(bearing, fr)

    # --- признаки --------------------------------------------------------
    def features(
        self,
        rpm: float,
        sensor_id: Optional[int] = None,
    ) -> List[Feature]:
        """
        Построить список измеряемых характерных частот для RPM.

        Args:
            rpm: Generator Speed конкретной записи (> 0).
            sensor_id: если задан, подшипниковые признаки фильтруются
                по привязке к датчику.

        Raises:
            ValueError: если RPM не положительный.
        """
        rpm = float(rpm)
        if rpm <= 0:
            raise ValueError('RPM должен быть > 0')

        f_hss = rpm / 60.0
        f_lss = f_hss / self.gearbox_ratio
        features: List[Feature] = []

        # --- роторная сетка --------------------------------------------
        features.append(Feature(
            key='1X_LSS',
            label='1X тихоходного вала',
            family='ROTOR_1X_LSS',
            kind=FeatureKind.ROTOR,
            frequency_hz=f_lss,
            source='confirmed',
            observability=self._observability('1X_LSS'),
            note='наблюдается 7/100; не использовать как признак',
            verified=True,
        ))
        features.append(Feature(
            key='3P_LSS',
            label='3P (планетарная)',
            family='ROTOR_3P_LSS',
            kind=FeatureKind.ROTOR,
            frequency_hz=3.0 * f_lss,
            source='confirmed',
            observability=self._observability('3P_LSS'),
            verified=True,
        ))
        features.append(Feature(
            key='planet1',
            label='4×LSS (1-я ступень, 4 сателлита)',
            family='ROTOR_PLANET1',
            kind=FeatureKind.ROTOR,
            frequency_hz=4.0 * f_lss,
            source='confirmed',
            verified=True,
        ))
        features.append(Feature(
            key='1X_HSS',
            label='1X быстроходного вала',
            family='ROTOR_1X_HSS',
            kind=FeatureKind.ROTOR,
            frequency_hz=f_hss,
            source='confirmed',
            observability=self._observability('1X_HSS'),
            verified=True,
        ))
        features.append(Feature(
            key='2X_HSS',
            label='2X быстроходного вала',
            family='ROTOR_2X_HSS',
            kind=FeatureKind.ROTOR,
            frequency_hz=2.0 * f_hss,
            source='confirmed',
            verified=True,
        ))

        # --- зубцовая частота 3-й ступени ------------------------------
        stage = self.config['gearbox']['stages']['3']
        gmf3 = float(stage['zp']) * f_hss
        gmf3_source = str(stage.get('source', 'confirmed'))
        features.append(Feature(
            key='GMF3',
            label='GMF₃',
            family='GEAR_GMF3',
            kind=FeatureKind.GEAR,
            frequency_hz=gmf3,
            source=gmf3_source,
            verified=gmf3_source == 'confirmed',
        ))
        features.append(Feature(
            key='2xGMF3',
            label='2×GMF₃',
            family='GEAR_GMF3',
            kind=FeatureKind.GEAR,
            frequency_hz=2.0 * gmf3,
            source=gmf3_source,
            verified=gmf3_source == 'confirmed',
        ))
        for order in (1, 2):
            for sign, sign_label in ((-1, 'm'), (1, 'p')):
                features.append(Feature(
                    key=f'GMF3_SB{sign_label}{order}',
                    label=f'GMF₃ {"−" if sign < 0 else "+"} {order}×f_HSS',
                    family='GEAR_GMF3_SB',
                    kind=FeatureKind.GEAR,
                    frequency_hz=gmf3 + sign * order * f_hss,
                    source=gmf3_source,
                    verified=gmf3_source == 'confirmed',
                ))

        # --- электрика ------------------------------------------------
        for component in self.config['electrical'].get('components', []):
            multiplier = float(component['multiplier'])
            key = str(component['key'])
            features.append(Feature(
                key=key,
                label=f'{multiplier:g}×f_line ({self.grid_hz * multiplier:g} Гц)',
                family=f'ELECTRICAL_{key}',
                kind=FeatureKind.ELECTRICAL,
                frequency_hz=self.grid_hz * multiplier,
                source=str(self.config['electrical'].get('source', 'confirmed')),
                observability=self._observability(key),
                note=str(component.get('note', '')),
                verified=True,
            ))

        # --- подшипники -----------------------------------------------
        for model_name, bearing in self.bearings.items():
            sensors = {int(value) for value in bearing.get('sensors', [])}
            if sensor_id is not None and sensors and int(sensor_id) not in sensors:
                continue

            freqs = self.bearing_frequencies(model_name, rpm)
            if freqs is None:
                continue

            source = str(bearing.get('source', 'hypothesis'))
            verified = bool(bearing.get('verified', False))
            note = str(bearing.get('note', ''))
            for name, value in freqs.items():
                uncertainty = self._bearing_uncertainty(bearing, value)
                features.append(Feature(
                    key=f'{model_name}_{name}',
                    label=f'{model_name} {name}',
                    family=f'BEARING_{model_name}_{name}',
                    kind=FeatureKind.BEARING,
                    frequency_hz=value,
                    source=source,
                    uncertainty_hz=uncertainty,
                    note=note,
                    verified=verified,
                ))
                if name in ('BPFO', 'BSF'):
                    features.append(Feature(
                        key=f'{model_name}_2x{name}',
                        label=f'{model_name} 2×{name}',
                        family=f'BEARING_{model_name}_2x{name}',
                        kind=FeatureKind.BEARING,
                        frequency_hz=2.0 * value,
                        source=source,
                        uncertainty_hz=2.0 * uncertainty,
                        note=note,
                        verified=verified,
                    ))

        # --- ШИМ ------------------------------------------------------
        pwm_cfg = self.config.get('pwm', {})
        if pwm_cfg:
            pwm_window = float(pwm_cfg.get('window_pct', self.tolerances['pwm_window_pct']))
            f_low, f_high = (float(value) for value in pwm_cfg['f_pwm_hz'])
            for key, label, value in (
                ('PWM_LOW', f'ШИМ {f_low / 1000:g} кГц', f_low),
                ('PWM_HIGH', f'ШИМ {f_high / 1000:g} кГц', f_high),
            ):
                features.append(Feature(
                    key=key,
                    label=label,
                    family='PWM',
                    kind=FeatureKind.PWM,
                    frequency_hz=value,
                    source=str(pwm_cfg.get('source', 'estimated')),
                    uncertainty_hz=value * pwm_window / 100.0,
                ))

        return features

    def references(
        self,
        rpm: float,
        exclude: Iterable[float] = (),
        tolerance_hz: float = 1e-6,
    ) -> List[Feature]:
        """
        Опорные гармоники валов для проверки коллизий.

        Это не признаки для отчёта, а «линии», с которыми может слиться
        измеряемый признак. Гармоники, совпадающие с уже существующим
        признаком (1X, 2X, 3P, planet1), исключаются.
        """
        rpm = float(rpm)
        if rpm <= 0:
            raise ValueError('RPM должен быть > 0')

        excluded = [float(value) for value in exclude]
        references: List[Feature] = []

        for name, spec in self.config['reference_orders'].items():
            shaft = str(spec.get('shaft', name))
            base = self.shaft_frequency(rpm, shaft)
            max_hz = float(spec.get('max_hz', float('inf')))
            for order in spec.get('orders', []):
                frequency = float(order) * base
                if frequency > max_hz:
                    continue
                if any(abs(frequency - value) <= tolerance_hz for value in excluded):
                    continue
                references.append(Feature(
                    key=f'REF_{shaft}_{order:g}X',
                    label=f'{order:g}×{shaft}',
                    family=f'REFERENCE_{shaft}',
                    kind=FeatureKind.ROTOR,
                    frequency_hz=frequency,
                    source='reference',
                    reference=True,
                ))

        return references

    def skipped_bearings(self) -> List[Dict[str, Any]]:
        """Подшипники, для которых геометрия не подтверждена."""
        skipped: List[Dict[str, Any]] = []
        for model_name, bearing in self.bearings.items():
            has_geometry = all(key in bearing for key in ('n', 'd_mm', 'D_mm'))
            if bearing.get('source') == 'unknown' or not has_geometry:
                skipped.append({'model': model_name, **bearing})
        return skipped

    def unverified_bearings(self) -> List[Dict[str, Any]]:
        """Подшипники с расчётной, но не подтверждённой геометрией."""
        return [
            {'model': model_name, **bearing}
            for model_name, bearing in self.bearings.items()
            if bearing.get('source') != 'unknown'
            and all(key in bearing for key in ('n', 'd_mm', 'D_mm'))
            and not bearing.get('verified')
        ]


__all__ = [
    'Feature',
    'FeatureKind',
    'FrequencyConfigError',
    'FrequencyModel',
    'Observability',
    'bearing_frequencies',
    'find_frequency_config',
    'load_frequency_config',
    'reload_frequency_config',
]
