# -*- coding: utf-8 -*-
"""Единый стиль кнопок KUBATRON: hover-подсветка и эффект нажатия.

Эталон — кнопки окна «Настройка подключения БД» (``db_dialog._flat_button``):
плоская кнопка без рамки и скруглений, при наведении фон светлеет, при
нажатии — темнеет, при отпускании возвращается hover/базовый цвет.
Размеры, тексты и базовые цвета кнопок окон не меняются.

Модуль даёт:
- ``lighten`` / ``darken`` — осветлить/затемнить ``#RRGGBB``;
- ``style_flat_button`` — применить hover/press к ``tk.Button``;
- ``set_button_base`` — сменить базовый цвет кнопки (шестерёнка, фильтр
  журнала), пересчитав hover/press;
- ``FlatButton`` — подкласс ``matplotlib.widgets.Button`` (у него уже есть
  hover) с press-эффектом: фон темнеет на время нажатия.
"""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Dict, Optional

from matplotlib import colors as mcolors
from matplotlib.widgets import Button as _MplButton


def _parse_color(color: str):
    """``#RRGGBB`` / ``#RGB`` → (r, g, b) как int."""
    text = str(color).strip().lstrip('#')
    if len(text) == 3:
        text = ''.join(ch * 2 for ch in text)
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _clamp(amount: float) -> float:
    return max(0.0, min(1.0, float(amount)))


def lighten(color: str, amount: float = 0.15) -> str:
    """Смешать цвет с белым: ``amount=0`` — исходный, ``1`` — белый."""
    r, g, b = _parse_color(color)
    k = _clamp(amount)
    r = int(round(r + (255 - r) * k))
    g = int(round(g + (255 - g) * k))
    b = int(round(b + (255 - b) * k))
    return f'#{r:02X}{g:02X}{b:02X}'


def darken(color: str, amount: float = 0.18) -> str:
    """Смешать цвет с чёрным: ``amount=0`` — исходный, ``1`` — чёрный."""
    r, g, b = _parse_color(color)
    k = 1.0 - _clamp(amount)
    r = int(round(r * k))
    g = int(round(g * k))
    b = int(round(b * k))
    return f'#{r:02X}{g:02X}{b:02X}'


def _is_disabled(btn: tk.Misc) -> bool:
    try:
        return str(btn.cget('state')) == tk.DISABLED
    except tk.TclError:
        return True


def _pointer_inside(btn: tk.Misc) -> bool:
    """Курсор мыши сейчас над кнопкой (для отображённых окон)."""
    try:
        if not btn.winfo_ismapped():
            return False
        return (btn.winfo_containing(btn.winfo_pointerx(),
                                     btn.winfo_pointery()) is btn)
    except tk.TclError:
        return False


def style_flat_button(btn: tk.Button, hover: Optional[str] = None,
                      active: Optional[str] = None) -> tk.Button:
    """Применить к ``tk.Button`` hover-подсветку и эффект нажатия.

    ``hover`` — фон при наведении (по умолчанию светлее базового),
    ``active`` — фон при нажатии (по умолчанию темнее базового).
    Базовый цвет берётся из текущего ``bg`` кнопки; размеры, текст, шрифт
    и команда не меняются. Недоступная кнопка (``state='disabled'``) на
    hover/press не реагирует.
    """
    base = btn.cget('bg')
    hover_color = hover or lighten(base)
    active_color = active or darken(base)
    fg = btn.cget('fg')
    btn.configure(relief=tk.FLAT, bd=0, highlightthickness=0,
                  cursor='hand2', activebackground=active_color,
                  activeforeground=fg)
    btn._base_bg = base                # type: ignore[attr-defined]
    btn._hover_bg = hover_color        # type: ignore[attr-defined]
    btn._active_bg = active_color      # type: ignore[attr-defined]
    btn._flat_pressed = False          # type: ignore[attr-defined]

    def _enter(_event: Any = None) -> None:
        if _is_disabled(btn):
            return
        try:
            bg = btn._active_bg if btn._flat_pressed else btn._hover_bg  # type: ignore[attr-defined]
            btn.configure(bg=bg)
        except tk.TclError:
            pass

    def _leave(_event: Any = None) -> None:
        if _is_disabled(btn):
            return
        try:
            btn.configure(bg=btn._base_bg)  # type: ignore[attr-defined]
        except tk.TclError:
            pass

    def _press(_event: Any = None) -> None:
        if _is_disabled(btn):
            return
        btn._flat_pressed = True       # type: ignore[attr-defined]
        try:
            btn.configure(bg=btn._active_bg)  # type: ignore[attr-defined]
        except tk.TclError:
            pass

    def _release(event: Any = None) -> None:
        if _is_disabled(btn):
            btn._flat_pressed = False  # type: ignore[attr-defined]
            return
        btn._flat_pressed = False      # type: ignore[attr-defined]
        inside = True
        if event is not None and hasattr(event, 'x') and hasattr(event, 'y'):
            try:
                inside = (0 <= event.x < max(1, btn.winfo_width())
                          and 0 <= event.y < max(1, btn.winfo_height()))
            except tk.TclError:
                inside = False
        try:
            bg = btn._hover_bg if inside else btn._base_bg  # type: ignore[attr-defined]
            btn.configure(bg=bg)
        except tk.TclError:
            pass

    btn.bind('<Enter>', _enter, add='+')
    btn.bind('<Leave>', _leave, add='+')
    btn.bind('<ButtonPress-1>', _press, add='+')
    btn.bind('<ButtonRelease-1>', _release, add='+')
    btn._flat_handlers: Dict[str, Callable[..., None]] = {  # type: ignore[attr-defined]
        'enter': _enter, 'leave': _leave, 'press': _press,
        'release': _release,
    }
    btn._flat_style = True             # type: ignore[attr-defined]
    return btn


def set_button_base(btn: tk.Button, color: str,
                    hover: Optional[str] = None,
                    active: Optional[str] = None) -> tk.Button:
    """Сменить базовый цвет стилизованной кнопки и пересчитать hover/press.

    Нужна для кнопок, чей цвет меняется программно (шестерёнка БД,
    фильтр «Все ВЭУ»/«WTG…»): обычный ``configure(bg=...)`` оставил бы
    старые ``_hover_bg``/``_active_bg``, и hover возвращал бы прошлый фон.
    """
    btn._base_bg = color               # type: ignore[attr-defined]
    btn._hover_bg = hover or lighten(color)      # type: ignore[attr-defined]
    btn._active_bg = active or darken(color)     # type: ignore[attr-defined]
    bg = color
    try:
        if not _is_disabled(btn) and _pointer_inside(btn):
            bg = btn._hover_bg         # type: ignore[attr-defined]
        btn.configure(bg=bg, activebackground=btn._active_bg)  # type: ignore[attr-defined]
    except tk.TclError:
        pass
    return btn


class FlatButton(_MplButton):
    """Кнопка matplotlib с press-эффектом (фон темнеет на время клика).

    Наследует ``matplotlib.widgets.Button`` (hover там уже есть) и
    добавляет состояние нажатия: при ``button_press_event`` внутри кнопки
    фон темнеет (``darken(color)``), при отпускании возвращается hover
    (если курсор внутри) или базовый цвет. Недоступная кнопка
    (``eventson=False``) press-эффект не показывает. Смена фона рисуется
    синхронно (blit области кнопки или полная перерисовка холста), а не
    через ``draw_idle``: при обычном клике press и release приходят подряд,
    и отложенная на idle перерисовка показала бы уже hover-цвет.
    """

    def __init__(self, ax: Any, label: str, image: Any = None,
                 color: str = '0.85', hovercolor: str = '0.95', *,
                 useblit: bool = True):
        super().__init__(ax, label, image=image, color=color,
                         hovercolor=hovercolor, useblit=useblit)
        self._pressed = False

    def _pressed_color(self) -> str:
        return darken(self.color)

    def _set_facecolor(self, color: str) -> None:
        """Сменить фон кнопки и сразу перерисовать (без откладывания на idle).

        ``draw_idle`` планирует перерисовку на простой Tk: при обычном клике
        press и release приходят подряд, idle-задача выполняется уже после
        отпускания — и тёмный «нажатый» фон пользователь не видит. Поэтому
        цвет рисуется синхронно: blit области кнопки (если бэкенд умеет)
        или полная перерисовка холста.
        """
        if mcolors.same_color(color, self.ax.get_facecolor()):
            return
        self.ax.set_facecolor(color)
        if not self.drawon:
            return
        if self._useblit:
            self.ax.draw_artist(self.ax)
            self.canvas.blit(self.ax.bbox)
        else:
            self.canvas.draw()

    def _click(self, event: Any) -> None:
        if (not self.eventson or self.ignore(event)
                or not self.ax.contains(event)[0]):
            return
        self._pressed = True
        self._set_facecolor(self._pressed_color())
        super()._click(event)

    def _release(self, event: Any) -> None:
        was_pressed = self._pressed
        super()._release(event)
        if not was_pressed:
            return
        self._pressed = False
        inside = (not self.ignore(event)) and self.ax.contains(event)[0]
        self._set_facecolor(self.hovercolor if inside else self.color)

    def _motion(self, event: Any) -> None:
        if not self._pressed:
            super()._motion(event)
            return
        inside = (not self.ignore(event)) and self.ax.contains(event)[0]
        self._set_facecolor(self._pressed_color() if inside else self.color)


__all__ = [
    'FlatButton',
    'darken',
    'lighten',
    'set_button_base',
    'style_flat_button',
]
