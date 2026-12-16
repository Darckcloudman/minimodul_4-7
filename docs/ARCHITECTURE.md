# Архитектура KUBATRON

**Структура модуля и взаимодействие компонентов**

---

## 📁 Структура проекта

```
minimodul_4-7/
├── main.py                          # Главный модуль (CascadeSpectrumViewer)
├── progress_window.py               # Окно прогресса разбора (ParseProgressWindow)
├── retrospective_window.py          # M6: окно Retrospective (Tk + matplotlib)
├── CascadeSpectrumTest.bat          # BAT-файл запуска
├── requirements.txt                 # Зависимости
├── README.md                        # Главное описание
├── CHANGELOG.md                     # История версий
├── KODA.md                          # Инструкционный контекст проекта
├── kubatron/                        # Ядро анализа M0–M6 (без UI, numpy)
│   ├── parsers/                     # M0: ArchiveReader, ChannelData, HeaderParser
│   ├── quality/                     # M1, M4: проверки, гейты, зоны, режим работы
│   ├── analysis/                    # M2–M5: FrequencyModel, resolvability, спектр, огибающая/кепстр/ШИМ
│   └── store/                       # M6: SQLite-хранилище (store.py, scales.py, ingest.py)
├── config/                          # kubatron_frequencies.json, quality_gates.json
├── analysis/                        # Диагностика (v1.11.0), только numpy
│   ├── __init__.py                  # Реэкспорт публичных функций
│   ├── methods.py                   # Огибающая, кепстр, полосовые СКЗ, статистика
│   ├── diagnosis.py                 # Частоты узлов, сигнатуры, прогноз
│   ├── sensor_map.py                # Карта «датчик SG3.X -> частоты», семейства
│   └── report.py                    # Текст заключения и Markdown
├── parsers/
│   ├── __init__.py
│   └── rd2_parser.py               # Парсер .rd2 + анализатор вибрации
├── utils/
│   ├── __init__.py
│   └── conversions.py              # Преобразование единиц
├── tests/                           # pytest: 317 тестов, backend Agg
│   ├── conftest.py                  # Фикстуры: синтетические .rd2/ZIP, viewer
│   ├── test_parser.py
│   ├── test_analyzer.py
│   ├── test_methods.py              # Огибающая, кепстр, СКЗ, пик-фактор, эксцесс
│   ├── test_diagnosis.py            # Частоты, сигнатуры, прогноз, отчёт
│   ├── test_kubatron_parser.py      # M0
│   ├── test_quality_gates.py        # M1
│   ├── test_resolvability.py        # M2
│   ├── test_stat_spectrum.py        # M3
│   ├── test_operating_mode.py       # M4: режимы записи
│   ├── test_m5_methods.py           # M5: огибающая, кепстр, ШИМ
│   ├── test_store.py                # M6: SQLite-хранилище, шкала зон, импорт архивов
│   ├── test_retrospective.py        # M6: окно Retrospective (чекбоксы, подсветка, гистограмма зон)
│   ├── test_version_consistency.py  # версия и статус совпадают во всех документах
│   └── test_ui_smoke.py             # UI: каналы, панель, прогресс-окно, заключение, огибающая, кепстр, ШИМ
├── docs/
│   ├── ISO_10816.md                 # Стандарт ISO 10816
│   ├── ALGORITHMS.md                # Алгоритмы (FFT, RMS, пики, огибающая, прогноз)
│   ├── DIAGNOSTICS.md               # Каталог сигнатур, карта датчиков SG3.X, пороги
│   ├── STATUS.md                    # Единый источник статуса (M0–M10)
│   ├── KUBATRON_CORE.md             # M0–M5 и план M6–M10
│   ├── KUBATRON_IMPLEMENTATION_PLAN.md # Детальный план + проект SQLite (M6)
│   ├── KUBATRON_PARSER.md           # M0: формат записи и объекты
│   ├── KUBATRON_QUALITY.md          # M1/M4: гейты и режимы
│   ├── KUBATRON_GUIDE.md            # Инженерная справка: частоты и формулы
│   ├── KUBATRON_DATA_FINDINGS.md    # Измеренные факты SMP12C
│   ├── KUBATRON_ANALYSIS_PROMPT.md  # Инженерный промт анализа
│   ├── ARCHITECTURE.md              # Этот файл
│   └── releases/v1.11/              # Эталонные скриншоты UI (18 кадров) + описание
├── tools/
│   └── save_reference_shots.py      # Offscreen-рендер эталонов (Agg)
└── test_data/
    └── m2_record/                   # 24 файла .rd2 — реальная запись для M2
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
| `plot_empty()` | Стартовое окно: пустые оси, инструкция, все панели |
| `load_spectra(sensor_id, filter_type)` | Загрузка и FFT анализ данных |
| `_load_from_archives(sensor_id, channel)` | Загрузка выбранных архивов; HIGH — всегда |
| `_spectrum_for(arch, sensor, channel)` | Спектр записи с кэшем (label, sensor, channel) |
| `_channel_click(mode)` | Переключение канала HIGH/FILTER/BOTH |
| `_display_series(label)` | Ряды для отрисовки (BOTH → HIGH + FILTER) |
| `_iso_for(label)` | ISO-уровень и зона — всегда по HIGH |
| `_draw_lines()` | Отрисовка спектров и маркеров |
| `_setup_axes()` | Настройка осей и легенды |
| `_add_buttons()` | Создание кнопок датчиков, Bands, Peaks, Y/dB/Hz/Огиб. |
| `_add_right_panel()` | Каналы, список архивов, индикатор ISO, заключение |
| `_show_progress(total)` / `_hide_progress()` | Окно прогресса `ParseProgressWindow` (`progress_window.py`): полоса, счётчик, «Отмена», журнал |
| `_emit_progress()` / `_drain_progress_events()` | События воркера через `queue.Queue` → журнал/счётчик в главном потоке |
| `_set_mode(target)` | Переключение 2D ⇄ 3D (2D требует ровно 1 запись) |
| `_update_mode_btn()` | Подсветка активной из двух кнопок режима |
| `_update_checkboxes()` | Список архивов: окно 14 строк, 8 зон, номер, мм/с |
| `_layout_archive_rows(window)` | Геометрия строк и колонок списка |
| `_update_scrollbar(total, visible)` | Скролл-лента и ползунок списка |
| `_refresh_row_highlights()` | Подсветка выбранных строк |
| `_on_archive_hover(event)` | Подсветка строки под курсором |
| `_sensor_click(sid)` | Обработчик выбора датчика |
| `_band_click(band_idx)` | Обработчик трендовых линий |
| `_compute_record_analysis(label)` | Метрики одной записи включёнными методами |
| `_build_conclusion_text()` | Текст заключения по всем записям |
| `_show_conclusion(event)` | Окно «Заключение и прогноз» |
| `_export_conclusion()` | Экспорт в `kubatron_conclusion_*.md` |
| `_envelope_click(event)` | Вкл/выкл спектр огибающей (только 2D) |
| `_compute_envelope()` | Полоса демодуляции → Гильберт → спектр в `envelope_data` |
| `_draw_envelope_series()` | Отрисовка спектра огибающей с ISO-цветом записи |
| `_draw_bearing_lines()` | Линии BPFO/BPFI из `FrequencyModel` (M5), плашка допущения HSS |
| `_cepstrum_click(event)` | Вкл/выкл кепстр (только 2D, взаимоисключающ с огибающей) |
| `_compute_cepstrum()` | Кепстр текущего канала → `cepstrum_data` (мс, амплитуда) |
| `_draw_cepstrum_series()` / `_draw_cepstrum_lines()` | Кепстр и линии периодов 1/BPFO, 1/BPFI, 1/2×BPFO, 1/GMF3 |
| `_update_pwm_note()` | Строка наблюдаемости ШИМ 2–4 кГц (датчики 6–8) |
| `_hf_ratio(label)` / `_draw_hf_badge()` | HF/ref 5–10 кГц и плашка `BEARING_HF` в обычном 2D |
| `_assumed_bearing_sensors()` | Датчики с допущением HSS (`assumed_sensors`) |
| `_frequency_model()` | Ленивое создание модели частот M2 |

### 2. analysis/ — диагностика (исторический слой v1.8.0, ещё используется UI)

#### methods.py

| Функция | Назначение |
|---------|------------|
| `bandpass_fft(values, fs, band)` | Полосовая фильтрация маской спектра |
| `envelope_spectrum(values, fs, band)` | Спектр огибающей (Гильберт) |
| `cepstrum(values, fs)` | Кепстр: квефренси (с) и амплитуда |
| `band_rms(values, fs, band)` | СКЗ в полосе |
| `crest_factor(values)` | Пик-фактор |
| `kurtosis(values)` | Эксцесс |

#### diagnosis.py

| Функция | Назначение |
|---------|------------|
| `characteristic_freqs(rpm)` | Частоты узлов из RPM записи |
| `bearing_freqs(model, fr)` | BPFO/BPFI/FTF/BSF подшипника |
| `classify_peaks(freq, amp, rpm)` | Топ-N пиков с привязкой к узлам |
| `detect_signatures(...)` | Сигнатуры IMPACT / HF_RISE / EDM_SUSPECT / … |
| `linear_prognosis(days, levels)` | Наклон, R², срок до порога D |
| `channel_limitations(channel, sensor)` | Что не видно в канале |

#### report.py

| Функция | Назначение |
|---------|------------|
| `build_conclusion(records, ...)` | Текст заключения (5 блоков) |
| `conclusion_to_markdown(text)` | Обёртка в Markdown-блок |

#### sensor_map.py — карта частот SG3.X

| Функция / данные | Назначение |
|------------------|------------|
| `SG3X_BASE_RPM = 1125` | опорный режим кинематики (18.75 Гц), пересчёт `K = rpm / 1125` |
| `SENSOR_GROUPS` / `GROUP_COLORS` | группы датчиков 1–3 / 4–5 / 6–8 и их цвета |
| `HF_SENSORS = (4, 7, 8)` | датчики с контролем полосы 5–10 кГц и огибающей |
| `FAMILY_ORDER` / `FAMILY_LABELS` | семейства для чекбоксов: GMF1/GMF2/GMF3, BPFO, BPFI, 1X/2X, 50/100 Гц, ±GMF3, водила |
| `sensor_frequencies(sid, rpm)` | частоты датчика: `{freq, label, main, family, color}` |
| `hss_bearing_freqs(rpm)` | BPFO/BPFI подшипника HSS (18 роликов, D=310, d=70) |

В UI: `_rebuild_freq_checks()` создаёт чекбоксы семейств для текущего
датчика, `_draw_char_freqs()` рисует линии и полосы ±2 % поверх 2D-спектра.

### 3. parsers/rd2_parser.py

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

### 4. utils/conversions.py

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
ZIP-архив
    │
    ▼
MultiSensorRD2Parser.parse() → sensor_data[sid][filter]
    │
    ├── HIGH  (Fs 2560/5120/10240) ──► spectra_high ──► ISO-зона, индикатор
    ├── FILTER (Fs 25600)          ──► spectra_alt  ──► ВЧ-диагностика
    └── LOW   (Fs 64/128/256)      ──► не используется для ISO
    │
    ▼
VibrationAnalyzer.calculate_spectrum() → [(freq, amp), ...]
    │
    ▼
spectra_data / spectra_high / spectra_alt / raw_values
    │
    ├──► plot_cascade() → 2D/3D график matplotlib
    │
    └──► _compute_record_analysis()
             │
             ├── classify_peaks()      — привязка пиков к узлам
             ├── envelope_spectrum()   — модуляция
             ├── cepstrum()            — период гармоник
             ├── band_rms()            — полосные СКЗ
             ├── crest_factor()/kurtosis()
             ├── detect_signatures()   — сигнатуры неисправностей
             └── linear_prognosis()    — тренд по датам
                     │
                     ▼
             build_conclusion() → окно «Заключение» / .md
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
'#4CAF50'  # Зелёный — активный датчик (2D)
'#E0E0E0'  # Серый — неактивный датчик (2D)
'#212121'  # Тёмный — активный датчик (3D, нейтральные)
'#BDBDBD'  # Светло-серый — остальные датчики (3D)
'#2196F3'  # Синий — активный режим анализа (2D/3D)
'#546E7A'  # Серо-синий — неактивный режим
'#666666'  # Тёмно-серый — неактивные диапазоны
'#BBDEFB'  # Бледно-голубой — выбранная строка списка
'#CFE8FB'  # Светлее — строка под курсором
```

---

## ⚙️ Параметры по умолчанию

```python
# Датчик
current_sensor = 2          # Датчик по умолчанию
filter_type = 'HIGH'        # Фильтр по умолчанию

# График
figsize = (16, 10)          # Размер фигуры
view_init = (elev=25, azim=-60)  # Угол обзора
layout = dict(left=0.08, right=0.71, top=0.872, bottom=0.11)

# Список архивов
ARCHIVE_ROWS = 14           # Видимых строк в окне списка
ARCHIVE_LIMIT = 60          # Максимум архивов за один разбор (0 — без лимита)

# Линии
linewidth = 1.2             # Толщина линий спектра
alpha = 0.9                 # Прозрачность

# Анимация
blink_interval = 500        # мс (0.5 секунды)

# Оси
xlabel_pad = 15
ylabel_pad = 27
zlabel_pad = 15
```

---

**Версия документа:** 1.2  
**Дата:** 2026-12-10
