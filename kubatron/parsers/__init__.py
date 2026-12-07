# -*- coding: utf-8 -*-
"""M0: чтение записей SMP12C.

Точка входа — ``ArchiveReader`` / ``read_archive``. Модель данных —
``ChannelData``, ``RecordData``, ``ArchiveResult``.
"""

from .archive_reader import ArchiveReader, detect_archive_format, read_archive
from .channel_data import (
    ArchiveResult,
    ArchiveStatus,
    Channel,
    ChannelData,
    ChannelParseError,
    RecordData,
    RecordType,
    apply_record_metadata,
    classify_record_type,
    parse_channel_text,
    parse_sensor_channel,
)
from .header_parser import HeaderParserMixin, parse_datetime, parse_header_lines

__all__ = [
    'ArchiveReader',
    'ArchiveResult',
    'ArchiveStatus',
    'Channel',
    'ChannelData',
    'ChannelParseError',
    'HeaderParserMixin',
    'RecordData',
    'RecordType',
    'apply_record_metadata',
    'classify_record_type',
    'detect_archive_format',
    'parse_channel_text',
    'parse_datetime',
    'parse_header_lines',
    'parse_sensor_channel',
    'read_archive',
]
