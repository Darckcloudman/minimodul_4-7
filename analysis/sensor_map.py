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

# Семейства частот для чекбоксов на графике (порядок — как в панели)
FAMILY_ORDER = ['GMF1', 'GMF2', 'GMF3', 'BPFO', 'BPFI', 'ROTOR',
                'ELECTRICAL', 'SIDEBANDS', 'CARRIER']

FAMILY_LABELS = {
    'GMF1': 'GMF1',
    'GMF2': 'GMF2',
    'GMF3': 'GMF3',
    'BPFO': 'BPFO',
    'BPFI': 'BPFI',
    'ROTOR': '1X/2X',
    'ELECTRICAL': '50/100 Гц',
    'SIDEBANDS': '±GMF3',
    'CARRIER': 'Водила',
}

# Частоты при 1125 об/мин, Гц: (частота, подпись, основная линия, семейство).
# Основные линии подписываются всегда; боковые полосы рисуются без
# подписи, чтобы не перекрывать друг друга на широкой полосе.
_BASE_FREQS = {
    1: [
        (6.43, 'Водило 1', True, 'CARRIER'),
        (18.75, '1X HSS', True, 'ROTOR'),
        (37.5, '2X HSS', True, 'ROTOR'),
        (56.25, '3X HSS', True, 'ROTOR'),
    ],
    2: [
        (6.43, 'Водило 1', True, 'CARRIER'),
        (18.75, '1X HSS', True, 'ROTOR'),
        (37.5, '2X HSS', True, 'ROTOR'),
        (182.6, 'BPFO Sun1', True, 'BPFO'),
        (438.0, 'BPFI Sun1', True, 'BPFI'),
        (900.0, 'GMF1', True, 'GMF1'),
    ],
    3: [
        (6.43, 'Водило 1', True, 'CARRIER'),
        (18.75, '1X HSS', True, 'ROTOR'),
        (37.3, 'BPFO INT', True, 'BPFO'),
        (45.4, 'BPFI INT', True, 'BPFI'),
        (744.8, 'GMF2', True, 'GMF2'),
    ],
    4: [
        (5.91, 'Водило 2', True, 'CARRIER'),
        (18.75, '1X HSS', True, 'ROTOR'),
        (130.6, 'BPFO HSS', True, 'BPFO'),
        (206.9, 'BPFI HSS', True, 'BPFI'),
        (525.0, '-1X', False, 'SIDEBANDS'),
        (537.84, '-P2', False, 'SIDEBANDS'),
        (543.75, 'GMF3', True, 'GMF3'),
        (549.66, '+P2', False, 'SIDEBANDS'),
        (562.5, '+1X', False, 'SIDEBANDS'),
    ],
    5: [
        (18.75, '1X HSS', True, 'ROTOR'),
        (130.6, 'BPFO HSS', True, 'BPFO'),
        (206.9, 'BPFI HSS', True, 'BPFI'),
        (543.75, 'GMF3', True, 'GMF3'),
        (1087.5, '2xGMF3', True, 'GMF3'),
        (1631.25, '3xGMF3', True, 'GMF3'),
    ],
    6: [
        (18.75, '1X HSS', True, 'ROTOR'),
        (37.5, '2X HSS', True, 'ROTOR'),
        (50.0, '50 Hz', True, 'ELECTRICAL'),
        (100.0, '100 Hz', True, 'ELECTRICAL'),
    ],
    7: [
        (18.75, '1X HSS', True, 'ROTOR'),
        (37.5, '2X HSS', True, 'ROTOR'),
        (50.0, '50 Hz', True, 'ELECTRICAL'),
        (100.0, '100 Hz', True, 'ELECTRICAL'),
        (130.6, 'BPFO HSS', True, 'BPFO'),
        (206.9, 'BPFI HSS', True, 'BPFI'),
    ],
    8: [
        (18.75, '1X HSS', True, 'ROTOR'),
        (37.5, '2X HSS', True, 'ROTOR'),
        (50.0, '50 Hz', True, 'ELECTRICAL'),
        (100.0, '100 Hz', True, 'ELECTRICAL'),
        (130.6, 'BPFO HSS', True, 'BPFO'),
        (206.9, 'BPFI HSS', True, 'BPFI'),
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

    Возвращает список словарей: freq, label, main, family, color.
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
        {'freq': f * k, 'label': name, 'main': main, 'family': family,
         'color': color}
        for f, name, main, family in _BASE_FREQS.get(int(sensor_id), [])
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
