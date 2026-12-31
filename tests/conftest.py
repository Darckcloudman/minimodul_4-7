# -*- coding: utf-8 -*-
"""Общие фикстуры pytest: безголовый backend и синтетические архивы."""

import os
import sys
import zipfile
from pathlib import Path

import matplotlib

# Тесты идут без GUI: фиксируем Agg и запрещаем main.py переключать backend
matplotlib.use('Agg')
matplotlib.use = lambda *args, **kwargs: None
import matplotlib.pyplot as plt  # noqa: E402

plt.show = lambda *args, **kwargs: None

# ``draw_idle`` в тестах — пустышка: у Agg он синхронно рисует фигуру целиком
# (16×10, 3D-куб, кнопки), у TkAgg — планирует полный рендер на idle, который
# запускают ``update_idletasks()``/``update()``. Тесты, которым нужен реальный
# рендер, вызывают ``canvas.draw()`` явно (раскладка, пиксели, тултипы).
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402

FigureCanvasAgg.draw_idle = lambda self, *args, **kwargs: None
try:  # TkAgg может быть недоступен — тесты окон тогда пропускаются
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402

    FigureCanvasTkAgg.draw_idle = lambda self, *args, **kwargs: None
except Exception:  # pragma: no cover - зависит от окружения
    pass

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np
import pytest

SAMPLES = 512
FS = 2560.0
FREQ = 50.0


def rd2_content(sensor_id: int = 1, record: str = '36106',
                wtg: str = 'WTG35', rpm: int = 1120, power: int = 3416) -> str:
    """Сгенерировать валидное содержимое .rd2 (SMP12C)."""
    lines = [
        f'{record}, 03/10/2025 00:43:39, W1436, {wtg}, Sensor_{sensor_id:02d}',
        f'Sampling Time, {1 / FS:.8f}, s, Sampling Frequency, {FS:.0f}, Hz, '
        f'Samples, {SAMPLES}, sp, Duration, {SAMPLES / FS:.1f}, s',
        f'Generator Speed, {rpm}, rpm, Active Power, {power}, kW, '
        f'Wind Speed, 8.5, m/s, Cumulative Power, 12345678, kWh',
        'Device, SMP12C, SN, 12345, MAC, 00:11:22:33:44:55, '
        'IP, 192.168.1.100, FW version, 3.2.1',
        'Config, 1, Table, 100, Layout, 5, Exception, 0, PLC IP Address, 192.168.1.1',
    ]
    for i in range(SAMPLES):
        t = i / FS
        value = np.sin(2 * np.pi * FREQ * t)
        lines.append(f'{i}, {t:.6f}, {value:.6f}')
    return '\n'.join(lines)


def build_zip(path: Path, sensors=(1, 2, 3, 4, 5, 6, 7, 8),
              filters=('FILTER', 'LOW', 'HIGH'), record: str = '36106') -> Path:
    """Собрать ZIP-архив с .rd2 файлами по датчикам и фильтрам."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for sid in sensors:
            for flt in filters:
                name = f'W1436 WTG35 SMP_20251003_{record}_SENSOR_{sid:02d}_{flt}_W.rd2'
                zf.writestr(name, rd2_content(sensor_id=sid, record=record))
    return path


@pytest.fixture(scope='session', autouse=True)
def _isolate_default_db(tmp_path_factory):
    """Страховка: тесты не пишут в реальную data/kubatron.sqlite3.

    Явно заданное пользователем значение ``KUBATRON_SQLITE_DB`` сохраняется;
    фикстура ``viewer`` дополнительно переопределяет путь на свой tmp.
    """
    os.environ.setdefault(
        'KUBATRON_SQLITE_DB',
        str(tmp_path_factory.mktemp('default_db') / 'kubatron.sqlite3'),
    )


@pytest.fixture(scope='session')
def sample_zip(tmp_path_factory) -> Path:
    """Полный архив: 8 датчиков × 3 фильтра."""
    path = tmp_path_factory.mktemp('zips') / 'W1436 WTG35 SMP_20251003_36106_W.zip'
    return build_zip(path)


@pytest.fixture(scope='session')
def partial_zip(tmp_path_factory) -> Path:
    """Неполный архив: только датчики 1-2, фильтр HIGH."""
    path = tmp_path_factory.mktemp('zips') / 'W1436 WTG35 SMP_20251003_36199_W.zip'
    return build_zip(path, sensors=(1, 2), filters=('HIGH',), record='36199')


@pytest.fixture
def viewer(monkeypatch, tmp_path):
    """Экземпляр приложения с пустым окном и фейковым таймером."""
    import main

    # Изолированная БД: фоновый разбор пишет записи в tmp, а не в data/
    monkeypatch.setenv('KUBATRON_SQLITE_DB', str(tmp_path / 'ui_smoke.sqlite3'))
    monkeypatch.setattr(main.plt, 'savefig', lambda *a, **k: None)
    v = main.CascadeSpectrumViewer()
    v.plot_empty()

    class FakeTimer:
        def __init__(self):
            self.callbacks = []
            self.stopped = False

        def add_callback(self, cb):
            self.callbacks.append(cb)

        def start(self):
            pass

        def stop(self):
            self.stopped = True

    v.fig.canvas.new_timer = lambda interval=100: FakeTimer()
    yield v
    main.plt.close(v.fig)
