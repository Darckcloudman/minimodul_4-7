# -*- coding: utf-8 -*-
"""Smoke-тесты UI: заключение и экспорт в .md."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

import main
from parsers.rd2_parser import MultiSensorRD2Parser
from analysis.sensor_map import sensor_frequencies

from ui_helpers import (
    _ScrollEvent,
    _add_archive,
    _all_nav_buttons,
    _fake_archives,
    _make_archive,
    _parse_cached,
    _plot_2d,
    _plot_3d,
)


pytestmark = pytest.mark.ui


def test_conclusion_text_has_blocks(viewer, sample_zip):
    """Текст заключения содержит все блоки."""
    _plot_2d(viewer, sample_zip)
    text = viewer._build_conclusion_text()
    for block in ('СОСТОЯНИЕ', 'ПРИЗНАКИ В ЗАПИСИ',
                  'ПРЕДПОЛАГАЕМЫЕ НЕИСПРАВНОСТИ', 'ПРОГНОЗ РАЗВИТИЯ',
                  'ОГРАНИЧЕНИЯ'):
        assert block in text
    assert 'HIGH' in text
    assert 'мм/с' in text


def test_export_conclusion_writes_md(viewer, sample_zip, tmp_path, monkeypatch):
    """Экспорт .md пишет Markdown-файл с текстом заключения."""
    import main

    _plot_2d(viewer, sample_zip)
    viewer.last_conclusion = 'ТЕКСТ ЗАКЛЮЧЕНИЯ'
    real_path = main.Path

    class FakePath:
        def __init__(self, *args):
            self._p = real_path(*args)

        @property
        def parent(self):
            return tmp_path

        def __truediv__(self, other):
            return tmp_path / other

    monkeypatch.setattr(main, 'Path', FakePath)
    viewer._export_conclusion()

    files = list(tmp_path.glob('kubatron_conclusion_*.md'))
    assert len(files) == 1
    content = files[0].read_text(encoding='utf-8')
    assert content.startswith('# KUBATRON')
    assert 'ТЕКСТ ЗАКЛЮЧЕНИЯ' in content


# ─── Блок: 3D-тултип, ширина списка, скроллбар со стрелками, верхний ряд ───
