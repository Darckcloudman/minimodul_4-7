# -*- coding: utf-8 -*-
"""Привязка пиков к узлам, поиск сигнатур, прогноз развития.

Физика — см. docs/DIAGNOSTICS.md и docs/KUBATRON_CORE.md (M2):
i = 106.404, GMF3 = 29 * f_HSS, подшипники HSS 32038 / 32238.
"""

import numpy as np

from .sensor_map import HF_SENSORS, hss_bearing_freqs

# Передаточное число редуктора gBOX3.3 (50 Гц) — подтверждено
RATIO = 106.404
# Число зубьев 3-й ступени — подтверждено по вибрации
Z_GMF3 = 29

# Геометрия подшипников. nominal — из мануала SGRE; approximate — оценка,
# требует сверки с чертежом (открытый вопрос №3 в промте).
BEARINGS = {
    '32038': {'unit': 'HSS-GEN-ROT', 'n': 18, 'd': 23.0, 'D': 240.0,
              'alpha': 15.5, 'confidence': 'nominal'},
    '32238': {'unit': 'HSS-GEN-GEN', 'n': 18, 'd': 29.0, 'D': 265.0,
              'alpha': 15.5, 'confidence': 'nominal'},
}


def bearing_freqs(model, fr):
    """Частоты подшипника от частоты вращения fr (Гц).

    Возвращает dict с BPFO, BPFI, FTF, BSF или None, если геометрии нет.
    """
    b = BEARINGS.get(model)
    if not b:
        return None
    cos_a = np.cos(np.radians(b['alpha']))
    ratio = b['d'] / b['D'] * cos_a
    n = b['n']
    return {
        'BPFO': n / 2.0 * fr * (1 - ratio),
        'BPFI': n / 2.0 * fr * (1 + ratio),
        'FTF': 0.5 * fr * (1 - ratio),
        'BSF': b['D'] / (2.0 * b['d']) * fr * (1 - ratio ** 2),
    }


def characteristic_freqs(rpm):
    """Характерные частоты для конкретного RPM записи.

    Все частоты пересчитываются из RPM этой записи — константы запрещены.
    """
    rpm = float(rpm) or 1120.0
    f_hss = rpm / 60.0
    f_lss = f_hss / RATIO
    table = {
        '1X HSS': f_hss,
        '2X HSS': 2 * f_hss,
        '3P LSS': 3 * f_lss,
        'GMF3': Z_GMF3 * f_hss,
        '2xGMF3': 2 * Z_GMF3 * f_hss,
        '5xGMF3': 5 * Z_GMF3 * f_hss,
        '10xGMF3': 10 * Z_GMF3 * f_hss,
        '100 Hz': 100.0,
        '200 Hz': 200.0,
    }
    for model in BEARINGS:
        freqs = bearing_freqs(model, f_hss)
        for name, value in freqs.items():
            table[f'{model} {name}'] = value
    return table


def _peak_near(freq, amp, f0, tol_hz):
    """Максимум спектра в окне f0 ± tol_hz. None, если окно пустое."""
    mask = np.abs(freq - f0) <= tol_hz
    if not np.any(mask):
        return None
    return float(np.max(amp[mask]))


def classify_peaks(freq, amp, rpm, top_n=5, df=1.0, harmonics=3):
    """Топ-N пиков с привязкой к узлам.

    Допуск — max(2*df, 1.5 % от частоты): разрешение плюс возможный
    уход RPM внутри записи. Гармоники ищутся для GMF3 и 1X HSS.
    """
    freq = np.asarray(freq, dtype=float)
    amp = np.asarray(amp, dtype=float)
    if len(freq) == 0:
        return []
    table = characteristic_freqs(rpm)
    # Добавляем гармоники главных порядков
    base = {'GMF3': table['GMF3'], '1X HSS': table['1X HSS']}
    for name, f0 in base.items():
        for k in range(2, harmonics + 1):
            table[f'{k}x{name}'] = k * f0

    order = np.argsort(amp)[::-1]
    out = []
    used = []
    for i in order:
        if len(out) >= top_n:
            break
        f = float(freq[i])
        # Не берём соседние бины одного и того же пика
        if any(abs(f - u) < max(2 * df, 0.01 * f) for u in used):
            continue
        label, best_dev, best_f0 = 'не идентифицирован', None, None
        for name, f0 in table.items():
            if f0 <= 0:
                continue
            tol = max(2 * df, 0.015 * f0)
            dev = abs(f - f0)
            if dev <= tol and (best_dev is None or dev < best_dev):
                label, best_dev, best_f0 = name, dev, f0
        used.append(f)
        out.append({
            'freq': f,
            'amp': float(amp[i]),
            'label': label,
            'expected': best_f0,
            'dev_pct': (best_dev / best_f0 * 100) if best_f0 else None,
        })
    return out


def detect_signatures(freq, amp, values, fs, rpm, sensor_id=None):
    """Сигнатуры по правилам. Возвращает список findings.

    Каждый finding: code, severity ('info'|'warning'|'alarm'), text, hint.
    """
    from .methods import band_rms, crest_factor, kurtosis

    freq = np.asarray(freq, dtype=float)
    amp = np.asarray(amp, dtype=float)
    values = np.asarray(values, dtype=float)
    fs = float(fs)
    nyq = fs / 2.0
    df = float(freq[1] - freq[0]) if len(freq) > 1 else 1.0
    table = characteristic_freqs(rpm)
    found = []

    # 1. Ударный сигнал
    cf = crest_factor(values)
    ku = kurtosis(values)
    if cf > 4.0 or ku > 5.0:
        found.append({
            'code': 'IMPACT', 'severity': 'warning',
            'text': f'ударный сигнал: пик-фактор {cf:.1f}, эксцесс {ku:.1f}',
            'hint': 'люфт, ослабление крепления, дефект подшипника',
        })

    # 2. Подъём ВЧ (смазка / подшипник) — только если полоса наблюдаема
    if nyq > 10000:
        hf = band_rms(values, fs, (5000.0, 10000.0))
        ref = band_rms(values, fs, (1000.0, 2000.0)) or 1e-12
        if hf / ref > 1.0:
            found.append({
                'code': 'HF_RISE', 'severity': 'warning',
                'text': f'подъём 5-10 кГц: HF/ref = {hf / ref:.2f}',
                'hint': 'нарушение смазки или развитие дефекта подшипника',
            })
            # Для датчиков быстроходного вала и генератора — прямая подсказка
            # по частотам подшипника HSS (спектр огибающей)
            if sensor_id in HF_SENSORS:
                b = hss_bearing_freqs(rpm)
                found.append({
                    'code': 'BEARING_HF', 'severity': 'warning',
                    'text': ('Внимание! Рост высокочастотной вибрации 5-10 кГц: '
                             f'HF/ref = {hf / ref:.2f}'),
                    'hint': (f'проверьте подшипники на частотах {b["BPFO"]:.1f} Гц '
                             f'(BPFO) и {b["BPFI"]:.1f} Гц (BPFI) в спектре огибающей'),
                })

    # 3. Электроэрозия (EDM) — нужен FILTER, HIGH не видит
    if nyq > 12000:
        edm = band_rms(values, fs, (10000.0, 12500.0))
        ref = band_rms(values, fs, (1000.0, 2000.0)) or 1e-12
        if edm / ref > 0.5:
            found.append({
                'code': 'EDM_SUSPECT', 'severity': 'warning',
                'text': f'ВЧ 10-12.5 кГц: ratio {edm / ref:.2f}',
                'hint': 'электроэрозия подшипника (токи вала, изоляция)',
            })

    # 4. Боковые полосы вокруг GMF3
    gm = table['GMF3']
    f_hss = table['1X HSS']
    tol = max(3 * df, 0.01 * gm)
    center = _peak_near(freq, amp, gm, tol)
    if center:
        sides = []
        for k in (1, 2):
            for sign in (-1, 1):
                val = _peak_near(freq, amp, gm + sign * k * f_hss, tol)
                if val is not None:
                    sides.append(val)
        if sides and max(sides) / center > 0.1:
            found.append({
                'code': 'GMF3_SIDEBANDS', 'severity': 'warning',
                'text': f'боковые GMF3: {max(sides) / center * 100:.0f} % от несущей',
                'hint': 'износ зуба, перекос зацепления 3-й ступени',
            })

    # 5. Электрика 100 Гц
    p100 = _peak_near(freq, amp, 100.0, max(2 * df, 1.0))
    p50 = _peak_near(freq, amp, 50.0, max(2 * df, 1.0))
    if p100 and (not p50 or p100 > 3 * p50):
        found.append({
            'code': 'ELECTRICAL_100HZ', 'severity': 'info',
            'text': 'доминирует 100 Гц',
            'hint': 'норма для DFIG (2x сети); следить за ростом при неизменном RPM',
        })

    # 6. 3P тихоходного вала
    p3p = _peak_near(freq, amp, table['3P LSS'], max(3 * df, 0.05))
    if p3p:
        low_mask = (freq > 0.2) & (freq < 5.0)
        med = float(np.median(amp[low_mask])) if np.any(low_mask) else 1e-12
        if med <= 0:
            med = 1e-12
        if p3p / med > 5:
            found.append({
                'code': 'LSS_3P', 'severity': 'info',
                'text': 'выражена 3P тихоходного вала',
                'hint': 'аэродинамический дисбаланс ротора; сравнить с соседними ВЭУ',
            })

    return found


def linear_prognosis(times_days, levels, threshold=7.8, min_r2=0.3, min_points=3):
    """Линейный прогноз до порога по точкам режима.

    times_days — дни от первой записи, levels — ISO-уровни, мм/с.
    Возвращает None, если точек меньше min_points.
    """
    if len(levels) < min_points or len(times_days) != len(levels):
        return None
    t = np.asarray(times_days, dtype=float)
    y = np.asarray(levels, dtype=float)
    if np.ptp(t) == 0:
        return {'significant': False, 'r2': 0.0, 'slope_per_week': 0.0,
                'weeks_to_threshold': None, 'n_points': len(y)}
    slope, intercept = np.polyfit(t, y, 1)
    pred = slope * t + intercept
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    slope_week = float(slope * 7.0)
    if r2 < min_r2 or slope_week <= 0:
        return {'significant': False, 'r2': r2, 'slope_per_week': slope_week,
                'weeks_to_threshold': None, 'n_points': len(y)}
    weeks = (threshold - float(y[-1])) / slope_week
    return {'significant': True, 'r2': r2, 'slope_per_week': slope_week,
            'weeks_to_threshold': float(weeks), 'n_points': len(y)}


def channel_limitations(channel, sensor_id=None):
    """Что физически не видно в выбранном канале — для блока «Ограничения»."""
    notes = []
    if channel == 'HIGH':
        nyq = {1: 1280, 2: 2560, 3: 2560}.get(sensor_id, 5120)
        notes.append(f'HIGH: Nyquist {nyq} Гц — ВЧ-признаки (смазка 5-10 кГц, '
                     f'EDM 10-12.5 кГц, резонансы подшипников) не наблюдаемы.')
        notes.append('Для ВЧ-диагностики переключите канал на FILTER.')
        if sensor_id in HF_SENSORS:
            b = hss_bearing_freqs(0)
            notes.append(f'Подшипниковый контроль датчика {sensor_id}: полоса 5-10 кГц '
                         f'и огибающая по BPFO {b["BPFO"]:.1f} / BPFI {b["BPFI"]:.1f} Гц '
                         f'(при 1125 об/мин) — только в FILTER.')
    elif channel == 'FILTER':
        notes.append('FILTER: passband шире полосы ISO (10-1000 Гц) — '
                     'абсолютный уровень завышен, зона ISO считается по HIGH.')
        notes.append('Разрешение по частоте df = 0.48 Гц; тренды не смешивать с HIGH.')
        notes.append('Последние 5 % полосы (12.2-12.8 кГц) — спад антиалиасинга, '
                     'не интерпретировать.')
    else:
        notes.append('BOTH: две шкалы на одном графике — сравнивать форму, '
                     'не абсолютные уровни между каналами.')
        notes.append('Зона ISO и индикатор запаса всегда по HIGH.')
    return notes
