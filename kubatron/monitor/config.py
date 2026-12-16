# -*- coding: utf-8 -*-
"""
Конфигурация мониторинга KUBATRON – Monitor.

Все параметры опроса живут в ``config/monitor.json``:
- ``poll_interval_minutes`` — интервал фоновой проверки (30 минут);
- ``folders`` — 4 подкаталога сервера диагностики;
- ``warning_folders`` — папки, записи из которых помечаются «⚠»;
- ``archive_suffixes`` — расширения файлов записей;
- ``turbine_count`` — число ВЭУ в рейтинге (57);
- ``scale_max_mm_s`` — верх шкалы виброскорости (мм/с);
- ``delta_epsilon`` — порог «без изменений» для тренда (мм/с).

Пороги зон ISO A/B/C/D берутся только из ``config/quality_gates.json``
(``zones.velocity_mm_s``), а не отсюда.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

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


__all__ = [
    'REQUIRED_KEYS',
    'MonitorConfigError',
    'find_monitor_config_path',
    'load_monitor_config',
    'reload_monitor_config',
    'poll_interval_seconds',
]
