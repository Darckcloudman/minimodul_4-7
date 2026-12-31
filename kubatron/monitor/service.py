# -*- coding: utf-8 -*-
"""
Фоновая служба мониторинга KUBATRON – Monitor (без Tk).

``MonitorService`` раз в ``poll_interval_minutes`` (по умолчанию 30 минут,
из ``config/monitor.json``; пользователь может изменить интервал в журнале
Retrospective — тогда он хранится в настройках) сканирует папку архива
сервера диагностики и добавляет новые записи в SQLite. Служба используется
окном Retrospective (панель «Путь к архивным записям»); окно Monitor читает
только БД. Скан идёт в отдельном потоке-демоне и не блокирует интерфейс;
события передаются в UI через ``on_event``:

- ``('log', text)`` — строка системного журнала;
- ``('scan_started', {'root': ...})``;
- ``('scan_finished', ScanResult)``.

Настройка пути хранится в общем ``~/.kubatron_settings.json`` под ключом
``monitor_path``, пользовательский интервал — под ключом
``monitor_poll_interval_minutes`` (остальные ключи файла не затираются).

Дата запуска фиксируется при старте службы (``startup_date``): сканируются
файлы начиная с этой даты и далее по смене суток (``today`` вычисляется
заново при каждом скане).

Режим мониторинга по свежести: каждый цикл передаёт в сканер порог
``newer_than`` — при первом скане это окно догона ``lookback_minutes`` от
текущего момента (файлы, появившиеся пока приложение было закрыто), далее
время прошлой проверки минус запас. Файл, появившийся после порога,
импортируется независимо от даты записи. ``check_now(full=True)`` —
полный скан: обход всей папки без фильтра дат (кнопка «Полный скан»).
"""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from ..store import Store
from .config import (
    load_monitor_config,
    lookback_seconds,
    poll_interval_seconds,
    settle_seconds,
    validate_poll_interval,
)
from .scanner import ScanResult, scan_and_import

SETTINGS_PATH = Path.home() / '.kubatron_settings.json'
SETTINGS_KEY = 'monitor_path'
SETTINGS_POLL_KEY = 'monitor_poll_interval_minutes'

EventCallback = Callable[[str, Any], None]


def load_monitor_path(path: Optional[Any] = None) -> Optional[str]:
    """Прочитать сохранённый путь к архивным записям из JSON настроек."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        data = json.loads(target.read_text(encoding='utf-8'))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    value = data.get(SETTINGS_KEY)
    if not value:
        return None
    return str(value)


def _load_settings(path: Optional[Any] = None) -> Dict[str, Any]:
    """Прочитать JSON настроек (пустой словарь при любой ошибке)."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        loaded = json.loads(target.read_text(encoding='utf-8'))
    except Exception:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _update_settings(path: Optional[Any], key: str, value: Any) -> bool:
    """Записать/удалить ключ настроек, не затирая остальные ключи JSON."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        data = _load_settings(target)
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding='utf-8')
        return True
    except Exception:
        return False


def save_monitor_path(folder: Optional[Any],
                      path: Optional[Any] = None) -> bool:
    """Сохранить путь к архивным записям, не затирая прочие ключи JSON."""
    return _update_settings(path, SETTINGS_KEY, str(folder) if folder else None)


def load_monitor_poll_interval(path: Optional[Any] = None) -> Optional[int]:
    """Пользовательский интервал опроса (минуты) из настроек или ``None``."""
    value = _load_settings(path).get(SETTINGS_POLL_KEY)
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def save_monitor_poll_interval(minutes: Optional[Any],
                               path: Optional[Any] = None) -> bool:
    """Сохранить пользовательский интервал опроса (``None`` — сбросить)."""
    if minutes is None:
        return _update_settings(path, SETTINGS_POLL_KEY, None)
    return _update_settings(path, SETTINGS_POLL_KEY, int(minutes))


class MonitorService:
    """Фоновая служба: скан папки архива по интервалу + «Проверить сейчас»."""

    def __init__(
        self,
        db_path: Optional[Any] = None,
        settings_path: Optional[Any] = None,
        *,
        interval_seconds: Optional[float] = None,
        config: Optional[Dict[str, Any]] = None,
        on_event: Optional[EventCallback] = None,
    ):
        self.store = Store(db_path)
        self.settings_path = (Path(settings_path) if settings_path is not None
                              else SETTINGS_PATH)
        self.config = config if config is not None else load_monitor_config()
        # Приоритет интервала: явный аргумент → пользовательская настройка
        # → config/monitor.json.
        self._explicit_interval = interval_seconds is not None
        if interval_seconds is not None:
            self.interval_seconds = float(interval_seconds)
        else:
            override = load_monitor_poll_interval(self.settings_path)
            valid = validate_poll_interval(override, self.config)
            if valid is not None:
                self.interval_seconds = float(valid) * 60.0
            else:
                self.interval_seconds = poll_interval_seconds(self.config)
        self.on_event = on_event
        self.root_path: Optional[Path] = None
        saved = load_monitor_path(self.settings_path)
        if saved:
            self.root_path = Path(saved)
        self.startup_date: date = date.today()
        self.last_check_at: Optional[datetime] = None
        self.next_check_at: Optional[datetime] = None
        self.last_result: Optional[ScanResult] = None
        self.busy = False
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._force = False
        self._force_full = False
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None

    @property
    def interval_minutes(self) -> int:
        """Интервал опроса в минутах (для отображения в журнале)."""
        return max(1, int(round(self.interval_seconds / 60.0)))

    # ------------------------------------------------------------------
    # Управление
    # ------------------------------------------------------------------
    def set_db_path(self, db_path: Optional[Any]) -> None:
        """Переключить БД службы: новый ``Store`` вместо прежнего.

        Скан не запускается — следующий импорт (по таймеру или
        «Обновить БД») пойдёт уже в новую базу.
        """
        old = self.store
        self.store = Store(db_path)
        try:
            old.close()
        except Exception:
            pass

    def set_root(self, folder: Optional[Any]) -> None:
        """Задать папку архива, сохранить в настройках и запустить скан."""
        self.root_path = Path(folder) if folder else None
        save_monitor_path(self.root_path, self.settings_path)
        self.startup_date = date.today()
        self.last_check_at = None
        self.next_check_at = None
        self.last_result = None
        self._force = True
        self._force_full = False
        self._wake.set()
        if self.root_path is not None:
            self.start()

    def set_interval(self, minutes: Any) -> bool:
        """Изменить интервал опроса (минуты): валидация, сохранение, пересчёт.

        Допустимое значение — целое в границах ``min_poll_interval_minutes`` …
        ``max_poll_interval_minutes`` из ``config/monitor.json``. Значение
        сохраняется в ``~/.kubatron_settings.json`` и переживает перезапуск.
        Обратный отсчёт до следующей проверки пересчитывается от текущего
        момента; если служба ещё не запущена, а папка выбрана — запускается.
        """
        valid = validate_poll_interval(minutes, self.config)
        if valid is None:
            return False
        self.interval_seconds = float(valid) * 60.0
        save_monitor_poll_interval(valid, self.settings_path)
        if self.next_check_at is not None:
            self.next_check_at = (datetime.now()
                                  + timedelta(seconds=self.interval_seconds))
        self._wake.set()
        if self.root_path is not None:
            self.start()
        return True

    def start(self) -> None:
        """Запустить фоновый поток (идемпотентно)."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run, name='kubatron-monitor', daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Остановить фоновый поток (ожидание завершения до 2 с)."""
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None

    def check_now(self, full: bool = False) -> bool:
        """Запросить внеочередную проверку прямо сейчас.

        ``full=True`` — полный скан: обход всей папки без фильтра дат
        (импортируются все записи, которых ещё нет в БД).
        """
        if self.root_path is None:
            self._emit('log', 'Путь к архивным записям не выбран')
            return False
        self._force = True
        if full:
            self._force_full = True
        self._wake.set()
        self.start()
        return True

    # ------------------------------------------------------------------
    # Фоновый цикл
    # ------------------------------------------------------------------
    def _emit(self, kind: str, payload: Any) -> None:
        if self.on_event is None:
            return
        try:
            self.on_event(kind, payload)
        except Exception:
            pass

    def _run(self) -> None:
        while not self._stop.is_set():
            if self.root_path is None:
                self._wake.wait(0.5)
                self._wake.clear()
                continue
            now = datetime.now()
            due = (self._force or self.next_check_at is None
                   or now >= self.next_check_at)
            if due:
                self._force = False
                full = self._force_full
                self._force_full = False
                self._scan_once(full=full)
                if self._stop.is_set():
                    break
                self.next_check_at = (datetime.now()
                                      + timedelta(seconds=self.interval_seconds))
                continue
            remaining = max(0.0, (self.next_check_at - datetime.now()).total_seconds())
            self._wake.wait(max(0.01, remaining))
            self._wake.clear()

    def _newer_than(self, now: datetime) -> datetime:
        """Порог свежести файлов для очередного цикла мониторинга.

        Первый скан после выбора папки/запуска — окно догона
        ``lookback_minutes`` (файлы, появившиеся пока приложение было
        закрыто). Далее — время прошлой проверки минус запас (не меньше
        60 с и не меньше двух ``settle_seconds``), чтобы файл, скопированный
        во время скана, не потерялся.
        """
        if self.last_check_at is None:
            return now - timedelta(seconds=lookback_seconds(self.config))
        margin = timedelta(
            seconds=max(60.0, 2.0 * settle_seconds(self.config)))
        return self.last_check_at - margin

    def _scan_once(self, full: bool = False) -> None:
        if self._stop.is_set() or self.root_path is None:
            return
        with self._lock:
            self.busy = True
        started = datetime.now()
        if full:
            self._emit('log', f'Полный скан папки: {self.root_path}')
        else:
            self._emit('log', f'Проверка папки: {self.root_path}')
        self._emit('scan_started', {'root': str(self.root_path), 'full': full})
        try:
            result = scan_and_import(
                self.root_path, self.store,
                start_date=self.startup_date, config=self.config,
                on_log=lambda text: self._emit('log', text),
                newer_than=None if full else self._newer_than(started),
                settle_seconds=settle_seconds(self.config),
                include_old=full,
                now=started,
            )
        except Exception as exc:  # noqa: BLE001 - сбой скана не должен ронять поток
            result = ScanResult(
                root=str(self.root_path), started_at=started,
                finished_at=datetime.now(), startup_date=self.startup_date,
            )
            message = f'Сбой сканирования: {exc}'
            result.errors.append(message)
            result.log.append(message)
            self._emit('log', f'✗ {message}')
        self.last_check_at = datetime.now()
        self.last_result = result
        try:
            # История сканов для журнала: сбой записи не должен ломать скан
            self.store.record_scan_run(result)
        except Exception:
            pass
        self.busy = False
        self._emit('scan_finished', result)


__all__ = [
    'SETTINGS_PATH',
    'SETTINGS_KEY',
    'SETTINGS_POLL_KEY',
    'load_monitor_path',
    'save_monitor_path',
    'load_monitor_poll_interval',
    'save_monitor_poll_interval',
    'MonitorService',
]
