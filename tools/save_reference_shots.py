# -*- coding: utf-8 -*-
"""Эталонные скриншоты KUBATRON v1.11 для регрессионного сравнения.

Генерирует кадры из реальной записи `test_data/m2_record` в offscreen-режиме
(Agg, без окна TkAgg):

    01          — пустое окно (3D, нет данных);
    02-07       — датчики 3-8, FILTER, 2D, ускорение (g);
    08-13       — датчики 3-8, FILTER, 2D, виброскорость (мм/с, зоны ISO);
    14-16       — спектр огибающей: датчики 4 и 7 (5–10 кГц), датчик 2 (1–5 кГц);
    17-18       — кепстр: датчики 4 и 7 (0–50 мс, линии периодов BPFO/BPFI/GMF3).

Снимки нужны, чтобы при правках UI быстро увидеть регрессию: пропавшие
подписи частот, полосы, чекбоксы, зоны ISO, графики огибающей и кепстра,
строку наблюдаемости ШИМ.

Запуск:
    python tools/save_reference_shots.py
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
matplotlib.use = lambda *args, **kwargs: None
import matplotlib.pyplot as plt  # noqa: E402
plt.show = lambda *args, **kwargs: None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import main  # noqa: E402

DATA = ROOT / 'test_data' / 'm2_record'
OUT = ROOT / 'docs' / 'releases' / 'v1.11' / 'shots'
SENSORS = (3, 4, 5, 6, 7, 8)
ENVELOPE_SENSORS = (4, 7, 2)
CEPSTRUM_SENSORS = (4, 7)


def save(fig, name):
    """Сохранить кадр в папку эталонов."""
    fig.savefig(OUT / name, dpi=100)
    print(f'  {name}')


def main_():
    OUT.mkdir(parents=True, exist_ok=True)
    viewer = main.CascadeSpectrumViewer()
    viewer.plot_empty()
    save(viewer.fig, '01_empty_3d.png')

    viewer.data_path = DATA
    viewer.channel_mode = 'FILTER'
    viewer._update_channel_buttons()
    viewer.analysis_mode = '2D'
    viewer._rebuild_axes('2D')
    viewer._setup_empty_axes()
    viewer._update_mode_btn()
    viewer._update_band_visibility()

    for n, sid in enumerate(SENSORS, start=2):
        viewer.current_sensor = sid
        viewer._update_sensor_buttons()
        viewer._rebuild_freq_checks()
        if not viewer.load_spectra(sid, 'FILTER'):
            print(f'Датчик {sid}: записей нет — кадр пропущен')
            continue
        viewer._has_data = True
        viewer._redraw_current()
        save(viewer.fig, f'{n:02d}_sensor{sid}_filter_accel.png')

        viewer._y_mode_click(None)   # → мм/с, зоны ISO
        save(viewer.fig, f'{n + 6:02d}_sensor{sid}_filter_velocity.png')
        viewer._y_mode_click(None)   # → обратно в g

    for n, sid in enumerate(ENVELOPE_SENSORS, start=14):
        viewer._set_envelope_off()
        viewer.current_sensor = sid
        viewer._update_sensor_buttons()
        viewer._rebuild_freq_checks()
        if not viewer.load_spectra(sid, 'FILTER'):
            print(f'Датчик {sid}: записей нет — огибающая пропущена')
            continue
        viewer._has_data = True
        viewer._envelope_click(None)
        if not viewer.show_envelope:
            print(f'Датчик {sid}: огибающая недоступна')
            continue
        save(viewer.fig, f'{n:02d}_sensor{sid}_envelope.png')

    for n, sid in enumerate(CEPSTRUM_SENSORS, start=17):
        viewer._set_cepstrum_off()
        viewer.current_sensor = sid
        viewer._update_sensor_buttons()
        viewer._rebuild_freq_checks()
        if not viewer.load_spectra(sid, 'FILTER'):
            print(f'Датчик {sid}: записей нет — кепстр пропущен')
            continue
        viewer._has_data = True
        viewer._cepstrum_click(None)
        if not viewer.show_cepstrum:
            print(f'Датчик {sid}: кепстр недоступен')
            continue
        save(viewer.fig, f'{n:02d}_sensor{sid}_cepstrum.png')

    plt.close(viewer.fig)
    print(f'Готово: {OUT}')


if __name__ == '__main__':
    main_()
