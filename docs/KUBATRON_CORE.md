# Ядро анализа KUBATRON (M0–M5)

Конспект модулей `kubatron/`: что они делают, какие правила соблюдают
и где лежат числа. Пакет не зависит от интерфейса и использует только
`numpy`.

> **Статус на v1.22.1:** этапы **M0–M6 и M9 готовы** (код + тесты),
> **M7, M8, M10 — частично** (M6 закрыт: SQLite схема v3 (`scan_runs`,
> история сканов), Retrospective с журналом сканирования (сутки
> 00:00–00:00), Monitor, baseline по парку — медиана/MAD, окно 8 недель,
> только `WORKING`; M9 закрыт: UI читает архивы через M0, качество M1,
> считает спектр, виброскорость и зоны через M3). Каноническая таблица статусов
> и приоритет следующего этапа — **`docs/STATUS.md`**. При расхождении
> прав `docs/STATUS.md`, а не этот конспект. Детальный план этапов
> и проект SQLite для M6 — `docs/KUBATRON_IMPLEMENTATION_PLAN.md`.

---

## 1. Назначение и границы

`kubatron/` — слой анализа между файлами записей и интерфейсом:

```text
ZIP / .rd2
   → M0: чтение и метаданные
   → M1: можно ли анализировать эти данные
   → M2: какие частоты искать и что из них можно выводить
   → M3: статистики, спектр, пики, виброскорость
   → M4: в каком режиме сделана запись
   → M5: огибающая, кепстр, ШИМ — на той же модели частот
```

Правила, общие для всех модулей:

- числа (передаточное число, зубья, пороги, полосы) не хранятся в коде —
  только в `config/`;
- RPM берётся из конкретной записи, а не из константы;
- если данных недостаточно, модуль возвращает честный отказ
  (`NOT_COMPUTED`, `NOT_RESOLVABLE`, `OUT_OF_BAND`, `MODE_UNKNOWN`),
  а не «красивый» вывод;
- единицы величин проверяются до расчёта зон и порогов.

---

## 2. Структура пакета

| Модуль | Этап | Назначение |
| --- | --- | --- |
| `kubatron/parsers/archive_reader.py` | M0 | чтение ZIP, RWD, каталога, одиночного `.rd2`; CRC-32 |
| `kubatron/parsers/channel_data.py` | M0 | `ChannelData`, `RecordData`, `ArchiveResult`, статусы |
| `kubatron/parsers/header_parser.py` | M0 | единый разбор 5-строчной шапки, `HeaderParserMixin` |
| `kubatron/quality/basic_checks.py` | M1 | 10 базовых проверок канала и записи |
| `kubatron/quality/gates.py` | M1 | 12 гейтов, серьёзности, матрица блокировки методов |
| `kubatron/quality/checker.py` | M1 | `QualityChecker`, `QualityReport`, раздел B |
| `kubatron/quality/zone_audit.py` | M1 | единицы, `NOT_COMPUTED`, отображение зон |
| `kubatron/quality/operating_mode.py` | M4 | `TEST` / `WORKING` / `STANDSTILL` / `UNKNOWN` |
| `kubatron/analysis/frequency_model.py` | M2 | частоты от RPM записи, подшипники, ШИМ |
| `kubatron/analysis/resolvability.py` | M2 | `RESOLVED` / `AMBIGUOUS` / `NOT_RESOLVABLE` / `OUT_OF_BAND` |
| `kubatron/analysis/analysis_stat_spectrum.py` | M3 | статистики, спектр, пики, виброскорость |
| `kubatron/analysis/envelope.py` | M5 | полоса демодуляции, спектр огибающей, пики подшипников |
| `kubatron/analysis/cepstrum.py` | M5 | кепстр, кефренция → частота повторения |
| `kubatron/analysis/pwm.py` | M5 | наблюдаемость полосы ШИМ 2–4 кГц |

---

## 3. M0 — чтение записей

### Форматы

| Источник | Что читается |
| --- | --- |
| ZIP | 24 файла `.rd2`: 8 датчиков × 3 фильтра (`FILTER`, `LOW`, `HIGH`) |
| RWD | архив с той же структурой каналов |
| каталог | набор файлов `.rd2` на диске |
| одиночный `.rd2` | одна запись одного датчика и фильтра |

### Шапка записи

Первые пять строк каждого файла разбираются один раз и одинаково
для всех слоёв приложения (`HeaderParserMixin`):

| Строка | Поля |
| --- | --- |
| 1 | ID замера, дата/время, парк, WTG, датчик |
| 2 | Sampling Time, Sampling Frequency, Samples, Duration |
| 3 | Generator Speed, Active Power, Wind Speed, Cumulative Power |
| 4 | Device, Serial Number, MAC, IP, FW version |
| 5 | Number of Configuration, Configuration Table Version, Layout Version, Exception Applied, PLC IP |

Поддерживаются оба встречающихся варианта: с названиями полей
(`Sampling Frequency, 25600, Hz`) и старый позиционный формат.

### Модель данных

- `ChannelData` — один канал: отсчёты, `fs`, метаданные, имя фильтра;
- `RecordData` — запись: набор каналов и общая шапка;
- `ArchiveResult` — результат чтения архива целиком.

Ошибки чтения не маскируются: повреждённый архив получает статус
`ARCHIVE_CORRUPTED`, а не пустые данные.

---

## 4. M1 — контроль качества

### Базовые проверки (10)

| Код | Что проверяется |
| --- | --- |
| `IDX_GAP` | пропуски в индексах отсчётов |
| `TIME_STEP_MISMATCH` | шаг времени не соответствует `1/fs` |
| `LENGTH_MISMATCH` | число отсчётов не совпадает с шапкой |
| `DURATION_MISMATCH` | длительность не совпадает с `Samples/fs` |
| `NON_FINITE` | `NaN` или `Inf` в данных |
| `CLIPPING_ABSOLUTE` | абсолютный клиппинг по порогу канала |
| `CLIPPING_PLATEAU` | «полка»: повторение максимума |
| `RMS_TOO_LOW` | СКЗ ниже минимального уровня |
| `DEVICE_ID_INCONSISTENT` | разные ID устройства внутри архива |
| `RPM_MISSING` | в шапке нет оборотов |

### Гейты (11)

| Код | Смысл |
| --- | --- |
| `ARCHIVE_CORRUPTED` | архив не читается или повреждён |
| `SPEED_TEST_MODE` | обороты в тестовом диапазоне 400–600 об/мин |
| `WIND_SPEED_NOT_POPULATED` | скорость ветра не заполнена |
| `STATIONARY_PROBABLY` | запись похожа на стоянку |
| `CONFIG_EXCEPTION_ACTIVE` | `Exception Applied` не равно 0 |
| `LAYOUT_INCOMPLETE` | Layout не соответствует ожидаемому |
| `ENVELOPE_RESOLUTION_INSUFFICIENT` | `df` слишком велик для огибающей |
| `PWM_BAND_NOT_OBSERVABLE` | полоса ШИМ выше Найквиста |
| `METALSCAN_BIT_FAIL` | бит MetalSCAN не выставлен |
| `CHANNEL_CONFIG_UNEXPECTED` | неожиданная конфигурация канала |
| `EXTENDED_RECORD_CONFIG` | расширенная запись (другая длительность) |

Сработавший гейт блокирует не весь анализ, а конкретные методы
(`GATE_BLOCKED_METHODS`): например, `SPEED_TEST_MODE` запрещает тренды,
парк и baseline, но не запрещает посмотреть спектр одной записи.

### Серьёзности и статусы

| Понятие | Значения |
| --- | --- |
| `Severity` | `INFO`, `WARNING`, `BLOCK` |
| `GateStatus` | `PASS`, `FIRED`, `NOT_EVALUATED`, `ERROR` |
| `GateScope` | `ARCHIVE`, `RECORD`, `CHANNEL`, `METHOD` |

`NOT_EVALUATED` и `ERROR` — это не «всё хорошо»: причина пишется
в отчёт, а не скрывается.

### Зоны ISO

Зона A/B/C/D считается только по виброскорости в мм/с.
Если единицы не подтверждены, возвращается `NOT_COMPUTED`,
а интерфейс показывает «—». Пороги зон — в
`config/quality_gates.json`, раздел `zones.velocity_mm_s`.

---

## 5. M2 — частотная модель и разрешимость

### Частоты от RPM записи

`FrequencyModel(rpm)` строит признаки для конкретной записи:

| Признак | Формула |
| --- | --- |
| `1X_HSS` | `rpm / 60` |
| `2X_HSS` | `2 × f_HSS` |
| `1X_LSS` | `f_HSS / 106.404` |
| `3P_LSS` | `3 × f_LSS` |
| `planet1` | `4 × f_LSS` |
| `GMF3` | `29 × f_HSS` |
| `2xGMF3` | `2 × GMF3` |
| боковые GMF3 | `GMF3 ± k × f_HSS`, `k = 1, 2` |
| электрика | `100`, `150`, `200` Гц |
| подшипники | BPFO, BPFI, FTF, BSF по геометрии |
| ШИМ | 2000–4000 Гц (оценка) |

Передаточное число, число зубьев, полюса и геометрия подшипников —
в `config/kubatron_frequencies.json`. В коде этих чисел нет.

### Подшипники

- `source: unknown` или отсутствие геометрии — подшипник пропускается
  (`skipped_bearings`);
- `verified: false` — частота рассчитывается, но в выводы не попадает;
- два подшипника с одинаковым отношением `d_b/D` могут быть неразличимы
  (`inseparable_with`), это отдельный запрет на вывод.

### Разрешимость

| Статус | Условие |
| --- | --- |
| `RESOLVED` | расстояние до соседней линии `Δ ≥ 3·df` |
| `AMBIGUOUS` | `2·df ≤ Δ < 3·df` |
| `NOT_RESOLVABLE` | `Δ < 2·df` |
| `OUT_OF_BAND` | частота выше Найквиста канала |

Вывод (`conclusion_allowed`) разрешён только если одновременно:

- статус `RESOLVED` или `AMBIGUOUS`;
- наблюдаемость `NORMAL`;
- для подшипника геометрия подтверждена (`verified: true`);
- нет неразличимого двойника;
- нет коллизии, блокирующей вывод.

### Проверка на реальной записи

Запись 38408, WTG37, 1123 об/мин, 24 канала:

| Статус | Количество |
| --- | --- |
| `RESOLVED` | 246 |
| `AMBIGUOUS` | 29 |
| `NOT_RESOLVABLE` | 101 |
| `OUT_OF_BAND` | 188 |
| Выводов разрешено | 224 |

Подшипники 6036 и NU236 пропущены (нет геометрии); 32038, 32238,
230/980 и 231/630 рассчитаны, но не подтверждены и в выводы не попали.

---

## 6. M3 — статистика и спектр

### Статистики канала

`compute_statistics(values, fs)` возвращает:

| Величина | Смысл |
| --- | --- |
| `rms` | СКЗ сигнала |
| `peak` | максимальное абсолютное значение |
| `crest` | пик-фактор `peak / rms` |
| `kurtosis` | эксцесс (нормальное распределение ≈ 3) |
| `skewness` | асимметрия |
| `peak_to_peak` | размах |
| `outliers_4rms_per_1000` | выбросы > 4·СКЗ на 1000 отсчётов |
| `outliers_6rms_per_1000` | выбросы > 6·СКЗ на 1000 отсчётов |
| `zero_crossing_rate` | частота пересечений нуля |

### Спектр

`compute_spectrum(values, fs)`:

- окно Ханна;
- нормировка `|X| / Σw`;
- удвоение амплитуд, кроме постоянной составляющей;
- последний бин делится на 2 при чётном числе отсчётов;
- `enbw = 1.5` для окна Ханна и `1.0` без окна.

### Пики

`find_peaks(spectrum)` ищет локальные максимумы и оценивает prominence
без `scipy`:

- порог `prominence ≥ 5 %` от максимальной амплитуды;
- минимальное расстояние между пиками задаётся в герцах;
- `classify_peaks(peaks, resolution)` привязывает пик к признаку M2
  с допуском `max(3·df, uncertainty_hz)`.

### Виброскорость

`accel_spectrum_to_velocity(freq, amp, unit_scale)` и `velocity_rms(...)`:

```text
v = a · unit_scale / (2πf) · 1000     [мм/с]
СКЗ = sqrt(0.5 / enbw · Σv²)
```

`unit_scale` — множитель приведения ускорения к м/с²: `1.0` для SMP12C
(сырые данные в м/с²), `G_TO_MS2 = 9.80665` для данных в g. `analyze_channel`
по умолчанию использует `unit_scale=1.0` (окно Ханна, `enbw=1.5`);
`to_g(values)` пересчитывает ускорение в g для отображения.

Полоса по умолчанию — 10–1000 Гц (`velocity_band()` из
`config/kubatron_frequencies.json`). Именно эта величина сравнивается
с зонами A/B/C/D (`kubatron.store.scales.zone_for_velocity`, пороги
`zone_thresholds()` из `config/quality_gates.json`, границы включительно).

### Полосные статистики

Полосы LF / MF / HF / VHF берутся из `analysis_bands_hz`.
`compute_band_statistics` считает СКЗ и долю энергии в каждой полосе,
`band_ratios` — отношения полос (например, HF/LF).

---

## 7. Конфигурация

| Файл | Что задаёт |
| --- | --- |
| `config/quality_gates.json` | RPM test/working/stationary, клиппинг, СКЗ-минимум, «полка», огибающая, ШИМ, план каналов, допуски, зоны |
| `config/kubatron_frequencies.json` | передаточное число, зубья, полюса, электрика, подшипники (включая `SG3X_HSS`), полосы, допуски, наблюдаемость, коллизии, секция `envelope` |

Путь можно переопределить переменными окружения
`KUBATRON_QUALITY_CONFIG` и `KUBATRON_FREQUENCY_CONFIG`.
При отсутствии обязательного раздела модуль выбрасывает ошибку
конфигурации, а не подставляет «запасное» число.

---

## 8. Тесты

| Файл | Что покрывает | Тестов |
| --- | --- | --- |
| `tests/test_kubatron_parser.py` | M0: шапка, каналы, архивы | 23 |
| `tests/test_quality_gates.py` | M1: проверки, гейты, зоны | 32 |
| `tests/test_resolvability.py` | M2: частоты, коллизии, выводы | 26 |
| `tests/test_stat_spectrum.py` | M3: статистики, спектр, пики, виброскорость (`unit_scale`, `to_g`) | 21 |
| `tests/test_operating_mode.py` | M4: режимы и гейт `MODE_UNKNOWN` | 19 |
| `tests/test_m5_methods.py` | M5: огибающая, кепстр, наблюдаемость ШИМ | 16 |

Запуск:

```powershell
cd D:\Coding\minimodul_4-7
python -m pytest -q --no-header -p no:cacheprovider
```

Полный набор проекта — 601 тест. Реальная запись для проверки M2:
`test_data/m2_record/` (24 файла `.rd2`).

---

## 9. Пример использования

```python
from kubatron.analysis import FrequencyModel, resolve_channel
from kubatron.analysis import compute_spectrum, find_peaks, classify_peaks
from kubatron.parsers import read_archive

archive = read_archive(r'D:\RAW_DATA\SMP_20251202_38408.zip')
record = archive.records[0]
channel = record.channel(2, 'HIGH')

model = FrequencyModel()
resolution = resolve_channel(channel, model=model, rpm=1123.0)
spectrum = compute_spectrum(channel.values, channel.fs)
peaks = classify_peaks(find_peaks(spectrum, count=10), resolution)

for peak in peaks:
    mark = 'вывод' if peak.conclusion_allowed else 'только упоминание'
    print(f'{peak.frequency_hz:8.2f} Гц  {peak.feature_label:24s} {mark}')
```

---

## 10. Статус этапов и план M6–M10

### Что уже сделано

| Этап | Статус | Результат |
| --- | --- | --- |
| M0 | готово | `kubatron/parsers/`: ZIP/RWD/каталог/`.rd2`, CRC-32, `ARCHIVE_CORRUPTED`, единая шапка, `ChannelData`/`RecordData` |
| M1 | готово | `kubatron/quality/`: 10 проверок, 12 гейтов (включая `MODE_UNKNOWN`), `INFO/WARNING/BLOCK`, матрица блокировки методов, зоны `NOT_COMPUTED` |
| M2 | готово | `FrequencyModel` от RPM записи, подшипники, ШИМ, `RESOLVED/AMBIGUOUS/NOT_RESOLVABLE/OUT_OF_BAND`, коллизии |
| M3 | готово | статистики, спектр с окном Ханна и ENBW, пики без `scipy`, виброскорость 10–1000 Гц, полосные статистики |
| M4 | готово | `kubatron/quality/operating_mode.py`: `TEST/WORKING/STANDSTILL/UNKNOWN`, гейт `MODE_UNKNOWN` блокирует тренды/парк/baseline, поле `operating_mode` в отчёте |
| M5 | готово | `kubatron/analysis/envelope.py`, `cepstrum.py`, `pwm.py`: демодуляция, кепстр и ШИМ на `FrequencyModel`; подшипник `SG3X_HSS` в конфиге |
| M6 | готово | `kubatron/store/` (SQLite схема v3: `records.operating_mode`, `sensor_levels`, кэш `baselines`, история сканов `scan_runs` + индексы по `created_at`; `scales.py`, `ingest.py`, `baseline.py`, `probe_db_file`, `sqlite_library_version`, `journal_stats`/`records_added_on`/`scan_runs_on`/`count_added_last_hours`, локальные сутки `local_day_bounds_utc`), `config/baseline.json`: медиана/MAD/p05/p95, окно 8 недель, только `WORKING`, RPM ±1 %, мощность ±10 %, leave-one-out, `z = (x − медиана)/(1.4826·MAD)`, выброс парка — `|z| ≥ 3.0` по ≥ 2 датчикам, честные отказы; Retrospective (угловое меню, журнал сканирования, детали дня, сутки 00:00–00:00), диалог БД «Настройка подключения БД» 460×310 (версия SQLite, инфоблок из 4 строк, кнопки в один ряд, v1.22.1), Monitor (бейдж `FLEET`/`⚠Z`), сканирование сетевой папки (v1.21.0), история сканов (v1.22.0) |
| M9 | готово | `main.py`: чтение архивов через M0 `ArchiveReader` + адаптер первым (старый `MultiSensorRD2Parser` — fallback, `KUBATRON_LEGACY_PARSER=1`), `QualityReport` (M1) и режим (M4) в фоновом воркере, маркер `⚠` и строка «Качество: …» в UI; расчёты на M3 (`compute_spectrum`, `velocity_rms`, `zone_for_velocity`), пороги и полоса из конфига; `VibrationAnalyzer` — фасад над M3 (v1.20.0); M2/M5 в UI |
| M10 | частично | `analysis/sensor_map.py` (кинематика, семейства, BPFO/BPFI HSS), чекбоксы семейств в 2D, сигнатура `BEARING_HF`, график огибающей в UI с линиями BPFO/BPFI |

### План

| Этап | Статус | Задача | Критерий готовности |
| --- | --- | --- | --- |
| M6 | готово | Хранилище и baseline: SQLite `kubatron/store/`, Retrospective, Monitor, сканирование сетевой папки, baseline по парку | кэш спектров/статистик (необязательное ускорение) |
| M7 | частично | Baseline по парку, тренды, ранжирование записей, сигнатуры на данных M2–M3 | перенос сигнатур на M2–M3, дифдиагностика «преднатяг TRB vs EDM» |
| M8 | частично | Отчёт и CLI: Markdown/PDF, `python -m kubatron`, пакетный прогон | CLI-команда `analyze`; отчёт с ограничениями; код возврата |
| M9 | готово | Интеграция UI с `kubatron.*`: M0 `ArchiveReader` + адаптер первым (fallback — `parsers/rd2_parser.py`), `QualityReport`/режим M4 в UI, M2/M3/M5, `VibrationAnalyzer` — фасад над M3 | — |
| M10 | частично | Карта частот SG3.X и подсказки в UI | осталось: частоты по каждой записи (а не по первой); геометрия генератора для 7/8 (сейчас — явное допущение HSS) |

### Сделано в v1.11 (из «Ближайших задач UI»)

1. **Кепстр и ШИМ в окне.** Кнопка «Кепстр» (2D, 0–50 мс, линии периодов
   `1/GMF3`, `1/(2×BPFO)`, `1/BPFI`, `1/BPFO`) и строка наблюдаемости
   ШИМ 2–4 кГц для датчиков 6–8.
2. **Плашка `BEARING_HF` в обычном 2D** — при `HF/ref > 1` на датчиках 4/7/8
   с подсказкой включить «Огиб.».
3. **Допущение HSS помечено явно** — `assumed_sensors: [7, 8]` и плашка
   «геометрия генератора не подтверждена».

### Ближайшие задачи UI (v1.12 → v2.0)

1. **RPM по каждой записи.** `current_rpm` сейчас один на набор;
   при разных RPM в 3D и в трендах частоты должны считаться по записи.
2. **Геометрия подшипников генератора** для датчиков 7/8 — заменить
   временное использование геометрии HSS.
3. **Эталоны UI.** `tools/save_reference_shots.py` + `docs/releases/v1.11/shots/`
   — обновлять при каждом изменении внешнего вида (правило 22 в `KODA.md`).

### Приоритеты

1. **M8** — CLI (`python -m kubatron`) и пакетный отчёт; **M7** — сигнатуры
   на M2–M3, дифдиагностика «преднатяг TRB vs EDM».
2. **M10 (остаток)** — RPM по записи, геометрия генератора для 7/8.
3. **Кэш спектров/статистик** — необязательное ускорение M6.
4. **Мелкое** — унифицировать `ingest.py: _velocity_from_signal` на M3
   `compute_spectrum` (сейчас дублирует rfft).

### Общие требования к этапам

- числа — только в `config/`, в коде констант нет;
- при недостатке данных — честный отказ (`NOT_COMPUTED`, `NOT_RESOLVABLE`,
  `MODE_UNKNOWN`), а не «красивый» вывод;
- каждый этап закрывается тестами и обновлением `docs/KUBATRON_CORE.md`;
- UI не импортирует внутренние детали этапов — только публичные функции пакета.
