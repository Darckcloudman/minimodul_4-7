# Архитектура KUBATRON

**Структура модуля и взаимодействие компонентов**

---

## 📁 Структура проекта

```
minimodul_4-7/
├── main.py                          # Главный модуль (CascadeSpectrumViewer)
├── progress_window.py               # Окно прогресса разбора (ParseProgressWindow)
├── retrospective_window.py          # M6: окно Retrospective (Tk + matplotlib) + сканирование сетевой папки
├── monitor_window.py                # KUBATRON – Monitor: окно мониторинга 57 ВЭУ по БД (Tk)
├── CascadeSpectrumTest.bat          # BAT-файл запуска
├── requirements.txt                 # Зависимости
├── README.md                        # Главное описание
├── CHANGELOG.md                     # История версий
├── KODA.md                          # Инструкционный контекст проекта
├── kubatron/                        # Ядро анализа M0–M6 (без UI, numpy)
│   ├── parsers/                     # M0: ArchiveReader, ChannelData, HeaderParser
│   ├── quality/                     # M1, M4: проверки, гейты, зоны, режим работы
│   ├── analysis/                    # M2–M5: FrequencyModel, resolvability, спектр, огибающая/кепстр/ШИМ
│   ├── store/                       # M6: SQLite-хранилище (store.py, scales.py, ingest.py, baseline.py)
│   └── monitor/                     # Monitor: config.py, scanner.py, ranking.py, service.py
├── config/                          # kubatron_frequencies.json, quality_gates.json, baseline.json, monitor.json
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
├── tests/                           # pytest: 675 тестов, backend Agg (28 файлов + 2 хелпера)
│   ├── conftest.py                  # Фикстуры: синтетические .rd2/ZIP, viewer, изоляция БД
│   ├── ui_helpers.py                # Хелперы UI-тестов главного окна
│   ├── retro_helpers.py             # Фикстуры Retrospective (два Tk-корня, db_path, window)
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
│   ├── test_baseline.py             # M6: baseline по парку (конфиг, robust_stats/z, миграция v1→v2, update/evaluate/fleet_outliers, импорт)
│   ├── test_retro_core.py           # M6: Retrospective — ВЭУ, цвета, опции, подсветка, годы, singleton
│   ├── test_retro_badges_hist.py    # M6: Retrospective — бейджи зон, гистограмма, дизайн таблицы
│   ├── test_retro_journal.py        # M6: Retrospective — журнал сканирования
│   ├── test_retro_db.py             # M6: Retrospective — панель сканирования и диалог БД
│   ├── test_monitor.py              # Monitor: сканер, рейтинг 57 ВЭУ по общему состоянию, служба, окно, настройка пути
│   ├── test_version_consistency.py  # версия и статус совпадают во всех документах
│   ├── test_ui_window.py            # UI: окно, кнопки, рамки, чекбоксы, скрытые инструменты
│   ├── test_ui_modes.py             # UI: режимы 2D/3D, кэш спектров, фоновый парсинг
│   ├── test_ui_plot.py              # UI: ISO, шкалы, каналы, огибающая, кепстр, ШИМ, HSS
│   ├── test_ui_archive_list.py      # UI: список архивов, скроллбар, сортировка, hover
│   ├── test_ui_conclusion.py        # UI: заключение и экспорт в .md
│   ├── test_ui_3d.py                # UI: 3D-куб, линии, тултип
│   └── test_ui_progress.py          # UI: окно прогресса разбора архивов
├── docs/
│   ├── ISO_10816.md                 # Стандарт ISO 10816
│   ├── ALGORITHMS.md                # Алгоритмы (FFT, RMS, пики, огибающая, прогноз)
│   ├── DIAGNOSTICS.md               # Каталог сигнатур, карта датчиков SG3.X, пороги
│   ├── STATUS.md                    # Единый источник статуса (M0–M10)
│   ├── KUBATRON_CORE.md             # M0–M6 и план M7–M10
│   ├── KUBATRON_IMPLEMENTATION_PLAN.md # Детальный план + проект SQLite (M6)
│   ├── KUBATRON_PARSER.md           # M0: формат записи и объекты
│   ├── KUBATRON_QUALITY.md          # M1/M4: гейты и режимы
│   ├── KUBATRON_GUIDE.md            # Инженерная справка: частоты и формулы
│   ├── KUBATRON_DATA_FINDINGS.md    # Измеренные факты SMP12C
│   ├── KUBATRON_ANALYSIS_PROMPT.md  # Инженерный промт анализа
│   ├── KUBATRON_MONITOR.md          # KUBATRON – Monitor: папки, планировщик, рейтинг, UI
│   ├── ARCHITECTURE.md              # Этот файл
│   └── releases/v1.11/              # Эталонные скриншоты UI (18 кадров) + описание
├── tools/
│   ├── save_reference_shots.py      # Offscreen-рендер эталонов (Agg)
│   └── test_affected.py             # Запуск только тестов, затронутых git diff
└── test_data/
    └── m2_record/                   # 24 файла .rd2 — реальная запись для M2
```

---

## 🧩 Компоненты

### 1. main.py — CascadeSpectrumViewer

Главный класс модуля. Отвечает за:

- Загрузку данных из .rd2 файлов
- Построение 3D графика
- Интерактивное управление (плоские кнопки-сегменты `Button` с рамкой `UI['border']`)
- Тултип 3D-каскада (частота · значение · зона ISO)

#### Ключевые методы

| Метод | Назначение |
|-------|------------|
| `_make_button(rect, ...)` | Плоская кнопка-сегмент `Button`: цвет `color`, рамка `UI['border']` (0.8), спины скрыты, hover-цвет |
| `_apply_layout()` | Компоновка: 2D — `left=0.08, right=0.71, bottom=0.11`; 3D — `left=0.03, bottom=0.08, top=0.89`, `zoom=CASCADE_3D_ZOOM=1.10` |
| `plot_empty()` | Стартовое окно: пустые оси, инструкция, все панели |
| `load_spectra(sensor_id, filter_type)` | Загрузка и FFT анализ данных |
| `_load_from_archives(sensor_id, channel)` | Загрузка выбранных архивов; HIGH — всегда |
| `_spectrum_for(arch, sensor, channel)` | Спектр записи с кэшем (label, sensor, channel) |
| `_channel_click(mode)` | Переключение канала HIGH/FILTER/BOTH |
| `_display_series(label)` | Ряды для отрисовки (BOTH → HIGH + FILTER) |
| `_iso_for(label)` | ISO-уровень и зона — всегда по HIGH |
| `_draw_lines()` | Отрисовка спектров и маркеров; в 3D — единый цвет `CASCADE_3D_COLOR = '#00FF66'`, в 2D — по зонам ISO |
| `_setup_axes()` | Настройка осей и легенды |
| `_add_buttons()` | Создание кнопок датчиков, Bands, Peaks, Y/dB/Hz/Огиб. |
| `_add_right_panel()` | Верхняя строка из 3 равных кнопок («Выбрать архивы» / «Retrospective» / «Monitor»), каналы, список архивов, индикатор ISO, заключение |
| `_show_monitor(event)` | Открыть окно Monitor (`monitor_window.open_monitor_window`) |
| `_show_progress(total)` / `_hide_progress()` | Окно прогресса `ParseProgressWindow` (`progress_window.py`): полоса, счётчик, «Отмена», журнал |
| `_emit_progress()` / `_drain_progress_events()` | События воркера через `queue.Queue` → журнал/счётчик в главном потоке |
| `_set_mode(target)` | Переключение 2D ⇄ 3D (2D требует ровно 1 запись) |
| `_update_mode_btn()` | Подсветка активной из двух кнопок режима |
| `_update_checkboxes()` | Список архивов: окно 14 строк, крупные чекбоксы (`CHECKBOX_MARKER_SIZE = 42`), 8 зон, номер, мм/с |
| `_layout_archive_rows(window)` | Геометрия строк и колонок списка (маркер, подпись, зоны, номер, мм/с) |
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

### 1a. KUBATRON – Monitor (`monitor_window.py`, `kubatron/monitor/`, `config/monitor.json`)

Оперативный мониторинг 57 ВЭУ для дежурного персонала 24/7. Окно Monitor
читает **только БД**; выбор сетевой папки и фоновый парсинг — в окне
Retrospective (v1.17.0). Подробное описание — `docs/KUBATRON_MONITOR.md`.

```
RetrospectiveWindow (панель «Путь к архивным записям»)
  → MonitorService (daemon-поток, каждые 30 мин / «Проверить сейчас»)
      → scan_and_import(root, store, start_date=startup_date)
          → collect_candidates(): os.walk + onerror, 4 подкаталога, фильтр дат,
            метаданные из имени/пути, группировка .rd2
          → сверка с SQLite: (WTG, № записи, дата) и source_path
          → MultiSensorRD2Parser / ArchiveReader + adapt_archive_result
          → import_parsed_archive(): виброскорость 10–1000 Гц, зоны A/B/C/D
      → события log / scan_started / scan_finished → queue.Queue
      → RetrospectiveWindow: root.after(150, _drain_scan_events) → refresh()
  → MonitorWindow (только БД): build_ranking(store) → canvas-дашборд 57 строк
      (шкалы общего вибросостояния, пороги 2.3/4.5/7.8, Δ/тренд, «Записей»,
        бейджи NEW / ⚠ NEW / FLEET / ⚠Z, baseline_z), нижняя панель 8 датчиков
        (среднее мм/с, зона, %)
```

| Компонент | Назначение |
|-----------|------------|
| `config/monitor.json` | интервал 30 минут, 4 подкаталога, WARNING-папки, расширения, 57 ВЭУ, шкала 0…10 мм/с, `delta_epsilon` |
| `kubatron/monitor/scanner.py` | `collect_candidates`, `extract_metadata`, `scan_and_import`, `ScanResult` |
| `kubatron/monitor/ranking.py` | `build_ranking` (средние по всем записям ВЭУ, `overall_velocity`, `shares` %, тренд по половинам, `is_new`/`is_warning`, baseline `baseline_z`/`fleet_outlier`/`outlier_sensors`), `TurbineRank`, `gradient_color`, `format_trend` |
| `kubatron/store/baseline.py` | baseline по парку: `robust_stats`, `z_score`, `filter_reference_records`, `compute_baseline`, `update_baselines`, `evaluate_record`, `fleet_outliers`, `load_baseline_config` (`config/baseline.json`) |
| `kubatron/monitor/service.py` | `MonitorService`, `load_monitor_path`/`save_monitor_path` (`monitor_path` в `~/.kubatron_settings.json`); используется Retrospective |
| `monitor_window.py` | `MonitorWindow` (только БД, автообновление раз в 2 с), `open_monitor_window`, `close_monitor_window` |
| `retrospective_window.py` | панель сканирования: «Путь к архивным записям», «Проверить сейчас», статус, окно журнала, `MonitorService`, `close()` |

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

Фасад над ядром M3 (`kubatron.analysis`) и `kubatron.store.scales`.
С v1.20.0 `main.py` вызывает M3 напрямую, а класс сохранён для обратной
совместимости тестов и внешнего API.

| Метод | Назначение |
|-------|------------|
| `calculate_rms(values)` | Исторический расчёт RMS по окнам (в UI не используется) |
| `calculate_spectrum(values, fs)` | FFT → `compute_spectrum(window='none', detrend=False)` без DC (Nyquist-бин не удваивается) |
| `determine_zone(rms)` | Зона по ISO 10816 → `zone_for_velocity` (пороги из `config/quality_gates.json`, границы ≤) |
| `find_spectrum_peaks(freq, amp)` | Исторический топ-N пиков (в UI не используется) |
| `accel_spectrum_to_velocity(freq, amp)` | Спектр ускорения → виброскорость (мм/с), M3 |
| `iso_velocity_rms(freq, amp)` | СКЗ виброскорости в полосе 10–1000 Гц → `velocity_rms(unit_scale=1.0, enbw=1.0)`, полоса из конфига |
| `to_g(values)` | м/с² → g (для отображения), M3 |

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
ZIP / RWD / каталог
    │
    ▼
_read_records(): ArchiveReader().read() (M0) + адаптер → KubatronRecordAdapter
    └─ fallback: MultiSensorRD2Parser.parse() (KUBATRON_LEGACY_PARSER=1 — первым)
    │
    ├── HIGH  (Fs 2560/5120/10240) ──► spectra_high ──► ISO-зона, индикатор
    ├── FILTER (Fs 25600)          ──► spectra_alt  ──► ВЧ-диагностика
    └── LOW   (Fs 64/128/256)      ──► не используется для ISO
    │
    ▼
_spectrum_points() → compute_spectrum(window='none', detrend=False) → [(freq, amp), ...]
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
# Кнопки (плоские сегменты Button с рамкой UI['border'])
'#00897B'  # Active (btn_on), hover '#4DB6AC' (btn_on_hover)
'#465056'  # Inactive (btn), hover '#56636A' (btn_hover)
'#56636A'  # Ghost (btn_ghost), hover '#71838F' (btn_ghost_hover)
'#B5544A'  # Danger (btn_danger) — «Очистить список», hover '#C6685D'
'#5A6065'  # UI['border'] — рамка кнопок, легенды, индикатора, чекбоксов

# 3D-каскад
CASCADE_3D_COLOR = '#00FF66'   # линии каскада в 3D (в т.ч. FILTER в BOTH, тренды)
CASCADE_3D_LINEWIDTH = 0.9
CASCADE_3D_ALPHA = 0.95
CASCADE_3D_ZOOM = 1.10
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
layout_2d = dict(left=0.08, right=0.71, top=0.872, bottom=0.11)
layout_3d = dict(left=0.03, right=0.71, top=0.89, bottom=0.08)  # + set_box_aspect(zoom=1.10)

# Список архивов
ARCHIVE_ROWS = 14           # Видимых строк в окне списка
ARCHIVE_LIMIT = 60          # Максимум архивов за один разбор (0 — без лимита)
CHECKBOX_MARKER_SIZE = 42   # Площадь маркера чекбокса, pt^2 (~x2 по стороне)

# Monitor (config/monitor.json)
poll_interval_minutes = 30  # Интервал фоновой проверки папки архива
turbine_count = 57          # ВЭУ в рейтинге (WTG01…WTG57)
scale_max_mm_s = 10.0       # Верх шкалы виброскорости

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

## ⚡ Производительность разбора и импорта

- **Быстрый путь парсинга** — `kubatron/parsers/channel_data.py:
  parse_numeric_rows()`: числовые строки канала разбираются `np.loadtxt`
  (`usecols=(0,1,2)`, `dtype=float`); при любой нестандартной строке
  (`nan`/`inf`, пустое поле, другое число столбцов, переполнение int64) —
  откат на прежний построчный цикл, счётчики `dropped_rows`/`invalid_rows`
  сохраняются. Общий helper используют `parse_channel_text`, `RD2Parser`,
  `RD2ParserFromContent`.
- **Потоки на каналы** — `ArchiveReader._read_zip_handle` и
  `MultiSensorRD2Parser._parse_zip`: при `PARALLEL_MIN_CHANNELS = 4`
  каналах (и `os.cpu_count() > 1`) — `ThreadPoolExecutor` до
  `MAX_PARSE_WORKERS = 4` потоков; каждый воркер открывает свой `ZipFile`,
  результаты применяются в порядке исходного списка (каналы, ошибки,
  метаданные).
- **Потоки на FFT** — `kubatron/store/ingest.py: extract_levels()`: расчёт
  виброскорости по датчикам 01–08 в пуле до 4 потоков при ≥ 100 000
  отсчётов (`_PARALLEL_MIN_SAMPLES`); `get_sensor_data()` вызывается в
  главном потоке, порядок `SensorLevel` — 01…08.
- **Пакетная запись в БД** — `Store.ensure_schema(conn)` (схема применяется
  один раз на Store), `Store.upsert_record(..., conn=None)`,
  `import_parsed_archive(..., conn=None)`; `main._parse_worker` и
  `scan_and_import` используют одно соединение на пакет/скан; уровни
  датчиков пишутся одним `conn.executemany` (`Store._upsert_record`).
- **Один sha256 на файл** — `main._parse_worker` и
  `kubatron/monitor/scanner.py` (`hash_cache`, `hash_used`) считают
  `file_sha256` однократно; хэш передаётся только первой записи файла
  (RWD-контейнер), последующим — пустой (нормализуется в `None`).
- Замер на `D:\RAW_DATA` (6 CPU): плоский ZIP 7.7 МБ — 1.40 → 0.84 с
  (1.7×), RWD 38.7 МБ (5 записей) — 12.15 → 3.81 с (3.2×),
  `extract_levels` — 53 → 21 мс (2.6×), `scan_and_import` RWD — 4.33 с.
- **Миграция БД v1→v2 и baseline (v1.21.0)** — `Store._migrate_columns`:
  `ALTER TABLE records ADD COLUMN operating_mode` + бэкфилл через M4
  (конфиг качества читается один раз); на копии реальной БД (17725 записей,
  141800 уровней, 56 ВЭУ) — миграция 0.48 с, `update_baselines(store)` —
  2.36 с (111 строк baseline у 14 ВЭУ с достаточным окном),
  `update_baselines(store, wtg_id)` — ~62 мс (вызывается при импорте),
  `build_ranking` — ~2.1 с (только по `change_token`, не каждые 2 с),
  `PRAGMA integrity_check` — ok.
- **Схема БД v3 и журнал сканирования (v1.22.0)** — таблица `scan_runs`
  (история сканов, `day` — локальная дата завершения) и индексы
  `idx_records_created`, `idx_records_wtg_created`, `idx_scan_runs_day`;
  `records.created_at` — UTC, отчётные сутки — локальные `[00:00, 00:00)`
  (`local_day_bounds_utc`/`local_to_utc_str`, фильтр по индексу);
  `probe_db_file` — read-only проба (`?mode=ro`, fallback `PRAGMA
  query_only=ON`, файл не создаётся); `journal_stats`, `records_added_on`,
  `scan_runs_on`, `count_added_last_hours`; `MonitorService._scan_once`
  пишет `scan_runs`; окно «Журнал сканирования» (карточки СЕГОДНЯ/7/30 дней,
  фильтр ВЭУ, график 30 суток с кликом и тултипом, детали дня, лог),
  угловое меню Retrospective и диалог БД с инфоблоком.
- **Окно «Настройка подключения БД» (v1.22.1)** — `db_dialog.py`:
  `DIALOG_WIDTH = 460`, `DIALOG_HEIGHT = 310`, chrome-заголовок «Настройка
  подключения БД», крупный «База данных SQLite <версия>»
  (`sqlite_library_version()` — `sqlite3.sqlite_version`, не хардкод),
  инфоблок из 4 строк высотой `info_block_height()` (метрики шрифта),
  кнопки в один ряд [Выбрать файл…][ОК][Отмена]; фоновая пластина
  `progress_window._build_plate_image(width, height)` параметризована
  (дефолты 392×262 — окно прогресса и эталоны не изменены);
  `probe_db_file()` возвращает поле `sqlite_version`.
- **Журнал сканирования v1.22.2** — окно 1180×570 (минимум 980×470),
  «Всего в БД» под кнопками фильтра, `_PillScrollbar` в логе и «Деталях
  дня», тултип столбца в две строки; карточки «СЕГОДНЯ»/«ЗА 7 ДНЕЙ»/«ЗА 30
  ДНЕЙ» с hover и выбором периода графика (1/7/30 столбцов, адаптивные
  `xlim`, ширина столбцов и подписи X), совместно с фильтром ВЭУ; итоги
  сканов за 1/7/30 суток (`scan_*_1d/7d/30d` в `Store.journal_stats`);
  автоскрытие по `FocusOut` (отложенная проверка `_check_journal_focus`)
  и клику по окну Retrospective вне журнала.
- **Retrospective v1.22.3** — цветные бейджи зон в выделенной строке
  таблицы: оверлей `tk.Canvas` (`_zone_badges`) поверх ячейки «Зоны 01–08»
  (`ttk.Treeview` не красит часть текста ячейки), 8 плашек со скошенными
  углами: буква и рамка цветом зоны (`ZONE_BADGE_COLORS`), тёмный фон
  `ZONE_BADGE_BG`, серое «—» для `NOT_COMPUTED`; фон Canvas под цвет строки
  (`ZONE_BADGE_SELECTED_BG` для выделения, `ZONE_TAG_BG` по тегу
  `zone_B/C/D`); показ только для видимой целиком строки
  (`_zone_badge_bbox`), обновление при прокрутке (`_on_tree_wheel`,
  `_on_table_scroll`), ресайзе (`<Configure>`) и выборе; кэш без
  перерисовки при той же записи/размере. Заголовок гистограммы —
  `WTG1 — Статистика зон A/B/C/D (записей: N)` (`_zone_hist_title`);
  числа над столбцами — вертикальные (`HIST_BAR_LABEL_ROTATION = 90`),
  из реальных счётчиков, `HIST_YLIM_TOP = 125`, тики 0…100.
- **Retrospective v1.22.4** — бейджи зон при прокрутке: раскладка
  `ttk.Treeview` обновляется на idle, поэтому прокрутка идёт через
  `_scroll_tree` (сравнение `yview()` до/после, `_hide_zone_badges_keep_cache`,
  `_schedule_zone_badges_update` → `after_idle` с коалесценцией, возврат по
  новому `bbox` без перерисовки, отмена job в `_hide_zone_badges`/`close()`);
  цифры гистограммы — `HIST_BAR_LABEL_PADDING = 2` (≈ 2.8 px).
- **Единый стиль кнопок v1.22.4** — `ui_buttons.py`: `lighten`/`darken`,
  `style_flat_button(btn, hover, active)` (tk.Button: `relief=FLAT`, `bd=0`,
  hover светлее, нажатие темнее, disabled не реагирует),
  `set_button_base(btn, color, hover, active)` (программная смена базового
  цвета — шестерёнка, фильтр журнала), `FlatButton(matplotlib.widgets.Button)`
  (press-эффект `darken(color)`, синхронная отрисовка через blit/перерисовку
  холста, `eventson=False` — без эффекта). Используется
  в `retrospective_window.py`, `db_dialog.py`, `monitor_window.py`, `main.py`
  (все кнопки главного окна через `_make_button`); `progress_window.py` —
  свои картинки normal/hover/active/disabled.
- **Мониторинг папки v1.23.0** — журнал Retrospective: под «Всего в БД» —
  поле «Интервал, мин» + «Применить» (`_apply_poll_interval` →
  `validate_poll_interval` → `MonitorService.set_interval`, ключ
  `monitor_poll_interval_minutes` в `~/.kubatron_settings.json`) и кнопка
  «Полный скан» (`_check_full_scan` → `check_now(full=True)`);
  `config/monitor.json` — опциональные `min/max_poll_interval_minutes`,
  `lookback_minutes`, `settle_seconds`; `scanner.py` — `file_freshness_ts`
  = max(`mtime`, `st_birthtime`/`st_ctime`), `collect_candidates(newer_than,
  include_old)` (в режиме мониторинга ветки не отсекаются, свежий файл —
  кандидат независимо от даты), `ScanResult` — `already_in_db`, `deferred`,
  `ignored_outside`; `service.py` — `_newer_than` (lookback на первом скане,
  далее `last_check_at − запас`), лог «Проверка папки: …» / «Полный скан
  папки: …»; `main._show_monitor` передаёт путь к БД из настроек,
  `MonitorWindow.set_db_path` синхронизирует окно Monitor при смене БД
  в Retrospective.

---

**Версия документа:** 1.6  
**Дата:** 2026-12-22
