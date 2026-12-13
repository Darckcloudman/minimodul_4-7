# -*- coding: utf-8 -*-
"""
Контроль качества данных KUBATRON (M1).

Модуль отвечает на вопрос «можно ли анализировать эти данные» до того,
как запускается физика: гейты §2.2, базовые проверки §2.1, серьёзности
INFO/WARNING/BLOCK и раздел B «Замечания к данным».

Пример::

    from kubatron.parsers.archive_reader import ArchiveReader
    from kubatron.quality import QualityChecker

    archive = ArchiveReader().read(r'D:\\RAW_DATA\\record.zip')
    reports = QualityChecker().check_archive(archive)

    for report in reports:
        print(report.summary())
        print(report.section_b_markdown())
"""

from .config import (
    QualityConfigError,
    find_config_path,
    get_zone_thresholds,
    load_quality_config,
    reload_quality_config,
)
from .zone_audit import (
    ACCELERATION_UNITS,
    NOT_COMPUTED,
    VALID_ZONES,
    VELOCITY_UNITS,
    display_zone,
    is_valid_zone,
    normalize_acceleration_units,
    normalize_velocity_units,
)
from .gates import (
    GATE_BLOCKED_METHODS,
    GateCode,
    GateResult,
    GateScope,
    GateStatus,
    Method,
    Severity,
)
from .checker import (
    QualityChecker,
    QualityReport,
    check_archive,
    check_record,
)
from .operating_mode import (
    OperatingMode,
    OperatingModeResult,
    classify_operating_mode,
)

__all__ = [
    # конфиг
    'QualityConfigError',
    'find_config_path',
    'get_zone_thresholds',
    'load_quality_config',
    'reload_quality_config',
    # зоны
    'ACCELERATION_UNITS',
    'NOT_COMPUTED',
    'VALID_ZONES',
    'VELOCITY_UNITS',
    'display_zone',
    'is_valid_zone',
    'normalize_acceleration_units',
    'normalize_velocity_units',
    # гейты
    'GATE_BLOCKED_METHODS',
    'GateCode',
    'GateResult',
    'GateScope',
    'GateStatus',
    'Method',
    'Severity',
    # проверка
    'QualityChecker',
    'QualityReport',
    'check_archive',
    'check_record',
    # режим работы (M4)
    'OperatingMode',
    'OperatingModeResult',
    'classify_operating_mode',
]
