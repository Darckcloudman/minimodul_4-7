# -*- coding: utf-8 -*-
"""
Загрузка конфигурации контроля качества M1.

Все пороги гейтов живут в ``config/quality_gates.json``. В коде нет
«запасных» чисел: если конфиг неполный, гейт получает статус ERROR,
а не тихо подставляет значение.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional


class QualityConfigError(RuntimeError):
    """Конфигурация контроля качества отсутствует или неполная."""


def find_config_path(explicit: Optional[Path] = None) -> Path:
    """
    Найти ``quality_gates.json``.

    Порядок поиска:
    1. явный путь;
    2. переменная окружения ``KUBATRON_QUALITY_CONFIG``;
    3. ``<repo>/config/quality_gates.json``;
    4. ``<package>/config/quality_gates.json`` (упакованная сборка).
    """
    if explicit is not None:
        return Path(explicit)

    env_path = os.environ.get('KUBATRON_QUALITY_CONFIG')
    if env_path:
        return Path(env_path)

    repo_candidate = Path(__file__).resolve().parents[2] / 'config' / 'quality_gates.json'
    if repo_candidate.exists():
        return repo_candidate

    package_candidate = Path(__file__).resolve().parents[1] / 'config' / 'quality_gates.json'
    if package_candidate.exists():
        return package_candidate

    raise QualityConfigError(
        'Не найден config/quality_gates.json. '
        'Задайте путь через KUBATRON_QUALITY_CONFIG.'
    )


@lru_cache(maxsize=8)
def _load_cached(path_str: str) -> Dict[str, Any]:
    path = Path(path_str)
    with path.open('r', encoding='utf-8') as handle:
        data = json.load(handle)

    if not isinstance(data, dict):
        raise QualityConfigError(f'{path}: ожидался JSON-объект')

    missing = [
        key for key in (
            'rpm', 'power_kw', 'clipping_g', 'rms_min_g', 'plateau',
            'envelope', 'pwm', 'channel_plan', 'tolerances', 'record_types',
            'zones',
        )
        if key not in data
    ]
    if missing:
        raise QualityConfigError(
            f'{path}: отсутствуют обязательные разделы: {", ".join(missing)}'
        )

    return data


def load_quality_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """Загрузить и провалидировать конфиг (кэшируется по пути)."""
    return _load_cached(str(find_config_path(path)))


def get_zone_thresholds() -> Dict[str, Any]:
    """Пороги зон из конфига (для ``vibration_analysis``)."""
    return load_quality_config()['zones']


def reload_quality_config() -> None:
    """Сбросить кэш — полезно в тестах при подмене конфига."""
    _load_cached.cache_clear()
