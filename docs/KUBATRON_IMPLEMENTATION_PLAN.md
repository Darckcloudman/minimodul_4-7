# KUBATRON — план реализации M0–M10

> **Проект:** KUBATRON v1.22.1, репозиторий `D:\Coding\minimodul_4-7`.
> **Канон статусов:** `docs/STATUS.md`. Этот документ — **детализация**:
> цель этапа, критерии приёмки, что осталось. При расхождении прав
> `docs/STATUS.md`.
> **Происхождение:** структура плана адаптирована из инженерного плана SMP12C
> с явного разрешения пользователя. Оценки, релизы и статусы — этого
> репозитория; чужой пакет, DAL/Postgres и `gui/` не используются.

---

## 0. Принципы планирования

1. **Этап закрыт только тестами.** «Работает на моей машине» не считается.
2. **Ядро без UI.** M0–M6 не импортируют `tkinter` и `matplotlib`.
3. **Один источник частот** — `config/*.json`; один источник версии —
   `kubatron/__init__.py`; один источник статуса — `docs/STATUS.md`.
4. **Честный отказ** — допустимый результат этапа. `NOT_COMPUTED`,
   `NOT_RESOLVABLE`, `OUT_OF_BAND`, `MODE_UNKNOWN` лучше выдуманного числа.
5. **Обратная совместимость UI.** Эталоны `docs/releases/` не ломаются
   молча: изменение → перегенерация + README релиза в том же коммите.

---

## 1. Сводная таблица этапов

| Этап | Статус | Результат | Тесты |
| --- | --- | --- | --- |
| M0 — парсер и модель данных | ✅ | `kubatron/parsers/` | 23 |
| M1 — контроль качества | ✅ | `kubatron/quality/` | 32 |
| M2 — частотная модель и разрешимость | ✅ | `frequency_model.py`, `resolvability.py` | 26 |
| M3 — статистики и спектры | ✅ | `analysis_stat_spectrum.py` (`compute_spectrum`, `velocity_rms`, `accel_spectrum_to_velocity`, `to_g`) | 21 |
| M4 — режим работы | ✅ | `operating_mode.py` + гейт | 19 |
| M5 — огибающая, кепстр, ШИМ | ✅ | `envelope.py`, `cepstrum.py`, `pwm.py` + UI | 16 + UI |
| M6 — хранилище и baseline | ✅ | `kubatron/store/` (SQLite схема v3 + `baseline.py`), `config/baseline.json`, `db_dialog.py`, `retrospective_window.py` (в т.ч. сканирование сетевой папки, угловое меню, журнал сканирования), `progress_window.py`, `monitor_window.py` (только БД) + `kubatron/monitor/` (KUBATRON – Monitor, бейдж `FLEET`/`⚠Z`, история сканов `scan_runs`) | 56 + 41 + 89 + 63 |
| M7 — сигнатуры и дифдиагностика | 🟡 | старый `analysis/diagnosis.py` | 21 |
| M8 — отчёт и CLI | 🟡 | отчёт в UI | — |
| M9 — UI на ядре `kubatron.*` | ✅ | `main.py`: M0 `ArchiveReader` + адаптер первым (старый парсер — fallback), `QualityReport`/режим M4 в UI; расчёты на M3 (`compute_spectrum`, `velocity_rms`, `zone_for_velocity`), пороги и полоса из конфига, `VibrationAnalyzer` — фасад; M2/M5, окно прогресса, окно Monitor | 72 + 22 + 14 |
| M10 — карта SG3.X в UI | 🟡 | `analysis/sensor_map.py` | UI |

Итого: 8 готово, 3 частично, 0 не начато. Число тестов — 601.

---

## 2. M0 — парсер и модель данных (✅)

**Цель:** любой архив SMP12C → `ArchiveResult` без потери информации
о качестве данных.

**Сделано:**

- `detect_archive_format` по содержимому (`rd2` / `rwd` / `mixed` /
  `single` / `directory` / `corrupted`);
- `ArchiveReader.read/read_directory`, вложенность до 3;
- `ChannelData` с фактическими `fs/n/duration/df`, `dropped_rows`,
  `invalid_rows`, `declared_n`, `is_truncated`;
- `RecordData` с 24 каналами и `missing_channels()`;
- CRC-32 → `ARCHIVE_CORRUPTED` без исключения;
- типы записей, включая `UNKNOWN`.

**Критерии приёмки:** 24 реальных файла читаются; обрезанный файл даёт
`df = fs/len`, а не `fs/N`; новый слой совпадает со старым `RD2Parser`
на контрольных файлах.

**Документ:** `docs/KUBATRON_PARSER.md`.

---

## 3. M1 — контроль качества (✅)

**Цель:** до любого анализа ответить, каким методам можно верить.

**Сделано:** 11 специальных гейтов + 10 базовых проверок; `GateResult`
со статусом `PASSED/FIRED/NOT_EVALUATED/ERROR`; матрица
`GATE_BLOCKED_METHODS`; `QualityReport.is_method_allowed`;
`section_b_markdown()` для отчёта; аудит зон ISO.

**Критерии приёмки:** каждый код срабатывает на своём дефекте;
`NOT_EVALUATED` не считается `PASSED`; конфиг читается без протечек кэша.

**Документ:** `docs/KUBATRON_QUALITY.md`.

---

## 4. M2 — частотная модель и разрешимость (✅)

**Цель:** из RPM и конфига получить частоты и честно сказать, что
разрешимо при данном `df`.

**Сделано:** `FrequencyModel` (`features`, `references`, `bearings`,
`skipped_bearings`, `unverified_bearings`); `FeatureResolution` с
`observability/reportable/conclusion_allowed`; коллизии и
`AMBIGUOUS_COLLISION`; `RecordResolution.to_markdown()`; подтверждённый
`SG3X_HSS` и явные `assumed_sensors` для 7/8.

**Критерии приёмки:** неподтверждённые подшипники не попадают в вывод;
`df` учитывается; GMF1/GMF2 — только кандидаты.

---

## 5. M3 — статистики и спектры (✅)

**Цель:** числовая база для отчёта без UI.

**Сделано:** `compute_statistics`, `compute_band_statistics`,
`band_ratios`, `compute_spectrum`, `find_peaks`, `classify_peaks`,
`velocity_rms`, `analyze_channel`.

**Критерии приёмки:** Hann с амплитудной коррекцией; отброс бинов 0–2
и > 0.45·Fs; ISO-полоса 10–1000 Гц только из FILTER_W/HIGH_W;
классификация пиков (FIXED_ELECTRICAL / SPEED_PROPORTIONAL / …).

---

## 6. M4 — режим работы (✅)

**Цель:** не смешивать тест, работу и стоянку.

**Сделано:** `classify_operating_mode` → `TEST` / `WORKING` /
`STANDSTILL` / `UNKNOWN`; гейт `MODE_UNKNOWN` блокирует
`TRENDS/FLEET/BASELINE`.

**Критерии приёмки:** границы 400/600/1400/30; отсутствие RPM → `UNKNOWN`,
а не «рабочий режим по умолчанию».

---

## 7. M5 — огибающая, кепстр, ШИМ (✅)

**Цель:** три метода, которые нельзя заменить общим RMS.

**Сделано:**

- `select_envelope_band` → `compute_envelope` (полосовой фильтр →
  Гильберт → вычитание среднего → rfft), `envelope_features`,
  `match_envelope_peaks`;
- `compute_cepstrum` + `cepstrum_peaks` (0–50 мс в UI);
- `pwm_observability` (2–4 кГц, overlap 1.0 / 0.28 / 0.0);
- UI: отдельные режимы 2D «Огиб.» и «Кепстр», взаимоисключающие;
  строка ШИМ только для 6/7/8; плашка ВЧ `HF/ref` в обычном 2D.

**Критерии приёмки:** `df_envelope > 1 Гц` → отказ; ШИМ при
`f_PWM > Nyquist` → отказ; кепстр не рисует зоны ISO и блокирует dB/мм/с.

---

## 8. M6 — хранилище и baseline (✅, закрыт в v1.21.0)

> **Журнал сканирования и схема v3 (v1.22.0):** таблица `scan_runs` (история
> сканов, `day` — локальная дата завершения; скан через полночь — по суткам
> завершения), индексы `idx_records_created`/`idx_records_wtg_created`/
> `idx_scan_runs_day`, read-only проба `probe_db_file`, `journal_stats`,
> `records_added_on`, `scan_runs_on`, `count_added_last_hours`,
> `local_day_bounds_utc`/`local_to_utc_str` (сутки — локальные
> `[00:00, 00:00)`, `records.created_at` — UTC); окно «Журнал сканирования»
> (карточки СЕГОДНЯ/ЗА 7 ДНЕЙ/ЗА 30 ДНЕЙ с диапазонами и подписью «Сутки
> 00:00–00:00 · ДД.ММ.ГГГГ — ДД.ММ.ГГГГ», фильтр «Все ВЭУ»/«WTG…», график
> 30 суток с кликом по столбцу → детали дня и hover-тултипом, итоги «За 30
> дней: N занесено • M дублей • K ошибок (по сканам)», «Всего в БД: N
> записей», лог событий); угловое меню Retrospective (grid 3×3 [⚙][Обновить
> БД]/[Путь к архивам]/[Журнал] + «обновление через: MM:SS», путь, «за 12 ч
> записей: N», красная шестерёнка при любом предупреждении); диалог БД
> «Настройка подключения БД» 460×310 (v1.22.1): версия SQLite в крупном
> заголовке (`sqlite_library_version()`), инфоблок из 4 строк виден целиком
> (высота по метрикам шрифта), кнопки в один ряд [Выбрать файл…][ОК][Отмена],
> зелёный `#A5D6A7`/красный `#EF9A9A`, `probe_db_file()['sqlite_version']`;
> тесты — `test_store.py` (56), `test_baseline.py` (41),
> `test_monitor.py` (63), `test_retrospective.py` (89); всего 601 тест.
>
> **Baseline по парку (v1.21.0):** `config/baseline.json` + `kubatron/store/baseline.py`
> (метрика v1 — `sensor_levels.velocity_mm_s`, датчики 01–08, канал `ANY`;
> медиана/MAD/p05/p95, окно 8 недель, только `WORKING`, RPM ±1 %, мощность
> ±10 %, leave-one-out, выброс парка `|z| ≥ 3.0` по ≥ 2 датчикам, честные
> отказы), схема БД v2 (`records.operating_mode`, таблица `baselines`),
> обновление при импорте (`baseline_error`), в Monitor — `baseline_z`,
> `fleet_outlier`, `outlier_sensors`, бейдж `FLEET`/`⚠Z`; тесты —
> `tests/test_baseline.py` (40), `tests/test_monitor.py` (+2).
>
> **KUBATRON – Monitor (v1.16.0–v1.18.0):** фоновый опрос папки архива
> сервера диагностики каждые 30 минут (`config/monitor.json`), сверка с
> SQLite по `(WTG, № записи, дата)` и `source_path`, импорт новых ZIP/`.rd2`
> с виброскоростью 10–1000 Гц по датчикам 01–08; в v1.17.0 выбор и парсинг
> сетевой папки перенесены в окно Retrospective, а окно Monitor читает
> только БД и показывает рейтинг 57 ВЭУ по общему вибросостоянию (средние
> замеров по датчикам 01–08 за все записи ВЭУ в БД, доли %, тренд, `NEW`/
> `⚠ NEW`, градиентная шкала, пороги A/B/C/D), нижнюю панель 8 датчиков
> (среднее мм/с, зона ISO, доля %) и переход в Retrospective. Пакет
> `kubatron/monitor/` (`config.py`, `scanner.py`, `ranking.py`, `service.py`),
> окно `monitor_window.py`, описание — `docs/KUBATRON_MONITOR.md`,
> тесты — `tests/test_monitor.py` (62) и `tests/test_retrospective.py` (53).
> В v1.18.0: колонки рейтинга перенесены влево, шкала общего вибросостояния
> растянута вправо; панель статистики зон A/B/C/D по датчикам 01–08 в нижнем
> правом углу (`build_zone_statistics`); сортировка по клику на заголовки
> столбцов; оптимизация БД и разбора архивов (WAL и DDL один раз, батч-коммиты
> с `SAVEPOINT`, пропуск FFT для полного дубля, пропуск `sha256` для известного
> ключа, `stats()` без `PRAGMA quick_check`, `Store.change_token()` и
> автообновление окон по токену).

### 8.1 Зачем

Сейчас каждая сессия начинает с нуля: нет истории, нельзя отличить
развивающийся дефект от снимка, нельзя сравнить турбины. Нужна компактная
локальная БД на **57 турбин**, которая хранит метаданные, статистики,
пики и (опционально) спектры, но **не** 205 ГБ сырых архивов.

### 8.2 Границы

- **В БД:** метаданные записей и каналов, полосные статистики, топ-пики,
  пики огибающей/кепстра, статусы гейтов, baseline, хэши файлов.
- **Вне БД:** сырые `.rd2/.rw2/.txt` и `.med` — остаются файлами;
  БД хранит путь, размер, mtime, CRC/хэш и Measure ID.
- **Формат:** SQLite 3 (stdlib `sqlite3`), один файл `data/kubatron.sqlite3`.
  WAL, `synchronous=NORMAL`, `foreign_keys=ON`.

### 8.3 Схема (v1)

```sql
PRAGMA user_version = 1;

CREATE TABLE turbines (
    id            INTEGER PRIMARY KEY,
    park          TEXT NOT NULL,           -- W1436
    wtg           TEXT NOT NULL,           -- WTG37
    model         TEXT,                    -- SG3.4-132
    layout_version INTEGER,
    config_number  INTEGER,
    UNIQUE (park, wtg)
);

CREATE TABLE files (
    id            INTEGER PRIMARY KEY,
    path          TEXT NOT NULL UNIQUE,
    size_bytes    INTEGER NOT NULL,
    mtime         REAL NOT NULL,
    sha256        TEXT,                    -- ленивый хэш
    archive_format TEXT,                   -- rd2/rwd/single
    record_type   TEXT,                    -- Periodic/Warning/…/UNKNOWN
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL
);

CREATE TABLE records (
    id            INTEGER PRIMARY KEY,
    turbine_id    INTEGER NOT NULL REFERENCES turbines(id),
    measure_id    TEXT NOT NULL,           -- ID замера из шапки
    recorded_at   TEXT NOT NULL,           -- ISO-8601
    record_type   TEXT NOT NULL,
    rpm           REAL,
    power_kw      REAL,
    wind_speed    REAL,
    operating_mode TEXT,                   -- TEST/WORKING/STANDSTILL/UNKNOWN
    quality_json  TEXT,                    -- сводка гейтов (JSON)
    file_id       INTEGER REFERENCES files(id),
    UNIQUE (turbine_id, measure_id)
);

CREATE TABLE channels (
    id            INTEGER PRIMARY KEY,
    record_id     INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    sensor        INTEGER NOT NULL,
    channel       TEXT NOT NULL,           -- LOW_W/HIGH_W/FILTER_W
    fs            REAL NOT NULL,
    n             INTEGER NOT NULL,
    duration_s    REAL NOT NULL,
    df_hz         REAL NOT NULL,
    rms           REAL,
    peak          REAL,
    crest         REAL,
    kurtosis      REAL,
    skewness      REAL,
    dropped_rows  INTEGER DEFAULT 0,
    invalid_rows  INTEGER DEFAULT 0,
    UNIQUE (record_id, sensor, channel)
);

CREATE TABLE band_stats (
    id            INTEGER PRIMARY KEY,
    channel_id    INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    band          TEXT NOT NULL,           -- LF/MF/HF/VHF/ISO
    rms           REAL,
    peak          REAL,
    crest         REAL,
    kurtosis      REAL,
    UNIQUE (channel_id, band)
);

CREATE TABLE peaks (
    id            INTEGER PRIMARY KEY,
    channel_id    INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    method        TEXT NOT NULL,           -- FFT/ENVELOPE/CEPSTRUM
    rank          INTEGER NOT NULL,
    frequency_hz  REAL NOT NULL,
    amplitude     REAL NOT NULL,
    unit          TEXT NOT NULL,
    order_hss     REAL,
    order_lss     REAL,
    feature_key   TEXT,                    -- GMF3/BPFO_HSS/…
    klass         TEXT,                    -- FIXED_ELECTRICAL/…
    df_hz         REAL,
    UNIQUE (channel_id, method, rank)
);

CREATE TABLE features (
    id            INTEGER PRIMARY KEY,
    channel_id    INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    key           TEXT NOT NULL,           -- BPFO_HSS, GMF3, 1X_HSS
    frequency_hz  REAL NOT NULL,
    status        TEXT NOT NULL,           -- REPORTABLE/NOT_RESOLVABLE/OUT_OF_BAND
    amplitude     REAL,
    baseline_z    REAL,
    UNIQUE (channel_id, key)
);

CREATE TABLE baselines (
    id            INTEGER PRIMARY KEY,
    turbine_id    INTEGER REFERENCES turbines(id),
    sensor        INTEGER NOT NULL,
    channel       TEXT NOT NULL,
    metric        TEXT NOT NULL,           -- band_rms:VHF, BPFO_HSS, …
    window_weeks  INTEGER NOT NULL,
    median        REAL,
    mad           REAL,
    p05           REAL,
    p95           REAL,
    n_records     INTEGER,
    updated_at    TEXT NOT NULL,
    UNIQUE (turbine_id, sensor, channel, metric, window_weeks)
);

CREATE INDEX idx_records_time ON records(turbine_id, recorded_at);
CREATE INDEX idx_records_mode ON records(operating_mode, recorded_at);
CREATE INDEX idx_channels_lookup ON channels(record_id, sensor, channel);
CREATE INDEX idx_band_lookup ON band_stats(channel_id, band);
CREATE INDEX idx_peaks_lookup ON peaks(channel_id, method, frequency_hz);
CREATE INDEX idx_features_key ON features(key, status);
```

Спектры в v1 **не хранятся** (только пики и статистики). Если понадобятся
полные кривые — отдельная таблица `spectra(channel_id, kind, dtype,
n_points, blob)` с `float16`, но это +0.9…1.8 ГБ/год (см. 8.5).

> **Фактическая схема в коде — v3 (5 таблиц, `kubatron/store/store.py`,
> `SCHEMA_VERSION = 3`):** `turbines`, `records` (+ `operating_mode TEXT`,
> бэкфилл при миграции v1→v2 через M4; `created_at` — UTC), `sensor_levels`
> (виброскорость 10–1000 Гц и зона по датчикам 01–08), `baselines`
> (PK `wtg_id, sensor_id, channel, metric, window_weeks`; `median, mad, p05,
> p95, n_records, updated_at`; индекс `idx_baselines_wtg`) и `scan_runs`
> (история сканов папки: `started_at, finished_at, day` — локальная дата
> завершения, `root, files_seen, candidates, new_files, added, duplicates,
> errors_count, elapsed_seconds, errors_text`; индекс `idx_scan_runs_day`),
> индексы `idx_records_created`, `idx_records_wtg_created`. Таблицы
> `channels`, `band_stats`, `peaks`, `features`, `files` и метод `trend()`
> из проекта выше в v1 не реализованы — они остаются ориентиром для
> развития (M7/M8). Миграция идемпотентна: `PRAGMA table_info(records)` +
> `ALTER TABLE` + `executescript` схемы при `PRAGMA user_version != 3`.

### 8.4 Дедупликация

1. `records.UNIQUE (turbine_id, measure_id)` — повторная запись того же
   замера обновляет метаданные, а не плодит строки.
2. `files.path UNIQUE` + `sha256` (считать лениво, при повторной встрече).
3. Вложенные RWD-контейнеры: один и тот же файл может встречаться
   в разных архивах → `sha256` решает.
4. `INSERT … ON CONFLICT DO UPDATE` для идемпотентного импорта.

### 8.5 Оценка объёма (57 турбин)

Периодический cadence — 1 запись в неделю на турбину (мануал п.6.7.11):

| Объект | Строк/год | Объём/год |
| --- | --- | --- |
| records | 57 × 52 ≈ 3 000 | < 1 МБ |
| channels | 3 000 × 24 = 72 000 | ~20 МБ |
| band_stats | 72 000 × 5 = 360 000 | ~30 МБ |
| peaks | 72 000 × 10 = 720 000 | ~80 МБ |
| features | 72 000 × 8 = 576 000 | ~50 МБ |
| baselines | 57 × 8 × 3 × 10 ≈ 14 000 | ~2 МБ |
| **Итого** | | **~180 МБ/год** |

Для сравнения: сырые данные — 205.9 ГБ. БД в 1000 раз компактнее.
Полные спектры (если включать) добавили бы ~1.8 ГБ/год в float32
(72 000 × 6400 × 4 байта) или ~0.9 ГБ/год в float16 — поэтому в v1
только пики.

### 8.6 Baseline

**Реализовано (v1.21.0):** `config/baseline.json` (версия 1) + `kubatron/store/baseline.py`.

- окно 8 недель (56 суток) до опорной записи включительно, только `WORKING`,
  та же ВЭУ, `RPM ±1 %`, `Power ±10 %` (если у опорной записи есть мощность;
  иначе фильтр по мощности пропускается), leave-one-out — сама оцениваемая
  запись исключается; опорная точка кэша — последняя `WORKING` запись ВЭУ;
- метрика v1: `sensor_levels.velocity_mm_s` (10–1000 Гц, мм/с) по датчикам
  01–08 (`channel='ANY'`, `metric='velocity_mm_s'`);
- статистики: медиана, MAD (`median(|x − median|)`), p05/p95 (`np.percentile`,
  linear), число записей n; нечисловые/NaN/inf отбрасываются;
- `z_score = (x − медиана) / (1.4826·MAD)`; при `n < min_records (8)` или
  медиане None → `None`; `MAD == 0` → `0.0` только если `x == медиана`,
  иначе `None` (честный отказ); не-WORKING/без RPM → `None` + причина;
- `FLEET_OUTLIER` — `|z| ≥ z_threshold (3.0)` по ≥ `min_metrics (2)` датчикам;
  `outlier_sensors` — список датчиков;
- обновление: при импорте новой записи (`update_baselines`, ошибка не роняет
  импорт — `baseline_error`), в `import_paths` — один пересчёт на затронутую
  ВЭУ после пакета; кэш `baselines`: `INSERT … ON CONFLICT DO UPDATE`
  (идемпотентно), при n < 8 строка датчика удаляется;
- API: `load_baseline_config`, `robust_stats`, `z_score`,
  `filter_reference_records`, `compute_baseline`, `update_baselines`,
  `evaluate_record`, `fleet_outliers(latest_only=True/False)`;
- Monitor: `TurbineRank.baseline_z/baseline_z_sensors/fleet_outlier/
  outlier_sensors`, бейдж `FLEET` (свежая запись-выброс — `⚠Z`), строка
  «выброс парка: |z|=… (Д..)».

**План v2 (по мере накопления данных):** band-RMS по полосам, амплитуды
`features`, HF/ref, другие каналы и метрики — те же `robust_stats`/`z_score`.

### 8.7 Импорт и API

```python
from kubatron.store import Store, import_archive

store = Store.open(r'data\kubatron.sqlite3')
store.migrate()                      # PRAGMA user_version
report = import_archive(store, r'test_data\m2_record')
print(report.records, report.channels, report.skipped)

rows = store.trend(turbine='WTG37', sensor=4, channel='FILTER_W',
                   metric='band_rms:VHF', weeks=52)
```

Пакетный импорт: `python -m kubatron.store.import_cli D:\RAW_DATA --db …`
(появится в M8/M9; в M6 — только библиотека и тесты).

### 8.8 Критерии приёмки M6

1. Повторный импорт той же папки не создаёт дублей (тест).
2. `trend()` возвращает ряд по неделям с режимом и RPM.
3. Baseline считается и обновляется идемпотентно.
4. Импорт 24 файлов `test_data/m2_record` < 2 с на ноутбуке.
5. БД открывается в DB Browser for SQLite без ошибок.
6. `PRAGMA integrity_check` → `ok`.

**Статус v1.21.0:** п.1, 3, 5, 6 — выполнены (тесты `test_store.py`,
`test_baseline.py`; на копии реальной БД: 17725 записей, 141800 уровней,
56 ВЭУ, миграция v1→v2 — 0.48 с, `update_baselines` — 2.36 с, 111 строк
baseline у 14 ВЭУ с достаточным окном, `integrity_check` — ok, данные не
потеряны). П.2 (`trend()`) — проект: в коде — `records_for_wtg`,
`evaluate_record`, `fleet_outliers`. П.4 — по замерам v1.17.0 разбор
ускорен (ZIP 1.7×, RWD 3.2×, FFT 2.6×); отдельного замера `m2_record`
в этом этапе не делали.

### 8.9 Риски

| Риск | Митигация |
| --- | --- |
| Разрастание БД | v1 без спектров; `VACUUM` по расписанию |
| Блокировки при параллельном импорте | WAL + один писатель |
| Изменение схемы | `PRAGMA user_version` + миграции |
| Ошибочный Measure ID | `UNIQUE` + лог конфликтов, ручной разбор |
| Часовые пояса | хранить ISO-8601 с локальным временем записи |

---

## 9. M7 — сигнатуры и дифдиагностика (🟡)

**Есть:** старый `analysis/diagnosis.py` — сигнатуры, прогноз, 21 тест.

**Осталось:** перенести сигнатуры на `FrequencyModel` + `FeatureResolution`
(чтобы каждая сигнатура ссылалась на разрешённую частоту), добавить
дифдиагностику «преднатяг TRB vs EDM» по 7 критериям
(`KUBATRON_ANALYSIS_PROMPT.md` §11), статус
`AMBIGUOUS_PRELOAD_VS_EDM` при пересечении признаков.

**Критерии:** ни одна сигнатура не срабатывает на частоте, которая
`NOT_RESOLVABLE`; при конфликте — отказ, а не выбор «более вероятного».

---

## 10. M8 — отчёт и CLI (🟡)

**Есть:** текст заключения и экспорт `.md` в UI.

**Осталось:** CLI `python -m kubatron.report --archive … --out …`;
пакетный прогон по папке; CSV метаданных/пиков/полосных статистик;
PDF (без новых тяжёлых зависимостей — через matplotlib PdfPages);
шаблон отчёта по §13 промта (A, B, A3, C, D, E, F).

**Критерии:** отчёт по `test_data/m2_record` воспроизводится байт-в-байт
(кроме даты); CLI не требует GUI.

---

## 11. M9 — UI на ядре `kubatron.*` (✅, закрыт в v1.20.0)

**Есть (v1.19.0–v1.20.0):** чтение архивов через M0 `ArchiveReader` + адаптер
(`KubatronRecordAdapter`): `_read_records(fp)` сначала пробует M0, старый
`MultiSensorRD2Parser` — fallback; `KUBATRON_LEGACY_PARSER=1` разворачивает
порядок. RWD-контейнеры читаются одним проходом, каталог 24 `.rd2` — как
одна запись. Метаданные (WTG, №, дата/время, RPM, кВт) берутся из шапки
записи, имя файла — fallback. `QualityReport` (M1) и режим работы (M4)
считаются в фоновом воркере; в списке архивов у записей с WARNING/BLOCK —
маркер `⚠` (между меткой и зонами), для выбранной записи — строка
«Качество: …» внизу правой панели в две строки (режим/гейты и запрещённые
методы). Расчёты UI — на M3: `_spectrum_points` → `compute_spectrum`
(прямоугольное окно, без DC, Nyquist-бин не удваивается), `_iso_from_points`
→ `velocity_rms(unit_scale=1.0, enbw=1.0)` и `zone_for_velocity`; пороги
зон (`zone_thresholds`) и полоса 10–1000 Гц (`velocity_band`) — из
`config/*.json`; границы зон включительно (`2.3 → A`, `4.5 → B`,
`7.8 → C`), в индикаторе D — строгое `>`. `VibrationAnalyzer` оставлен
фасадом над M3 (`compute_spectrum`, `velocity_rms`, `accel_spectrum_to_velocity`,
`to_g`, `zone_for_velocity`), `calculate_rms`/`find_spectrum_peaks` —
исторические. Исправлено завышение виброскорости в `analyze_channel` в
9.8 раза (вход SMP12C в м/с², `unit_scale=1.0`). UI также использует M2
(`FrequencyModel`), M5 (`envelope`, `cepstrum`, `pwm`), карту датчиков;
окно прогресса разбора `ParseProgressWindow` (`progress_window.py`, события
воркера через `queue.Queue`); тесты — `test_ui_smoke.py` (72),
`test_m9_core_ui.py` (22), `test_m9_m3_ui.py` (14).

**Критерии:** выполнены — все UI-тесты зелёные; эталоны v1.11 сверены
(17/18 кадров без отличий, в `06_sensor7_filter_accel.png` изменён 1 пиксель
Nyquist-бина); эквивалентность на 16 каналах `test_data/m2_record`
подтверждена (0 расхождений с golden); в UI виден гейт — маркер `⚠` и
строка «Качество: …».

---

## 12. M10 — карта SG3.X в UI (🟡)

**Есть:** карта датчиков, чекбоксы семейств ±2 %, линии GMF/BPFO,
огибающая, кепстр, ШИМ.

**Осталось:** RPM по каждой записи (сейчас один на набор);
подтверждённая геометрия генератора для 7/8 (сейчас — явное допущение
HSS); линии GMF1/GMF2 только как кандидаты с пометкой.

**Критерии:** при загрузке записей с разными RPM линии пересчитываются
для каждой; плашка допущения исчезает только после `verified: true`
в конфиге.

---

## 13. Порядок работ

1. **M8** — CLI (`python -m kubatron`) и пакетный отчёт (Markdown/PDF).
2. **M7** — перенос сигнатур на M2–M3, дифдиагностика «преднатяг TRB vs EDM».
3. **M10 (остаток)** — RPM по записи, геометрия 7/8.
4. **Кэш спектров/статистик** — необязательное ускорение M6.
5. **Мелкое** — унифицировать `ingest.py: _velocity_from_signal` на M3
   `compute_spectrum` (сейчас дублирует rfft).

---

## 14. Журнал версий

| Версия | Дата | Главное |
| --- | --- | --- |
| **1.23.0** | 2026-12-31 | Мониторинг папки с архивами: в журнале под «Всего в БД» — поле «Интервал, мин» + «Применить» (1–1440 мин, `monitor_poll_interval_minutes`, `MonitorService.set_interval`) и кнопка «Полный скан» (`check_now(full=True)`); обнаружение новых записей по свежести `file_freshness_ts = max(mtime, время создания)` (свежий файл в старой ветке — кандидат, ветки в режиме `newer_than` не отсекаются), догон `lookback_minutes = 1440`, `settle_seconds = 5` → «отложено» без ошибки, `ignored_outside` + предупреждение о файлах вне PERIODIC/WARNING, счётчики `already_in_db`/`deferred`, лог «Проверка папки: …» / «Полный скан папки: …»; одна БД для Monitor и Retrospective (`_show_monitor` передаёт путь, `MonitorWindow.set_db_path`); тестовая инфраструктура (полный прогон ~240 с, `tools/test_affected.py`, маркеры `ui`/`slow`); 675 тестов |
| **1.22.4** | 2026-12-30 | Retrospective: исправлен баг смещения бейджей зон при прокрутке таблицы (отложенное на idle обновление после пересчёта раскладки `Treeview`, коалесценция прокруток, скрытие на время прокрутки и возврат по новому `bbox` без перерисовки, отмена job в `close()`); отступ цифр над столбцами гистограммы `HIST_BAR_LABEL_PADDING = 2` (≈ 2.8 px); единый стиль кнопок во всех окнах (`ui_buttons.py`: `style_flat_button`/`set_button_base` для `tk.Button` — hover светлее, нажатие темнее; `FlatButton` для matplotlib-кнопок главного окна — press-эффект рисуется синхронно через blit/перерисовку холста); 651 тест |
| **1.22.3** | 2026-12-30 | Retrospective: цветные бейджи зон в выделенной строке таблицы (оверлей `Canvas` поверх ячейки «Зоны 01–08»: буква и рамка цветом зоны, тёмная плашка, серое «—» для `NOT_COMPUTED`; следует за прокруткой/ресайзом, скрывается вне видимой области); номер ВЭУ в заголовке гистограммы (`WTG1 — Статистика зон A/B/C/D (записей: N)`); вертикальные числа над столбцами гистограммы (`rotation=90`, реальные счётчики, `ylim` до 125 %); 629 тестов |
| **1.22.2** | 2026-12-30 | Журнал сканирования: окно поджато (1180×570, минимум 980×470), «Всего в БД» под кнопками фильтра; пилюльные скроллбары в логе и «Деталях дня»; тултип столбца в две строки; карточки с hover и выбором периода (сутки/7 дней/30 дней) — график с адаптивными шкалой X, шириной столбцов и подписями, совместно с фильтром ВЭУ; автоскрытие при уходе фокуса и клике по окну Retrospective вне журнала; итоги сканов `scan_*_1d/7d/30d`; 613 тестов |
| **1.22.1** | 2026-12-29 | Окно «Настройка подключения БД» по макету: заголовок «Настройка подключения БД» (без KUBATRON), крупный «База данных SQLite <версия>» (`sqlite_library_version()`, stdlib), окно 460×310 (пластина `_build_plate_image(width, height)` под свой размер), инфоблок из 4 строк виден целиком (`info_block_height()` по метрикам шрифта), кнопки в один ряд [Выбрать файл…][ОК][Отмена], статус под инфоблоком; `probe_db_file()['sqlite_version']`; 601 тест |
| **1.22.0** | 2026-12-29 | Журнал сканирования (карточки СЕГОДНЯ/ЗА 7 ДНЕЙ/ЗА 30 ДНЕЙ с диапазонами, сутки 00:00–00:00, фильтр ВЭУ, график 30 суток с кликом по столбцу и деталями дня, итоги сканов, лог событий); схема БД v3 — `scan_runs` (история сканов) и индексы по `records.created_at`; `probe_db_file` (read-only), `journal_stats`, `records_added_on`, `scan_runs_on`, `count_added_last_hours`, `local_day_bounds_utc`, `local_to_utc_str`, `record_scan_run`, `is_connected`; `MonitorService._scan_once` пишет `scan_runs`, `set_root` сбрасывает статус; угловое меню Retrospective (grid 3×3 [⚙][Обновить БД]/[Путь к архивам]/[Журнал] + отсчёт/путь/«за 12 ч записей»), красная шестерёнка при любом предупреждении; диалог БД без KUBATRON с инфоблоком зелёный/красный, широкая «Выбрать файл…», таймер 1 с; 599 тестов |
| **1.21.0** | 2026-12-22 | M6 закрыт: baseline по парку (`config/baseline.json`, `kubatron/store/baseline.py` — медиана/MAD/p05/p95 по датчикам 01–08, окно 8 недель, только `WORKING`, RPM ±1 %, мощность ±10 %, leave-one-out, `|z| ≥ 3.0` по ≥ 2 датчикам, честные отказы); схема БД v2 (`records.operating_mode`, кэш `baselines`); baseline при импорте (`baseline_error`, один пересчёт на ВЭУ); Monitor — `baseline_z`/`fleet_outlier`/`outlier_sensors`, бейдж `FLEET`/`⚠Z`; миграция реальной БД — 0.48 с, `integrity_check` ok; 519 тестов |
| **1.20.0** | 2026-12-22 | M9 закрыт: `VibrationAnalyzer` — фасад над M3 (`compute_spectrum`, `velocity_rms`, `accel_spectrum_to_velocity`, `to_g`), `main.py` считает через M3 напрямую; пороги зон и полоса 10–1000 Гц — из `config/*.json`; границы зон включительно (`2.3 → A`, `4.5 → B`, `7.8 → C`), в индикаторе D — строгое `>`; исправлено завышение виброскорости в `analyze_channel` в 9.8 раза (вход SMP12C в м/с²); Nyquist-бин не удваивается; строка «Качество: …» перенесена вниз правой панели и разбита на две строки, маркер `⚠` — между меткой и зонами; 477 тестов |
| **1.19.0** | 2026-12-20 | M9: единый парсер — M0 `ArchiveReader` + адаптер первым, старый `MultiSensorRD2Parser` — fallback (`KUBATRON_LEGACY_PARSER=1` разворачивает порядок); RWD читается одним проходом; метаданные из шапки записи, имя файла — fallback; `QualityReport` (M1) и режим M4 считаются в фоновом воркере; маркер `⚠` в списке архивов для WARNING/BLOCK и строка «Качество: …» для выбранной записи; 456 тестов |
| **1.18.0** | 2026-12-20 | Monitor: колонки рейтинга перенесены влево, шкала общего вибросостояния растянута вправо; панель статистики зон A/B/C/D по датчикам 01–08 в нижнем правом углу (накопительные полосы с процентами, ось 0–100 %); сортировка по клику на заголовки столбцов (первый клик — по возрастанию, повторный — по убыванию, пустые в конце). Оптимизация БД и разбора: WAL и DDL схемы один раз, пакетные коммиты раз в 20 записей с `SAVEPOINT`, пропуск FFT для полного дубля, пропуск `sha256` для известного ключа, `stats()` без `PRAGMA quick_check`; `Store.change_token()` (`PRAGMA data_version` + `MAX(id)`) и автообновление окон Monitor/Retrospective по токену; 437 тестов |
| **1.17.0** | 2026-12-16 | Monitor читает только БД (убран путь/сканер/журнал); выбор и фоновый парсинг сетевой папки перенесены в Retrospective («Путь к архивным записям», «Проверить сейчас», статус, окно журнала, `MonitorService`); рейтинг 57 ВЭУ по общему вибросостоянию (средние замеров по датчикам 01–08 за все записи ВЭУ в БД, доли %, тренд по половинам, колонка «Записей», `NEW`/`⚠` из БД); нижняя панель — среднее мм/с, зона ISO и доля датчика в общем вибрационном состоянии ВЭУ (%); оптимизация разбора (шаги 1–2): векторизация `parse_numeric_rows`, один `Store`/соединение на пакет, один sha256 на файл, потоки на каналы и FFT (ZIP 1.7×, RWD 3.2×, FFT 2.6×), `executemany` для уровней датчиков; 413 тестов |
| 1.16.0 | 2026-12-16 | KUBATRON – Monitor (24/7): `config/monitor.json`, `kubatron/monitor/` (сканер 4 подкаталогов с фильтром по дате запуска, сверка с БД, импорт новых ZIP/`.rd2`, рейтинг 57 ВЭУ, фоновая служба), `monitor_window.py` (путь к архиву, «Проверить сейчас», градиентные шкалы с порогами A/B/C/D, Δ/тренд, `NEW`/`⚠ NEW`, панель 8 датчиков, переход в Retrospective, журнал); главное окно — три равные кнопки и крупные чекбоксы списка архивов; `docs/KUBATRON_MONITOR.md`; 387 тестов |
| 1.15.0 | 2026-12-16 | Окно прогресса 340×230 по центру главного окна; Retrospective: кнопки у датчиков, хронологическая сортировка (баг WTG7), singleton окна, статистика зон всегда видна, легенда под «Датчиками», тултип «N из M записей в БД», пунктирные границы годов, полная ширина графика в режиме окна (без пустого поля справа), скрытые инструменты по Ctrl+Alt+Shift+Home; 335 тестов |
| 1.14.0 | 2026-12-16 | Окно прогресса `ParseProgressWindow` (журнал, «Отмена», очередь событий); Retrospective: 4 чекбокса (равномерная шкала, окно 30 записей + прокрутка, подсветка, гистограмма зон), `NOT_COMPUTED` → «—»/«н/д N», клик по графику → таблица, фильтр дат, CSV, настройки в `~/.kubatron_settings.json`; 317 тестов |
| 1.13.0 | 2026-12-15 | M6: локальная БД SQLite `data/kubatron.sqlite3`, автозапись архивов, окно Retrospective, RWD через M0; 289 тестов |
| 1.12.0 | 2026-12-13 | Документы разработки: PARSER, QUALITY, GUIDE, DATA_FINDINGS, ANALYSIS_PROMPT, этот план; проект SQLite для M6; очистка репозитория |
| 1.11.1 | 2026-12-13 | Единый источник версии, `docs/STATUS.md`, `AGENTS.md`, тест согласованности |
| 1.11.0 | 2026-12-13 | Кепстр, ШИМ, `BEARING_HF`, допущение HSS, «запас до D» |
| 1.10.0 | 2026-12-13 | Огибающая в UI, M5, M4, `SG3X_HSS` |
| 1.9.0 | 2026-12-10 | Карта частот SG3.X, чекбоксы семейств ±2 % |

Полная история — `CHANGELOG.md`.
