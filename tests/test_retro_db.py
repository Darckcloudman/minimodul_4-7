# -*- coding: utf-8 -*-
"""M6: окно Retrospective — панель сканирования и диалог БД."""

import json
import tkinter as tk
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import matplotlib.colors as mcolors
import matplotlib.dates as mdates
import numpy as np
import pytest

from kubatron.monitor import ScanResult, load_monitor_path
from kubatron.store import (
    SensorLevel,
    Store,
    local_to_utc_str,
    zone_thresholds,
)
from retrospective_window import (
    JOURNAL_BAR_COLOR,
    JOURNAL_BAR_SELECTED,
    JOURNAL_BAR_TODAY,
    SENSOR_COLORS,
    SENSOR_TEXT_COLORS,
    YEAR_LINE_COLOR,
    ZONE_BADGE_BG,
    ZONE_BADGE_COLORS,
    ZONE_BADGE_NOT_COMPUTED,
    ZONE_BADGE_SELECTED_BG,
    ZONE_COLORS,
    ZONE_TAG_BG,
    RetrospectiveWindow,
    close_retrospective_window,
    format_zone_tooltip,
    load_retro_settings,
    markevery_for,
    open_retrospective_window,
    sort_records_chronologically,
)

from retro_helpers import (
    _levels,
    db_path,
    main_root,
    retro_root,
    settings_path,
    tk_roots,
    window,
)


pytestmark = pytest.mark.ui
class TestScanPanel:
    """Выбор сетевой папки и фоновая проверка перенесены в Retrospective."""

    def test_scan_controls_present(self, window):
        assert window.path_btn.cget('text') == 'Путь к архивам'
        assert window.check_btn.cget('text') == 'Обновить БД'
        assert window.gear_btn.cget('text') == '⚙'
        assert window.scan_log_btn.cget('text') == 'Журнал'
        assert window.path_label.cget('text') == 'Путь не выбран'
        assert window.added_label.cget('text').startswith('за 12 ч записей: ')
        assert 'путь не выбран' in window.scan_status_label.cget('text')
        assert window._scan_status_full() == 'Путь к архиву не выбран'
        assert window.scan_log_window.state() == 'withdrawn'

    def test_db_controls_compact_in_top_right(self, window):
        """Угловое меню: grid 3×3 — ⚙, кнопки в одной колонке, инфо справа."""
        corner = window.gear_btn.master
        assert window.check_btn.master is corner
        assert window.path_btn.master is corner
        assert window.scan_log_btn.master is corner
        assert window.scan_status_label.master is corner
        assert window.path_label.master is corner
        assert window.added_label.master is corner
        assert corner.pack_info()['side'] == 'right'
        gear = window.gear_btn.grid_info()
        assert (int(gear['row']), int(gear['column'])) == (0, 0)
        # Кнопки [Обновить БД]/[Путь к архивам]/[Журнал] — одна колонка
        for row, btn in enumerate((window.check_btn, window.path_btn,
                                   window.scan_log_btn)):
            info = btn.grid_info()
            assert (int(info['row']), int(info['column'])) == (row, 1)
            assert int(btn.cget('width')) == 16
            assert int(btn.cget('bd')) == 0
            assert int(btn.cget('highlightthickness')) == 0
        # Информативные подписи справа от кнопок, по строкам
        for row, label in enumerate((window.scan_status_label,
                                     window.path_label,
                                     window.added_label)):
            info = label.grid_info()
            assert (int(info['row']), int(info['column'])) == (row, 2)
        # Старая строка «SQLite: …» с главного окна перенесена в диалог БД
        assert not hasattr(window, 'db_label')

    def test_set_scan_root_saves_path_and_status(self, window, tmp_path,
                                                  monkeypatch):
        folder = tmp_path / 'RAW_DATA' / 'smp12c'
        folder.mkdir(parents=True)
        # Не запускаем реальный фоновый поток в этом тесте
        monkeypatch.setattr(window._scan_service, 'start', lambda: None)
        window.set_scan_root(folder)
        assert window._scan_service.root_path == folder
        # Длинный путь сокращается в подписи (42 символа), полный — в подсказке
        shown = window.path_label.cget('text')
        assert len(shown) <= 42
        assert str(folder).endswith(shown.lstrip('…'))
        assert window.path_label._tooltip.text == str(folder)
        assert load_monitor_path(window.settings_path) == str(folder)
        assert window._scanning is True
        assert window.scan_status_label.cget('text') == 'проверка…'
        log = window.scan_log_text.get('1.0', 'end')
        assert 'Путь к архивам' in log

    def test_status_countdown(self, window, tmp_path):
        service = window._scan_service
        service.root_path = tmp_path
        service.last_check_at = datetime.now()
        service.next_check_at = datetime.now() + timedelta(seconds=125)
        window._scanning = False
        window._update_scan_status()
        status = window.scan_status_label.cget('text')
        assert status.startswith('обновление через: 02:0')
        full = window._scan_status_full()
        assert 'Последняя проверка:' in full
        assert 'следующая через 02:0' in full
        assert window.scan_status_label._tooltip.text == full

    def test_check_now_without_path(self, window):
        window._check_scan_now()
        assert 'Сначала выберите путь' in window.scan_log_text.get(
            '1.0', 'end')

    def test_log_toggle(self, window):
        assert window._scan_log_visible is False
        window._toggle_scan_log()
        assert window._scan_log_visible is True
        assert window.scan_log_window.state() == 'normal'
        assert window.scan_log_btn.cget('text') == 'Скрыть журнал'
        window._toggle_scan_log()
        assert window._scan_log_visible is False
        assert window.scan_log_window.state() == 'withdrawn'
        assert window.scan_log_btn.cget('text') == 'Журнал'

    def test_scan_finished_refreshes_db_and_log(self, window):
        window.store.upsert_record(
            wtg_id='WTG3', record_number='300',
            recorded_at='2026-12-03 10:00:00', rpm=1000, power_kw=2500,
            levels=_levels(2.0))
        now = datetime.now()
        result = ScanResult(
            root='', started_at=now, finished_at=now,
            startup_date=date(2025, 10, 3),
            new_records=[{
                'record_id': 1, 'wtg_id': 'WTG3', 'record_number': '300',
                'recorded_at': '2026-12-03 10:00:00',
                'warning': False, 'source_path': 'x.zip',
            }])
        window._enqueue_scan_event('scan_started', {'root': 'x'})
        window._enqueue_scan_event('log', '+ WTG3 #300 2026-12-03 10:00:00')
        window._enqueue_scan_event('scan_finished', result)
        window._drain_scan_events()
        log = window.scan_log_text.get('1.0', 'end')
        assert '+ WTG3 #300' in log
        assert 'Скан' in log
        values = window.wtg_combo['values']
        assert any(str(v).startswith('WTG3 ') for v in values)
        assert window._scanning is False
        # Подпись «за 12 ч записей» обновилась по БД
        added = window.store.count_added_last_hours(12)
        assert added > 0
        assert window.added_label.cget('text') == f'за 12 ч записей: {added}'


class TestDbPanel:
    """Панель БД: шестерёнка-индикатор, диалог выбора БД, сохранение пути."""

    def test_gear_green_when_connected_red_when_not(self, window, monkeypatch,
                                                    tmp_path):
        import retrospective_window as rw

        # Без пути к архивам — предупреждение, шестерёнка красная
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_DISCONNECTED_BG
        assert window._gear_connected is False
        assert 'не выбран путь' in window.gear_btn._tooltip.text

        # Путь выбран, БД подключена, скан без ошибок — шестерёнка серая
        window._scan_service.root_path = tmp_path
        window._scan_service.last_result = None
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_BG
        assert window._gear_connected is True
        assert 'БД подключена' in window.gear_btn._tooltip.text

        # Последний скан с ошибками — шестерёнка красная
        window._scan_service.last_result = ScanResult(
            root='', started_at=datetime.now(), finished_at=datetime.now(),
            startup_date=date.today(), errors=['bad.zip'])
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_DISCONNECTED_BG
        assert 'ошибками' in window.gear_btn._tooltip.text
        window._scan_service.last_result = None

        # БД не подключена — шестерёнка красная, как кнопка «Отмена»
        monkeypatch.setattr(window.store, 'is_connected', lambda: False)
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_DISCONNECTED_BG
        assert rw.GEAR_DISCONNECTED_BG == '#B5544A'
        assert window._gear_connected is False
        assert 'нет подключения' in window.gear_btn._tooltip.text

    def test_db_dialog_info_moved_from_retrospective(self, window, tmp_path):
        """Инфоблок диалога: статус проверки + проба файла; зелёный при ОК."""
        import db_dialog as dd

        window._scan_service.root_path = tmp_path
        lines, ok = window._db_dialog_info(window._db_path)
        assert ok is True
        assert len(lines) == 4
        assert 'проверк' in lines[0].lower()
        text = '\n'.join(lines)
        assert 'SQLite: подключена' in text
        assert 'записей: 5' in text
        assert 'ВЭУ: 2' in text

        # Путь не выбран — предупреждение: красный цвет и ok=False
        window._scan_service.root_path = None
        lines, ok = window._db_dialog_info(window._db_path)
        assert ok is False
        assert lines[0] == 'Путь к архиву не выбран'

        # Несуществующий файл — ok=False, файл не создан
        missing = tmp_path / 'nope.sqlite3'
        lines, ok = window._db_dialog_info(str(missing))
        assert ok is False
        assert 'НЕТ ПОДКЛЮЧЕНИЯ' in '\n'.join(lines)
        assert not missing.exists()
        assert dd.INFO_WARN == '#EF9A9A'

    def test_db_path_saved_without_overwriting_other_keys(self, tmp_path):
        import retrospective_window as rw
        from kubatron.monitor import save_monitor_path

        settings = tmp_path / 'settings.json'
        save_monitor_path(tmp_path / 'RAW_DATA', settings)
        rw.save_retro_settings({'order': True, 'window': False}, settings)
        db_file = tmp_path / 'my_base.sqlite3'
        assert rw.save_db_path(db_file, settings) is True
        assert rw.load_db_path(settings) == str(db_file)
        # Прочие ключи общего JSON не затёрты
        assert load_monitor_path(settings) == str(tmp_path / 'RAW_DATA')
        assert rw.load_retro_settings(settings)['order'] is True
        # Пустой путь удаляет ключ, а не ломает JSON
        assert rw.save_db_path(None, settings) is True
        assert rw.load_db_path(settings) is None
        assert load_monitor_path(settings) == str(tmp_path / 'RAW_DATA')

    def test_db_path_restored_from_settings(self, tk_roots, db_path,
                                            settings_path):
        """Сохранённый путь к БД подхватывается при новом открытии окна."""
        _main_root, retro_root = tk_roots
        import retrospective_window as rw

        rw.save_db_path(db_path, settings_path)
        other = RetrospectiveWindow(retro_root, settings_path=settings_path)
        try:
            assert other._db_path == db_path
            assert str(other.store.path) == db_path
            assert other._wtg == 'WTG1'
        finally:
            try:
                other.close()
            except Exception:
                pass

    def test_apply_db_path_switches_store_and_saves(self, window, tmp_path):
        """Выбор другой БД: новый Store, путь сохранён, служба переключена."""
        import retrospective_window as rw

        other_path = tmp_path / 'other_base.sqlite3'
        other = Store.open(other_path)
        other.upsert_record(
            wtg_id='WTG9', record_number='900',
            recorded_at='2026-12-05 10:00:00', rpm=1000, power_kw=2000,
            levels=_levels(1.5))
        other.close()

        assert window._apply_db_path(str(other_path)) is True
        assert window._db_path == str(other_path)
        assert str(window.store.path) == str(other_path)
        assert rw.load_db_path(window.settings_path) == str(other_path)
        assert str(window._scan_service.store.path) == str(other_path)
        # Список ВЭУ перечитан из новой БД
        values = [str(v) for v in window.wtg_combo['values']]
        assert any(v.startswith('WTG9 ') for v in values)
        assert window._wtg == 'WTG9'
        # Шестерёнка серая, когда БД подключена, путь выбран и скан без ошибок
        window._scan_service.root_path = tmp_path
        window._scan_service.last_result = None
        window._update_db_indicator()
        assert window.gear_btn.cget('bg') == rw.GEAR_BG

    def test_apply_db_path_rejects_directory(self, window, tmp_path):
        """Путь-папка не принимается как файл БД: Store не меняется."""
        before = str(window.store.path)
        assert window._apply_db_path(str(tmp_path)) is False
        assert str(window.store.path) == before
        assert 'указывает на папку' in window.scan_log_text.get('1.0', 'end')

    def test_db_dialog_matches_progress_window(self, tk_roots, tmp_path):
        """Окно «Настройка подключения БД»: 460×310, версия SQLite, кнопки в ряд."""
        _main_root, retro_root = tk_roots
        import sqlite3
        import tkinter.font as tkfont

        import db_dialog as dd
        import progress_window as pw
        from db_dialog import DbPathDialog

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'a.db'))
        try:
            assert bool(dialog.top.overrideredirect()) is True
            # Прогресс-окно не изменилось — 392×262; диалог БД — 460×310
            assert pw.WINDOW_WIDTH == 392 and pw.WINDOW_HEIGHT == 262
            assert (dd.DIALOG_WIDTH, dd.DIALOG_HEIGHT) == (460, 310)
            assert dialog.top.minsize() == (dd.DIALOG_WIDTH, dd.DIALOG_HEIGHT)
            assert len(dialog._placement) == 2
            assert all(isinstance(v, int) and v >= 0
                       for v in dialog._placement)
            assert dialog.path_var.get() == str(tmp_path / 'a.db')
            assert int(dialog.accept_btn.cget('bd')) == 0
            assert int(dialog.cancel_btn.cget('bd')) == 0
            assert int(dialog.cancel_btn.cget('highlightthickness')) == 0
            assert dialog.cancel_btn.cget('bg') == pw.CANCEL_BG
            assert dialog.accept_btn.cget('bg') == pw.ACCENT_MAGENTA

            # Заголовки: chrome — «Настройка подключения БД» без KUBATRON,
            # крупный — «База данных SQLite <версия stdlib>» (не хардкод)
            assert dialog._chrome_title.cget('text') == 'Настройка подключения БД'
            assert 'KUBATRON' not in dialog._chrome_title.cget('text')
            assert dialog._title_label.cget('text') == (
                f'База данных SQLite {sqlite3.sqlite_version}')

            # Инфоблок из 4 строк виден целиком и не перекрыт строкой
            # статуса и кнопками; высота — по метрикам шрифта
            info = dialog.info_label.place_info()
            status = dialog.status_label.place_info()
            choose = dialog.choose_btn.place_info()
            accept = dialog.accept_btn.place_info()
            cancel = dialog.cancel_btn.place_info()
            info_y, info_h = int(info['y']), int(info['height'])
            linespace = tkfont.Font(root=retro_root,
                                    font=dd.INFO_FONT).metrics('linespace')
            assert info_h >= 4 * linespace
            assert info_y + info_h <= int(status['y'])
            assert int(status['y']) + 20 <= int(choose['y'])
            assert dialog.info_label.winfo_manager() == 'place'

            # Кнопки — один ряд: [Выбрать файл…][ОК][Отмена]
            assert int(choose['y']) == int(accept['y']) == int(cancel['y'])
            assert int(choose['x']) == 14 and int(choose['width']) == 240
            assert int(accept['x']) == 262 and int(accept['width']) == 88
            assert int(cancel['x']) == 358 and int(cancel['width']) == 88
            assert (int(cancel['x']) + int(cancel['width'])
                    == dd.DIALOG_WIDTH - 14)
            assert int(choose['y']) + int(choose['height']) <= dd.DIALOG_HEIGHT

            # Пустой путь не принимается — окно остаётся открытым
            dialog.path_var.set('   ')
            dialog._accept()
            assert dialog.result is None
            assert dialog._closed is False
            assert 'Укажите путь' in dialog.status_var.get()

            # Непустой путь подтверждается и закрывает окно
            target = tmp_path / 'chosen.sqlite3'
            dialog.path_var.set(str(target))
            dialog._accept()
            assert dialog.result == str(target)
            assert dialog._closed is True
        finally:
            try:
                dialog._close()
            except Exception:
                pass

    def test_db_dialog_engine_version_and_plate(self, tk_roots, tmp_path):
        """Версия SQLite подставляется динамически; пластина — под 460×310."""
        _main_root, retro_root = tk_roots
        import db_dialog as dd
        import progress_window as pw
        from db_dialog import DbPathDialog

        # Подмена версии (для будущих движков) отражается в заголовке
        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'a.db'),
                              engine_version='9.9.9')
        try:
            assert dialog.engine_version == '9.9.9'
            assert dialog._title_label.cget('text') == (
                'База данных SQLite 9.9.9')
            # Высота инфоблока: 4 строки + запас
            assert dialog.info_height >= 4 * dialog.info_linespace
            assert dialog.info_height > 4 * 10
        finally:
            dialog._close()

        # Пластина-фон: у прогресс-окна прежний размер, у диалога — свой
        if pw._HAS_PIL:
            assert pw._build_plate_image().size == (
                pw.WINDOW_WIDTH, pw.WINDOW_HEIGHT)
            assert pw._build_plate_image(dd.DIALOG_WIDTH,
                                         dd.DIALOG_HEIGHT).size == (
                dd.DIALOG_WIDTH, dd.DIALOG_HEIGHT)

    def test_db_dialog_cancel_returns_none(self, tk_roots):
        _main_root, retro_root = tk_roots
        from db_dialog import DbPathDialog

        dialog = DbPathDialog(retro_root, current_path='')
        try:
            dialog._cancel()
            assert dialog.result is None
            assert dialog._closed is True
        finally:
            try:
                dialog._close()
            except Exception:
                pass

    def test_db_dialog_info_green_when_ok(self, tk_roots, db_path):
        """Существующая БД: инфоблок зелёный, путь/статус/записи/ВЭУ видны."""
        _main_root, retro_root = tk_roots
        from db_dialog import INFO_OK, DbPathDialog

        dialog = DbPathDialog(retro_root, current_path=db_path)
        try:
            text = dialog.info_var.get()
            assert dialog.info_label.cget('fg') == INFO_OK
            assert 'SQLite: подключена' in text
            assert 'схема v' in text
            assert 'записей: 5' in text
            assert 'ВЭУ: 2' in text
            assert 'kubatron.sqlite3' in text
        finally:
            dialog._close()

    def test_db_dialog_info_red_when_missing_or_corrupt(self, tk_roots,
                                                        tmp_path):
        """Нет файла / битый файл / папка: инфоблок красный, файл не создаётся."""
        _main_root, retro_root = tk_roots
        from db_dialog import INFO_WARN, DbPathDialog

        missing = tmp_path / 'missing.sqlite3'
        dialog = DbPathDialog(retro_root, current_path=str(missing))
        try:
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'НЕТ ПОДКЛЮЧЕНИЯ' in dialog.info_var.get()
            assert 'не найден' in dialog.info_var.get()
            assert not missing.exists()
        finally:
            dialog._close()

        bad = tmp_path / 'bad.sqlite3'
        bad.write_bytes(b'not sqlite' * 20)
        dialog = DbPathDialog(retro_root, current_path=str(bad))
        try:
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'НЕТ ПОДКЛЮЧЕНИЯ' in dialog.info_var.get()
        finally:
            dialog._close()

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path))
        try:
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'папку' in dialog.info_var.get()
        finally:
            dialog._close()

    def test_db_dialog_info_provider_called_with_path(self, tk_roots,
                                                      tmp_path):
        """Провайдер получает путь и задаёт строки/цвет инфоблока."""
        _main_root, retro_root = tk_roots
        from db_dialog import INFO_OK, INFO_WARN, DbPathDialog

        calls = []

        def provider(path):
            calls.append(path)
            ok = path.endswith('good.db')
            return ([f'Строка 1: {path}', 'Строка 2'], ok)

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'bad.db'),
                              info_provider=provider)
        try:
            assert calls and calls[-1] == str(tmp_path / 'bad.db')
            assert dialog.info_label.cget('fg') == INFO_WARN
            assert 'Строка 1:' in dialog.info_var.get()
            assert 'Строка 2' in dialog.info_var.get()

            good = str(tmp_path / 'good.db')
            dialog.path_var.set(good)
            dialog._refresh_info()
            assert calls[-1] == good
            assert dialog.info_label.cget('fg') == INFO_OK
            assert good in dialog.info_var.get()

            # Путь очищен — нейтральный серый, провайдер не вызывается
            before = len(calls)
            dialog.path_var.set('   ')
            dialog._refresh_info()
            assert len(calls) == before
            assert 'не выбран' in dialog.info_var.get()
        finally:
            dialog._close()

    def test_db_dialog_timer_cancelled_on_close(self, tk_roots, tmp_path):
        _main_root, retro_root = tk_roots
        from db_dialog import DbPathDialog

        dialog = DbPathDialog(retro_root, current_path=str(tmp_path / 'a.db'))
        assert dialog._info_timer is not None
        dialog._close()
        assert dialog._info_timer is None
        dialog._tick_info()          # после закрытия — безопасный no-op
        assert dialog._info_timer is None

    def test_shorten_path(self):
        from db_dialog import shorten_path

        assert shorten_path('D:\\short.db', 56) == 'D:\\short.db'
        long_path = 'D:\\Coding\\minimodul_4-7\\data\\very_long_folder_name\\kubatron.sqlite3'
        shown = shorten_path(long_path, 56)
        assert len(shown) <= 56
        assert '…' in shown
        assert shown.startswith('D:\\')
        assert shown.endswith('kubatron.sqlite3')
