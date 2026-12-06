# -*- coding: utf-8 -*-
"""Спектральные методы: огибающая, кепстр, полосные статистики.

Только numpy — без scipy, чтобы не тянуть зависимость в продукт.
Все функции принимают сырые отсчёты в единицах .rd2 (м/с²).
"""

import numpy as np


def bandpass_fft(values, fs, band):
    """Полосовая фильтрация через маску спектра (без scipy).

    values — временной ряд, fs — частота дискретизации, band — (f_lo, f_hi).
    Возвращает отфильтрованный ряд той же длины.
    """
    x = np.asarray(values, dtype=float)
    n = len(x)
    if n == 0:
        return x
    spec = np.fft.rfft(x)
    freq = np.fft.rfftfreq(n, 1.0 / fs)
    spec[(freq < band[0]) | (freq > band[1])] = 0
    return np.fft.irfft(spec, n)


def _hilbert(x):
    """Аналитический сигнал (преобразование Гильберта) через FFT."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    spec = np.fft.fft(x)
    h = np.zeros(n)
    if n % 2 == 0:
        h[0] = h[n // 2] = 1.0
        h[1:n // 2] = 2.0
    else:
        h[0] = 1.0
        h[1:(n + 1) // 2] = 2.0
    return np.fft.ifft(spec * h)


def envelope_spectrum(values, fs, band=(500.0, 5000.0)):
    """Спектр огибающей: полоса -> Гильберт -> FFT модуляции.

    Возвращает (freq_Hz, amp) спектра огибающей. Разрешение по частоте
    огибающей равно fs/N — для 53248 отсчётов при 25600 Гц это 0.48 Гц.
    """
    env = np.abs(_hilbert(bandpass_fft(values, fs, band)))
    env = env - np.mean(env)
    n = len(env)
    amp = np.abs(np.fft.rfft(env)) * 2.0 / n
    freq = np.fft.rfftfreq(n, 1.0 / fs)
    return freq[1:], amp[1:]


def cepstrum(values, fs):
    """Реальный кепстр: IFFT(log|FFT|).

    Возвращает (quefrency_s, amp). Пик на кепстре = период повторения
    импульсов (1/f), используется для выделения семейств гармоник.
    """
    x = np.asarray(values, dtype=float)
    x = x - np.mean(x)
    n = len(x)
    spec = np.abs(np.fft.rfft(x)) + 1e-12
    cep = np.fft.irfft(np.log(spec), n)
    q = np.arange(len(cep)) / fs
    return q[1:], cep[1:]


def band_rms(values, fs, band):
    """СКЗ сигнала в полосе, в тех же единицах, что и вход."""
    xb = bandpass_fft(values, fs, band)
    return float(np.sqrt(np.mean(xb ** 2))) if len(xb) else 0.0


def crest_factor(values):
    """Пик-фактор: пик / СКЗ. Синус 1.41, гаусс ~3, удары > 4."""
    x = np.asarray(values, dtype=float)
    if len(x) == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(x ** 2)))
    return float(np.max(np.abs(x)) / rms) if rms > 0 else 0.0


def kurtosis(values):
    """Эксцесс: гаусс 3, синус 1.5, ударный сигнал > 5."""
    x = np.asarray(values, dtype=float)
    if len(x) == 0:
        return 0.0
    x = x - np.mean(x)
    std = float(np.std(x))
    return float(np.mean((x / std) ** 4)) if std > 0 else 0.0
