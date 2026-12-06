# -*- coding: utf-8 -*-
"""Формирование текста заключения и экспорт в Markdown."""

from datetime import datetime

ZONE_NAMES = {
    'A': 'A — хорошо',
    'B': 'B — удовлетворительно',
    'C': 'C — неудовлетворительно',
    'D': 'D — критично',
}

SEVERITY_ORDER = {'alarm': 0, 'warning': 1, 'info': 2}


def _fmt(value, digits=2):
    return f'{value:.{digits}f}' if isinstance(value, (int, float)) else '—'


def _record_block(rec, methods):
    """Блок «ПРИЗНАКИ В ЗАПИСИ» по одной записи."""
    lines = []
    lines.append(f'  {rec["label"]}')
    lines.append(f'    RPM {rec.get("rpm", 0):.0f}, мощность {rec.get("power", 0):.0f} кВт, '
                 f'зона {rec.get("zone", "?")} ({_fmt(rec.get("iso_level", 0.0))} мм/с)')

    peaks = rec.get('peaks') or []
    if peaks and 'FFT' in methods:
        lines.append('    Пики (FFT):')
        for p in peaks:
            dev = f', откл. {p["dev_pct"]:.1f} %' if p.get('dev_pct') is not None else ''
            lines.append(f'      {p["freq"]:8.2f} Гц  {p["amp"]:7.3f}  {p["label"]}{dev}')

    env = rec.get('envelope_peaks') or []
    if env and 'ENVELOPE' in methods:
        lines.append('    Огибающая (модуляция):')
        for p in env[:3]:
            lines.append(f'      {p["freq"]:8.2f} Гц  {p["amp"]:7.3f}  {p["label"]}')

    cep = rec.get('cepstrum_peaks') or []
    if cep and 'CEPSTRUM' in methods:
        lines.append('    Кепстр (период повторения):')
        for q, a in cep[:3]:
            lines.append(f'      {q * 1000:8.2f} мс  {a:7.3f}')

    if 'BAND_RMS' in methods:
        stats = rec.get('band_stats') or {}
        if stats:
            parts = [f'{name} {value:.3f}' for name, value in stats.items()]
            lines.append('    Полосные СКЗ: ' + ', '.join(parts))

    if 'STATS' in methods:
        cf = rec.get('crest_factor')
        ku = rec.get('kurtosis')
        if cf is not None and ku is not None:
            lines.append(f'    Пик-фактор {cf:.2f}, эксцесс {ku:.2f}')

    return lines


def build_conclusion(records, sensor_id, channel, methods, prognosis=None,
                     limitations=None, generated_at=None):
    """Собрать текст заключения.

    records — список словарей (по одной записи): label, rpm, power,
    iso_level, zone, peaks, envelope_peaks, cepstrum_peaks, band_stats,
    crest_factor, kurtosis, signatures.
    """
    methods = list(methods or [])
    generated_at = generated_at or datetime.now()
    lines = []
    lines.append('=' * 66)
    lines.append('  KUBATRON — ЗАКЛЮЧЕНИЕ')
    lines.append('=' * 66)
    lines.append(f'  Сформировано: {generated_at:%d.%m.%Y %H:%M}')
    lines.append(f'  Датчик: {sensor_id}   Канал: {channel}')
    lines.append(f'  Методы: {", ".join(methods) if methods else "—"}')
    lines.append('')

    if not records:
        lines.append('  Нет данных для заключения.')
        return '\n'.join(lines)

    # Худшая запись по ISO-уровню
    worst = max(records, key=lambda r: r.get('iso_level') or 0.0)
    level = worst.get('iso_level') or 0.0
    zone = worst.get('zone', '?')
    margin = 7.8 - level
    lines.append('СОСТОЯНИЕ')
    lines.append('-' * 66)
    if level >= 7.8:
        lines.append(f'  Зона {ZONE_NAMES.get(zone, zone)}: {_fmt(level)} мм/с — '
                     f'превышен порог D (7.8 мм/с).')
    else:
        ratio = (7.8 / level) if level > 0 else float('inf')
        lines.append(f'  Зона {ZONE_NAMES.get(zone, zone)}: {_fmt(level)} мм/с. '
                     f'До критического уровня D: {_fmt(margin)} мм/с (x{ratio:.1f}).')
    if len(records) > 1:
        levels = ', '.join(f'{r.get("zone", "?")} {_fmt(r.get("iso_level", 0.0))}'
                           for r in records)
        lines.append(f'  Записи: {levels}')
    lines.append('  Зона считается по СКЗ виброскорости 10-1000 Гц (ГОСТ Р ИСО 10816-21), '
                 'всегда по каналу HIGH.')
    lines.append('')

    lines.append('ПРИЗНАКИ В ЗАПИСИ')
    lines.append('-' * 66)
    for rec in records:
        lines.extend(_record_block(rec, methods))
    lines.append('')

    # Сигнатуры
    all_sig = []
    for rec in records:
        for sig in rec.get('signatures') or []:
            all_sig.append((rec['label'], sig))
    all_sig.sort(key=lambda item: SEVERITY_ORDER.get(item[1].get('severity'), 9))

    lines.append('ПРЕДПОЛАГАЕМЫЕ НЕИСПРАВНОСТИ')
    lines.append('-' * 66)
    if not all_sig:
        lines.append('  Не выявлено. Отклонений от типовых признаков в выбранных '
                     'методах не обнаружено.')
    else:
        for label, sig in all_sig:
            mark = {'alarm': '!!', 'warning': '! ', 'info': 'i '}.get(
                sig.get('severity'), '  ')
            lines.append(f'  {mark}{sig.get("text", "")}')
            if sig.get('hint'):
                lines.append(f'      Возможно: {sig["hint"]}')
            lines.append(f'      Запись: {label}')
    lines.append('')

    lines.append('ПРОГНОЗ РАЗВИТИЯ')
    lines.append('-' * 66)
    if prognosis is None:
        lines.append('  Недостаточно записей для тренда (нужно минимум 3).')
    elif not prognosis.get('significant'):
        r2 = prognosis.get('r2', 0.0)
        slope = prognosis.get('slope_per_week', 0.0)
        lines.append(f'  Тренд не значим: R² = {r2:.2f} (< 0.30), '
                     f'наклон {slope:+.2f} мм/с за неделю.')
        lines.append('  Вывод о развитии делать нельзя — нужны однотипные записи '
                     'при близких RPM и мощности.')
    else:
        weeks = prognosis.get('weeks_to_threshold')
        lines.append(f'  Тренд значим: R² = {prognosis["r2"]:.2f}, '
                     f'{prognosis["slope_per_week"]:+.2f} мм/с за неделю.')
        if weeks is not None and weeks > 0:
            lines.append(f'  При сохранении темпа порог D (7.8 мм/с) будет достигнут '
                         f'через ~{weeks:.1f} нед.')
        elif weeks is not None:
            lines.append('  Порог D уже превышен.')
    lines.append('')

    lines.append('ОГРАНИЧЕНИЯ')
    lines.append('-' * 66)
    for note in limitations or []:
        lines.append(f'  • {note}')
    lines.append('')
    lines.append('Заключение автоматическое. Абсолютные пороги без baseline — '
                 'предварительная оценка;')
    lines.append('окончательный вывод — после сравнения однотипных записей и с парком.')
    return '\n'.join(lines)


def conclusion_to_markdown(text):
    """Обернуть текст заключения в Markdown-блок."""
    stamp = datetime.now().strftime('%d.%m.%Y %H:%M')
    body = '\n'.join(f'    {line}' if line.strip() else '' for line in text.splitlines())
    return f'# KUBATRON — заключение\n\n_{stamp}_\n\n```text\n{body}\n```\n'
