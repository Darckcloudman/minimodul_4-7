# -*- coding: utf-8 -*-
"""M6: окно Retrospective — журнал сканирования."""

import json
import tkinter as tk
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import matplotlib.colors as mcolors
import matplotlib.dates as mdates
import numpy as np
import pytest

from kubatron.monitor import (
    ScanResult,
    load_monitor_path,
    load_monitor_poll_interval,
)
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
class TestScanJournal:
    """Журнал сканирования: сутки 00:00–00:00, карточки, график 30 дней."""

    @staticmethod
    def _set_created(store, wtg, number, local_dt):
        with store.connection() as conn:
            conn.execute(
                'UPDATE records SET created_at = ? '
                'WHERE wtg_id = ? AND record_number = ?',
                (local_to_utc_str(local_dt), wtg, number))
            conn.commit()

    @staticmethod
    def _reload(window):
        """Сбросить кэш статистики и перечитать журнал."""
        window._journal_cache.clear()
        window._last_change_token = None
        window._refresh_journal()

    @staticmethod
    def _seed_scan_run(store, day, added=0, duplicates=0, errors=0):
        stamp = f'{day} 10:00:00'
        with store.connection() as conn:
            conn.execute(
                'INSERT INTO scan_runs (started_at, finished_at, day, added, '
                'duplicates, errors_count) VALUES (?, ?, ?, ?, ?, ?)',
                (stamp, stamp, day, added, duplicates, errors))
            conn.commit()

    def test_journal_window_layout(self, window):
        """Окно журнала: заголовок без KUBATRON и все блоки на месте."""
        import retrospective_window as rw

        window._toggle_scan_log()
        win = window.scan_log_window
        assert win.title() == 'Журнал сканирования'
        assert 'KUBATRON' not in win.title()
        assert window.today_var.get().isdigit()
        assert window.week_var.get().isdigit()
        assert window.month_var.get().isdigit()
        assert '00:00–00:00' in window.period_note.cget('text')
        assert window.journal_summary_label.cget('text').startswith('За 30 дней')
        assert window.journal_total_label.cget('text').startswith('Всего в БД')
        # «Всего в БД» перенесено под кнопки фильтра в левую панель
        assert window.journal_total_label.master is window.stats_panel
        assert window.journal_total_label.winfo_manager() == 'pack'
        assert window.all_wtg_btn.cget('text') == 'Все ВЭУ'
        assert window.wtg_btn.cget('text') == 'WTG1'
        assert window.details_tree.cget('columns') == (
            'added', 'wtg', 'number', 'recorded', 'file')
        assert window.scan_log_text.winfo_manager() == 'pack'
        # Скроллбары-«пилюли» со стрелками, как в таблице Retrospective
        assert isinstance(window.scan_log_scroll, rw._PillScrollbar)
        assert isinstance(window.details_scroll, rw._PillScrollbar)
        assert int(window.scan_log_scroll.cget('width')) == rw.SCROLL_W
        assert int(window.details_scroll.cget('width')) == rw.SCROLL_W
        window._hide_scan_log()

    def test_journal_cards_and_summary(self, window):
        """Карточки суток, диапазоны и строка итогов за 30 дней."""
        now = datetime.now()
        today = now.date()
        # Фикстура: WTG1 100..102, WTG2 200..201 (created_at ≈ сейчас)
        self._set_created(window.store, 'WTG1', '100',
                          now - timedelta(days=20))
        self._set_created(window.store, 'WTG1', '101',
                          now - timedelta(days=3))
        self._set_created(window.store, 'WTG2', '200',
                          now - timedelta(days=40))
        self._set_created(window.store, 'WTG2', '201',
                          now - timedelta(days=40))
        self._seed_scan_run(window.store, today.isoformat(),
                            added=7, duplicates=2, errors=1)
        self._seed_scan_run(window.store,
                            (today - timedelta(days=40)).isoformat(),
                            added=100)
        self._reload(window)
        assert window.today_var.get() == '1'
        assert window.week_var.get() == '2'
        assert window.month_var.get() == '3'
        assert window.today_sub_var.get() == today.strftime('%d.%m.%Y')
        assert window.week_sub_var.get() == (
            f'{(today - timedelta(days=6)):%d.%m} — {today:%d.%m}')
        assert window.month_sub_var.get() == (
            f'{(today - timedelta(days=29)):%d.%m} — {today:%d.%m}')
        range_30d = (f'{(today - timedelta(days=29)):%d.%m.%Y} — '
                     f'{today:%d.%m.%Y}')
        assert range_30d in window.period_note.cget('text')
        assert '00:00–00:00' in window.period_note.cget('text')
        summary = window.journal_summary_label.cget('text')
        assert range_30d in summary
        assert '7 занесено' in summary
        assert '2 дублей' in summary
        assert '1 ошибок' in summary
        assert '(по сканам)' in summary
        assert window.journal_total_label.cget('text') == (
            'Всего в БД: 5 записей')

    def test_journal_chart_has_30_bars(self, window):
        self._reload(window)
        ax = window.journal_ax
        patches = ax.patches
        assert len(patches) == 30
        stats = window._journal_cache['stats']
        heights = [int(round(patch.get_height())) for patch in patches]
        assert heights == [item['count'] for item in stats['by_day']]
        assert mcolors.to_hex(patches[-1].get_facecolor()) == JOURNAL_BAR_TODAY.lower()
        assert mcolors.to_hex(patches[0].get_facecolor()) == JOURNAL_BAR_COLOR.lower()
        title = ax.get_title(loc='left')
        assert stats['range_30d'] in title
        assert '00:00–00:00' in title

    def test_journal_empty_state(self, window, tmp_path):
        empty = Store.open(tmp_path / 'empty.sqlite3')
        try:
            assert window._apply_db_path(str(empty.path)) is True
            self._reload(window)
            assert window.today_var.get() == '0'
            assert window.week_var.get() == '0'
            assert window.month_var.get() == '0'
            assert '0 занесено' in window.journal_summary_label.cget('text')
            assert window.journal_total_label.cget('text') == (
                'Всего в БД: 0 записей')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за 30 дней записей нет' in texts
        finally:
            empty.close()

    def test_journal_wtg_filter(self, window):
        window._toggle_scan_log()
        window._set_journal_filter('WTG1')
        assert window._journal_wtg == 'WTG1'
        assert window.today_var.get() == '3'
        assert window.month_var.get() == '3'
        summary = window.journal_summary_label.cget('text')
        assert 'WTG1' in summary
        assert '3 занесено' in summary
        assert 'дубли/ошибки: —' in summary
        assert window.journal_total_label.cget('text') == (
            'Всего в БД (WTG1): 3 записей')
        assert window.wtg_btn.cget('text') == 'WTG1'
        # Кнопка выбранного ВЭУ активна, «Все ВЭУ» — нет
        assert window.wtg_btn.cget('bg') == '#00897B'
        assert window.all_wtg_btn.cget('bg') == '#455A64'
        # Повторный клик по кнопке ВЭУ — сброс фильтра
        window._toggle_journal_wtg_filter()
        assert window._journal_wtg is None
        assert window.today_var.get() == '5'
        assert window.all_wtg_btn.cget('bg') == '#00897B'
        # Смена ВЭУ в окне: фильтр следует за выбранной ВЭУ
        window._set_journal_filter('WTG1')
        window._wtg_var.set('WTG2 (2)')
        window._load_wtg('WTG2')
        assert window._journal_wtg == 'WTG2'
        assert window.wtg_btn.cget('text') == 'WTG2'
        window._hide_scan_log()

    def test_journal_bar_click_shows_day_details(self, window):
        window._toggle_scan_log()
        self._reload(window)
        today = date.today()
        stats = window._journal_cache['stats']
        assert stats['by_day'][-1]['date'] == today.isoformat()
        event = SimpleNamespace(inaxes=window.journal_ax, xdata=29.0)
        window._on_journal_chart_click(event)
        assert window._journal_selected_day == today.isoformat()
        title = window.details_title_var.get()
        assert f'Детали за {today:%d.%m.%Y} (00:00–00:00)' in title
        assert '5 записей' in title
        rows = window.details_tree.get_children()
        assert len(rows) == 5
        values = window.details_tree.item(rows[0], 'values')
        assert values[0] == '00:00:00' or len(values[0]) == 8
        assert values[1] == 'WTG1'
        assert values[2] == '100'
        assert values[3] == '2026-12-02 10:00:00'
        assert values[4] == '—'
        assert mcolors.to_hex(
            window.journal_ax.patches[-1].get_facecolor()) == JOURNAL_BAR_SELECTED.lower()
        # Повторный клик — выбор снят, детали очищены
        window._on_journal_chart_click(event)
        assert window._journal_selected_day is None
        assert window.details_tree.get_children() == ()
        assert window.details_title_var.get() == 'Детали дня — кликните по столбцу'
        assert mcolors.to_hex(
            window.journal_ax.patches[-1].get_facecolor()) == JOURNAL_BAR_TODAY.lower()
        window._hide_scan_log()

    def test_journal_bar_click_outside_axes_ignored(self, window):
        window._toggle_scan_log()
        self._reload(window)
        window._on_journal_chart_click(
            SimpleNamespace(inaxes=None, xdata=29.0))
        window._on_journal_chart_click(
            SimpleNamespace(inaxes=window.journal_ax, xdata=None))
        assert window._journal_selected_day is None
        window._hide_scan_log()

    def test_journal_hover_tooltip(self, window):
        self._reload(window)
        today = date.today()
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=window.journal_ax, xdata=29.0))
        annotation = window._journal_hover_annotation
        assert annotation.get_visible() is True
        text = annotation.get_text()
        lines = text.split('\n')
        # Компактный тултип в две строки: дата и число записей
        assert lines == [f'{today:%d.%m.%Y}', '5 записей']
        assert '(00:00–00:00)' not in text
        # Курсор вне столбцов (правее последнего / левее первого) — скрыт
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=window.journal_ax, xdata=29.6))
        assert annotation.get_visible() is False
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=window.journal_ax, xdata=-0.8))
        assert annotation.get_visible() is False
        window._on_journal_chart_motion(
            SimpleNamespace(inaxes=None, xdata=None))
        assert annotation.get_visible() is False

    def test_journal_updates_on_scan_finished(self, window):
        window._toggle_scan_log()
        self._reload(window)
        before = int(window.today_var.get())
        window.store.upsert_record(
            wtg_id='WTG3', record_number='300',
            recorded_at='2026-12-03 10:00:00', rpm=1000, power_kw=2500,
            levels=_levels(2.0))
        now = datetime.now()
        result = ScanResult(
            root='', started_at=now, finished_at=now,
            startup_date=date.today(),
            new_records=[{
                'record_id': 1, 'wtg_id': 'WTG3', 'record_number': '300',
                'recorded_at': '2026-12-03 10:00:00',
                'warning': False, 'source_path': 'x.zip',
            }])
        window._enqueue_scan_event('scan_finished', result)
        window._drain_scan_events()
        assert int(window.today_var.get()) == before + 1
        window._hide_scan_log()

    def test_journal_refreshes_on_db_switch(self, window, tmp_path):
        window._toggle_scan_log()
        other_path = tmp_path / 'journal_other.sqlite3'
        other = Store.open(other_path)
        other.upsert_record(
            wtg_id='WTG9', record_number='900',
            recorded_at='2026-12-05 10:00:00', rpm=1000, power_kw=2000,
            levels=_levels(1.5))
        other.close()
        assert window._apply_db_path(str(other_path)) is True
        assert window.today_var.get() == '1'
        assert window.journal_total_label.cget('text') == (
            'Всего в БД: 1 записей')
        assert window._journal_selected_day is None
        assert window._journal_wtg is None
        window._hide_scan_log()

    def test_journal_hidden_does_not_query(self, window, monkeypatch):
        """Скрытый журнал не читает БД (обновление — только при показе)."""
        calls = []
        real = window.store.journal_stats

        def spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(window.store, 'journal_stats', spy)
        window._refresh_journal_if_visible()
        assert calls == []
        window._toggle_scan_log()
        assert len(calls) == 1
        window._hide_scan_log()

    def test_journal_helpers(self):
        assert RetrospectiveWindow._journal_day_short('2026-12-26') == '26.12.2026'
        assert RetrospectiveWindow._journal_range_short(
            '20.12.2026 — 26.12.2026') == '20.12 — 26.12'
        assert RetrospectiveWindow._journal_range_short('—') == '—'

    def test_journal_period_switch_changes_bars_and_xlim(self, window):
        """Клик по карточке: сутки — 1 столбец, неделя — 7, месяц — 30."""
        self._reload(window)
        today = date.today()
        month_xlim = window.journal_ax.get_xlim()
        assert len(window.journal_ax.patches) == 30

        window._select_journal_period('week')
        ax = window.journal_ax
        assert window._journal_period == 'week'
        assert len(ax.patches) == 7
        assert ax.get_xlim()[1] - ax.get_xlim()[0] < month_xlim[1] - month_xlim[0]
        assert len(ax.get_xticks()) == 7
        assert window._journal_cache['stats']['range_7d'] in ax.get_title(loc='left')
        assert 'За 7 дней' in window.journal_summary_label.cget('text')
        assert f'{(today - timedelta(days=6)):%d.%m.%Y} — {today:%d.%m.%Y}' in (
            window.period_note.cget('text'))

        window._select_journal_period('day')
        ax = window.journal_ax
        assert len(ax.patches) == 1
        assert ax.get_xlim() == pytest.approx((-0.6, 0.6))
        assert ax.get_xticklabels()[0].get_text() == today.strftime('%d.%m.%Y')
        assert today.strftime('%d.%m.%Y') in ax.get_title(loc='left')
        assert 'За сутки' in window.journal_summary_label.cget('text')
        assert window.period_note.cget('text').endswith(today.strftime('%d.%m.%Y'))

        # Повторный клик по активной карточке — без изменений
        window._select_journal_period('day')
        assert len(window.journal_ax.patches) == 1

        window._select_journal_period('month')
        assert len(window.journal_ax.patches) == 30

    def test_journal_period_empty_state(self, window, tmp_path):
        """Пустая БД: своё сообщение для каждого периода."""
        empty = Store.open(tmp_path / 'empty_period.sqlite3')
        try:
            assert window._apply_db_path(str(empty.path)) is True
            self._reload(window)
            window._select_journal_period('day')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за сутки записей нет' in texts
            window._select_journal_period('week')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за 7 дней записей нет' in texts
            window._select_journal_period('month')
            texts = [t.get_text() for t in window.journal_ax.texts]
            assert 'за 30 дней записей нет' in texts
        finally:
            empty.close()

    def test_journal_period_resets_out_of_range_day(self, window):
        """Смена периода сбрасывает выбранный день вне видимого среза."""
        window._toggle_scan_log()
        self._reload(window)
        today = date.today()
        old_day = (today - timedelta(days=20)).isoformat()
        window._journal_selected_day = old_day
        window._select_journal_period('week')
        assert window._journal_selected_day is None
        assert window.details_tree.get_children() == ()
        # Сегодняшний день входит и в «сутки», и в «неделю» — остаётся
        window._select_journal_period('day')
        window._on_journal_chart_click(
            SimpleNamespace(inaxes=window.journal_ax, xdata=0.0))
        assert window._journal_selected_day == today.isoformat()
        window._select_journal_period('week')
        assert window._journal_selected_day == today.isoformat()
        window._hide_scan_log()

    def test_journal_period_filter_combination(self, window):
        """Период и фильтр ВЭУ работают вместе."""
        self._reload(window)
        window._set_journal_filter('WTG1')
        window._select_journal_period('week')
        heights = [int(round(p.get_height())) for p in window.journal_ax.patches]
        assert heights[-1] == 3
        assert sum(heights) == 3
        summary = window.journal_summary_label.cget('text')
        assert 'За 7 дней' in summary
        assert 'WTG1' in summary
        assert '3 занесено' in summary
        assert window.journal_total_label.cget('text') == (
            'Всего в БД (WTG1): 3 записей')
        # Переключение фильтра не сбрасывает выбранный период
        window._set_journal_filter(None)
        assert window._journal_period == 'week'
        heights = [int(round(p.get_height())) for p in window.journal_ax.patches]
        assert heights[-1] == 5

    def test_journal_period_switch_uses_cache(self, window, monkeypatch):
        """Смена периода не делает новый запрос в БД."""
        self._reload(window)
        calls = []
        real = window.store.journal_stats

        def spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(window.store, 'journal_stats', spy)
        window._select_journal_period('week')
        window._select_journal_period('day')
        window._select_journal_period('month')
        assert calls == []

    def test_journal_card_hover_and_active_style(self, window):
        """Hover светлеет, активная карточка — акцентный фон и рамка."""
        import retrospective_window as rw

        window._toggle_scan_log()
        self._reload(window)
        week = window.card_week
        month = window.card_month
        # По умолчанию активен месяц
        assert month.cget('bg') == rw.JOURNAL_CARD_ACTIVE_BG
        assert month.cget('highlightbackground') == rw.JOURNAL_CARD_ACTIVE_BORDER
        assert week.cget('bg') == rw.JOURNAL_CARD_BG

        window._on_journal_card_enter('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_HOVER
        assert window._journal_card_labels['week'][0].cget('bg') == (
            rw.JOURNAL_CARD_HOVER)
        window._on_journal_card_leave('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_BG

        window._select_journal_period('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_ACTIVE_BG
        assert week.cget('highlightbackground') == rw.JOURNAL_CARD_ACTIVE_BORDER
        assert month.cget('bg') == rw.JOURNAL_CARD_BG
        assert month.cget('highlightbackground') == rw.TABLE_BORDER
        window._on_journal_card_enter('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_ACTIVE_HOVER
        window._on_journal_card_leave('week')
        assert week.cget('bg') == rw.JOURNAL_CARD_ACTIVE_BG
        window._hide_scan_log()

    def test_journal_auto_hide_on_focus_out(self, window, monkeypatch):
        """Уход фокуса в другое окно/приложение скрывает журнал."""
        window._toggle_scan_log()
        # Фокус внутри журнала — окно остаётся
        monkeypatch.setattr(
            window, '_journal_focused_widget', lambda: window.scan_log_text)
        window._check_journal_focus()
        assert window._scan_log_visible is True
        # Фокус в окне Retrospective — скрывается
        monkeypatch.setattr(
            window, '_journal_focused_widget', lambda: window.root)
        window._check_journal_focus()
        assert window._scan_log_visible is False
        # Повторно открыть и проверить уход фокуса в никуда
        window._toggle_scan_log()
        monkeypatch.setattr(window, '_journal_focused_widget', lambda: None)
        window._check_journal_focus()
        assert window._scan_log_visible is False
        assert window.scan_log_btn.cget('text') == 'Журнал'

    def test_journal_focus_out_schedules_check(self, window):
        """FocusOut ставит отложенную проверку, скрытие её отменяет."""
        window._toggle_scan_log()
        window._on_journal_focus_out()
        assert window._journal_focus_job is not None
        window._hide_scan_log()
        assert window._journal_focus_job is None
        # При скрытом журнале FocusOut ничего не планирует
        window._on_journal_focus_out()
        assert window._journal_focus_job is None

    def test_journal_auto_hide_on_root_click(self, window):
        """Клик по окну Retrospective скрывает журнал, кнопка — исключение."""
        window._toggle_scan_log()
        window._on_root_click_hide_journal(
            SimpleNamespace(widget=window.scan_log_btn))
        assert window._scan_log_visible is True
        window._on_root_click_hide_journal(
            SimpleNamespace(widget=window.root))
        assert window._scan_log_visible is False
        # Повторный вызов при скрытом журнале безопасен
        window._on_root_click_hide_journal(
            SimpleNamespace(widget=window.root))
        assert window._scan_log_visible is False

    def test_journal_close_cancels_focus_job(self, window):
        window._toggle_scan_log()
        window._on_journal_focus_out()
        assert window._journal_focus_job is not None
        window.close()
        assert window._journal_focus_job is None

    def test_journal_pill_scrollbars_scroll(self, window):
        """Пилюльные скроллбары реально листают лог и таблицу деталей."""
        window._toggle_scan_log()
        for i in range(60):
            window._append_scan_log(f'строка журнала {i}')
        window.scan_log_window.update()
        first, last = window.scan_log_scroll._range
        assert last - first < 1.0
        before = window.scan_log_text.yview()
        window.scan_log_scroll._scroll_by(-5)
        window.scan_log_window.update()
        after = window.scan_log_text.yview()
        assert after != before

        for i in range(30):
            window.details_tree.insert('', tk.END, values=(
                '10:00:00', 'WTG1', str(i), '2026-12-02 10:00:00', '—'))
        window.scan_log_window.update()
        first, last = window.details_scroll._range
        assert last - first < 1.0
        before = window.details_tree.yview()
        window.details_scroll._scroll_by(5)
        window.scan_log_window.update()
        assert window.details_tree.yview() != before
        window._hide_scan_log()


class TestJournalPollInterval:
    """Поле «Интервал, мин» и кнопка «Полный скан» в окне журнала."""

    def test_interval_controls_present(self, window):
        assert window.interval_entry is not None
        assert window.interval_btn.cget('text') == 'Применить'
        assert window.full_scan_btn.cget('text') == 'Полный скан'
        assert window.interval_var.get() == '30'
        assert window.interval_entry.bind('<Return>')
        assert 'мин' in window.interval_entry._tooltip.text
        assert 'папку' in window.full_scan_btn._tooltip.text

    def test_apply_poll_interval_valid_saves_and_logs(self, window,
                                                       settings_path):
        window._toggle_scan_log()
        window.interval_var.set('1')
        assert window._apply_poll_interval() is True
        assert window._scan_service.interval_seconds == 60.0
        assert window._scan_service.interval_minutes == 1
        assert load_monitor_poll_interval(settings_path) == 1
        log = window.scan_log_text.get('1.0', 'end')
        assert 'Интервал опроса: 1 мин' in log
        assert window.interval_var.get() == '1'
        window._hide_scan_log()

    def test_apply_poll_interval_invalid_rejected(self, window,
                                                  settings_path):
        window._toggle_scan_log()
        window.interval_var.set('0')
        assert window._apply_poll_interval() is False
        assert window._scan_service.interval_minutes == 30
        assert load_monitor_poll_interval(settings_path) is None
        window.interval_var.set('abc')
        assert window._apply_poll_interval() is False
        log = window.scan_log_text.get('1.0', 'end')
        assert '✗ Интервал опроса' in log
        assert 'от 1 до 1440' in log
        window._hide_scan_log()

    def test_full_scan_requires_path(self, window):
        window._check_full_scan()
        assert 'Сначала выберите путь' in window.scan_log_text.get(
            '1.0', 'end')
        assert window._scanning is False

    def test_full_scan_requests_full_check(self, window, tmp_path):
        calls = []
        window._scan_service.root_path = tmp_path
        window._scan_service.check_now = (
            lambda full=False: calls.append(full) or True)
        window._check_full_scan()
        assert calls == [True]
        assert window._scanning is True
        assert window.scan_status_label.cget('text') == 'проверка…'

    def test_status_tooltip_shows_interval(self, window, tmp_path):
        service = window._scan_service
        service.root_path = tmp_path
        service.last_check_at = datetime.now()
        service.next_check_at = datetime.now() + timedelta(seconds=60)
        window._scanning = False
        window._update_scan_status()
        assert 'интервал 30 мин' in window._scan_status_full()
