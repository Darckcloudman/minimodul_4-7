# -*- coding: utf-8 -*-
"""
Фоновая служба мониторинга KUBATRON – Monitor (без Tk).

``MonitorService`` раз в ``poll_interval_minutes`` (30 минут, из
``config/monitor.json``) сканирует папку архива сервера диагностики и
добавляет новые записи в SQLite. Служба используется окном Retrospective
(панель «Путь к архивным записям»); окно Monitor читает только БД.
Скан идёт в отдельном потоке-демоне и не блокирует интерфейс; события
передаются в UI через ``on_event``:

- ``('log', text)`` — строка системного журнала;
- ``('scan_started', {'root': ...})``;
- ``('scan_finished', ScanResult)``.

Настройка пути хранится в общем ``~/.kubatron_settings.json`` под ключом
``monitor_path`` (остальные ключи файла не затираются).

Дата запуска фиксируется при старте службы (``startup_date``): сканируются
файлы начиная с этой даты и далее по смене суток (``today`` вычисляется
заново при каждом скане).
"""

from __future__ import annotations

import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from ..store import Store
from .config import load_monitor_config, poll_interval_seconds
from .scanner import ScanResult, scan_and_import

SETTINGS_PATH = Path.home() / '.kubatron_settings.json'
SETTINGS_KEY = 'monitor_path'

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


def save_monitor_path(folder: Optional[Any],
                      path: Optional[Any] = None) -> bool:
    """Сохранить путь к архивным записям, не затирая прочие ключи JSON."""
    target = Path(path) if path is not None else SETTINGS_PATH
    try:
        data: Dict[str, Any] = {}
        if target.exists():
            try:
                loaded = json.loads(target.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        if folder:
            data[SETTINGS_KEY] = str(folder)
        else:
            data.pop(SETTINGS_KEY, None)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          encoding='utf-8')
        return True
    except Exception:
        return False


class MonitorService:
    """Фоновая служба: скан папки архива каждые 30 минут + «Проверить сейчас»."""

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
        self.interval_seconds = (
            float(interval_seconds) if interval_seconds is not None
            else poll_interval_seconds(self.config)
        )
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
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None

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
        self._wake.set()
        if self.root_path is not None:
            self.start()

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

    def check_now(self) -> bool:
        """Запросить внеочередную проверку прямо сейчас."""
        if self.root_path is None:
            self._emit('log', 'Путь к архивным записям не выбран')
            return False
        self._force = True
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
                self._scan_once()
                if self._stop.is_set():
                    break
                self.next_check_at = (datetime.now()
                                      + timedelta(seconds=self.interval_seconds))
                continue
            remaining = max(0.0, (self.next_check_at - datetime.now()).total_seconds())
            self._wake.wait(max(0.01, remaining))
            self._wake.clear()

    def _scan_once(self) -> None:
        if self._stop.is_set() or self.root_path is None:
            return
        with self._lock:
            self.busy = True
        self._emit('scan_started', {'root': str(self.root_path)})
        started = datetime.now()
        try:
            result = scan_and_import(
                self.root_path, self.store,
                start_date=self.startup_date, config=self.config,
                on_log=lambda text: self._emit('log', text),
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
    'load_monitor_path',
    'save_monitor_path',
    'MonitorService',
]
