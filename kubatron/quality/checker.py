# -*- coding: utf-8 -*-
"""
QualityChecker M1: единая точка «можно ли анализировать эти данные».

Что делает проверка
-------------------
1. Берёт ``RecordData`` из M0 (24 канала, шапки, отсчёты).
2. Запускает базовые проверки §2.1 (форма документа).
3. Запускает гейты §2.2 (условия эксплуатации и конфигурация).
4. Собирает ``QualityReport``: серьёзность по записи и каналам,
   запрещённые методы и раздел B «Замечания к данным».

Проверка ничего не считает по физике и не ставит диагнозов. Её результат —
разрешение или запрет будущих выводов M2–M7 с объяснением причин.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Tuple, Union

from .basic_checks import check_channel_basics, check_record_basics, first_header_value
from .config import load_quality_config
from .gates import (
    GateCode,
    GateResult,
    GateScope,
    GateStatus,
    Method,
    Severity,
    error,
    fired,
    not_evaluated,
    passed,
)
from .operating_mode import OperatingMode, classify_operating_mode
from .zone_audit import NOT_COMPUTED  # noqa: F401  (реэкспорт для удобства)

if TYPE_CHECKING:  # pragma: no cover - только для типов
    from ..parsers.archive_reader import ArchiveResult
    from ..parsers.channel_data import ChannelData, RecordData


_CHANNEL_ALIASES = {
    'LOW': 'LOW_W',
    'LOW_W': 'LOW_W',
    'HIGH': 'HIGH_W',
    'HIGH_W': 'HIGH_W',
    'FILTER': 'FILTER_W',
    'FILTER_W': 'FILTER_W',
}


def _channel_key(value: Optional[str]) -> Optional[str]:
    """Нормализовать имя канала для сравнения."""
    if value is None:
        return None
    return _CHANNEL_ALIASES.get(str(value).strip().upper(), str(value).strip().upper())


def _as_float(value: Any) -> Optional[float]:
    """Привести значение к float или вернуть None."""
    if value is None or value == '':
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass
class QualityReport:
    """Итог контроля качества одной записи."""

    record_id: Optional[str] = None
    wtg: Optional[str] = None
    record_type: str = 'UNKNOWN'
    gates: List[GateResult] = field(default_factory=list)
    record_status: Severity = Severity.INFO
    channel_status: Dict[Tuple[int, str], Severity] = field(default_factory=dict)
    blocked_methods: Dict[Method, List[GateCode]] = field(default_factory=dict)
    record_analysis_allowed: bool = True
    channels_total: int = 0
    operating_mode: str = 'UNKNOWN'

    # --- выборки --------------------------------------------------------
    def fired(self, code: Optional[GateCode] = None) -> List[GateResult]:
        """Сработавшие гейты (опционально — только указанного кода)."""
        return [
            gate for gate in self.gates
            if gate.is_fired and (code is None or gate.code == code)
        ]

    def not_evaluated(self) -> List[GateResult]:
        """Проверки, которые невозможно было выполнить."""
        return [gate for gate in self.gates if gate.is_not_evaluated]

    def errors(self) -> List[GateResult]:
        """Ошибки самих проверок/конфигурации."""
        return [gate for gate in self.gates if gate.status == GateStatus.ERROR]

    # --- разрешения -----------------------------------------------------
    def is_method_allowed(
        self,
        method: Union[Method, str],
        sensor_id: Optional[int] = None,
        channel: Optional[str] = None,
    ) -> bool:
        """
        Разрешён ли метод для канала.

        Метод блокируется, если сработал гейт с этим методом:
        - на уровне записи/архива — для всех каналов;
        - на уровне канала — только для совпадающего датчика/канала.
        """
        method = Method(method)
        if method not in self.blocked_methods:
            return True

        target_channel = _channel_key(channel)

        for gate in self.gates:
            if not gate.is_fired or method not in gate.blocked_methods:
                continue
            if gate.scope in (GateScope.RECORD, GateScope.ARCHIVE, GateScope.METHOD):
                return False
            if gate.scope == GateScope.CHANNEL:
                if sensor_id is not None and gate.sensor_id is not None:
                    if int(gate.sensor_id) != int(sensor_id):
                        continue
                if target_channel is not None and gate.channel is not None:
                    if _channel_key(gate.channel) != target_channel:
                        continue
                return False

        return True

    # --- отчёты ---------------------------------------------------------
    def summary(self) -> Dict[str, Any]:
        """Краткая сводка для логов/CLI/JSON."""
        counts = {'INFO': 0, 'WARNING': 0, 'BLOCK': 0, 'NOT_EVALUATED': 0, 'PASS': 0, 'ERROR': 0}
        for gate in self.gates:
            if gate.is_fired and gate.severity is not None:
                counts[gate.severity.value] += 1
            else:
                counts[gate.status.value] += 1

        return {
            'record_id': self.record_id,
            'wtg': self.wtg,
            'record_type': self.record_type,
            'record_status': self.record_status.value,
            'analysis_allowed': self.record_analysis_allowed,
            'operating_mode': self.operating_mode,
            'channels_total': self.channels_total,
            'counts': counts,
            'blocked_methods': {
                method.value: [code.value for code in codes]
                for method, codes in sorted(self.blocked_methods.items(), key=lambda item: item[0].value)
            },
        }

    def section_b(self) -> List[Dict[str, Any]]:
        """
        Раздел B «Замечания к данным».

        В таблицу попадают только FIRED и NOT_EVALUATED. PASS не показывается.
        """
        rows = [gate.to_row() for gate in self.gates if gate.is_fired or gate.is_not_evaluated]
        rows.sort(key=lambda row: (
            {'BLOCK': 0, 'WARNING': 1, 'INFO': 2, '': 3}.get(row['severity'], 3),
            row['gate'],
            row['target'],
        ))
        return rows

    def section_b_markdown(self) -> str:
        """Раздел B в виде Markdown-таблицы."""
        rows = self.section_b()
        counts = self.summary()['counts']
        blocked = ', '.join(
            f'{method.value} ({", ".join(code.value for code in codes)})'
            for method, codes in sorted(self.blocked_methods.items(), key=lambda item: item[0].value)
        ) or 'нет'

        lines = [
            '## B. Замечания к данным',
            '',
            (
                f"Режим: BLOCK: {counts['BLOCK']} · WARNING: {counts['WARNING']} · "
                f"INFO: {counts['INFO']} · NOT_EVALUATED: {counts['NOT_EVALUATED']}"
            ),
            f"Анализ записи: {'разрешён' if self.record_analysis_allowed else 'запрещён'}",
            f'Заблокированные методы: {blocked}',
            '',
            '| # | Гейт | Severity | Датчик/канал | Измерено | Ожидалось | Влияние на выводы |',
            '| --- | --- | --- | --- | --- | --- | --- |',
        ]
        for index, row in enumerate(rows, start=1):
            lines.append(
                f"| {index} | {row['gate']} | {row['severity'] or 'NOT_EVALUATED'} | "
                f"{row['target']} | {row['measured']} | {row['expected']} | {row['impact']} |"
            )
        if not rows:
            lines.append('| — | замечаний нет | — | — | — | — | — |')

        return '\n'.join(lines)


class QualityChecker:
    """Контроль качества записей SMP12C по правилам M1."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        Args:
            config: готовый конфиг; если None — загружается
                ``config/quality_gates.json``.
        """
        self.config = config if config is not None else load_quality_config()
        self._extended_types = set(
            self.config.get('record_types', {}).get('extended', [])
        )

    @classmethod
    def from_config(cls, path: Optional[Any] = None) -> 'QualityChecker':
        """Создать проверку с конфигом из явного пути."""
        return cls(load_quality_config(path))

    # --- публичное API --------------------------------------------------
    def check_record(self, record: 'RecordData') -> QualityReport:
        """Проверить одну запись."""
        gates: List[GateResult] = []
        gates.extend(check_record_basics(record, self.config))

        for channel in record.channels:
            gates.extend(check_channel_basics(channel, self.config))

        gates.append(self._gate_speed_test_mode(record))
        gates.append(self._gate_operating_mode(record))
        gates.append(self._gate_wind_speed(record))
        gates.append(self._gate_stationary(record))
        gates.append(self._gate_config_exception(record))
        gates.append(self._gate_layout(record))
        gates.append(self._gate_envelope(record))
        gates.extend(self._gate_pwm(record))
        gates.append(self._gate_metalscan(record))
        gates.extend(self._gate_channel_config(record))

        return self._build_report(record, gates)

    def check_archive(self, archive_result: 'ArchiveResult') -> List[QualityReport]:
        """Проверить все записи результата чтения архива."""
        reports: List[QualityReport] = []

        corrupted = archive_result.status.value == 'ARCHIVE_CORRUPTED'

        if corrupted and not archive_result.records:
            report = QualityReport(
                record_id=None,
                wtg=None,
                record_type=archive_result.record_type.value,
                gates=[fired(
                    GateCode.ARCHIVE_CORRUPTED,
                    Severity.BLOCK,
                    scope=GateScope.ARCHIVE,
                    reason='Архив повреждён, ни одна запись не прочитана',
                    measured={'errors': len(archive_result.errors)},
                    expected={'errors': 0},
                    impact=('анализ архива невозможен',),
                )],
                record_status=Severity.BLOCK,
                record_analysis_allowed=False,
            )
            return [report]

        for record in archive_result.records:
            report = self.check_record(record)
            if corrupted:
                gate = self._gate_archive_corrupted(archive_result, record)
                report.gates.append(gate)
                report = self._build_report(record, report.gates)
            reports.append(report)

        return reports

    # --- гейты §2.2 -----------------------------------------------------
    def _gate_archive_corrupted(
        self,
        archive_result: 'ArchiveResult',
        record: 'RecordData',
    ) -> GateResult:
        """ARCHIVE_CORRUPTED: битый член архива."""
        has_channels = bool(record.channels)
        missing = 24 - len(record.channels)

        severity = Severity.WARNING if has_channels else Severity.BLOCK
        impact = (
            'отсутствующий канал нельзя считать нормой; '
            'кросс-анализ с его участием запрещён',
        )
        if not has_channels:
            impact = ('запись непригодна: не прочитан ни один канал',)

        return fired(
            GateCode.ARCHIVE_CORRUPTED,
            severity,
            scope=GateScope.RECORD if has_channels else GateScope.ARCHIVE,
            reason='Повреждён член ZIP-архива (CRC-32)',
            measured={
                'errors': len(archive_result.errors),
                'channels_read': len(record.channels),
                'channels_missing': max(0, missing),
            },
            expected={'errors': 0, 'channels_read': 24},
            impact=impact,
        )

    def _gate_speed_test_mode(self, record: 'RecordData') -> GateResult:
        """SPEED_TEST_MODE: 400 < RPM < 600."""
        rpm = self._record_rpm(record)
        low, high = self.config['rpm']['test_mode']

        if rpm is None:
            return not_evaluated(
                GateCode.SPEED_TEST_MODE,
                'Generator Speed отсутствует — режим не определить',
                expected={'rpm_range': [low, high]},
            )

        if low < rpm < high:
            return fired(
                GateCode.SPEED_TEST_MODE,
                Severity.WARNING,
                reason=f'RPM={rpm:g} попадает в тестовый режим {low}–{high}',
                measured={'generator_speed_rpm': rpm},
                expected={'rpm_not_in': [low, high]},
                impact=('запись исключается из трендов и сравнений с парком',),
            )

        return passed(GateCode.SPEED_TEST_MODE)

    def _gate_operating_mode(self, record: 'RecordData') -> GateResult:
        """MODE_UNKNOWN: режим не определён — тренды и парк запрещены."""
        result = classify_operating_mode(
            self._record_rpm(record),
            self._record_power(record),
            self._record_wind_speed(record),
            self.config,
        )
        if result.mode is OperatingMode.UNKNOWN:
            rpm_cfg = self.config['rpm']
            return fired(
                GateCode.MODE_UNKNOWN,
                Severity.WARNING,
                reason=result.reason,
                measured={
                    'generator_speed_rpm': result.rpm,
                    'active_power_kw': result.power_kw,
                    'wind_speed_ms': result.wind_speed_ms,
                },
                expected={
                    'test_mode_rpm': list(rpm_cfg['test_mode']),
                    'working_rpm': list(rpm_cfg['working']),
                    'standstill_max_rpm': rpm_cfg['stationary_max'],
                },
                impact=('режим не определён: тренды и сравнение с парком запрещены',),
            )
        return passed(
            GateCode.MODE_UNKNOWN,
            reason=f'режим {result.mode.value}: {result.reason}',
        )

    def _gate_wind_speed(self, record: 'RecordData') -> GateResult:
        """WIND_SPEED_NOT_POPULATED: WindSpeed=0 при Power > 200 кВт."""
        wind = _as_float(first_header_value(record, 'wind_speed'))
        power = self._record_power(record)
        threshold = float(self.config['power_kw']['wind_not_populated_min'])

        if wind is None or power is None:
            return not_evaluated(
                GateCode.WIND_SPEED_NOT_POPULATED,
                'Нет Wind Speed или Active Power',
                expected={'wind_speed_ms': '> 0', 'power_kw': f'> {threshold}'},
            )

        if wind == 0 and power > threshold:
            return fired(
                GateCode.WIND_SPEED_NOT_POPULATED,
                Severity.INFO,
                reason='Wind Speed = 0 при работающей турбине',
                measured={'wind_speed_ms': wind, 'power_kw': power},
                expected={'wind_speed_ms': '> 0'},
                impact=('нормировка по ветру невозможна; режим только по RPM/Power',),
            )

        return passed(GateCode.WIND_SPEED_NOT_POPULATED)

    def _gate_stationary(self, record: 'RecordData') -> GateResult:
        """STATIONARY_PROBABLY: WindSpeed=0, Power<50, RPM<30."""
        wind = _as_float(first_header_value(record, 'wind_speed'))
        power = self._record_power(record)
        rpm = self._record_rpm(record)

        power_max = float(self.config['power_kw']['stationary_max'])
        rpm_max = float(self.config['rpm']['stationary_max'])

        if wind is None or power is None or rpm is None:
            return not_evaluated(
                GateCode.STATIONARY_PROBABLY,
                'Недостаточно данных (Wind Speed / Power / RPM)',
                expected={
                    'wind_speed_ms': 0,
                    'power_kw_lt': power_max,
                    'rpm_lt': rpm_max,
                },
            )

        if wind == 0 and power < power_max and rpm < rpm_max:
            return fired(
                GateCode.STATIONARY_PROBABLY,
                Severity.BLOCK,
                reason='Признаки стоянки: WindSpeed=0, Power<50 кВт, RPM<30',
                measured={'wind_speed_ms': wind, 'power_kw': power, 'rpm': rpm},
                expected={
                    'power_kw_ge': power_max,
                    'rpm_ge': rpm_max,
                },
                impact=('все диагностические методы запрещены: запись нерабочая',),
            )

        return passed(GateCode.STATIONARY_PROBABLY)

    def _gate_config_exception(self, record: 'RecordData') -> GateResult:
        """CONFIG_EXCEPTION_ACTIVE: Exception Applied != 0."""
        value = first_header_value(record, 'exception_applied')
        exception = _as_float(value)

        if exception is None:
            return not_evaluated(
                GateCode.CONFIG_EXCEPTION_ACTIVE,
                'Exception Applied отсутствует в шапке',
                expected={'exception_applied': 0},
            )

        if exception != 0:
            return fired(
                GateCode.CONFIG_EXCEPTION_ACTIVE,
                Severity.WARNING,
                reason=f'Exception Applied = {exception:g}',
                measured={'exception_applied': exception},
                expected={'exception_applied': 0},
                impact=('пороги на ВЭУ отличаются от кампанийных; сравнение с парком ограничено',),
            )

        return passed(GateCode.CONFIG_EXCEPTION_ACTIVE)

    def _gate_layout(self, record: 'RecordData') -> GateResult:
        """LAYOUT_INCOMPLETE: Layout != 8 или меньше 8 датчиков."""
        layout_value = first_header_value(record, 'layout_version')
        layout = _as_float(layout_value)
        sensors = record.sensors()

        if layout is None:
            return not_evaluated(
                GateCode.LAYOUT_INCOMPLETE,
                'Layout Version отсутствует в шапке',
                expected={'layout_version': 8, 'sensors': 8},
            )

        if layout != 8 or len(sensors) < 8:
            return fired(
                GateCode.LAYOUT_INCOMPLETE,
                Severity.WARNING,
                reason='Карта датчиков неполная или версия Layout не 8',
                measured={'layout_version': layout, 'sensors': len(sensors)},
                expected={'layout_version': 8, 'sensors': 8},
                impact=(
                    'привязка «датчик → узел» может быть неверной',
                    'подшипниковые и зубчатые выводы ограничены',
                ),
            )

        return passed(GateCode.LAYOUT_INCOMPLETE)

    def _gate_envelope(self, record: 'RecordData') -> GateResult:
        """ENVELOPE_RESOLUTION_INSUFFICIENT: df огибающей > 1 Гц или только LOW_W."""
        envelope_cfg = self.config['envelope']
        max_df = float(envelope_cfg['max_df_hz'])
        preferred = _channel_key(envelope_cfg.get('preferred_channel'))
        fallback = _channel_key(envelope_cfg.get('fallback_channel'))

        candidates = [
            channel for channel in record.channels
            if _channel_key(channel.channel.value if channel.channel else None) in {preferred, fallback}
        ]

        if not candidates:
            return fired(
                GateCode.ENVELOPE_RESOLUTION_INSUFFICIENT,
                Severity.BLOCK,
                reason='Нет FILTER_W/HIGH_W — огибающая по LOW_W запрещена',
                measured={'channels': len(record.channels)},
                expected={'channels': [preferred, fallback]},
                impact=('огибающая не является диагнозом; подшипниковые выводы запрещены',),
            )

        measured = {
            channel.channel.value: round(channel.df, 6)
            for channel in candidates if channel.channel is not None
        }
        best = min(candidates, key=lambda item: item.df if item.df > 0 else float('inf'))

        if best.df <= 0:
            return not_evaluated(
                GateCode.ENVELOPE_RESOLUTION_INSUFFICIENT,
                'Не удалось определить df каналов огибающей',
                measured=measured,
            )

        if best.df > max_df:
            return fired(
                GateCode.ENVELOPE_RESOLUTION_INSUFFICIENT,
                Severity.BLOCK,
                reason=f'df огибающей {best.df:.3f} Гц > {max_df} Гц',
                measured=measured,
                expected={'df_hz_le': max_df},
                impact=('огибающая не является диагнозом; подшипниковые выводы запрещены',),
            )

        return passed(
            GateCode.ENVELOPE_RESOLUTION_INSUFFICIENT,
            reason=f'лучший канал {best.channel.value}, df={best.df:.3f} Гц',
        )

    def _gate_pwm(self, record: 'RecordData') -> List[GateResult]:
        """PWM_BAND_NOT_OBSERVABLE: полоса ШИМ выше Найквиста канала."""
        low, high = (float(value) for value in self.config['pwm']['f_pwm_hz'])
        band = high - low
        results: List[GateResult] = []

        for channel in record.channels:
            channel_name = channel.channel.value if channel.channel else None
            sensor_id = channel.sensor_id

            if _channel_key(channel_name) not in {'FILTER_W', 'HIGH_W'}:
                results.append(passed(
                    GateCode.PWM_BAND_NOT_OBSERVABLE,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason='LOW_W не используется для диагностики ШИМ',
                ))
                continue

            nyquist = channel.nyquist
            if nyquist <= 0:
                results.append(not_evaluated(
                    GateCode.PWM_BAND_NOT_OBSERVABLE,
                    'Nyquist неизвестен (fs=0)',
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    expected={'f_pwm_hz': [low, high]},
                ))
                continue

            overlap = max(0.0, min(high, nyquist) - low)
            fraction = overlap / band if band > 0 else 0.0

            if fraction <= 0:
                results.append(fired(
                    GateCode.PWM_BAND_NOT_OBSERVABLE,
                    Severity.BLOCK,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason=f'Nyquist={nyquist:.0f} Гц ниже полосы ШИМ {low:.0f}–{high:.0f} Гц',
                    measured={'nyquist_hz': nyquist, 'overlap_fraction': 0.0},
                    expected={'f_pwm_hz': [low, high]},
                    impact=('вывод о ШИМ по этому каналу невозможен',),
                ))
            elif fraction < 1:
                results.append(fired(
                    GateCode.PWM_BAND_NOT_OBSERVABLE,
                    Severity.WARNING,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason=f'Наблюдается только {fraction * 100:.0f} % полосы ШИМ',
                    measured={'nyquist_hz': nyquist, 'overlap_fraction': round(fraction, 4)},
                    expected={'f_pwm_hz': [low, high]},
                    impact=('вывод о ШИМ ограничен верхней частью полосы',),
                ))
            else:
                results.append(passed(
                    GateCode.PWM_BAND_NOT_OBSERVABLE,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                ))

        return results

    def _gate_metalscan(self, record: 'RecordData') -> GateResult:
        """METALSCAN_BIT_FAIL: BITStatus != OK, если данные вообще есть."""
        bit_status = first_header_value(record, 'bit_status')
        if bit_status is None:
            bit_status = first_header_value(record, 'BITStatus')

        if bit_status is None:
            return not_evaluated(
                GateCode.METALSCAN_BIT_FAIL,
                'Данных MetalScan/BITStatus нет в raw-файлах',
                expected={'bit_status': 'OK'},
                impact=(
                    'TCC/D24H/DCC недоступны',
                    'выводы по смазке и щёткам — только предварительные',
                ),
            )

        if str(bit_status).strip().upper() in {'OK', 'SUCCESS'}:
            return passed(GateCode.METALSCAN_BIT_FAIL)

        return fired(
            GateCode.METALSCAN_BIT_FAIL,
            Severity.BLOCK,
            reason=f'BITStatus = {bit_status}',
            measured={'bit_status': bit_status},
            expected={'bit_status': 'OK'},
            impact=('TCC/D24H/DCC использовать нельзя',),
        )

    def _gate_channel_config(self, record: 'RecordData') -> List[GateResult]:
        """CHANNEL_CONFIG_UNEXPECTED / EXTENDED_RECORD_CONFIG по каналам."""
        plan = self.config['channel_plan']
        results: List[GateResult] = []
        record_type = self._record_type_value(record)
        is_extended = record_type in self._extended_types

        for channel in record.channels:
            sensor_id = channel.sensor_id
            channel_name = channel.channel.value if channel.channel else None

            if sensor_id is None or channel_name is None:
                results.append(not_evaluated(
                    GateCode.CHANNEL_CONFIG_UNEXPECTED,
                    'Не удалось определить датчик/канал',
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                ))
                continue

            expected = plan.get(f'{int(sensor_id):02d}', {}).get(channel_name)
            if expected is None:
                results.append(not_evaluated(
                    GateCode.CHANNEL_CONFIG_UNEXPECTED,
                    f'Для датчика {sensor_id:02d}/{channel_name} нет частотного плана',
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                ))
                continue

            expected_fs, expected_n, _expected_t = expected
            if channel.fs == float(expected_fs) and channel.n == int(expected_n):
                results.append(passed(
                    GateCode.CHANNEL_CONFIG_UNEXPECTED,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                ))
                continue

            measured = {
                'fs_hz': channel.fs,
                'n': channel.n,
                'record_type': record_type,
            }
            expected_values = {
                'fs_hz': expected_fs,
                'n': expected_n,
            }

            if is_extended:
                results.append(fired(
                    GateCode.EXTENDED_RECORD_CONFIG,
                    Severity.INFO,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason='Extended/SecondWindow: свой частотный план',
                    measured=measured,
                    expected=expected_values,
                    impact=('в периодические тренды не включать',),
                ))
            elif record_type == 'UNKNOWN':
                results.append(fired(
                    GateCode.CHANNEL_CONFIG_UNEXPECTED,
                    Severity.WARNING,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason='Частотный план не совпал, тип записи неизвестен',
                    measured=measured,
                    expected=expected_values,
                    impact=('частотные выводы по каналу ограничены',),
                ))
            else:
                results.append(fired(
                    GateCode.CHANNEL_CONFIG_UNEXPECTED,
                    Severity.BLOCK,
                    scope=GateScope.CHANNEL,
                    sensor_id=sensor_id,
                    channel=channel_name,
                    reason='Частотный план не совпал с §3',
                    measured=measured,
                    expected=expected_values,
                    impact=('частотные методы по каналу запрещены',),
                ))

        return results

    # --- вспомогательное -------------------------------------------------
    @staticmethod
    def _record_rpm(record: 'RecordData') -> Optional[float]:
        """RPM записи (первое непустое значение)."""
        for channel in record.channels:
            if channel.rpm is not None:
                return float(channel.rpm)
        return None

    @staticmethod
    def _record_power(record: 'RecordData') -> Optional[float]:
        """Мощность записи (первое непустое значение)."""
        for channel in record.channels:
            if channel.power_kw is not None:
                return float(channel.power_kw)
        return None

    @staticmethod
    def _record_wind_speed(record: 'RecordData') -> Optional[float]:
        """Скорость ветра из заголовка (первое непустое значение)."""
        for channel in record.channels:
            value = _as_float((channel.header or {}).get('wind_speed'))
            if value is not None:
                return value
        return None

    @staticmethod
    def _record_type_value(record: 'RecordData') -> str:
        """Тип записи: из записи, иначе из первого канала."""
        value = getattr(record.record_type, 'value', record.record_type)
        if value and value != 'UNKNOWN':
            return str(value)
        for channel in record.channels:
            channel_value = getattr(channel.record_type, 'value', channel.record_type)
            if channel_value:
                return str(channel_value)
        return 'UNKNOWN'

    def _build_report(
        self,
        record: 'RecordData',
        gates: Iterable[GateResult],
    ) -> QualityReport:
        """Собрать QualityReport: агрегировать серьёзности и блокировки."""
        gates = list(gates)
        fired_gates = [gate for gate in gates if gate.is_fired]

        record_status = Severity.INFO
        for gate in fired_gates:
            if gate.severity is not None and gate.severity.rank > record_status.rank:
                record_status = gate.severity

        channel_status: Dict[Tuple[int, str], Severity] = {}
        for channel in record.channels:
            if channel.sensor_id is None or channel.channel is None:
                continue
            channel_status[(int(channel.sensor_id), channel.channel.value)] = Severity.INFO

        all_methods_blocked = False
        blocked_methods: Dict[Method, List[GateCode]] = {}
        for gate in fired_gates:
            for method in gate.blocked_methods:
                blocked_methods.setdefault(method, []).append(gate.code)
            if gate.scope == GateScope.RECORD and set(gate.blocked_methods) >= set(Method):
                all_methods_blocked = True

        for gate in fired_gates:
            if gate.severity is None or gate.sensor_id is None or gate.channel is None:
                continue
            key = (int(gate.sensor_id), _channel_key(gate.channel) or '')
            current = channel_status.get(key)
            if current is None:
                continue
            if gate.severity.rank > current.rank:
                channel_status[key] = gate.severity

        if all_methods_blocked:
            for key in list(channel_status):
                channel_status[key] = Severity.BLOCK

        analysis_allowed = bool(record.channels) and not all_methods_blocked
        if analysis_allowed:
            analysis_allowed = any(
                status != Severity.BLOCK for status in channel_status.values()
            )

        mode_result = classify_operating_mode(
            self._record_rpm(record),
            self._record_power(record),
            self._record_wind_speed(record),
            self.config,
        )

        return QualityReport(
            record_id=record.record_id,
            wtg=record.wtg,
            record_type=self._record_type_value(record),
            gates=gates,
            record_status=record_status,
            channel_status=channel_status,
            blocked_methods=blocked_methods,
            record_analysis_allowed=analysis_allowed,
            operating_mode=mode_result.mode.value,
            channels_total=len(record.channels),
        )


def check_record(record: 'RecordData', config: Optional[Dict[str, Any]] = None) -> QualityReport:
    """Короткая функция-обёртка для ``QualityChecker.check_record``."""
    return QualityChecker(config).check_record(record)


def check_archive(
    archive_result: 'ArchiveResult',
    config: Optional[Dict[str, Any]] = None,
) -> List[QualityReport]:
    """Короткая функция-обёртка для ``QualityChecker.check_archive``."""
    return QualityChecker(config).check_archive(archive_result)
