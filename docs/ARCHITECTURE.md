# Архитектура KUBATRON

**Структура модуля и взаимодействие компонентов**

---

## 📁 Структура проекта

```
minimodul_4-7/
├── main.py                          # Главный модуль (CascadeSpectrumViewer)
├── CascadeSpectrumTest.bat          # BAT-файл запуска
├── requirements.txt                 # Зависимости
├── README.md                        # Главное описание
├── CHANGELOG.md                     # История версий
├── parsers/
│   ├── __init__.py
│   └── rd2_parser.py               # Парсер .rd2 + анализатор вибрации
├── utils/
│   ├── __init__.py
│   └── conversions.py              # Преобразование единиц├── docs/
│   ├── ISO_10816.md                # Стандарт ISO 10816
│   ├── ALGORITHMS.md               # Алгоритмы (FFT, RMS, пики)
│   └── ARCHITECTURE.md             # Этот файл
├── test_data/                       # Тестовые данные
│   └── cascade_extracted/           # .rd2 файлы
└── cascade_spectrum.png             # Скриншот (создаётся при запуске)
```

---

## 🧩 Компоненты

### 1. main.py — CascadeSpectrumViewer

Главный класс модуля. Отвечает за:

- Загрузку данных из .rd2 файлов
- Построение 3D графика
- Интерактивное управление (кнопки)
- Анимацию маркеров

#### Ключевые методы

| Метод | Назначение |
|-------|------------|
| `__init__(data_path)` | Инициализация, настройка диапазонов |
| `load_spectra(sensor_id, filter_type)` | Загрузка и FFT анализ данных |
| `plot_cascade(title)` | Создание 3D графика |
| `_draw_lines()` | Отрисовка спектров и маркеров |
| `_setup_axes()` | Настройка осей и легенды |
| `_add_buttons()` | Создание кнопок управления |
| `_sensor_click(sid)` | Обработчик выбора датчика |
| `_toggle_click(e)` | Обработчик переключения 4/7 |
| `_band_click(band_idx)` | Обработчик трендовых линий |
| `_get_zone(v)` | Определение зоны ISO 10816 |

### 2. parsers/rd2_parser.py

#### RD2Parser

Чтение файлов .rd2 формата SMP12C.

| Метод | Назначение |
|-------|------------|
| `parse()` | Полный парсинг файла |
| `_parse_header(lines)` | Парсинг метаданных (5 строк) |
| `_parse_data(lines)` | Парсинг данных вибрации |

#### VibrationAnalyzer

Анализ вибрационных данных.

| Метод | Назначение |
|-------|------------|
| `calculate_rms(values)` | Расчёт RMS (СКЗ) |
| `calculate_spectrum(values, fs)` | FFT анализ |
| `determine_zone(rms)` | Зона по ISO 10816 (вход — мм/с) |
| `find_spectrum_peaks(freq, amp)` | Поиск пиков |
| `accel_spectrum_to_velocity(freq, amp)` | Спектр ускорения → виброскорость (мм/с) |
| `iso_velocity_rms(freq, amp)` | СКЗ виброскорости в полосе 10–1000 Гц |
| `to_g(values)` | м/с² → g (для отображения) |

**Единицы:** `INPUT_UNITS = 'm/s2'` — сырые данные SMP12C в м/с², не в g
(проверено на парке: RMS 5.85 м/с² = 0.6 g, норма).

### 3. utils/conversions.py

Преобразование единиц измерения.

| Функция | Преобразование |
|---------|----------------|
| `kw_to_mw(kw)` | кВт → МВт |
| `kwh_to_gwh(kwh)` | кВт·ч → ГВт·ч |
| `rpm_to_hz(rpm)` | об/мин → Гц |
| `ms2_to_g(ms2)` | м/с² → g |

---

## 📊 Поток данных

```
.r2 файл → RD2Parser.parse() → {metadata, values, timestamps}
                                        │
                                        ▼
                         VibrationAnalyzer.calculate_spectrum()
                                        │
                                        ▼
                              {frequencies, amplitudes}
                                        │
                                        ▼
                          CascadeSpectrumViewer.load_spectra()
                                        │
                                        ▼
                          spectra_data = {date: [(freq, amp), ...]}
                                        │
                                        ▼
                          CascadeSpectrumViewer.plot_cascade()
                                        │
                                        ▼
                              3D график matplotlib
```

---

## 🎨 Цветовая схема

### ISO 10816 зоны

```python
colors = {
    'A': '#2E7D32',  # Зелёный — Хорошо
    'B': '#F9A825',  # Жёлтый — Внимание
    'C': '#EF6C00',  # Оранжевый — Тревога
    'D': '#C62828'   # Красный — Критично
}
```

### Частотные диапазоны

```python
band_colors = ['#9C27B0', '#E91E63', '#FF5722']  # Фиолетовый, розовый, оранжевый
band_names = ['Low', 'Med', 'High']
peak_bands = [(0, 50), (50, 500), (500, 5000)]  # Гц
```

### UI элементы

```python
# Кнопки
'#4CAF50'  # Зелёный — активный датчик
'#E0E0E0'  # Серый — неактивный датчик
'#FF5722'  # Оранжевый — 7 графиков
'#2196F3'  # Синий — скрытые тренды
'#666666'  # Тёмно-серый — неактивные диапазоны
```

---

## ⚙️ Параметры по умолчанию

```python
# Датчик
current_sensor = 2          # Датчик по умолчанию
filter_type = 'HIGH'        # Фильтр по умолчанию

# График
show_7 = False              # 4 графика по умолчанию
figsize = (14, 10)          # Размер фигуры
view_init = (elev=25, azim=-60)  # Угол обзора

# Линии
linewidth = 1.2             # Толщина линий спектра
alpha = 0.9                 # Прозрачность

# Анимация
blink_interval = 500        # мс (0.5 секунды)

# Оси
xlabel_pad = 15             # +30% к стандартному
ylabel_pad = 27             # 12 + 15px смещение
zlabel_pad = 15
```

---

**Версия документа:** 1.0  
**Дата:** 2026-01-28
