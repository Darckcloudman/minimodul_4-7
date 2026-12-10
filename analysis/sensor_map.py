# -*- coding: utf-8 -*-
"""Карта «датчик SG3.X -> характерные частоты».

Кинематика редуктора gBOX3.3 (Siemens Gamesa SG3.X) привязана к HSS:
1125 об/мин = 18.75 Гц. Все частоты пересчитываются от RPM записи:
K = rpm / 1125, поэтому константы в спектре не используются.

Датчики: 1-3 — главный вал и планетарные ступени, 4-5 — быстроходный
вал (выход редуктора), 6-8 — генератор.
"""

# Опорный режим кинематики SG3.X
SG3X_BASE_RPM = 1125.0

# Группы датчиков: цвет линий на спектре и подпись группы
SENSOR_GROUPS = {
    1: 'main', 2: 'main', 3: 'main',
    4: 'hss', 5: 'hss',
    6: 'gen', 7: 'gen', 8: 'gen',
}

GROUP_COLORS = {'main': '#7B1FA2', 'hss': '#00897B', 'gen': '#EF6C00'}

GROUP_NAMES = {
    'main': 'главный вал / планетарные ступени',
    'hss': 'быстроходный вал',
    'gen': 'генератор',
}

# Датчики, для которых ведётся контроль ВЧ-полосы 5-10 кГц (подшипники)
HF_SENSORS = (4, 7, 8)

# Геометрия подшипника HSS по данным SG3.X: 18 роликов, D=310, d=70.
# При 1125 об/мин даёт BPFO = 130.6 Гц, BPFI = 206.9 Гц.
HSS_BEARING = {'n': 18, 'd': 70.0, 'D': 310.0}

# Частоты при 1125 об/мин, Гц: (частота, подпись, основная линия).
# Основные линии подписываются всегда; боковые полосы рисуются без
# подписи, чтобы не перекрывать друг друга на широкой полосе.
_BASE_FREQS = {
    1: [
        (6.43, 'Водило 1', True),
        (18.75, '1X HSS', True),
        (37.5, '2X HSS', True),
        (56.25, '3X HSS', True),
    ],
    2: [
        (6.43, 'Водило 1', True),
        (18.75, '1X HSS', True),
        (37.5, '2X HSS', True),
        (182.6, 'BPFO Sun1', True),
        (438.0, 'BPFI Sun1', True),
        (900.0, 'GMF1', True),
    ],
    3: [
        (6.43, 'Водило 1', True),
        (18.75, '1X HSS', True),
        (37.3, 'BPFO INT', True),
        (45.4, 'BPFI INT', True),
        (744.8, 'GMF2', True),
    ],
    4: [
        (5.91, 'Водило 2', True),
        (18.75, '1X HSS', True),
        (130.6, 'BPFO HSS', True),
        (206.9, 'BPFI HSS', True),
        (525.0, '-1X', False),
        (537.84, '-P2', False),
        (543.75, 'GMF3', True),
        (549.66, '+P2', False),
        (562.5, '+1X', False),
    ],
    5: [
        (18.75, '1X HSS', True),
        (130.6, 'BPFO HSS', True),
        (206.9, 'BPFI HSS', True),
        (543.75, 'GMF3', True),
        (1087.5, '2xGMF3', True),
        (1631.25, '3xGMF3', True),
    ],
    6: [
        (18.75, '1X HSS', True),
        (37.5, '2X HSS', True),
        (50.0, '50 Hz', True),
        (100.0, '100 Hz', True),
    ],
    7: [
        (18.75, '1X HSS', True),
        (37.5, '2X HSS', True),
        (50.0, '50 Hz', True),
        (100.0, '100 Hz', True),
        (130.6, 'BPFO HSS', True),
        (206.9, 'BPFI HSS', True),
    ],
    8: [
        (18.75, '1X HSS', True),
        (37.5, '2X HSS', True),
        (50.0, '50 Hz', True),
        (100.0, '100 Hz', True),
        (130.6, 'BPFO HSS', True),
        (206.9, 'BPFI HSS', True),
    ],
}


def sensor_group(sensor_id):
    """Группа датчика: 'main' | 'hss' | 'gen'."""
    return SENSOR_GROUPS.get(int(sensor_id), 'main')


def sensor_color(sensor_id):
    """Цвет линий характерных частот для датчика."""
    return GROUP_COLORS[sensor_group(sensor_id)]


def sensor_frequencies(sensor_id, rpm):
    """Характерные частоты датчика, пересчитанные от RPM записи.

    Возвращает список словарей: freq, label, main, color.
    Пустой список, если для датчика карта не задана.
    """
    try:
        rpm = float(rpm)
    except (TypeError, ValueError):
        rpm = 0.0
    if rpm <= 0:
        rpm = SG3X_BASE_RPM
    k = rpm / SG3X_BASE_RPM
    color = sensor_color(sensor_id)
    return [
        {'freq': f * k, 'label': name, 'main': main, 'color': color}
        for f, name, main in _BASE_FREQS.get(int(sensor_id), [])
    ]


def hss_bearing_freqs(rpm):
    """BPFO/BPFI подшипника HSS (18 роликов, D=310, d=70) от RPM."""
    try:
        rpm = float(rpm)
    except (TypeError, ValueError):
        rpm = 0.0
    if rpm <= 0:
        rpm = SG3X_BASE_RPM
    fr = rpm / 60.0
    n = HSS_BEARING['n']
    ratio = HSS_BEARING['d'] / HSS_BEARING['D']
    return {
        'BPFO': n / 2.0 * fr * (1 - ratio),
        'BPFI': n / 2.0 * fr * (1 + ratio),
    }
