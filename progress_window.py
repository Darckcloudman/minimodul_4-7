# -*- coding: utf-8 -*-
"""
KUBATRON — окно прогресса фонового разбора архивов.

``ParseProgressWindow`` — отдельное окно ``tk.Toplevel``:
- ``ttk.Progressbar`` (0…100 %) и счётчик «N из M (P%)»;
- кнопка «Отмена» (вызывает ``on_cancel``);
- журнал ``tk.Text``: ✓ разобран, RWD → контейнер, ✗ ошибка,
  SQLite: +1 запись / дубль.

Фоновый поток не обращается к Tk напрямую: события кладутся в
``queue.Queue``, а главный поток забирает их в ``_poll_parsing`` и
передаёт в окно (``log`` / ``update_progress``).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Optional

BG = '#2B2B2B'
PANEL_BG = '#1E1E1E'
FG = '#E0E0E0'

# Цвета строк журнала: тег -> цвет текста
LOG_COLORS = {
    'ok': '#A5D6A7',
    'rwd': '#90CAF9',
    'error': '#EF9A9A',
    'sqlite': '#FFE082',
    'info': FG,
}


def detect_log_tag(message: str) -> str:
    """Определить тег строки журнала по её началу."""
    text = str(message or '').lstrip()
    if text.startswith('✓'):
        return 'ok'
    if text.startswith('RWD'):
        return 'rwd'
    if text.startswith('✗'):
        return 'error'
    if text.startswith('SQLite'):
        return 'sqlite'
    return 'info'


class ParseProgressWindow:
    """Окно прогресса разбора архивов (Toplevel поверх главного окна)."""

    def __init__(self, master: tk.Misc, title: str = 'KUBATRON — загрузка архивов',
                 on_cancel: Optional[Callable[[], None]] = None):
        self.master = master
        self.on_cancel = on_cancel
        self.total = 0
        self.done = 0
        self._cancelled = False
        self._closed = False

        self.top = tk.Toplevel(master)
        self.top.title(title)
        self.top.configure(bg=BG)
        self.top.geometry('640x420')
        self.top.minsize(480, 320)
        try:
            self.top.transient(master)
        except tk.TclError:
            pass
        self.top.protocol('WM_DELETE_WINDOW', self._on_close)

        self.status_var = tk.StringVar(master=self.top,
                                       value='Загрузка архивов: 0 из 0')
        self.count_var = tk.StringVar(master=self.top, value='0 из 0 (0%)')
        self._percent_var = tk.DoubleVar(master=self.top, value=0.0)

        header = tk.Frame(self.top, bg=BG)
        header.pack(fill=tk.X, padx=12, pady=(12, 4))
        tk.Label(header, textvariable=self.status_var, bg=BG, fg=FG,
                 font=('Segoe UI', 10, 'bold'), anchor='w').pack(side=tk.LEFT)
        tk.Label(header, textvariable=self.count_var, bg=BG, fg='#90CAF9',
                 font=('Consolas', 10, 'bold'), anchor='e').pack(side=tk.RIGHT)

        bar_row = tk.Frame(self.top, bg=BG)
        bar_row.pack(fill=tk.X, padx=12, pady=(0, 8))
        self.progress = ttk.Progressbar(
            bar_row, orient=tk.HORIZONTAL, mode='determinate',
            maximum=100.0, variable=self._percent_var,
        )
        self.progress.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.cancel_btn = tk.Button(
            bar_row, text='Отмена', command=self._cancel,
            bg='#F44336', fg='white', activebackground='#C62828',
            activeforeground='white', font=('Segoe UI', 9, 'bold'),
            relief=tk.FLAT, padx=14, pady=2,
        )
        self.cancel_btn.pack(side=tk.RIGHT, padx=(8, 0))

        tk.Label(self.top, text='Журнал разбора:', bg=BG, fg='#B0BEC5',
                 font=('Segoe UI', 9), anchor='w').pack(
            fill=tk.X, padx=12, pady=(0, 2))

        log_frame = tk.Frame(self.top, bg=BG)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))
        self.log_text = tk.Text(
            log_frame, bg=PANEL_BG, fg=FG, insertbackground=FG,
            font=('Consolas', 9), wrap='word', state='disabled',
            relief=tk.FLAT, highlightthickness=0, padx=6, pady=6,
        )
        log_scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL,
                                   command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        for tag, color in LOG_COLORS.items():
            self.log_text.tag_configure(tag, foreground=color)

    # ------------------------------------------------------------------
    # Состояние
    # ------------------------------------------------------------------
    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def set_total(self, total: int) -> None:
        """Задать общее число архивов и сбросить счётчик."""
        self.total = max(0, int(total))
        self.done = 0
        self._percent_var.set(0.0)
        self.count_var.set(f'0 из {self.total} (0%)')
        self.status_var.set(f'Загрузка архивов: 0 из {self.total}')

    def update_progress(self, done: int, total: int) -> None:
        """Обновить полосу и счётчик «N из M (P%)»."""
        total = max(1, int(total))
        done = max(0, min(int(done), total))
        self.done = done
        self.total = total
        fraction = done / total
        self._percent_var.set(fraction * 100.0)
        self.count_var.set(f'{done} из {total} ({int(fraction * 100)}%)')
        if not self._cancelled:
            self.status_var.set(f'Загрузка архивов: {done} из {total}')

    def log(self, message: str, tag: Optional[str] = None) -> None:
        """Добавить строку в журнал (тег — ok/rwd/error/sqlite/info)."""
        if self._closed:
            return
        text = str(message)
        tag = tag or detect_log_tag(text)
        if tag not in LOG_COLORS:
            tag = 'info'
        self.log_text.configure(state='normal')
        self.log_text.insert(tk.END, text + '\n', (tag,))
        self.log_text.see(tk.END)
        self.log_text.configure(state='disabled')

    def log_lines(self) -> list:
        """Содержимое журнала списком строк (для тестов/диагностики)."""
        if self._closed:
            return []
        content = self.log_text.get('1.0', tk.END)
        return [line for line in content.splitlines() if line]

    def mark_cancelled(self) -> None:
        """Показать, что разбор отменяется."""
        if self._closed:
            return
        self._cancelled = True
        self.status_var.set('Загрузка архивов: отмена...')
        try:
            self.cancel_btn.configure(state='disabled')
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Закрытие
    # ------------------------------------------------------------------
    def _cancel(self) -> None:
        if self._cancelled:
            return
        self.mark_cancelled()
        if callable(self.on_cancel):
            try:
                self.on_cancel()
            except Exception:
                pass

    def _on_close(self) -> None:
        """Закрытие окна крестиком трактуется как отмена разбора."""
        self._cancel()
        self.close()

    def close(self) -> None:
        """Закрыть окно (идемпотентно)."""
        if self._closed:
            return
        self._closed = True
        try:
            self.top.destroy()
        except tk.TclError:
            pass


__all__ = [
    'BG',
    'PANEL_BG',
    'FG',
    'LOG_COLORS',
    'detect_log_tag',
    'ParseProgressWindow',
]
