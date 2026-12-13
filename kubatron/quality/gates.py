# -*- coding: utf-8 -*-
"""
Коды гейтов M1, серьёзности, области действия и результат одной проверки.

Смысл модели
------------
- ``GateStatus`` — что произошло с проверкой: прошла, сработала,
  не может быть оценена, ошибка конфигурации.
- ``Severity`` — насколько это важно для выводов: INFO/WARNING/BLOCK.
- ``GateScope`` — что именно ограничивается: архив, запись, канал, метод.
- ``GateResult`` — одна строка будущего раздела B отчёта.

``NOT_EVALUATED`` — это не «норма» и не ``BLOCK``: данных для проверки нет.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple


class GateStatus(str, Enum):
    """Результат выполнения проверки."""

    PASS = 'PASS'
    FIRED = 'FIRED'
    NOT_EVALUATED = 'NOT_EVALUATED'
    ERROR = 'ERROR'


class Severity(str, Enum):
    """Серьёзность сработавшего гейта."""

    INFO = 'INFO'
    WARNING = 'WARNING'
    BLOCK = 'BLOCK'

    @property
    def rank(self) -> int:
        """Числовой вес для агрегации (max)."""
        return {'INFO': 1, 'WARNING': 2, 'BLOCK': 3}[self.value]


class GateScope(str, Enum):
    """Область действия гейта."""

    ARCHIVE = 'ARCHIVE'
    RECORD = 'RECORD'
    CHANNEL = 'CHANNEL'
    METHOD = 'METHOD'


class Method(str, Enum):
    """Методы анализа, которые M1 может запретить."""

    FFT = 'FFT'
    ENVELOPE = 'ENVELOPE'
    CEPSTRUM = 'CEPSTRUM'
    PWM = 'PWM'
    BEARING = 'BEARING'
    GEAR = 'GEAR'
    ISO_ZONE = 'ISO_ZONE'
    TRENDS = 'TRENDS'
    CROSS_CHANNEL = 'CROSS_CHANNEL'
    METALSCAN = 'METALSCAN'
    FLEET = 'FLEET'
    BASELINE = 'BASELINE'


class GateCode(str, Enum):
    """Все коды M1: 11 гейтов §2.2 + базовые проверки §2.1."""

    # §2.2 — специальные гейты
    ARCHIVE_CORRUPTED = 'ARCHIVE_CORRUPTED'
    SPEED_TEST_MODE = 'SPEED_TEST_MODE'
    WIND_SPEED_NOT_POPULATED = 'WIND_SPEED_NOT_POPULATED'
    STATIONARY_PROBABLY = 'STATIONARY_PROBABLY'
    CONFIG_EXCEPTION_ACTIVE = 'CONFIG_EXCEPTION_ACTIVE'
    LAYOUT_INCOMPLETE = 'LAYOUT_INCOMPLETE'
    ENVELOPE_RESOLUTION_INSUFFICIENT = 'ENVELOPE_RESOLUTION_INSUFFICIENT'
    PWM_BAND_NOT_OBSERVABLE = 'PWM_BAND_NOT_OBSERVABLE'
    METALSCAN_BIT_FAIL = 'METALSCAN_BIT_FAIL'
    CHANNEL_CONFIG_UNEXPECTED = 'CHANNEL_CONFIG_UNEXPECTED'
    EXTENDED_RECORD_CONFIG = 'EXTENDED_RECORD_CONFIG'
    MODE_UNKNOWN = 'MODE_UNKNOWN'

    # §2.1 — базовые проверки
    IDX_GAP = 'IDX_GAP'
    TIME_STEP_MISMATCH = 'TIME_STEP_MISMATCH'
    LENGTH_MISMATCH = 'LENGTH_MISMATCH'
    DURATION_MISMATCH = 'DURATION_MISMATCH'
    NON_FINITE = 'NON_FINITE'
    CLIPPING_ABSOLUTE = 'CLIPPING_ABSOLUTE'
    CLIPPING_PLATEAU = 'CLIPPING_PLATEAU'
    RMS_TOO_LOW = 'RMS_TOO_LOW'
    DEVICE_ID_INCONSISTENT = 'DEVICE_ID_INCONSISTENT'
    RPM_MISSING = 'RPM_MISSING'


#: Какие методы блокирует каждый гейт (базовая матрица §7.2).
GATE_BLOCKED_METHODS: Dict[GateCode, Tuple[Method, ...]] = {
    GateCode.ARCHIVE_CORRUPTED: (Method.CROSS_CHANNEL,),
    GateCode.SPEED_TEST_MODE: (Method.TRENDS, Method.FLEET, Method.BASELINE),
    GateCode.WIND_SPEED_NOT_POPULATED: (),
    GateCode.STATIONARY_PROBABLY: tuple(Method),
    GateCode.CONFIG_EXCEPTION_ACTIVE: (Method.FLEET, Method.BASELINE),
    GateCode.LAYOUT_INCOMPLETE: (Method.BEARING, Method.GEAR),
    GateCode.ENVELOPE_RESOLUTION_INSUFFICIENT: (Method.ENVELOPE, Method.BEARING),
    GateCode.PWM_BAND_NOT_OBSERVABLE: (Method.PWM,),
    GateCode.METALSCAN_BIT_FAIL: (Method.METALSCAN,),
    GateCode.CHANNEL_CONFIG_UNEXPECTED: (
        Method.FFT, Method.ENVELOPE, Method.CEPSTRUM, Method.PWM,
        Method.BEARING, Method.GEAR, Method.TRENDS,
    ),
    GateCode.EXTENDED_RECORD_CONFIG: (Method.TRENDS, Method.FLEET),
    GateCode.MODE_UNKNOWN: (Method.TRENDS, Method.FLEET, Method.BASELINE),
    GateCode.IDX_GAP: (Method.TRENDS,),
    GateCode.TIME_STEP_MISMATCH: (),
    GateCode.LENGTH_MISMATCH: (),
    GateCode.DURATION_MISMATCH: (),
    GateCode.NON_FINITE: tuple(Method),
    GateCode.CLIPPING_ABSOLUTE: tuple(Method),
    GateCode.CLIPPING_PLATEAU: (),
    GateCode.RMS_TOO_LOW: (),
    GateCode.DEVICE_ID_INCONSISTENT: (Method.FLEET, Method.BASELINE),
    GateCode.RPM_MISSING: (Method.TRENDS, Method.FLEET, Method.BASELINE),
}


@dataclass(frozen=True)
class GateResult:
    """Одна проверка: что проверяли, что нашли и что из-за этого нельзя."""

    code: GateCode
    status: GateStatus
    severity: Optional[Severity] = None
    scope: GateScope = GateScope.RECORD
    sensor_id: Optional[int] = None
    channel: Optional[str] = None
    reason: str = ''
    measured: Dict[str, Any] = field(default_factory=dict)
    expected: Dict[str, Any] = field(default_factory=dict)
    blocked_methods: Tuple[Method, ...] = ()
    impact: Tuple[str, ...] = ()

    @property
    def is_fired(self) -> bool:
        """Гейт сработал (ограничивает выводы)."""
        return self.status == GateStatus.FIRED

    @property
    def is_not_evaluated(self) -> bool:
        """Проверка невозможна из-за отсутствия данных."""
        return self.status == GateStatus.NOT_EVALUATED

    def target(self) -> str:
        """Человекочитаемая адресация: «датчик/канал» или «запись»."""
        if self.sensor_id is None:
            return '—'
        sensor = f'{int(self.sensor_id):02d}'
        return f'{sensor}/{self.channel}' if self.channel else sensor

    def to_row(self) -> Dict[str, Any]:
        """Строка раздела B отчёта."""
        return {
            'gate': self.code.value,
            'status': self.status.value,
            'severity': self.severity.value if self.severity else '',
            'target': self.target(),
            'measured': _format_mapping(self.measured),
            'expected': _format_mapping(self.expected),
            'impact': '; '.join(self.impact),
        }

    def to_dict(self) -> Dict[str, Any]:
        """Полное представление для JSON/логов."""
        return {
            'code': self.code.value,
            'status': self.status.value,
            'severity': self.severity.value if self.severity else None,
            'scope': self.scope.value,
            'sensor_id': self.sensor_id,
            'channel': self.channel,
            'reason': self.reason,
            'measured': dict(self.measured),
            'expected': dict(self.expected),
            'blocked_methods': [method.value for method in self.blocked_methods],
            'impact': list(self.impact),
        }


def _format_mapping(values: Dict[str, Any]) -> str:
    """Компактно отформатировать словарь для таблицы отчёта."""
    if not values:
        return ''
    return ', '.join(f'{key}={value}' for key, value in values.items())


def fired(
    code: GateCode,
    severity: Severity,
    *,
    scope: GateScope = GateScope.RECORD,
    sensor_id: Optional[int] = None,
    channel: Optional[str] = None,
    reason: str = '',
    measured: Optional[Dict[str, Any]] = None,
    expected: Optional[Dict[str, Any]] = None,
    blocked_methods: Optional[Tuple[Method, ...]] = None,
    impact: Tuple[str, ...] = (),
) -> GateResult:
    """Создать сработавший гейт с блокировкой методов по матрице."""
    methods = GATE_BLOCKED_METHODS.get(code, ()) if blocked_methods is None else blocked_methods
    return GateResult(
        code=code,
        status=GateStatus.FIRED,
        severity=severity,
        scope=scope,
        sensor_id=sensor_id,
        channel=channel,
        reason=reason,
        measured=measured or {},
        expected=expected or {},
        blocked_methods=tuple(methods),
        impact=impact,
    )


def passed(
    code: GateCode,
    *,
    scope: GateScope = GateScope.RECORD,
    sensor_id: Optional[int] = None,
    channel: Optional[str] = None,
    reason: str = '',
) -> GateResult:
    """Создать пройденную проверку."""
    return GateResult(
        code=code,
        status=GateStatus.PASS,
        scope=scope,
        sensor_id=sensor_id,
        channel=channel,
        reason=reason,
    )


def not_evaluated(
    code: GateCode,
    reason: str,
    *,
    scope: GateScope = GateScope.RECORD,
    sensor_id: Optional[int] = None,
    channel: Optional[str] = None,
    expected: Optional[Dict[str, Any]] = None,
    impact: Tuple[str, ...] = (),
) -> GateResult:
    """Создать проверку, которую нельзя выполнить из-за отсутствия данных."""
    return GateResult(
        code=code,
        status=GateStatus.NOT_EVALUATED,
        severity=None,
        scope=scope,
        sensor_id=sensor_id,
        channel=channel,
        reason=reason,
        expected=expected or {},
        impact=impact,
    )


def error(code: GateCode, reason: str) -> GateResult:
    """Создать результат «ошибка проверки/конфигурации»."""
    return GateResult(
        code=code,
        status=GateStatus.ERROR,
        severity=None,
        reason=reason,
    )
