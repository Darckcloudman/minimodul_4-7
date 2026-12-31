# -*- coding: utf-8 -*-
"""Общие хелперы UI-тестов главного окна (viewer, sample_zip)."""

from parsers.rd2_parser import MultiSensorRD2Parser


_PARSER_CACHE = {}


def _parse_cached(zip_path):
    """Разобрать ZIP один раз на модуль (sample_zip — один и тот же файл)."""
    key = str(zip_path)
    parser = _PARSER_CACHE.get(key)
    if parser is None:
        parser = MultiSensorRD2Parser(key)
        assert parser.parse() is True
        _PARSER_CACHE[key] = parser
    return parser


def _add_archive(viewer, zip_path):
    """Разобрать ZIP и добавить запись в список архивов приложения."""
    parser = _parse_cached(zip_path)
    archive = viewer._build_archive(str(zip_path), parser)
    viewer.archives = [archive]
    viewer.selected_indices = {0}
    viewer.use_archives = True
    return archive


def _plot_2d(viewer, sample_zip):
    """Подготовить 2D-график по одной записи."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer._mode_click(None)
    assert viewer.analysis_mode == '2D'
    assert viewer.load_spectra(2, 'HIGH') is True
    viewer._has_data = True
    viewer.plot_cascade('2D test')


def _plot_3d(viewer, sample_zip):
    """Подготовить 3D-каскад по одной записи."""
    _add_archive(viewer, sample_zip)
    viewer._update_checkboxes()
    viewer.selected_indices = {0}
    viewer._set_mode('3D')
    assert viewer.load_spectra(2, 'HIGH') is True
    viewer._has_data = True
    viewer.plot_cascade('3D test')
    viewer.fig.canvas.draw()


def _fake_archives(n=8):
    return [{'label': f'{i:02d}.10.2025 (WTG35) 1120rpm/3416kW #{36100 + i}',
             'record_num': str(36100 + i)}
            for i in range(1, n + 1)]


class _ScrollEvent:
    def __init__(self, inaxes, button):
        self.inaxes = inaxes
        self.button = button


def _make_archive(viewer, tmp_path, record, sensors=(1, 2, 3, 4, 5, 6, 7, 8)):
    """Разобрать ZIP с заданным номером записи и набором датчиков."""
    from conftest import build_zip

    path = build_zip(tmp_path / f'W1436 WTG35 SMP_20251003_{record}_W.zip',
                     sensors=sensors, filters=('HIGH',), record=record)
    parser = MultiSensorRD2Parser(str(path))
    assert parser.parse() is True
    return viewer._build_archive(str(path), parser)


def _all_nav_buttons(viewer):
    return (list(viewer.buttons) + list(viewer.band_buttons)
            + list(viewer.peak_buttons)
            + [viewer.y_btn, viewer.db_btn, viewer.freq_btn,
               viewer.env_btn, viewer.cep_btn, viewer.select_btn,
               viewer.retrospective_btn, viewer.monitor_btn,
               viewer.mode_2d_btn, viewer.mode_3d_btn, viewer.clear_btn,
               viewer.process_btn, viewer.conclusion_btn, viewer.sort_btn,
               viewer.help_btn, *viewer.channel_buttons.values()])

