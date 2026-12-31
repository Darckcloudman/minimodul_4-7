# -*- coding: utf-8 -*-
"""
Конфигурация мониторинга KUBATRON – Monitor.

Все параметры опроса живут в ``config/monitor.json``:
- ``poll_interval_minutes`` — интервал фоновой проверки по умолчанию (30 минут);
- ``min_poll_interval_minutes`` / ``max_poll_interval_minutes`` — границы
  интервала, задаваемого пользователем в журнале (1…1440 мин);
- ``lookback_minutes`` — окно догона по времени файла при старте/перезапуске
  (1440 минут = сутки);
- ``settle_seconds`` — пауза после изменения файла: свежий файл моложе
  этой задержки считается недописанным и откладывается до следующего цикла;
- ``folders`` — 4 подкаталога сервера диагностики;
- ``warning_folders`` — папки, записи из которых помечаются «⚠»;
- ``archive_suffixes`` — расширения файлов записей;
- ``turbine_count`` — число ВЭУ в рейтинге (57);
- ``scale_max_mm_s`` — верх шкалы виброскорости (мм/с);
- ``delta_epsilon`` — порог «без изменений» для тренда (мм/с).

Новые ключи (границы, lookback, settle) опциональны: при отсутствии
берутся значения по умолчанию из этого модуля, поэтому старые конфиги
продолжают работать.

Пороги зон ISO A/B/C/D берутся только из ``config/quality_gates.json``
(``zones.velocity_mm_s``), а не отсюда.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

REQUIRED_KEYS = (
    'poll_interval_minutes', 'folders', 'warning_folders',
    'archive_suffixes', 'turbine_count', 'scale_max_mm_s', 'delta_epsilon',
)


class MonitorConfigError(RuntimeError):
    """Конфигурация мониторинга отсутствует или неполная."""


def find_monitor_config_path(explicit: Optional[Path] = None) -> Path:
    """Найти ``config/monitor.json`` (явный путь, env, репозиторий, пакет)."""
    if explicit is not None:
        return Path(explicit)
    env_path = os.environ.get('KUBATRON_MONITOR_CONFIG')
    if env_path:
        return Path(env_path)
    repo_candidate = Path(__file__).resolve().parents[2] / 'config' / 'monitor.json'
    if repo_candidate.exists():
        return repo_candidate
    package_candidate = Path(__file__).resolve().parents[1] / 'config' / 'monitor.json'
    if package_candidate.exists():
        return package_candidate
    raise MonitorConfigError(
        'Не найден config/monitor.json. Задайте путь через KUBATRON_MONITOR_CONFIG.'
    )


@lru_cache(maxsize=8)
def _load_cached(path_str: str) -> Dict[str, Any]:
    path = Path(path_str)
    with path.open('r', encoding='utf-8') as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise MonitorConfigError(f'{path}: ожидался JSON-объект')
    missing = [key for key in REQUIRED_KEYS if key not in data]
    if missing:
        raise MonitorConfigError(
            f'{path}: отсутствуют обязательные ключи: {", ".join(missing)}'
        )
    return data


def load_monitor_config(path: Optional[Path] = None) -> Dict[str, Any]:
    """Загрузить конфиг мониторинга (кэшируется по пути)."""
    return _load_cached(str(find_monitor_config_path(path)))


def reload_monitor_config() -> None:
    """Сбросить кэш — полезно в тестах при подмене конфига."""
    _load_cached.cache_clear()


def poll_interval_seconds(config: Optional[Dict[str, Any]] = None) -> float:
    """Интервал опроса в секундах из конфига (30 минут = 1800 с)."""
    data = config if config is not None else load_monitor_config()
    return max(1.0, float(data['poll_interval_minutes']) * 60.0)


# Значения по умолчанию для опциональных ключей (старые конфиги без них
# продолжают работать).
DEFAULT_MIN_POLL_MINUTES = 1
DEFAULT_MAX_POLL_MINUTES = 1440
DEFAULT_LOOKBACK_MINUTES = 1440
DEFAULT_SETTLE_SECONDS = 5.0


def poll_interval_bounds(config: Optional[Dict[str, Any]] = None
                         ) -> Tuple[int, int]:
    """Допустимые границы пользовательского интервала опроса (минуты)."""
    data = config if config is not None else load_monitor_config()
    low = int(data.get('min_poll_interval_minutes', DEFAULT_MIN_POLL_MINUTES))
    high = int(data.get('max_poll_interval_minutes', DEFAULT_MAX_POLL_MINUTES))
    if low < 1:
        low = 1
    if high < low:
        high = low
    return low, high


def validate_poll_interval(value: Any,
                           config: Optional[Dict[str, Any]] = None
                           ) -> Optional[int]:
    """Проверить интервал (минуты): целое в границах конфига или ``None``.

    Возвращает целое число минут либо ``None``, если значение недопустимо
    (не число, дробное, вне границ ``min_poll_interval_minutes`` …
    ``max_poll_interval_minutes``).
    """
    low, high = poll_interval_bounds(config)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        minutes = value
    elif isinstance(value, float):
        if not value.is_integer():
            return None
        minutes = int(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            minutes = int(text)
        except ValueError:
            return None
    else:
        return None
    if minutes < low or minutes > high:
        return None
    return minutes


def lookback_seconds(config: Optional[Dict[str, Any]] = None) -> float:
    """Окно догона по времени файла при старте (секунды)."""
    data = config if config is not None else load_monitor_config()
    minutes = float(data.get('lookback_minutes', DEFAULT_LOOKBACK_MINUTES))
    return max(0.0, minutes * 60.0)


def settle_seconds(config: Optional[Dict[str, Any]] = None) -> float:
    """Пауза после изменения файла (секунды): защита от недописанного ZIP."""
    data = config if config is not None else load_monitor_config()
    value = float(data.get('settle_seconds', DEFAULT_SETTLE_SECONDS))
    return max(0.0, value)


__all__ = [
    'REQUIRED_KEYS',
    'DEFAULT_MIN_POLL_MINUTES',
    'DEFAULT_MAX_POLL_MINUTES',
    'DEFAULT_LOOKBACK_MINUTES',
    'DEFAULT_SETTLE_SECONDS',
    'MonitorConfigError',
    'find_monitor_config_path',
    'load_monitor_config',
    'reload_monitor_config',
    'poll_interval_seconds',
    'poll_interval_bounds',
    'validate_poll_interval',
    'lookback_seconds',
    'settle_seconds',
]
