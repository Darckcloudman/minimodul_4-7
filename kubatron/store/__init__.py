# -*- coding: utf-8 -*-
"""M6: локальное хранилище SQLite и запись открытых архивов.

Пакет не зависит от UI: только стандартная библиотека и numpy.
"""

from .scales import (
    ZONE_ORDER,
    velocity_to_level,
    zone_for_velocity,
    zone_thresholds,
)
from .store import (
    DEFAULT_DB_RELATIVE,
    SCHEMA_VERSION,
    RecordRow,
    SensorLevel,
    Store,
    default_db_path,
    format_db_stats,
    format_size,
    wtg_sort_key,
)
from .ingest import (
    VELOCITY_CHANNELS,
    extract_levels,
    file_sha256,
    import_archive,
    import_parsed_archive,
    import_paths,
    record_metadata,
)
from .baseline import (
    SENSOR_IDS,
    BaselineConfig,
    BaselineConfigError,
    BaselineRow,
    RecordEvaluation,
    RobustStats,
    SensorEvaluation,
    compute_baseline,
    evaluate_record,
    evaluate_record_rows,
    filter_reference_records,
    find_baseline_config_path,
    fleet_outliers,
    load_baseline_config,
    reload_baseline_config,
    robust_stats,
    update_baselines,
    z_score,
)

__all__ = [
    'SCHEMA_VERSION',
    'DEFAULT_DB_RELATIVE',
    'ZONE_ORDER',
    'RecordRow',
    'SensorLevel',
    'Store',
    'default_db_path',
    'format_db_stats',
    'format_size',
    'wtg_sort_key',
    'zone_thresholds',
    'zone_for_velocity',
    'velocity_to_level',
    'VELOCITY_CHANNELS',
    'extract_levels',
    'file_sha256',
    'record_metadata',
    'import_parsed_archive',
    'import_archive',
    'import_paths',
    # baseline (M6)
    'SENSOR_IDS',
    'BaselineConfig',
    'BaselineConfigError',
    'BaselineRow',
    'RecordEvaluation',
    'RobustStats',
    'SensorEvaluation',
    'compute_baseline',
    'evaluate_record',
    'evaluate_record_rows',
    'filter_reference_records',
    'find_baseline_config_path',
    'fleet_outliers',
    'load_baseline_config',
    'reload_baseline_config',
    'robust_stats',
    'update_baselines',
    'z_score',
]
