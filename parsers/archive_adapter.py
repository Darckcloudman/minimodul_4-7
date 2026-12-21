# -*- coding: utf-8 -*-
"""
Адаптер RecordData (kubatron.parsers, M0) к интерфейсу MultiSensorRD2Parser.

Нужен для архивов, которые старый ``MultiSensorRD2Parser`` не читает:
RWD-контейнеры (``SMP_RWD_*.zip`` с вложенным ZIP), смешанные и одиночные
файлы. M0-ридер ``ArchiveReader`` разворачивает вложенные контейнеры и
отдаёт ``RecordData`` с 24 каналами; адаптер представляет запись в том же
виде, что ждёт UI и запись в SQLite.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from kubatron.parsers.channel_data import Channel


class KubatronRecordAdapter:
    """Обёртка ``RecordData`` под API ``MultiSensorRD2Parser``."""

    def __init__(self, record: Any):
        self.record = record
        self._quality_report = None
        self._channels: Dict[int, Dict[str, Any]] = {}
        for channel in getattr(record, 'channels', []) or []:
            sensor_id = getattr(channel, 'sensor_id', None)
            kind = getattr(channel, 'channel', None)
            if sensor_id is None or kind is None:
                continue
            name = kind.value if hasattr(kind, 'value') else str(kind)
            self._channels.setdefault(int(sensor_id), {})[name] = channel
        self.turbine_metadata = self._build_metadata()

    # ------------------------------------------------------------------
    def _first_channel(self) -> Optional[Any]:
        for channels in self._channels.values():
            for channel in channels.values():
                return channel
        return None

    def _build_metadata(self) -> Dict[str, Any]:
        record = self.record
        first = self._first_channel()
        timestamp = getattr(record, 'timestamp', None)
        if not isinstance(timestamp, datetime) and first is not None:
            timestamp = getattr(first, 'timestamp', None)
        if isinstance(timestamp, datetime):
            record_datetime = timestamp.strftime('%d/%m/%Y %H:%M:%S')
        else:
            record_datetime = str(timestamp or '')

        rpm = getattr(first, 'rpm', None) if first is not None else None
        power = getattr(first, 'power_kw', None) if first is not None else None
        header = getattr(first, 'header', {}) if first is not None else {}
        return {
            'record_number': str(getattr(record, 'record_id', '') or ''),
            'record_datetime': record_datetime,
            'wtg_id': str(getattr(record, 'wtg', '') or ''),
            'generator_speed': rpm,
            'active_power': power,
            'header': header,
        }

    # ------------------------------------------------------------------
    def parse(self) -> bool:
        return True

    def get_turbine_metrics(self) -> Dict[str, Any]:
        meta = self.turbine_metadata
        return {
            'power_kw': float(meta.get('active_power') or 0.0),
            'generator_speed_rpm': float(meta.get('generator_speed') or 0.0),
            'wind_speed_ms': 0.0,
            'cumulative_power_kwh': 0.0,
            'turbine_id': '',
            'wtg_id': meta.get('wtg_id', ''),
            'record_datetime': meta.get('record_datetime', ''),
        }

    def get_sensor_data(self, sensor_id: int) -> Optional[Dict[str, Any]]:
        if not (1 <= int(sensor_id) <= 8):
            return None
        channels = self._channels.get(int(sensor_id), {})
        result: Dict[str, Any] = {
            'sensor_id': int(sensor_id),
            'acceleration': None, 'acceleration_time': None, 'acceleration_fs': None,
            'velocity': None, 'velocity_time': None, 'velocity_fs': None,
            'high_freq': None, 'high_freq_time': None, 'high_freq_fs': None,
            'low_freq': None, 'low_freq_time': None, 'low_freq_fs': None,
        }

        def _fill(channel_name: str, values_key: str, time_key: str, fs_key: str):
            channel = channels.get(channel_name)
            if channel is None:
                return
            result[values_key] = channel.values
            result[time_key] = channel.timestamps
            result[fs_key] = channel.fs

        _fill(Channel.FILTER_W.value, 'acceleration', 'acceleration_time',
              'acceleration_fs')
        _fill(Channel.LOW_W.value, 'velocity', 'velocity_time', 'velocity_fs')
        _fill(Channel.HIGH_W.value, 'high_freq', 'high_freq_time', 'high_freq_fs')
        if result['velocity'] is not None:
            result['low_freq'] = result['velocity']
            result['low_freq_time'] = result['velocity_time']
            result['low_freq_fs'] = result['velocity_fs']
        return result

    def get_available_sensors(self) -> List[int]:
        return sorted(sid for sid, channels in self._channels.items() if channels)

    # ------------------------------------------------------------------
    # M1/M4: качество данных и режим работы записи
    # ------------------------------------------------------------------
    def check_quality(self, checker: Optional[Any] = None) -> Any:
        """Посчитать (и закэшировать) ``QualityReport`` записи (M1).

        ``checker`` можно передать общий на пакет архивов
        (``QualityChecker``), чтобы не перечитывать конфиг на каждую запись.
        """
        if self._quality_report is None:
            from kubatron.quality import QualityChecker

            self._quality_report = (checker or QualityChecker()).check_record(
                self.record)
        return self._quality_report

    def get_quality_report(self) -> Optional[Any]:
        """Уже посчитанный ``QualityReport`` или ``None`` (проверка не запускается)."""
        return self._quality_report

    def get_operating_mode(self) -> str:
        """Режим работы записи (M4): TEST / WORKING / STANDSTILL / UNKNOWN."""
        if self._quality_report is not None:
            return str(getattr(self._quality_report, 'operating_mode', '') or 'UNKNOWN')
        try:
            from kubatron.quality.operating_mode import classify_operating_mode

            header = (self.turbine_metadata.get('header') or {}) if self.turbine_metadata else {}
            wind_speed = header.get('wind_speed') if isinstance(header, dict) else None
            result = classify_operating_mode(
                self.turbine_metadata.get('generator_speed'),
                self.turbine_metadata.get('active_power'),
                wind_speed,
            )
            return result.mode.value
        except Exception:
            return 'UNKNOWN'


def adapt_archive_result(result: Any) -> List[KubatronRecordAdapter]:
    """Превратить ``ArchiveResult`` (M0) в список адаптеров записей."""
    return [KubatronRecordAdapter(record)
            for record in (getattr(result, 'records', []) or [])]


__all__ = ['KubatronRecordAdapter', 'adapt_archive_result']
