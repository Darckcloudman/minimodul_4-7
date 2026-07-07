# Алгоритмы MINIMODUL 4-7

**Описание математических алгоритмов вибродиагностики**

---

## 📋 Содержание

1. [FFT (Быстрое преобразование Фурье)](#1-fft-быстрое-преобразование-фурье)
2. [RMS (Среднеквадратичное значение)](#2-rms-среднеквадратичное-значение)
3. [Поиск пиков в спектре](#3-поиск-пиков-в-спектре)
4. [Зонирование по ISO 10816](#4-зонирование-по-iso-10816)
5. [3D Каскадная визуализация](#5-3d-каскадная-визуализация)
6. [Анимация мигающих маркеров](#6-анимация-мигающих-маркеров)
7. [Парсинг файлов .rd2](#7-парсинг-файлов-rd2)

---

## 1. FFT (Быстрое преобразование Фурье)

### Назначение

FFT переводит сигнал из временной области в частотную, позволяя увидеть спектральный состав вибрации.

### Алгоритм

```python
def calculate_spectrum(values, sampling_freq):
    n = len(values)
    
    # 1. FFT для вещественного сигнала (rfft)
    fft_result = np.fft.rfft(values)
    
    # 2. Вычисление частот
    frequencies = np.fft.rfftfreq(n, d=1/sampling_freq)
    
    # 3. Нормализация амплитуд
    amplitudes = np.abs(fft_result) * 2 / n
    
    # 4. Удаление DC компоненты (0 Гц)
    frequencies = frequencies[1:]
    amplitudes = amplitudes[1:]
    
    return frequencies, amplitudes
```

### Почему rfft, а не fft?

- `rfft` оптимизирован для **вещественных** сигналов
- Возвращает только **половину** спектра (вторая симметрична)
- Работает **в 2 раза быстрее**
- Память: **в 2 раза меньше**

### Нормализация амплитуд

Коэффициент `2 / n` используется потому что:

- FFT возвращает комплексные числа
- `np.abs()` вычисляет модуль
- Для вещественного сигнала каждая частота представлена **дважды** (симметрия)
- Деление на `n` нормализует к количеству отсчётов
- Умножение на `2` компенсирует отбрасывание симметричной части

### Частота дискретизации

Для файла SMP12C:
```
Sampling Frequency: 25600 Hz
```

По теореме Найквиста:
```
f_max = f_sampling / 2 = 12800 Гц
```

---

## 2. RMS (Среднеквадратичное значение)

### Назначение

RMS — интегральная оценка уровня вибрации. Используется для зонирования по ISO 10816.

### Алгоритм

```python
def calculate_rms(values, window_size=1024):
    # Общее RMS для всего сигнала
    total_rms = np.sqrt(np.mean(values ** 2))
    
    # Скользящее RMS с перекрытием 50%
    rms_values = []
    step = window_size // 2
    
    for i in range(0, len(values) - window_size, step):
        window = values[i:i + window_size]
        rms = np.sqrt(np.mean(window ** 2))
        rms_values.append({'index': i, 'rms': rms})
    
    return {
        'rms_values': rms_values,
        'total_rms': total_rms,
        'peak': np.max(np.abs(values)),
        'peak_to_peak': np.max(values) - np.min(values)
    }
```

### Формула

```
RMS = sqrt( (1/N) * Σ(x_i²) )
```

### Почему RMS, а не пик?

- **Пик** — максимальное мгновенное значение (чувствителен к выбросам)
- **RMS** — усреднённое значение (стабильный показатель)
- **Peak-to-Peak** — размах (полный диапазон)

---

## 3. Поиск пиков в спектре

### Алгоритм

```python
def find_spectrum_peaks(frequencies, amplitudes, top_n=10):
    # Сортировка по амплитуде (убывание)
    indices = np.argsort(amplitudes)[::-1][:top_n]
    
    peaks = []
    for idx in indices:
        peaks.append({
            'frequency': frequencies[idx],
            'amplitude': amplitudes[idx]
        })
    
    return peaks
```

### Частотные диапазоны

Модуль анализирует 3 диапазона:

```python
peak_bands = [
    (0, 50),      # Low:  0-50 Гц
    (50, 500),    # Med:  50-500 Гц
    (500, 5000)   # High: 500-5000 Гц
]
```

Для каждого диапазона:
1. Фильтрация частот по диапазону
2. Поиск максимума амплитуды
3. Отрисовка маркера
4. Соединение пиков трендовой линией

---

## 4. Зонирование по ISO 10816

### Пороговые значения

| Зона | Порог (мм/с) | Цвет | Hex |
|------|-------------|------|-----|
| A | < 2.3 | 🟢 Зелёный | `#2E7D32` |
| B | 2.3 - 4.5 | 🟡 Жёлтый | `#F9A825` |
| C | 4.5 - 7.8 | 🟠 Оранжевый | `#EF6C00` |
| D | > 7.8 | 🔴 Красный | `#C62828` |

### Реализация

```python
def _get_zone(self, v):
    v = v * 10  # Масштабирование амплитуды
    return 'A' if v < 2.3 else 'B' if v < 4.5 else 'C' if v < 7.8 else 'D'
```

### Почему умножение на 10?

Амплитуды FFT — относительные значения. Масштабирование `v * 10` приближает их к реальным значениям виброскорости (мм/с) для сопоставления с порогами ISO 10816.

---

## 5. 3D Каскадная визуализация

### Концепция

Каскад спектров — стандартный формат вибрационной диагностики:
- **Ось X** — частота (Гц)
- **Ось Y** — даты записей (хронологически)
- **Ось Z** — амплитуда

### Реализация

```python
for i, date in enumerate(dates_sorted):
    freq = np.array([p[0] for p in pts])
    amp = np.array([p[1] for p in pts])
    
    # Линия спектра на высоте i
    ax.plot(freq, [i]*len(freq), amp, 
           color=colors[zone], linewidth=1.2, 
           label=f'{date} ({zone})', alpha=0.9)
```

### Параметры осей

```python
ax.set_xlabel('Frequency (Hz)', labelpad=15)   # +30% padding
ax.set_ylabel('Records (by date)', labelpad=27) # 12 + 15px смещение
ax.set_zlabel('Amplitude', labelpad=15)
ax.view_init(elev=25, azim=-60)                 # Угол обзора
```

### Почему 4 или 7 спектров?

- **4 спектра** — оптимально для быстрого анализа, хорошая читаемость
- **7 спектров** — полный обзор за период, поиск аномалий

---

## 6. Анимация мигающих маркеров

### Назначение

Мигающие маркеры привлекают внимание к пикам в каждом частотном диапазоне.

### Реализация

```python
def _start_blink_animation(self):
    self.blink_state = True
    
    def toggle_blink():
        self.blink_state = not self.blink_state
        for pt in self.peak_points:
            pt.set_visible(self.blink_state)
        self.fig.canvas.draw_idle()
        return 500  # 500ms интервал
    
    timer = self.fig.canvas.new_timer(interval=500)
    timer.add_callback(toggle_blink)
    timer.start()
```

### Параметры

- **Интервал**: 500 мс (0.5 секунды)
- **Метод**: `fig.canvas.new_timer`
- **Действие**: переключение `set_visible(True/False)`

---

## 7. Парсинг файлов .rd2

### Структура файла

```
Строка 1: record_number, datetime, turbine_id, wtg_id, sensor_name
Строка 2: sampling_time, sampling_frequency, samples, duration
Строка 3: generator_speed, active_power, wind_speed, cumulative_power
Строка 4: device, serial, MAC, IP, firmware
Строка 5: config, table, layout, exception, PLC IP
Строки 6+: index, timestamp, value
```

### Алгоритм парсинга

```python
def parse(self):
    with open(filepath, 'r') as f:
        lines = f.readlines()
    
    self._parse_header(lines[:5])   # Метаданные
    self._parse_data(lines[5:])     # Данные вибрации
    
    return {
        'metadata': self.metadata,
        'timestamps': self.timestamps,
        'values': self.data
    }
```

### Поддержка двух форматов

Парсер поддерживает два формата заголовка:

1. **Новый формат** (с названиями полей):
   ```
   Sampling Time: 39.0625 us, Sampling Frequency: 25600 Hz, ...
   ```

2. **Старый формат** (без названий):
   ```
   39.0625, 25600, 32768, 1.28, ...
   ```

Автоматическое определение через проверку наличия ключевых слов.

### Извлечение даты

Дата извлекается из имени файла, а не из содержимого:

```python
m = re.search(r'SMP_(\d{8})', f.name)
if m:
    date_str = m.group(1)  # '20250902'
    dt = datetime.strptime(date_str, '%Y%m%d')
```

---

## 📊 Сводная таблица алгоритмов

| Алгоритм | Метод | Назначение |
|----------|-------|------------|
| FFT | `np.fft.rfft` | Спектральный анализ |
| RMS | `np.sqrt(np.mean(x²))` | Интегральная оценка |
| Пики | `np.argsort` | Поиск максимумов |
| Зоны | Пороговые значения | ISO 10816 |
| 3D каскад | `ax.plot(x, y, z)` | Визуализация |
| Анимация | `new_timer(500)` | Мигание маркеров |

---

**Версия документа:** 1.0  
**Дата:** 2026-01-28
