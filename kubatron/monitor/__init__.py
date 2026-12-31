# -*- coding: utf-8 -*-
"""KUBATRON – Monitor: фоновый мониторинг папки архива и рейтинг 57 ВЭУ.

Пакет не зависит от UI: только стандартная библиотека, numpy и
``kubatron.store`` / ``kubatron.parsers``.

Модули:
- ``config``  — ``config/monitor.json`` (интервал 30 минут, 4 папки, шкала);
- ``scanner`` — быстрый обход папок, сверка с БД, импорт новых записей;
- ``ranking`` — рейтинг 57 ВЭУ по общему вибросостоянию (средние по
  датчикам за все записи ВЭУ в БД, доли %, тренд, цвета);
- ``service`` — фоновая служба ``MonitorService`` и настройка пути
  (используется окном Retrospective).
"""

from .config import (
    MonitorConfigError,
    find_monitor_config_path,
    load_monitor_config,
    lookback_seconds,
    poll_interval_bounds,
    poll_interval_seconds,
    reload_monitor_config,
    settle_seconds,
    validate_poll_interval,
)
from .ranking import (
    GRADIENT_STOPS,
    ZONE_ORDER,
    TurbineRank,
    ZoneStatistics,
    build_ranking,
    build_zone_statistics,
    format_trend,
    format_velocity,
    gradient_color,
    normalize_wtg_id,
    parse_recorded_at,
    scale_fraction,
    wtg_label,
    wtg_number,
)
from .scanner import (
    ArchiveCandidate,
    ScanResult,
    collect_candidates,
    existing_record_keys,
    extract_metadata,
    file_freshness_ts,
    format_scan_summary,
    parse_archive_file,
    scan_and_import,
)
from .service import (
    SETTINGS_KEY,
    MonitorService,
    load_monitor_path,
    load_monitor_poll_interval,
    save_monitor_path,
    save_monitor_poll_interval,
)

__all__ = [
    'MonitorConfigError',
    'find_monitor_config_path',
    'load_monitor_config',
    'lookback_seconds',
    'poll_interval_bounds',
    'poll_interval_seconds',
    'reload_monitor_config',
    'settle_seconds',
    'validate_poll_interval',
    'GRADIENT_STOPS',
    'ZONE_ORDER',
    'TurbineRank',
    'ZoneStatistics',
    'build_ranking',
    'build_zone_statistics',
    'format_trend',
    'format_velocity',
    'gradient_color',
    'normalize_wtg_id',
    'parse_recorded_at',
    'scale_fraction',
    'wtg_label',
    'wtg_number',
    'ArchiveCandidate',
    'ScanResult',
    'collect_candidates',
    'existing_record_keys',
    'extract_metadata',
    'file_freshness_ts',
    'format_scan_summary',
    'parse_archive_file',
    'scan_and_import',
    'SETTINGS_KEY',
    'MonitorService',
    'load_monitor_path',
    'load_monitor_poll_interval',
    'save_monitor_path',
    'save_monitor_poll_interval',
]
