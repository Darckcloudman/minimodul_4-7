# KODA.md — инструкционный контекст проекта KUBATRON

> Файл описывает назначение проекта, архитектуру, команды запуска и правила разработки.
> Используется как контекст для будущих взаимодействий с AI-ассистентом.

---

## 1. Обзор проекта

- **Название:** KUBATRON (Cascade Spectrum Viewer); историческое имя репозитория — minimodul_4-7
- **Текущая версия:** **v1.23.0** — мониторинг папки с архивами: поле «Интервал, мин» в журнале под «Всего в БД» (1–1440 мин, по умолчанию 30, `monitor_poll_interval_minutes` в `~/.kubatron_settings.json`, `MonitorService.set_interval`), кнопка «Полный скан» (`check_now(full=True)`), обнаружение новых записей по свежести `file_freshness_ts = max(mtime, время создания)` (скопированная старая запись импортируется автоматически, свежий файл в старой ветке — тоже: в режиме мониторинга ветки не отсекаются), догон `lookback_minutes = 1440` при старте, недописанный ZIP моложе `settle_seconds = 5` → «отложено» без ошибки, предупреждение об архивах вне папок PERIODIC/WARNING, одна БД для Monitor и Retrospective (`MonitorWindow.set_db_path`, `main._show_monitor` передаёт путь); 2D/3D режимы, фоновый парсинг с компактным центрируемым окном прогресса `ParseProgressWindow` (полоса, «Отмена», журнал), кэш спектров, ядро анализа M0–M5, M6 закрыт: локальная БД SQLite (схема v3: `records.operating_mode`, кэш `baselines`, история сканов `scan_runs`), журнал сканирования (карточки СЕГОДНЯ/ЗА 7 ДНЕЙ/ЗА 30 ДНЕЙ с диапазонами и подписью «Сутки 00:00–00:00», фильтр ВЭУ, график 30 суток с кликом по столбцу и деталями дня, итоги сканов, лог событий), угловое меню Retrospective (grid 3×3 [⚙][Обновить БД]/[Путь к архивам]/[Журнал] + отсчёт/путь/«за 12 ч записей»), диалог БД — окно «Настройка подключения БД» 460×310 с версией SQLite в крупном заголовке (`sqlite_library_version()`), инфоблоком из 4 видимых строк (высота по метрикам шрифта) и кнопками в один ряд [Выбрать файл…][ОК][Отмена] (v1.22.1), baseline по парку (`config/baseline.json`, `kubatron/store/baseline.py`: медиана/MAD/p05/p95 по датчикам 01–08, окно 8 недель, только `WORKING`, RPM ±1 %, мощность ±10 %, leave-one-out, выброс парка — `|z| ≥ 3.0` по ≥ 2 датчикам, честные отказы), окно Retrospective с 3 чекбоксами, всегда включённой гистограммой зон, хронологической сортировкой, границами годов, фильтром дат и экспортом CSV; выбор и фоновый парсинг сетевой папки архивных записей — «Путь к архивным записям», «Проверить сейчас», статус, журнал), KUBATRON – Monitor (оперативный мониторинг 57 ВЭУ 24/7 только по БД: рейтинг по общему вибросостоянию ВЭУ — средние замеров по датчикам 01–08 за все записи, колонки слева и шкала справа, сортировка по клику на заголовки, панель статистики зон A/B/C/D по датчикам в нижнем правом углу, градиентные шкалы, пороги A/B/C/D, Δ/тренд, бейджи NEW/⚠ NEW/FLEET/⚠Z, нижняя панель 8 датчиков со средними мм/с и долей % и переходом в Retrospective), M9 закрыт (единый парсер: M0 `ArchiveReader` + адаптер первым, старый `MultiSensorRD2Parser` — fallback, `KUBATRON_LEGACY_PARSER=1`; метаданные из шапки записи; `QualityReport` M1 и режим M4 в фоновом воркере; маркер `⚠` в списке архивов и строка «Качество: …» внизу правой панели; расчёты UI на ядре M3: `VibrationAnalyzer` — фасад над `compute_spectrum`/`velocity_rms`/`zone_for_velocity`, пороги зон и полоса 10–1000 Гц — из `config/*.json`, границы зон включительно), оптимизация БД и разбора архивов (WAL и DDL один раз, батч-коммиты с `SAVEPOINT`, пропуск FFT для полных дублей, пропуск `sha256` для известных ключей, `stats()` без `quick_check`, автообновление окон по `Store.change_token()`), три равные кнопки верхней строки и крупные чекбоксы списка архивов, огибающая/кепстр/ШИМ в UI, полный комплект документов разработки, pytest
- **Единый источник версии:** `kubatron/__init__.py: __version__`; `main.APP_VERSION` берёт значение оттуда. Ни в одном другом файле версия не задаётся вручную.
- **Единый источник статуса:** `docs/STATUS.md` (таблица M0–M10, что готово и что осталось). При расхождении с любым другим документом прав `docs/STATUS.md`.
- **Назначение:** визуализация спектров вибрации ветроэнергетических установок (ВЭУ). Пользователь выбирает ZIP-архивы записей, затем либо 1 запись для 2D-графика, либо 4–7 записей для 3D-каскада, с зонированием по ISO 10816-21:2015 / ГОСТ 10816-21:2021.
- **Расположение:** `D:\Coding\minimodul_4-7` — автономный git-репозиторий (папка сохраняет историческое имя).
- **Удалённый репозиторий:** https://github.com/Darckcloudman/minimodul_4-7 (ветка `master`).
- **Происхождение:** автономный проект; развивается независимо, внешние кодовые базы и их данные в репозиторий не переносятся.
- **⚠️ Не путать:** `D:\Coding\pyton_pro` (KWF Prometheus) — другой проект. Лежащие там `docs/KUBATRON_ANALYSIS_PROMPT.md`, `KUBATRON_IMPLEMENTATION_PLAN.md`, `KUBATRON_GUIDE.md` и пакет `kwf_prometheus` к KUBATRON не относятся: другие этапы, другие оценки, другие статусы.
- **Технологии:** Python 3.8+ (проверено на 3.11.9, Windows 11), `numpy`, `matplotlib` (backend `TkAgg`), `tkinter` (диалог выбора файлов, окно справки). Без PyQt/PySide, без pandas, без scipy.
- **Константы бренда:** `APP_NAME = 'KUBATRON'`, `APP_VERSION = KUBATRON_VERSION`, `APP_TITLE` — в `main.py`.

---

## 2. Структура проекта

```
minimodul_4-7/                    # историческое имя папки; продукт — KUBATRON
├── main.py                       # Главный модуль — класс CascadeSpectrumViewer (UI + визуализация)
├── progress_window.py            # Окно прогресса разбора архивов (ParseProgressWindow, tk.Toplevel)
├── retrospective_window.py       # M6: окно Retrospective (Tk + matplotlib) по БД SQLite
├── monitor_window.py             # KUBATRON – Monitor: окно мониторинга 57 ВЭУ (Tk, тёмная тема)
├── ui_buttons.py                 # Единый стиль кнопок: style_flat_button/set_button_base (tk), FlatButton (matplotlib)
├── kubatron/                     # ядро анализа M0–M6 (без UI, только numpy/stdlib)
│   ├── __init__.py               # __version__ — ЕДИНЫЙ источник версии продукта
│   ├── parsers/                  # M0: ArchiveReader, ChannelData, HeaderParserMixin
│   ├── quality/                  # M1/M4: проверки, гейты, зоны NOT_COMPUTED, режим работы
│   ├── analysis/                 # M2/M3/M5: FrequencyModel, resolvability,
│   │                             #   analysis_stat_spectrum, envelope, cepstrum, pwm
│   ├── store/                    # M6: SQLite-хранилище (store.py, scales.py, ingest.py, baseline.py)
│   └── monitor/                  # Monitor: config.py, scanner.py, ranking.py, service.py
├── config/                       # kubatron_frequencies.json, quality_gates.json, baseline.json, monitor.json
├── analysis/                     # диагностика: methods, diagnosis, sensor_map, report (только numpy)
│   └── sensor_map.py             # карта «датчик SG3.X -> частоты», семейства, BPFO/BPFI HSS
├── parsers/
│   ├── __init__.py
│   └── rd2_parser.py             # Парсеры .rd2/ZIP + VibrationAnalyzer (фасад над M3)
├── utils/
│   ├── __init__.py
│   └── conversions.py            # Преобразование единиц (кВт→МВт, об/мин→Гц, м/с²→g)
├── tests/
│   ├── conftest.py               # Agg-backend, синтетические .rd2/ZIP, фикстура viewer
│   ├── test_parser.py            # .rd2, ZIP, одиночный файл, ошибки
│   ├── test_analyzer.py          # FFT, RMS, зоны ISO, пики, единицы
│   ├── test_methods.py           # огибающая, кепстр, полосовые СКЗ, статистика
│   ├── test_diagnosis.py         # частоты, сигнатуры, прогноз, отчёт
│   ├── test_kubatron_parser.py   # M0: шапка, каналы, архивы
│   ├── test_quality_gates.py     # M1: проверки, гейты, зоны
│   ├── test_resolvability.py     # M2: частоты, коллизии, выводы
│   ├── test_stat_spectrum.py     # M3: статистики, спектр, пики, виброскорость
│   ├── test_m5_methods.py        # M5: огибающая, кепстр, наблюдаемость ШИМ
│   ├── test_operating_mode.py    # M4: режимы TEST/WORKING/STANDSTILL/UNKNOWN
│   ├── test_store.py             # M6: зоны/шкала, SQLite-хранилище, импорт архивов
│   ├── retro_helpers.py          # фикстуры Retrospective: два Tk-корня, db_path, window
│   ├── test_retro_core.py        # M6: Retrospective — ВЭУ, цвета, опции, подсветка, годы, singleton
│   ├── test_retro_badges_hist.py # M6: Retrospective — бейджи зон, гистограмма, дизайн таблицы
│   ├── test_retro_journal.py     # M6: Retrospective — журнал сканирования
│   ├── test_retro_db.py          # M6: Retrospective — панель сканирования и диалог БД
│   ├── test_monitor.py           # Monitor: сканер, рейтинг по общему состоянию, служба, окно, настройка пути
│   ├── test_ui_buttons.py        # единый стиль кнопок: hover/press tk.Button, FlatButton, окна
│   ├── test_version_consistency.py # версия и число тестов во всех документах совпадают
│   ├── ui_helpers.py             # хелперы UI-тестов главного окна (кэш парсера, архивы, 2D/3D)
│   ├── test_ui_window.py         # UI: окно, кнопки, рамки, чекбоксы, скрытые инструменты
│   ├── test_ui_modes.py          # UI: режимы 2D/3D, кэш спектров, фоновый парсинг
│   ├── test_ui_plot.py           # UI: ISO, шкалы, каналы, огибающая, кепстр, ШИМ, HSS
│   ├── test_ui_archive_list.py   # UI: список архивов, скроллбар, сортировка, hover
│   ├── test_ui_conclusion.py     # UI: заключение и экспорт в .md
│   ├── test_ui_3d.py             # UI: 3D-куб, линии, тултип
│   └── test_ui_progress.py       # UI: окно прогресса разбора архивов
├── docs/
│   ├── STATUS.md                 # ЕДИНЫЙ источник статуса: M0–M10, версия, тесты
│   ├── ISO_10816.md              # Стандарт ISO 10816-21:2015: зоны A/B/C/D, пороги
│   ├── ALGORITHMS.md             # FFT, RMS, поиск пиков, каскад, анимация, парсинг
│   ├── DIAGNOSTICS.md            # Каталог сигнатур, пороги, ограничения каналов
│   ├── KUBATRON_CORE.md          # Конспект M0–M5 + план M6–M10
│   ├── KUBATRON_MONITOR.md       # KUBATRON – Monitor: структура папок, планировщик, рейтинг, UI
│   ├── ARCHITECTURE.md           # Актуальная структура и поток данных
│   └── releases/
│       ├── v1.10/
│       │   ├── README.md         # Что на эталонных кадрах v1.10
│       │   └── shots/            # 16 PNG: 01 пустое окно, 02–13 датчики 3–8, 14–16 огибающая
│       └── v1.11/
│           ├── README.md         # Что на эталонных кадрах v1.11
│           └── shots/            # 18 PNG: v1.10 + 17–18 кепстр (датчики 4, 7)
├── tools/
│   ├── save_reference_shots.py   # Offscreen-рендер эталонных скриншотов v1.11 (Agg)
│   └── test_affected.py          # Запуск только тестов, затронутых git diff
├── test_data/
│   └── m2_record/                # 24 файла .rd2 — реальная запись для тестов M2
├── CascadeSpectrumTest.bat       # Запуск приложения (python main.py)
├── requirements.txt              # numpy>=1.24.0, matplotlib>=3.7.0
├── requirements-dev.txt          # + pytest>=7.0
├── pytest.ini                    # testpaths = tests
├── README.md                     # Полное описание v1.22.1
├── CHANGELOG.md                  # История версий v1.0 → … → v1.22.1
├── KODA.md                       # Этот файл — инструкционный контекст («идеальный промт»)
├── AGENTS.md                     # Короткая точка входа для сторонних агентов
└── .gitignore                    # __pycache__, *.pyc, снимки, выгрузки заключений, SGRE/
```

Дополнительно: BAT-файл для запуска продублирован на рабочем столе —
`C:\Users\79537\Desktop\CascadeSpectrumTest.bat` (указывает на `D:\Coding\minimodul_4-7\main.py`).

---

## 3. Сборка и запуск

### Установка зависимостей

```powershell
cd D:\Coding\minimodul_4-7
pip install -r requirements.txt
```

### Запуск

```powershell
# Вариант 1 — BAT-файл с рабочего стола
C:\Users\79537\Desktop\KUBATRON.bat

# Вариант 2 — напрямую
cd D:\Coding\minimodul_4-7
python main.py
```

### Проверка синтаксиса (перед запуском после правок)

```powershell
python -c "import py_compile; py_compile.compile('main.py', doraise=True); py_compile.compile('parsers/rd2_parser.py', doraise=True); print('Syntax OK')"
```

Для визуальной проверки UI без запуска GUI — offscreen-рендер (`Agg` + `fig.savefig`):
он ловит наложения и обрезанные подписи, не открывая окно TkAgg.

### Тестирование

```powershell
pip install -r requirements-dev.txt
python -m pytest -q --no-header -p no:cacheprovider
# быстрые прогоны:
python tools/test_affected.py                    # только затронутые git-изменениями тесты
python -m pytest -m ui -x                        # только Tk-окна
python -m pytest --lf                            # только упавшие в прошлый раз
python -m pytest --ff -x                         # сначала упавшие, потом остальные
```

Полный набор — 675 тестов (28 тестовых файлов + `ui_helpers.py`/`retro_helpers.py`),
GUI не требуется (`Agg`; тесты окон Retrospective, Monitor и прогресс-окна создают
Tk-корни и пропускаются, если Tk недоступен). Маркеры `ui` (Tk-окна) и `slow`
зарегистрированы в `pytest.ini` (`--strict-markers`). В `tests/conftest.py`
`draw_idle` — no-op (рендер только по явному `canvas.draw()`), тесты не пишут
в реальную БД (`KUBATRON_SQLITE_DB` изолируется). UI- и Retro-тесты разбиты
по темам (бывшие `test_ui_smoke.py` и `test_retrospective.py`):
- `tests/test_parser.py` — `RD2Parser`, `RD2ParserFromContent`, `MultiSensorRD2Parser` (ZIP, одиночный `.rd2`, неполный архив, ошибки);
- `tests/test_analyzer.py` — FFT, RMS, зоны ISO, поиск пиков, единицы;
- `tests/test_methods.py` — огибающая, кепстр, полосовые СКЗ, пик-фактор, эксцесс;
- `tests/test_diagnosis.py` — частоты узлов, сигнатуры, прогноз, отчёт;
- `tests/test_ui_window.py` — окно, три равные кнопки, плоские кнопки навигации с рамкой `UI['border']` (hover/клик), крупные чекбоксы, скрытые инструменты, рамки/легенда;
- `tests/test_ui_modes.py` — режимы 2D/3D, 50/50, кэш спектров, фоновый парсинг, отсутствующий датчик;
- `tests/test_ui_plot.py` — ISO-пороги и шкала dB, частотные линии, огибающая, кепстр, ШИМ, HSS, каналы, фильтр, пиковые полосы;
- `tests/test_ui_archive_list.py` — список архивов, скролл-лента и колесо, лимит, подсветка строк, сортировка, hover, бейдж зоны;
- `tests/test_ui_conclusion.py` — заключение и экспорт `.md`;
- `tests/test_ui_3d.py` — 3D-куб (размер, сдвиг, пиксели), зелёные линии `#00FF66`, тултип 3D без даты/WTG/номера, отсутствующая запись;
- `tests/test_ui_progress.py` — окно прогресса и журнал разбора;
- `tests/test_retro_core.py` — Retrospective: выбор ВЭУ (два Tk-корня), цвета датчиков, опции, подсветка, годы, тулбар, singleton;
- `tests/test_retro_badges_hist.py` — бейджи зон, гистограмма, дизайн таблицы;
- `tests/test_retro_journal.py` — журнал сканирования;
- `tests/test_retro_db.py` — панель сканирования и диалог БД;
- `tests/test_monitor.py` — Monitor: конфиг, сканер папки, импорт, рейтинг 57 ВЭУ по общему вибросостоянию (средние по всем записям, доли %, тренд по половинам), статистика зон A/B/C/D по датчикам, перенос колонок влево, сортировка по клику на заголовки, панель зон в нижнем правом углу, поля baseline (`baseline_z`, `fleet_outlier`, `outlier_sensors`), бейджи `⚠Z`/`FLEET` и строка «выброс парка», батч-коммит сканера, автообновление по `change_token`, служба, окно (только БД) и singleton;
- `tests/test_baseline.py` — M6 baseline: конфиг (`config/baseline.json`, env-override, валидация), `robust_stats`/`z_score`, границы фильтра (окно 56 суток, RPM ±1 %, мощность ±10 %, только `WORKING`, leave-one-out, без мощности), миграция v1→v2 с бэкфиллом `operating_mode`, `update_baselines` (идемпотентность, удаление устаревших, savepoint), `evaluate_record` (порог `|z| ≥ 3.0`, честные отказы при n < 8 / MAD=0 / не-WORKING / без RPM), `fleet_outliers` (`latest_only`/all), интеграция с импортом (`baseline_error` не роняет импорт, один пересчёт на ВЭУ в `import_paths`).

Ядро M0–M5:
- `tests/test_kubatron_parser.py` — M0: шапка, каналы, архивы;
- `tests/test_quality_gates.py` — M1: проверки, гейты, зоны;
- `tests/test_resolvability.py` — M2: частоты, коллизии, выводы;
- `tests/test_stat_spectrum.py` — M3: статистики, спектр, пики, виброскорость;
- `tests/test_operating_mode.py` — M4: режимы записи и гейт `MODE_UNKNOWN`;
- `tests/test_m5_methods.py` — M5: огибающая, кепстр, наблюдаемость ШИМ;
- `tests/test_m9_core_ui.py` — M9: единый парсер (M0 `ArchiveReader` первым, fallback на старый `MultiSensorRD2Parser`, `KUBATRON_LEGACY_PARSER=1`), RWD и каталог, `ARCHIVE_CORRUPTED`, эквивалентность метаданных и отсчётов каналов, приоритет шапки записи над именем файла, `QualityReport`/режим M4 в воркере, маркер `⚠` в списке и строка «Качество: …» (две строки, позиция внизу правой панели, маркер не пересекает метку и зоны);
- `tests/test_m9_m3_ui.py` — M9 (M3 в UI): `VibrationAnalyzer` как фасад над M3 (эквивалентность спектра кроме Nyquist-бина, golden ISO `5.093562397020037` мм/с, зоны на границах, синтетика 3 м/с² @ 50 Гц → 6.75 мм/с), `_spectrum_for`/`_iso_for`/`_sensor_zone` через M3, пороги и полоса из конфига, строгое `>` в индикаторе D;
- `tests/test_store.py` — M6: зоны и кусочно-линейная шкала, SQLite-хранилище, импорт архивов, RWD-контейнеры, батч-коммиты и savepoint, пропуск DDL при актуальной схеме, пропуск FFT для полного дубля, `stats()` без `quick_check`, `change_token()`;
- `tests/test_retro_*.py` — M6: окно Retrospective (выбор ВЭУ при двух Tk-корнях, цвета датчиков под чекбоксами, 2 чекбокса: равномерная шкала, окно 30 записей + скроллбар; подсветка записи всегда включена — чекбокса нет, точки только при наведении и фиксируются кликом; всегда включённая гистограмма зон с легендой под «Датчиками» и тултипом «N из M записей в БД»; хронологическая сортировка записей при смешанных форматах дат; границы годов 2022…2026; кнопки у датчиков; singleton окна; фильтр дат, CSV, настройки, `NOT_COMPUTED`; панель сканирования сетевой папки: путь, «Проверить сейчас», статус, окно журнала, завершение скана; автообновление по `change_token`).

---

## 4. Архитектура и ключевые компоненты

### main.py — `CascadeSpectrumViewer`

Единственный класс приложения. Управляет всем UI на matplotlib-виджетах (`Button`, `CheckButtons`) и графиком (2D или 3D).

**Состояния (важные поля):**

| Поле | Назначение |
|------|------------|
| `is_loading` | Блокировка UI во время загрузки/обработки |
| `_has_data` | Разрешает кнопки датчиков/диапазонов только после обработки |
| `_buttons_created` | Кнопки создаются один раз (защита от дублирования) |
| `use_archives` | Режим источника данных: ZIP-архивы |
| `_in_callback` | Защита от рекурсии в обработчике чек-боксов |
| `archives` / `selected_indices` | Список распарсенных архивов и выбранные индексы |
| `spectra_data` | `{label: [(freq, amp), ...]}` — результат FFT по записям |
| `analysis_mode` | `'2D'` (1 запись) или `'3D'` (4–7 записей) |
| `empty_text` | Ссылка на `fig.text` с инструкцией — удаляется при построении |
| `mode_2d_btn` / `mode_3d_btn` | Две кнопки режима 50/50: «2D анализ (N/1)» / «3D анализ (N/7)» |
| `select_btn` / `retrospective_btn` / `monitor_btn` | Три равные кнопки верхней строки панели: «Выбрать архивы» / «Retrospective» / «Monitor» |
| `record_times` | `{label: 'ЧЧ:ММ:СС'}` — время записи для легенды и оси Y |
| `spectrum_cache` | `{(label, sensor_id, filter): [(freq, amp), ...]}` — кэш FFT |
| `_parse_timer` / `_parse_done` / `_parse_finished` | Состояние фонового парсинга архивов |
| `_parse_cancel` | Флаг отмены разбора (кнопка «Отмена» в окне прогресса) |
| `sensor_zone_strips` | `{sid: Rectangle}` — полосы зон под кнопками датчиков (2D) |
| `_progress_window` / `_progress_total` / `_progress_done` | Окно `ParseProgressWindow` и счётчики прогресса |
| `_tools_visible` / `_hidden_tool_buttons` / `_hotkey_bound` | Скрытые инструменты: флаг видимости, кнопки (`env_btn`, `cep_btn`, `conclusion_btn`), признак Tk-привязки Ctrl+Alt+Shift+Home |
| `_progress_queue` / `_progress_log` | Очередь событий воркера (`queue.Queue`) и накопленный журнал разбора |
| `scroll_ax` / `scroll_thumb` / `scroll_thumb_pill` / `_scroll_drag` | Скроллбар списка архивов: `scroll_thumb` (`Rectangle`) хранит геометрию ползунка для тестов, `scroll_thumb_pill` (`Line2D`) — видимая «пилюля»; состояние перетаскивания |
| `scroll_arrow_up` / `scroll_arrow_down` / `_scroll_scrollable` / `_scroll_hover` / `_scroll_thumb_range` | Стрелки ▲/▼ скроллбара списка, признак «есть что листать», hover и диапазон ползунка |
| `_line_meta` / `_cube_tooltip` / `_cube_tip_text` / `_cube_proj_cache` | Тултип 3D-каскада: метаданные линий (запись, зона, канал), текст-плашка на figure, последний текст и кэш проекций по `ax.get_proj()` |
| `_row_ys` / `_row_step` | `{label: y}` и шаг строк — геометрия окна списка |
| `_row_highlights` / `_hover_rect` / `_hover_label` | Прямоугольники подсветки выбранных и наведённой строки |
| `show_char_freqs` | Линии характерных частот (2D); по умолчанию `True` |
| `char_lines` / `char_bands` | Линии и полупрозрачные полосы ±2 % вокруг частот (2D) |
| `freq_family_state` | `{family: bool}` — состояние чекбоксов семейств частот |
| `freq_check_axes` / `freq_check_widgets` | Оси и `CheckButtons` семейств (пересоздаются под датчик) |
| `_freq_label_family` | `{подпись: family}` — связь чекбокса с семейством |
| `current_rpm` | RPM загруженных записей для пересчёта частот (0 — нет данных) |
| `show_envelope` / `env_btn` | Режим спектра огибающей (только 2D) и его кнопка «Огиб.» |
| `envelope_data` | `{label: (freq, amp)}` — спектр огибающей в g |
| `envelope_band` / `envelope_note` | Полоса демодуляции (Гц) и плашка ВЧ-предупреждения |
| `show_cepstrum` / `cep_btn` | Режим кепстра (только 2D) и его кнопка «Кепстр» |
| `cepstrum_data` | `{label: (quefrency_ms, amp)}` — кепстр, X в мс |
| `_hf_cache` | `{(label, sensor): HF/ref}` — кэш отношения ВЧ для плашки `BEARING_HF` |
| `pwm_note` | Строка наблюдаемости ШИМ 2–4 кГц (датчики 6–8) |
| `_freq_model` | `FrequencyModel` (M2), создаётся по требованию |

**Ключевые методы:**

| Метод | Назначение |
|-------|------------|
| `plot_empty()` | Стартовое окно: пустые оси + инструкция + все панели |
| `plot_cascade(title)` | Построение/обновление графика в текущем режиме |
| `_draw_lines()` | Отрисовка спектров, пиков-маркеров, трендов; перезапуск анимации |
| `_setup_axes()` | Оси, подписи Y (2D) или трёхстрочные (3D), легенда внутри осей |
| `_apply_layout()` | Единая компоновка: 2D — left=0.08, right=0.71, bottom=0.11; 3D — куб крупнее и по центру (`left=0.03, bottom=0.08, top=0.89`, `set_box_aspect(None, zoom=CASCADE_3D_ZOOM=1.10)`) |
| `_remove_empty_text()` | Удаление инструкции «Нет данных…» с figure |
| `_make_button(rect, ...)` | Плоская кнопка-сегмент `Button`: цвет `color`, тонкая рамка `UI['border']` (0.8), спины скрыты, hover-цвет |
| `_add_buttons()` | Кнопки Sensor 1–8 и Bands Low/Med/High (компактные) |
| `_add_right_panel()` | Правая панель: верхняя строка из 3 равных кнопок («Выбрать архивы» / «Retrospective» / «Monitor»), режимы, «Очистить список», «Архивов:», «Обработать», «?» |
| `_show_monitor(event)` | Открыть окно `MonitorWindow` (`open_monitor_window(master=self._progress_master())`) |
| `_setup_hidden_tools()` / `_set_tools_visible(visible)` | Скрыть/показать «Огиб.», «Кепстр», «Заключение и прогноз»; по умолчанию скрыты |
| `_is_hidden_tools_hotkey(key)` / `_on_hidden_tools_hotkey(event)` / `_on_key_press(event)` | Ctrl+Alt+Shift+Home: Tk `bind_all` на виджете окна + резерв `key_press_event` (порядок модификаторов любой) |
| `_toggle_hidden_tools()` | Переключить видимость скрытых инструментов (показать ⇄ скрыть) |
| `_select_archives(event)` | Диалог выбора ZIP → запуск фонового парсинга |
| `_start_parsing(paths)` | Блокировка UI, показ окна прогресса, старт потока, запуск опроса |
| `_parse_worker(paths)` | Поток: разбор архивов без обращения к UI (проверяет `_parse_cancel`, пишет события в `_progress_queue`); читает через `_read_records` (M0 первым), считает `QualityReport` (M1) и пишет в SQLite пакетами |
| `_read_records(fp)` / `_read_m0(fp)` / `_legacy_parse(fp)` / `_legacy_parser_first()` | M9: единый вход чтения архива — M0 `ArchiveReader` + адаптер первым, старый `MultiSensorRD2Parser` — fallback; `KUBATRON_LEGACY_PARSER=1` разворачивает порядок; возвращает `(records, legacy, archive_result)` |
| `_quality_info(arch)` / `_quality_marker(arch)` / `_quality_note_text(arch)` / `_update_quality_note()` | M1 в UI: сводка `QualityReport` (серьёзность, гейты, режим, запрещённые методы), маркер `⚠` в строке списка и строка «Качество: …» для выбранной записи |
| `_set_ui_blocked(blocked)` | Погасить/включить все кнопки главного окна (alpha `ax.patch` и `label` + `eventson`) |
| `_show_progress(total)` / `_hide_progress()` | Открыть/закрыть окно `ParseProgressWindow` (в Agg — `_progress_window = None`) |
| `_update_progress(done, total)` | Обновить полосу и счётчик «N из M (P%)» в окне прогресса |
| `_emit_progress(kind, ...)` / `_drain_progress_events()` | События воркера в очередь → журнал/счётчик в главном потоке |
| `_store_archive(archive)` / `_store_report_text(report)` | Автозапись архива в SQLite и строка журнала (`+1 запись` / `дубль` / `✗`) |
| `_cancel_parsing(event)` | Отмена разбора: `_parse_cancel = True`, список остаётся пустым |
| `_update_sensor_buttons()` | Раскраска датчиков: 3D — нейтральная, 2D — активный + полосы зон |
| `_sensor_zone(arch, sid)` | Зона ISO датчика по записи (HIGH), с кэшем `archive_iso` |
| `_update_sensor_strip(btn, sid, record)` | Цветная полоса A/B/C/D внизу кнопки датчика |
| `_on_archive_scroll(event)` | Прокрутка списка архивов колесом мыши (над полем списка или скроллбаром) |
| `_update_scrollbar(total, visible)` | Показать/скрыть скроллбар пропорционально окну списка; геометрия `scroll_thumb` (`Rectangle`) + отрисовка «пилюли» |
| `_draw_archive_scrollbar()` / `_scroll_axes_metrics()` | Стрелки ▲/▼ (полигоны) и ползунок-«пилюля» как в окне прогресса (`SCROLL_*` из `progress_window.py`) |
| `_scroll_to_y(y)` | Перейти к позиции списка по координате Y внутри трека скроллбара |
| `_on_scroll_press/_motion/_release(event)` | Клик по стрелке листает на строку, трек — перетаскивание; hover подсвечивает ползунок и стрелки |
| `_on_3d_motion(event)` / `_project_3d_lines()` / `_format_cube_tooltip(...)` / `_hide_cube_tooltip()` | Тултип 3D-каскада: ближайшая точка проекции линии (радиус 25 px) → «запись · частота (Hz) · значение (g / мм/с / dB) · FILTER · зона ISO» |
| `_on_archive_hover(event)` | Подсветка строки под курсором (`#CFE8FB`) |
| `_refresh_row_highlights()` | Бледная подсветка выбранных строк (`#BBDEFB`) |
| `_selected_labels()` | Метки выбранных архивов для подсветки строк |
| `_archive_row_label(arch)` | Метка строки: дата, время, WTG, режим (номер — отдельной колонкой) |
| `_archives_header_text(total)` | «Архивов: N» или «Архивы [limit: M]: N» при `ARCHIVE_LIMIT` |
| `_apply_archive_limit(paths)` | Обрезка выбора до `ARCHIVE_LIMIT` (60) файлов за разбор |
| `_layout_archive_rows(window)` | Строки: крупный маркер (x=0.018), метка (x=0.045), `⚠` (x=0.435), 8 букв зон (x=0.47 + шаг 0.024), `#номер` (x=0.665), `мм/с` (x=0.945); шаг `1/ARCHIVE_ROWS` (11 строк, шрифт 8 pt); поле списка — `ARCHIVE_LIST_RECT` шириной 0.26 (как кнопка «Обработать») |
| `_update_checkboxes()` | Перестройка списка `CheckButtons` (лимит 1 или 7); маркер `CHECKBOX_MARKER_SIZE = 42` pt² (×2 по стороне), рамка 1.5, галочка 2.0, шрифт 6 |
| `_on_checkbox_change(label)` | Выбор записей, ограничение по режиму (1 / 4–7), обновление подсветки |
| `_update_process_btn()` | Прогресс в % на кнопке «Обработать» с учётом режима |
| `_update_mode_btn()` | Подсветка активной из двух кнопок режима и счётчик `N/1`, `N/7` |
| `_set_mode(target)` | Переключить режим ('2D' требует ровно 1 запись / '3D') |
| `_mode_click(event)` | Совместимость: переключение 2D ⇄ 3D (обёртка над `_set_mode`) |
| `_rebuild_axes(mode)` | Удаление старых осей и создание 2D/3D |
| `_show_empty_state()` | Сброс графика и показ инструкции для текущего режима |
| `_show_sensor_missing(sid)` | Сообщение «Запись по этому датчику отсутствует» |
| `_process_archives(event)` | Валидация режима → блокировка UI → FFT → график → разблокировка |
| `_sensor_click(sid)` | Переключение датчика 1–8; пересоздаёт чекбоксы частот и грузит спектры |
| `_rebuild_freq_checks()` | Чекбоксы семейств частот текущего датчика (2D, две колонки; шрифт 8.5 pt, маркер 56 pt² — как в списке архивов) |
| `_freq_family_click(label)` | Вкл/выкл семейство частот, перерисовка 2D-спектра |
| `_update_freq_checks_visibility()` | Чекбоксы частот видны только в 2D (скрываются оси и artists `labels`/`_frames`/`_buttons`) |
| `_draw_char_freqs()` | Линии + полосы ±2 % и подписи частот текущего датчика (2D); подписи — вверху графика (`y≈0.985`, `va='top'`) |
| `_char_freq_click(event)` | Вкл/выкл линии частот (кнопка «Hz»), печать списка в консоль |
| `_band_click(idx)` | Вкл/выкл трендовой линии диапазона (только 3D) |
| `_stop_animation()` / `_start_blink_animation()` | Управление таймером мигания маркеров (500 мс) |
| `_show_help(event)` | Окно справки на tkinter (алгоритмы, ISO, управление) |
| `_get_zone(v)` | Зона ISO: `v*10` затем пороги 2.3 / 4.5 / 7.8 |

### kubatron/ — ядро анализа (M0–M5)

Пакет не зависит от UI. Импортируется как `kubatron.*`; UI подключён к
M0 (чтение архивов), M1/M4 (качество и режим), M2/M3 (частоты, спектр,
виброскорость, зоны) и M5 (огибающая, кепстр, ШИМ) — M9 закрыт в v1.20.0
(см. `docs/STATUS.md`).

| Модуль | Этап | Назначение |
|--------|------|------------|
| `kubatron/__init__.py` | — | `__version__` — единый источник версии продукта |
| `kubatron/parsers/archive_reader.py` | M0 | чтение ZIP/RWD/каталога, CRC-32, `ARCHIVE_CORRUPTED` |
| `kubatron/parsers/channel_data.py` | M0 | `ChannelData`, `RecordData`, `ArchiveResult` |
| `kubatron/parsers/header_parser.py` | M0 | единый разбор шапки, `HeaderParserMixin` |
| `kubatron/quality/` | M1 | 10 проверок §2.1, 11 гейтов §2.2, раздел B |
| `kubatron/quality/operating_mode.py` | M4 | `TEST`/`WORKING`/`STANDSTILL`/`UNKNOWN`, гейт `MODE_UNKNOWN` |
| `kubatron/analysis/frequency_model.py` | M2 | частоты из RPM записи, подшипники, ШИМ |
| `kubatron/analysis/resolvability.py` | M2 | `RESOLVED`/`AMBIGUOUS`/`NOT_RESOLVABLE`/`OUT_OF_BAND` |
| `kubatron/analysis/analysis_stat_spectrum.py` | M3 | статистики §7.1–§7.2, FFT Hann, пики, виброскорость |
| `kubatron/analysis/envelope.py` | M5 | полоса демодуляции, Гильберт, пики огибающей |
| `kubatron/analysis/cepstrum.py` | M5 | кепстр и пики периодов повторения |
| `kubatron/analysis/pwm.py` | M5 | наблюдаемость полосы ШИМ 2–4 кГц при данной Fs |

Все числа — в `config/kubatron_frequencies.json` (частоты, полосы, подшипники)
и `config/quality_gates.json` (пороги гейтов и режимов). В коде констант нет.

Тесты: `tests/test_kubatron_parser.py` (M0), `tests/test_quality_gates.py` (M1),
`tests/test_resolvability.py` (M2), `tests/test_stat_spectrum.py` (M3),
`tests/test_operating_mode.py` (M4), `tests/test_m5_methods.py` (M5),
`tests/test_version_consistency.py` (версии).
Реальная запись для тестов: `test_data/m2_record/` (24 `.rd2`).

`parsers/rd2_parser.py` (старый парсер приложения) переведён на общий
`HeaderParserMixin`; класс `VibrationAnalyzer` — фасад над ядром M3
(`compute_spectrum`, `velocity_rms`, `accel_spectrum_to_velocity`, `to_g`,
`zone_for_velocity`), UI вызывает M3 напрямую.

Производительность разбора (шаги 1–2):
- `kubatron/parsers/channel_data.py: parse_numeric_rows()` — быстрый путь
  `np.loadtxt` (0–2 столбцы, `float`) с откатом на прежний построчный цикл
  при любой нестандартной строке; `PARALLEL_MIN_CHANNELS = 4`,
  `MAX_PARSE_WORKERS = 4`.
- `ArchiveReader._read_zip_handle` и `MultiSensorRD2Parser._parse_zip` —
  `ThreadPoolExecutor` при ≥ 4 каналах, каждый воркер открывает свой
  `ZipFile`, результаты применяются в исходном порядке.
- `kubatron/store/ingest.py: extract_levels()` — потоки на FFT при ≥ 100 000
  отсчётов (до 4), порядок датчиков 01…08.
- `Store.ensure_schema(conn)`, `upsert_record(..., conn=None)`,
  `import_parsed_archive(..., conn=None)` — один `Store` и одно соединение
  на пакет/скан; `file_sha256` считается один раз на физический файл
  (`hash_cache`/`hash_used`), повторным записям RWD хэш не передаётся.
- `Store._upsert_record` пишет уровни датчиков одним `conn.executemany`
  (тот же SQL и порядок, `commit()` на месте; `_merge_missing_levels` не
  изменён).

### parsers/rd2_parser.py
| Класс | Назначение |
|-------|------------|
| `RD2Parser` | Парсинг файла .rd2 с диска (5 строк заголовка + данные) |
| `RD2ParserFromContent` | То же для содержимого файла из ZIP (строка) |
| `MultiSensorRD2Parser` | Парсинг ZIP (24 файла: 8 датчиков × 3 фильтра) или одиночного .rd2; `get_turbine_metrics()`, `get_sensor_data(sid)`, `get_available_sensors()` |
| `VibrationAnalyzer` | Фасад над M3: `calculate_spectrum()` → `compute_spectrum(window='none')`, `iso_velocity_rms()` → `velocity_rms(unit_scale=1.0)`, `determine_zone()` → `zone_for_velocity`; `calculate_rms()`/`find_spectrum_peaks()` — исторические (в UI не используются) |

Вспомогательные функции: `extract_number()`, `_parse_key_value_line()` — поддержка двух форматов заголовка .rd2 (с названиями полей и без).

### utils/conversions.py

`kw_to_mw`, `kwh_to_gwh`, `rpm_to_hz`, `ms2_to_g` — простые конвертеры единиц.

### analysis/sensor_map.py — карта частот SG3.X

Чистый модуль (numpy не нужен), зависимостей от UI нет.

| Функция / данные | Назначение |
|------------------|------------|
| `SG3X_BASE_RPM = 1125` | опорный режим кинематики (18.75 Гц) |
| `SENSOR_GROUPS` / `GROUP_COLORS` / `GROUP_NAMES` | 1–3 главный вал (`#BA68C8`), 4–5 HSS (`#4DB6AC`), 6–8 генератор (`#FFB74D`) — светлые оттенки для тёмной темы |
| `HF_SENSORS = (4, 7, 8)` | датчики с контролем полосы 5–10 кГц и огибающей |
| `HSS_BEARING` | подшипник HSS: 18 роликов, D=310, d=70 → BPFO 130.6 / BPFI 206.9 Гц |
| `FAMILY_ORDER` / `FAMILY_LABELS` | порядок и подписи чекбоксов: GMF1/GMF2/GMF3, BPFO, BPFI, ROTOR (1X/2X), ELECTRICAL, SIDEBANDS, CARRIER |
| `_BASE_FREQS` | частоты при 1125 об/мин: `(частота, подпись, main, family)` по датчикам 1–8 |
| `sensor_frequencies(sid, rpm)` | список `{freq, label, main, family, color}`, пересчёт `K = rpm / 1125` |
| `hss_bearing_freqs(rpm)` | `{'BPFO': …, 'BPFI': …}` от RPM записи |

Правило: **частоты только здесь**, в `main.py` их нет. Новый датчик или
узел — строка в `_BASE_FREQS` с корректным `family`, и он автоматически
появится в чекбоксах и на графике.

### kubatron/analysis — ядро M2–M5

| Модуль | Назначение |
|--------|------------|
| `frequency_model.py` | M2: `FrequencyModel.features(rpm, sensor_id)`, подшипники, ШИМ, неопределённости |
| `resolvability.py` | M2: `resolve_channel` / `resolve_record`, коллизии и разрешимость линий |
| `analysis_stat_spectrum.py` | M3: спектр, полосные СКЗ, пики, виброскорость |
| `envelope.py` | M5: `select_envelope_band`, `compute_envelope`, `envelope_features`, `match_envelope_peaks` |
| `cepstrum.py` | M5: `compute_cepstrum`, `cepstrum_peaks` (кефренция → частота повторения) |
| `pwm.py` | M5: `pwm_observability` — видимая часть полосы 2–4 кГц |

### kubatron/quality — M1 и M4

| Модуль | Назначение |
|--------|------------|
| `checker.py` | M1: `QualityChecker.check_record/check_archive`, `QualityReport` (поле `operating_mode`) |
| `gates.py` | гейты §2.2, коды (`SPEED_TEST_MODE`, `MODE_UNKNOWN`, …), матрица блокировок |
| `basic_checks.py` | базовые проверки §2.1 |
| `operating_mode.py` | M4: `classify_operating_mode` → `TEST`/`WORKING`/`STANDSTILL`/`UNKNOWN` |

### retrospective_window.py — окно Retrospective (M6)

Tk + matplotlib (`TkAgg`), открывается кнопкой «Retrospective» главного окна
как `Toplevel` в его цикле событий (`open_retrospective_window(master=...)`).
Окно единственное: singleton `_retro_window`/`_retro_root`, повторный вызов
поднимает существующее (`close_retrospective_window()` закрывает). Все
`StringVar` / `BooleanVar` создаются с `master=root` окна Retrospective.
Записи всегда упорядочены хронологически: `sort_records_chronologically()` /
`chronological_key()` (год, месяц, день, время; ISO и `ДД.ММ.ГГГГ`).

| Элемент | Назначение |
|---------|------------|
| `_order_var` — «По порядку записей» | равномерная шкала X = 0…N−1, тики `№43865 / 05.11 08:27` (`FuncFormatter`, `MultipleLocator`) |
| `_window_var` — «Фикс. шаг + прокрутка» | окно 30 записей (`WINDOW_SIZE`), `ttk.Scrollbar` под графиком, колесо мыши по X; активен только при `_order_var` |
| подсветка записи (всегда включена) | чекбокса нет; `_highlight` — маркеры по включённым датчикам выбранной записи + вертикальная линия `_vline`, без мигания; остаётся до клика в другом месте или сброса |
| `_hover_marker` — точка под курсором | одна точка цвета датчика при наведении на линию (`_show_hover_marker`/`_hide_hover_marker`); скрывается при уходе с линии/осей |
| `_draw_year_boundaries()` | полупрозрачный пунктир (`YEAR_LINE_COLOR`, `alpha=0.45`) с подписями годов на 1 января (в равномерном режиме — на первой записи года) |
| `refresh_btn` / `export_btn` | кнопки «Обновить» и «Экспорт CSV» в строке датчиков сразу после чекбоксов 01–08 |
| `_redraw_chart()` | чистые линии без точек (`marker` не задаётся) с `nan`-разрывами при `NOT_COMPUTED`; ось Y `>7.8 (D)`, заголовок с периодом, `AutoDateLocator(minticks=3, maxticks=8)` |
| `_apply_xlim()` | окно 30 записей или автошкала; `relim` + `autoscale_view(scalex=True)` в режиме дат (регрессия 1970 года); затем `_update_uniform_ticks()` и `_update_year_visibility()` — тики и подписи годов только внутри xlim (иначе `tight_layout` сжимает график в режиме окна) |
| `_on_tree_select` / `_on_chart_click` | строка таблицы ⇄ график; клик по точке фиксирует подсветку, клик в пустом месте снимает её, двойной клик — сброс (`_reset_view`) |
| `_compute_zone_stats()` / `_draw_zone_histogram()` | всегда включённая гистограмма A/B/C/D/NOT_COMPUTED по 01–08 от общего числа записей в `PanedWindow` 65/35; тёмная палитра индикатора Monitor: фон `HIST_BG = #2F3337`, поле шкал `HIST_AX_BG = #2A2E31`, сетка `#5A6065`, белый шрифт `FG = #ECEFF1`, `ZONE_COLORS` = `ZONE_BAR_COLORS` Monitor (`#4CAF50/#FDD835/#FB8C00/#E53935`); «н/д N» серым `#9E9E9E`; легенда цветов под словом «Датчики» (`bbox_to_anchor=(0.5, -0.24)`) |
| `table_box` / `table_scrollbar` (`_PillScrollbar`) | Таблица в рамке, как список архивов; колонки компактные и сгруппированы слева (`number 64`, `recorded_at 140`, `rpm 48`, `power 48`, `zones 116`, `velocities 336`, `stretch=False`), справа — пустая колонка `trends` (`stretch=True`) под будущие тренды 01–08; скроллбар — `tk.Canvas` со стрелками ▲/▼ и ползунком-«пилюлей» (как в окне прогресса), колесо мыши — `_on_tree_wheel` |
| `format_zone_tooltip()` | тултип гистограммы: «Датчик 06 | Зона B: 12 из 51 записей в БД (23.5 %)» |
| `_apply_date_filter()` | фильтр записей «с / по» (ДД.ММ.ГГГГ) |
| `_export_csv(path)` | таблица + статистика зон (`;`, utf-8-sig) |
| `load_retro_settings` / `save_retro_settings` | ключи `retro_order/window` в `~/.kubatron_settings.json` (не затирают `last_dir`; ключи `retro_zones` и `retro_highlight` больше не используются) |
| `select_wtg(wtg_id)` / `initial_wtg` | выбор ВЭУ по точному id или номеру (`WTG5` = `WTG05`) при создании окна и в уже открытом singleton-окне — переход из Monitor (`open_retrospective_window(..., wtg_id=...)`) |
| `path_btn` / `path_label` | панель сканирования (перенесена из Monitor в v1.17.0): «Путь к архивным записям» — диалог выбора папки, текущий путь с подсказкой (длинный сокращается с `…`) |
| `check_btn` / `scan_status_label` | «Проверить сейчас» и статус «Последняя проверка: ЧЧ:ММ:СС · следующая через ММ:СС» (таймер `after(1000, _scan_tick)`) |
| `scan_log_btn` / `scan_log_window` | «Журнал» — отдельное сворачиваемое окно (`Toplevel`, withdraw по умолчанию), теги `error/new/warn/time`, до 1000 строк |
| `_scan_service` (`MonitorService`) | фоновая служба: интервал по умолчанию из `config/monitor.json` (30 мин), пользовательский — из `monitor_poll_interval_minutes` (`set_interval(minutes)`), `startup_date = date.today()` при старте/смене пути; режим мониторинга по свежести (`newer_than`: `lookback_minutes` на первом скане, далее `last_check_at − запас`), `settle_seconds` → «отложено», `include_old` для полного скана; события `log`/`scan_started` (`{'root', 'full'}`)/`scan_finished` → `queue.Queue` → `root.after(150, _drain_scan_events)`; лог цикла «Проверка папки: …» / «Полный скан папки: …»; по завершении скана `refresh()` |
| `set_scan_root()` / `_choose_scan_path()` / `_check_scan_now()` / `_check_full_scan()` | установить папку (сохраняется в `monitor_path`), выбрать через диалог, запросить внеочередную проверку (`check_now()`), полный скан (`check_now(full=True)`) |
| `interval_var` / `interval_entry` / `interval_btn` / `full_scan_btn` | в журнале под «Всего в БД»: поле «Интервал, мин» (1–1440, Enter — применить), кнопка «Применить» (`_apply_poll_interval`: `validate_poll_interval` → `set_interval`, ошибка → `✗ Интервал опроса: …`, успех → «Интервал опроса: N мин»), кнопка «Полный скан»; тултип статуса дополнен «интервал N мин» |
| `close()` | остановить `MonitorService` и отменить таймеры (`_scan_events_job`, `_scan_tick_job`); вызывается из `close_retrospective_window`, `_on_close`, `mainloop` |

### progress_window.py — окно прогресса разбора

`ParseProgressWindow(master, on_cancel=...)` — безрамочное прямоугольное окно
`tk.Toplevel` в тёмно-серой палитре главного окна (`WINDOW_WIDTH=392`,
`WINDOW_HEIGHT=262`, border=0, без скруглений; поверх остальных окон через
`-topmost` — у `overrideredirect`-окна нет owner, поэтому без этого клик по
главному окну поднимал его поверх прелоадера): фон `BG = #3C4043`, панель
`PANEL_BG = #2F3337`, поле журнала `FIELD_BG = #2A2E31` с рамкой `#5A6065`,
текст `FG = #ECEFF1`, акцент `ACCENT = #90CAF9`, статусные ok `#81C784` /
warn `#FFB74D` / err `#EF5350`; фон окна — градиентная пластина на всё окно
(`_build_plate_image`: линейный градиент 145° `#474C50 → #3C4043 → #33373A`
и лёгкое бирюзовое свечение справа-снизу). Полоса прогресса 364×6
(`_build_aurora_strip`) — бесшовный бирюзово-голубой перелив
`#00897B → #4DB6AC → #90CAF9 → #4DB6AC → #00897B` (без фиолетово-малиновой
«радуги»), трек `BAR_TRACK = #262A2D`, фаза `_phase` в `_animate` каждые
40 мс; счётчик «N из M (P%)» (цветной % — `ACCENT`, «N из M» только в
заголовке — в правом счётчике лишь процент), кнопка «Отмена» внизу справа —
серая ghost-кнопка (скруглённая 6 px картинкой `_build_rounded_image`,
`#56636A`, hover `#71838F`, active `#465056`, disabled `#3A4045`; картинки
состояний в `_btn_photos`, закрытие крестиком = отмена), строка метрик
«Внесено в БД · Дублей · Ошибок · ВЭУ» (`_track_metrics` считает по строкам
журнала: `SQLite: +1` → added, `SQLite: дубль` → skipped, `✗` → errors,
`(WTG…)` → последняя ВЭУ), журнал `tk.Text` (`Consolas` 10 px, интервал 1.15,
`#2A2E31`) с тегами `ok/rwd/error/sqlite/dup/info/cancel` (`detect_log_tag`),
прокруткой колесом (`_on_mousewheel`) и полосой прокрутки: серый
ползунок-«пилюля» (`SCROLL_THUMB = #71838F`, hover `#90A4AE`) и стрелки ▲/▼
(`SCROLL_ARROW`, 10 px, внутри поля журнала, трек прозрачный; `_draw_scrollbar`,
клик по стрелкам `_scroll_press`, перетаскивание `_scroll_motion`/`_scroll_drag_to`),
шапка «ЖУРНАЛ РАЗБОРА · N событий» (`_plural_events`, без дубля «done из total»).
Окно перетаскивается за шапку (`_drag_start/_drag_move`), `set_total`
сбрасывает счётчики и очищает журнал. `_center_on_parent()` центрирует окно
относительно главного окна (или экрана), позиция — в `_placement`. Создаётся
заново в `main._show_progress` при каждой загрузке архивов и только при
наличии Tk-окна (`_progress_master()`); в безголовом `Agg` остаются счётчики
`_progress_total` / `_progress_done`.

### KUBATRON – Monitor (monitor_window.py, kubatron/monitor/)

Оперативный мониторинг 57 ВЭУ (WTG01…WTG57) для дежурного персонала 24/7.
Окно Monitor читает **только БД**; выбор сетевой папки и фоновый парсинг
перенесены в окно Retrospective (v1.17.0).
Подробное описание — `docs/KUBATRON_MONITOR.md`.

| Компонент | Назначение |
|-----------|------------|
| `config/monitor.json` | `poll_interval_minutes = 30`, опциональные `min_poll_interval_minutes = 1`, `max_poll_interval_minutes = 1440`, `lookback_minutes = 1440`, `settle_seconds = 5` (старые конфиги без них работают — дефолты в коде), 4 подкаталога (`PERIODIC RAWDATA`, `PERIODIC SPECTRA`, `WARNING RAWDATA`, `WARNING SPECTRA`), `archive_suffixes`, `turbine_count = 57`, `scale_max_mm_s = 10.0`, `delta_epsilon = 0.01`; пороги A/B/C/D — только из `config/quality_gates.json` |
| `kubatron/monitor/config.py` | `load_monitor_config`, `poll_interval_seconds`, `poll_interval_bounds`, `validate_poll_interval` (целое в границах или `None`), `lookback_seconds`, `settle_seconds`, `find_monitor_config_path` (env `KUBATRON_MONITOR_CONFIG`), `MonitorConfigError` |
| `kubatron/monitor/scanner.py` | `file_freshness_ts` = max(`st_mtime`, `st_birthtime`/`st_ctime`) — при копировании в Windows mtime сохраняется, а время создания новое; `extract_metadata` (WTG, `SMP_YYYYMMDD_NNNNN`, дата из пути); `collect_candidates(..., newer_than=None, include_old=False)`: `newer_than=None` — прежний фильтр дат и отсечение старых веток, `newer_than` задан — ветки не отсекаются, свежий файл (`fresh_by_mtime=True`) — кандидат независимо от даты, `include_old=True` — полный скан без фильтра дат; файлы вне маркерных папок → `ignored_outside` + примеры; `ScanResult` — `already_in_db`, `deferred`, `ignored_outside`, `ignored_examples`; `scan_and_import(..., newer_than, settle_seconds, include_old)` — свежий нераспознанный файл моложе `settle_seconds` → `deferred` («⏳ … повторим в следующем цикле») без ошибки, `allow_old` для свежих/полного скана; лог «Файлов просмотрено …, кандидатов …, вне структуры …», «⚠ Вне папок PERIODIC/WARNING найдено архивов: …», итог «… уже в БД …, отложено …»; `format_scan_summary` дополнен «в БД уже …, отложено …»; сверка по `(WTG, №, дата)` и `source_path`, `import_parsed_archive`, WARNING-флаг, ошибки в `ScanResult.errors` |
| `kubatron/monitor/ranking.py` | `build_ranking` по всем записям ВЭУ: средние замеров по датчикам 01–08 (`velocities`), зоны ISO по среднему, доли датчиков (`shares`, %), общее вибросостояние `overall_velocity` = среднее средних по 8 датчикам (шкала, цвет, сортировка по убыванию), худший датчик по среднему, тренд по половинам хронологического ряда (`prev_velocity`/`delta`/`up/down/flat/none`), `record_count`, `first/last_recorded_at`, `is_new`/`is_warning` (явные ID или `created_at` за 24 ч / путь `WARNING`); `_mean` округляет до 1e-6; `max_velocity` — свойство-совместимость; `gradient_color` (6 стопов), `scale_fraction`, `format_trend`, `format_velocity`; `ZONE_ORDER`, `ZoneStatistics(total_records, by_sensor)`, `build_zone_statistics(store)` — статистика зон A/B/C/D по датчикам 01–08 (`GROUP BY sensor_id, zone`, `NOT_COMPUTED = total - computed`) |
| `kubatron/monitor/service.py` | `MonitorService`: поток-демон, приоритет интервала — явный `interval_seconds` → `monitor_poll_interval_minutes` из настроек → `config/monitor.json`; `set_interval(minutes)` (валидация, сохранение, `next_check_at = now + interval`, `_wake`), `interval_minutes`; `startup_date = date.today()` при старте/смене пути; `_newer_than(now)` — `lookback_seconds` на первом скане, далее `last_check_at − max(60 с, 2×settle)`; `check_now(full=False)` (`_force`, `_force_full`), `_scan_once(full=False)` передаёт `newer_than`/`settle_seconds`/`include_old`, логи «Проверка папки: …» / «Полный скан папки: …», `scan_started` = `{'root', 'full'}`; события `log`/`scan_started`/`scan_finished` через callback; `load_monitor_path`/`save_monitor_path` (`monitor_path`), `load_monitor_poll_interval`/`save_monitor_poll_interval` (`monitor_poll_interval_minutes`) в `~/.kubatron_settings.json`. Используется окном Retrospective |
| `monitor_window.py` | `MonitorWindow` (только БД): `set_db_path(path)` — переключение на ту же БД, что читает Retrospective (новый `Store`, сброс токена, `refresh_ranking`), `open_monitor_window` при другом `db_path` переключает уже открытое окно; верхняя панель (заголовок, «Обновить», автообновление раз в 2 с по `Store.change_token()` — `PRAGMA data_version` + `MAX(id)`), canvas-дашборд 57 строк — колонки слева направо: ВЭУ (бейдж `NEW`/`⚠ NEW`), среднее мм/с · датчик, число записей, тренд, 48-сегментная градиентная шкала общего вибросостояния с пунктиром порогов A/B/C (растянута вправо); сортировка кликом по заголовку столбца (первый клик — по возрастанию, повторный — по убыванию, `▼`/`▲`, `None` в конце); нижняя панель: слева выбранная ВЭУ (заголовок «записей в БД: N • период • общее среднее: X.XX мм/с», поясняющая строка, 8 датчиков: зона, среднее мм/с, доля %, кнопка «Открыть в Retrospective»), справа внизу — панель статистики зон A/B/C/D по датчикам 01–08 (накопительные полосы с процентами, ось 0–100 %, сводка); singleton `open_monitor_window`/`close_monitor_window`, `close()` закрывает служебное соединение `Store` |
| `tests/test_monitor.py` | 81 тест: конфиг (включая границы/валидацию интервала, `lookback`, `settle`), метаданные, кандидаты, импорт/дубли/ошибки, рейтинг по общему состоянию (средние, доли %, тренд, свежесть/WARNING из БД), статистика зон, перенос колонок, сортировка по заголовкам, панель зон, батч-коммит сканера, автообновление по токену, настройка пути, служба (включая `record_scan_run` в `_scan_once`, сброс статуса в `set_root`, `set_interval`, `check_now(full=True)`), мониторинг по свежести (`file_freshness_ts`, свежий файл в старой ветке, `include_old`, `settle` → `deferred`, `ignored_outside`, `already_in_db`), сценарий оператора (новая запись → БД → `NEW` в рейтинге, `change_token`), окно (только БД), singleton, смена БД (`set_db_path`) |

Правила Monitor: окно Monitor не имеет доступа к сетевой папке и не
запускает сканер — только `Store`; фоновый парсинг не блокирует UI (служба в
daemon-потоке, Tk — только в главном потоке); интерфейс показывает только
телеметрию, без текстовых рекомендаций по остановке; WARNING-записи
помечаются `⚠ NEW`; Retrospective открывается с родителем — главным окном
приложения, а не окном Monitor.

### Поток данных

```
ZIP/RWD/каталог
  → _read_records(fp): ArchiveReader().read(fp) (M0) + adapt_archive_result()
    → KubatronRecordAdapter (API get_sensor_data / get_turbine_metrics)
    → fallback: MultiSensorRD2Parser.parse() (старый парсер; KUBATRON_LEGACY_PARSER=1 — первым)
  → QualityChecker().check_record(record) (M1) → archive['quality'] (в фоновом воркере)
  → get_sensor_data(sensor_id)  # high_freq / velocity / acceleration + sampling_frequency
  → _spectrum_points(values, fs) → compute_spectrum(window='none', detrend=False) (M3)  # FFT без DC
  → spectra_data[label] = [(freq, amp), ...]
  → CascadeSpectrumViewer._draw_lines() → 2D-график или 3D-каскад matplotlib
  → _draw_char_freqs(): sensor_frequencies(current_sensor, current_rpm)
    + freq_family_state → линии, полосы ±2 %, подписи

Огибающая (2D):
  raw_values[label] = (values, fs)
  → select_envelope_band(fs, sensor, n, config)  # 5–10 кГц для 4/7/8
  → compute_envelope(values, fs, band)           # Гильберт → rfft
  → envelope_data[label] = (freq, amp в g)
  → _draw_envelope_series() + _draw_bearing_lines()  # BPFO/BPFI из FrequencyModel

Кепстр (2D):
  raw_values[label] = (values, fs)
  → compute_cepstrum(values, fs)                 # irfft(log|rfft(x−mean)|)
  → cepstrum_data[label] = (quefrency_ms, amp)
  → _draw_cepstrum_series() + _draw_cepstrum_lines()  # 1/BPFO, 1/BPFI, 1/2×BPFO, 1/GMF3

Плашка ВЧ и ШИМ (обычный 2D):
  _hf_ratio(label) → band_rms(5–10 кГц) / band_rms(1–2 кГц) → _draw_hf_badge()
  _update_pwm_note() → pwm_observability(fs) → «видна / частично N % / не видна»
```

---

## 5. Пользовательский сценарий (workflow)

1. Запуск → пустое окно с инструкцией (графики не строятся).
2. **«Выбрать архивы»** → диалог tkinter → выбор ZIP-архивов ВЭУ.
   Принимается не более `ARCHIVE_LIMIT = 60` файлов за разбор; лишние
   отбрасываются. Парсинг идёт в фоновом потоке: открывается окно
   **`ParseProgressWindow`** с полосой «Загрузка архивов: N из M»,
   счётчиком «N из M (P%)», кнопкой «Отмена» и журналом разбора
   (`✓` архив, `RWD →` контейнер, `✗` ошибка, `SQLite: +1 запись` /
   `дубль`), все кнопки главного окна погашены и заблокированы.
   «Отмена» (или закрытие окна) прерывает разбор, список остаётся
   пустым — можно сразу выбрать другие архивы.
3. Архивы парсятся; заголовок списка показывает «Архивы [limit: 60]: N»
   (без лимита — «Архивов: N»), строки — `03.10.2025 00:43:39
   (WTG35)` (без `rpm/kW` — `_archive_list_label`), отдельной колонкой
   `#36106`, перед ней 8 букв зон ISO по датчикам 1–8.
   Выбранные строки подсвечены `UI['selected']`, строка под курсором —
   `UI['row_hover']`. Прокрутка — колесом мыши или ползунком скролл-ленты.
4. Пользователь выбирает режим кнопкой **«2D анализ (N/1)»** / **«3D анализ (N/7)»**:
   - 2D — ровно 1 запись, оси частота × амплитуда; выбранная запись
     строится сразу при переключении режима и при выборе в списке
     (`_load_selected`), кнопка «Обработать» в 2D неактивна;
   - 3D — от 4 до 7 записей, каскад по записям.
   Активная кнопка подсвечена `UI['btn_on']` (`#00897B`), в скобках — число выбранных.
5. Кнопка «Обработать» (только 3D) показывает прогресс: `0%` → `25%` → `50%` → `75%` → `100% ✓`.
6. **«Обработать»** (3D) → UI блокируется (`is_loading`), кнопка становится оранжевой «Обработка...»,
   выполняется FFT и строится график в текущем режиме.
7. Кнопки **1–8** — переключение датчика; **Low/Med/High** — трендовые линии пиков (3D).
   Если датчика нет в записях — вместо графика сообщение «Запись по этому датчику отсутствует».
8. **«?»** — окно справки; **«Очистить список»** — сброс архивов и кэша спектров.

---

## 6. Форматы данных

### Файлы .rd2 (SMP12C)

Текстовый CSV-подобный формат:

```
36106, 03/10/2025 00:43:39, W1436, WTG35, Sensor_01
Sampling Time, 0.00039063, s, Sampling Frequency, 2560, Hz, Samples, 8192, sp, Duration, 3.2, s
Generator Speed, 1120, rpm, Active Power, 3416, kW, Wind Speed, 8.5, m/s, Cumulative Power, ...
Device, SMP12C, SN, ..., MAC, ..., IP, ..., FW version, ...
Config, 1, Table, 100, Layout, 5, Exception, 0, PLC IP Address, ...
0, 0.0000, 0.123
1, 0.0005, 0.456
...
```

- Строки 1–5 — метаданные; строки 6+ — данные (индекс, время, значение).
- Парсер поддерживает оба варианта заголовка: с названиями полей и без.

### Именование файлов и ZIP

```
W1436 WTG35 SMP_20251003_36106_W.zip
│     │     │          │     └─ признак/суффикс
│     │     │          └─ индивидуальный номер записи (может быть несколько на одну турбину/дату)
│     │     └─ дата записи YYYYMMDD
│     └─ ID турбины (WTG35)
└─ тип/парк (W1436)
```

ZIP содержит 24 файла: `..._SENSOR_01..08_{FILTER|LOW|HIGH}_W.rd2`.

| Фильтр | Диапазон | Смысл |
|--------|----------|-------|
| `FILTER` | 0.1–10 Гц | НЧ, ускорение (`acceleration`) |
| `LOW` | 10–1000 Гц | виброскорость (`velocity`) |
| `HIGH` | 0–12000 Гц | широкополосный (`high_freq`) — используется по умолчанию |

### Лейблы

- В списке архивов: `ДД.ММ.ГГГГ ЧЧ:ММ:СС (WTGxx) {rpm}rpm/{kW}kW`;
  номер записи `#NNNNN` — отдельной колонкой, перед ним 8 букв зон ISO
  по датчикам 1–8 (A/B/C/D, «·» — датчика нет), справа — уровень `мм/с`.
- На оси Y 3D-графика (трёхстрочный): `ДД.ММ.ГГГГ, ЧЧ:ММ` / `WTGxx` / `#record`.
- В легенде: `ДД.ММ.ГГГГ ЧЧ:ММ:СС (WTGxx) {rpm}rpm/{kW}kW #{record} (зона)`.
- **Уникальность обязательна**: номер записи `#NNNNN` отличает записи одной турбины с одной датой
  (иначе `CheckButtons` не различает чек-боксы).

### Тестовые данные

`test_data/m2_record/` — 24 файла `.rd2` (одна реальная запись: 8 датчиков × 3 фильтра,
21.3 МБ). Используется тестами M2/M3 и ручной проверкой.
Режим файловой системы (`_load_from_files`) оставлен как fallback, но по умолчанию `data_path = None`.

`docs/releases/v1.11/shots/` — 18 эталонных PNG этой записи (offscreen `Agg`):
`01_empty_3d.png`, `02–07` датчики 3–8 в g, `08–13` они же в мм/с с зонами ISO,
`14–16` спектр огибающей (датчики 4 и 7 — 5–10 кГц, датчик 2 — 1–5 кГц),
`17–18` кепстр (датчики 4 и 7, 0–50 мс, линии периодов BPFO/BPFI/GMF3).
Перегенерация после правок UI:

```powershell
python tools/save_reference_shots.py
```

Сравнивать глазами (или скриншот-диффом) до и после правок: пропавшие
подписи частот, полосы ±2 %, чекбоксы, зоны ISO, подписи BPFO/BPFI
в огибающей, линии периодов в кепстре, строку ШИМ — видны сразу.

---

## 7. Алгоритмы

### FFT (`compute_spectrum` M3, `VibrationAnalyzer.calculate_spectrum` — фасад)

```python
# kubatron.analysis.analysis_stat_spectrum.compute_spectrum(values, fs, window='none', detrend=False)
spectrum    = np.fft.rfft(values)                    # вещественный сигнал
frequencies = np.fft.rfftfreq(n, d=1/fs)
amplitudes  = np.abs(spectrum) * 2 / n               # прямоугольное окно; Nyquist-бин не удваивается
frequencies, amplitudes = frequencies[1:], amplitudes[1:]  # удаление DC (0 Гц)
```

Для синуса амплитудой A пик равен A; `window='hann'` (по умолчанию в
`analyze_channel`) даёт коррекцию `×2/Σw` и `enbw = 1.5` в `velocity_rms`.

### RMS (`calculate_rms`)

`RMS = sqrt(mean(x²))` — интегральная оценка; также peak и peak-to-peak; скользящее окно 1024 с шагом 50%.

### Пики и диапазоны

- Low: 0–50 Гц (дисбаланс, несоосность), цвет `#9C27B0`;
- Med: 50–500 Гц (редуктор, электромагнетика), цвет `#E91E63`;
- High: 500–5000 Гц (подшипники, кавитация), цвет `#FF5722`.
- В каждом диапазоне берётся максимум амплитуды → маркер на каскаде; тренд — пунктирная линия между пиками записей.

### ISO 10816-21:2015 (зоны по виброскорости, мм/с)

| Зона | Диапазон | Цвет |
|------|----------|------|
| A | < 2.3 | `#2E7D32` (зелёный) |
| B | 2.3–4.5 | `#F9A825` (жёлтый) |
| C | 4.5–7.8 | `#EF6C00` (оранжевый) |
| D | > 7.8 | `#C62828` (красный) |

Примечание: `_get_zone(v)` умножает амплитуду на 10 перед сравнением с порогами (историческое соглашение модуля).

### 3D-каскад и 2D-режим

3D: ось X — частота (Гц), ось Y — записи (по дате, трёхстрочные подписи), ось Z — амплитуда.
Угол обзора `elev=25, azim=-60`; размер фигуры 16×10. Легенда ISO-зон — **внутри осей**
(`ax.legend`, `loc='upper left'`), как ключ к схеме.

2D: оси X — частота (Гц), Y — амплитуда; рисуется один спектр, маркеры пиков — обычный `scatter`,
тренды диапазонов отключены (нет оси записей). Оси пересоздаются методами `_rebuild_axes()` /
`_show_empty_state()`; компоновка — единый `_apply_layout()`: `left=0.08`, `right=0.71`,
`top=0.872`, `bottom=0.11` (запас под верхнюю панель; окно прогресса разбора — отдельный `Toplevel` и вёрстку главного окна не сдвигает).

### Анимация

Маркеры пиков мигают с интервалом 500 мс (`canvas.new_timer`). Перед каждой перерисовкой
обязательно вызывается `_stop_animation()` — иначе таймеры накапливаются и приложение падает.

---

## 8. Правила разработки

1. **Минимальные изменения.** Не переписывать рабочие части без необходимости; сохранять стиль существующего кода.
2. **Язык.** Интерфейс и документация — русский; код (имена, докстринги) — английский; существующие русские докстринги не переводить без запроса.
3. **Кнопки создаются один раз.** Новые кнопки — только через `_add_buttons()` / `_add_right_panel()` при `_buttons_created == False`. Повторный вызов создаёт дубликаты и ломает UI.
4. **Таймеры.** Любая перерисовка (`_draw_lines`) начинается с `_stop_animation()`.
5. **Уникальные лейблы архивов.** Всегда включать `#record_num` в лейбл; не сокращать до даты+WTG. В строке списка номер рисуется отдельной колонкой (`_archive_row_label` его вырезает).
6. **Блокировка UI.** Во время загрузки/обработки `is_loading = True`; все обработчики обязаны проверять его первым делом.
7. **Валидация выбора.** 2D — ровно 1 запись; 3D — от 4 до 7. Прогресс на кнопке «Обработать» — в процентах.
8. **Git.** Не выполнять `commit`/`push`/`reset`/`rebase` без явной просьбы пользователя. Стабильные версии помечать тегами (`v1.5`).
9. **Проверка после правок.** Обязательный `py_compile` + `python -m pytest`; для UI — offscreen-рендер (`Agg` + `fig.savefig`). Не перезапускать GUI многократно ради отладки.
10. **Документация.** При выпуске версии обновлять `README.md` и `CHANGELOG.md`; актуальную архитектуру сверять с `main.py`.
11. **`CheckButtons` пересоздаются.** Перед `check_axes.clear()` вызывать `disconnect_events()` у старого виджета — иначе краш на `draw_event`.
12. **Потокобезопасность.** Фоновый поток только читает файлы и пишет в поля-счётчики; любые обращения к UI (кнопки, чек-боксы, canvas) — строго в главном потоке через `_poll_parsing()`.
13. **Тесты обязательны.** После изменения парсера/анализатора/UI запускать `python -m pytest`; новые баги закрывать регрессионным тестом. Быстрый цикл: `python tools/test_affected.py` (только затронутые `git diff` тесты), `python -m pytest --lf` / `--ff -x`, `python -m pytest -m ui -x`. Полный прогон — ~240 с, 651 тест; не удалять и не объединять тесты ради скорости.
14. **Прогресс — отдельное окно `ParseProgressWindow`.** `progress_window.py`: компактный `tk.Toplevel` (392×262, тема — серая палитра главного окна `BG = #3C4043` / `PANEL_BG = #2F3337` / акцент `#90CAF9` / бирюзовая полоса `#00897B → #4DB6AC → #90CAF9`) с `master` — Tk-окно главного приложения (`_progress_master()`), полоса `ttk.Progressbar`, счётчик «N из M (P%)», «Отмена» и журнал; окно центрируется относительно главного (`_center_on_parent`) и создаётся заново при каждой загрузке архивов. Фоновый поток не трогает Tk: события идут через `queue.Queue` (`_emit_progress`), главный поток забирает их в `_poll_parsing` (`_drain_progress_events`). В безголовом режиме (`Agg`) окно не создаётся — счётчики `_progress_total` / `_progress_done` обновляются без Tk. Верхней полосы на matplotlib в главном окне больше нет.
15. **Цвет датчиков по режиму.** 3D — только нейтральные серые кнопки; зоны A/B/C/D показываются полосами под кнопками и только в 2D (`_update_sensor_buttons`).
16. **Режим — две кнопки.** `mode_2d_btn` / `mode_3d_btn` 50/50; активная подсвечена `UI['btn_on']`, неактивная `UI['btn']` (`_update_mode_btn`). Переключение — `_set_mode`, переход в 2D требует ровно одну запись и сразу строит график; кнопка «Обработать» в 2D неактивна (`eventson=False`).
17. **Список архивов — единая геометрия.** Поле списка — `ARCHIVE_LIST_RECT` (ширина 0.26, как у кнопки «Обработать»); позиции строк задаются в `_layout_archive_rows` (`_row_ys`, `_row_step`), подсветка — `_refresh_row_highlights` (выбранные) и `_on_archive_hover` (курсор). Скроллбар — стрелки ▲/▼ и ползунок-«пилюля» (`_draw_archive_scrollbar`, `_update_scrollbar`, `_scroll_to_y`), колесо мыши — `_on_archive_scroll`.
18. **Лимит архивов.** `ARCHIVE_LIMIT = 60`: за один разбор принимается не более 60 файлов (`_apply_archive_limit`), в заголовке списка — «Архивы [limit: 60]: N». `0` отключает ограничение.
19. **Автономия проекта.** KUBATRON не импортирует и не копирует код, данные и конфиги из других проектов (в частности, `D:\Coding\pyton_pro` / KWF Prometheus) без явного разрешения пользователя. В репозитории — только собственные модули и тестовые данные.
20. **Частоты — только в `analysis/sensor_map.py`.** Кинематика SG3.X (опора 1125 об/мин, `K = rpm / 1125`), семейства и BPFO/BPFI HSS живут в одном модуле; в `main.py` и `diagnosis.py` числовых частот нет. Новый узел — строка в `_BASE_FREQS` с `family`, и он сам появится в чекбоксах и на графике.
21. **Чекбоксы частот — по семействам.** `_rebuild_freq_checks()` пересоздаёт чекбоксы при смене датчика; состояние хранится в `freq_family_state` (по умолчанию всё включено). Видимы только в 2D; в 3D, огибающей и кепстре скрываются и оси, и artists `CheckButtons` (`labels`, `_frames`, `_buttons`/`_checks` — `PathCollection` в matplotlib 3.11); линии частот включены по умолчанию (`show_char_freqs = True`). Полоса вокруг частоты — ±2 % (минимум ±0.4 Гц). Подписи частот — в верхней части 2D-графика (`va='top'`, при конфликте ступенчато вниз), а не у нижней кромки, где их перекрывал спектр.
22. **Эталоны UI не ломать молча.** После изменений вёрстки/отрисовки прогонять `python tools/save_reference_shots.py` и сверять с `docs/releases/v1.11/shots/`; намеренное изменение внешнего вида — обновлять эталоны и `docs/releases/v1.11/README.md` в том же коммите.
23. **Проверка без GUI.** Любая визуальная правка проверяется offscreen-рендером (`Agg` + `fig.savefig`), а не серией перезапусков TkAgg-окна.
24. **Огибающая — отдельный режим 2D.** `show_envelope` взаимоисключающ с чекбоксами семейств: в огибающей показываются линии подшипников из `FrequencyModel` (только `verified`), а не карта SG3.X. При смене датчика/канала и переходе в 3D режим выключается (`_set_envelope_off`).
25. **Режим работы — явный статус.** `classify_operating_mode` не подставляет номинал при отсутствии RPM: `UNKNOWN` + гейт `MODE_UNKNOWN`, тренды и парк блокируются. Пороги — только в `config/quality_gates.json`.
26. **Кепстр — отдельный режим 2D.** `show_cepstrum` взаимоисключающ с `show_envelope`; X — кефренция 0–50 мс (`CEPSTRUM_X_MAX_MS`), Y — знакопеременная амплитуда (dB и g/мм/с в этом режиме заблокированы). Линии периодов — `1/GMF3`, `1/(2×BPFO)`, `1/BPFI`, `1/BPFO` из `FrequencyModel`. При смене датчика/канала и переходе в 3D выключается (`_set_cepstrum_off`).
27. **Допущение HSS явное.** Датчики 7/8 берут геометрию `SG3X_HSS` как допущение (`assumed_sensors`): в огибающей показывается плашка «геометрия генератора не подтверждена». Не выдавать допущение за подтверждённую геометрию генератора.
28. **Единый источник версии и статуса.** Версия продукта задаётся **только** в `kubatron/__init__.py: __version__`; `main.APP_VERSION` берёт её оттуда. Статус этапов — **только** `docs/STATUS.md`. При выпуске версии обновлять README (первая строка), CHANGELOG (новый раздел `## [x.y.z]`), KODA.md (строка «**Текущая версия:** **vX.Y.Z**»), `docs/STATUS.md` и `AGENTS.md` — рассинхрон ловит `tests/test_version_consistency.py`. Версию в тестах не хардкодить: сверять с `main.APP_VERSION`.
29. **Скрытые инструменты — Ctrl+Alt+Shift+Home.** Кнопки «Огиб.», «Кепстр», «Заключение и прогноз» скрыты по умолчанию (`_tools_visible = False`) и показываются/скрываются по Ctrl+Alt+Shift+Home (`_setup_hidden_tools`, `_toggle_hidden_tools`, `_set_tools_visible`). В TkAgg — `bind_all` на виджете окна, резерв — `mpl_connect('key_press_event')`; при активной Tk-привязке mpl-дубль игнорируется. Переключение 2D/3D и блокировка UI видимость не сбрасывают; после показа кнопки работают по своим правилам (24/26 — только 2D, заключение — в 2D и 3D).
30. **Тестирование: структура и быстрые прогоны.** Полный набор — 675 тестов, 28 файлов `tests/test_*.py` + `tests/ui_helpers.py` (хелперы главного окна: `_parse_cached` — кэш разобранного `sample_zip`, `_add_archive`, `_plot_2d`, `_plot_3d`, `_make_archive`, `_fake_archives`) и `tests/retro_helpers.py` (фикстуры Retrospective: `main_root`, `retro_root`, `tk_roots`, `db_path`, `settings_path`, `window`); общие фикстуры (`sample_zip`, `partial_zip`, `viewer`, `_isolate_default_db`) — в `tests/conftest.py`. Маркеры в `pytest.ini` (`--strict-markers`): `ui` — 246 тестов с Tk-окнами (`pytestmark = pytest.mark.ui` в модуле), `slow` — 3 тяжёлых теста. Быстрый цикл: `python tools/test_affected.py` (по `git diff`; при правке `conftest.py`, `pytest.ini`, `main.py`, `kubatron/store.py`, `ui_buttons.py`, `config/*` запускает всё), `python -m pytest --lf`, `--ff -x`, `-m ui -x`. Полный прогон ~240 с; `pytest-xdist` не внедрять — на Windows с Tk параллельные воркеры иногда не находят Tcl/Tk и тесты пропускаются. В `tests/conftest.py` `draw_idle` — no-op: тесты не должны полагаться на отложенную перерисовку, для реального рендера — явный `canvas.draw()`; `update_idletasks()` в тестах бейджей/журнала и пиксельные тесты не отключать. Фикстуры с Tk: `main_root`/`tk_root` — module-scope с уничтожением детей после теста, `retro_root`/`window`/`viewer`/`monitor_window` — function-scope (order-independent); эталонная БД (`_ranking_template`) копируется через `sqlite3.Connection.backup()`, не `shutil.copy` (WAL). Новый тест — в тематический файл: `test_ui_*` (окно, режимы, график, список архивов, заключение, 3D, прогресс), `test_retro_*` (ядро, бейджи/гистограмма, журнал, БД), `test_monitor.py`, `test_store.py` и т.д.
31. **Monitor — только БД, сканирование — в Retrospective.** Окно Monitor не имеет кнопки пути и не запускает сканер: оно читает только `Store` (автообновление раз в 2 с по токену `Store.change_token()` — `PRAGMA data_version` + `MAX(id)`). Выбор сетевой папки («Путь к архивным записям»), «Проверить сейчас», статус и журнал — в окне Retrospective; скан идёт в `MonitorService` (daemon-поток), события `log`/`scan_started`/`scan_finished` передаются в UI через `queue.Queue` и `root.after`, UI не блокируется; `close()` останавливает службу. Интервал опроса по умолчанию (30 минут), границы 1–1440 мин, `lookback_minutes`, `settle_seconds`, 4 подкаталога, расширения, число ВЭУ и шкала — только в `config/monitor.json` (новые ключи опциональны, дефолты в `kubatron/monitor/config.py`); пользовательский интервал — в журнале Retrospective («Интервал, мин» + «Применить», `validate_poll_interval` → `MonitorService.set_interval`) и в `~/.kubatron_settings.json` (`monitor_poll_interval_minutes`), путь — там же (`monitor_path`), ключи не затирают друг друга; пороги A/B/C/D — из `config/quality_gates.json`. Обнаружение новых записей — по свежести файла (`file_freshness_ts = max(mtime, время создания)`: копирование в Windows сохраняет mtime, поэтому скопированная старая запись всё равно импортируется; в режиме `newer_than` ветки по дате не отсекаются, свежий файл в старой ветке — кандидат независимо от даты), при старте догоняется окно `lookback_minutes`; недописанный ZIP моложе `settle_seconds` → `deferred` без ошибки; файлы с расширением записи вне папок PERIODIC/WARNING не обрабатываются, но считаются (`ignored_outside`) и дают предупреждение в журнале; кнопка «Полный скан» — `check_now(full=True)` (`include_old=True`, без фильтра дат); Monitor и Retrospective читают одну БД (`main._show_monitor` передаёт `load_db_path() or default_db_path()`, `_apply_db_path` синхронизирует открытое окно Monitor через `set_db_path`); `NEW` в Monitor — по `created_at` за 24 ч (UTC), т.е. появляется сразу после коммита импорта (автообновление по `change_token` ≤ 2 с). Рейтинг — по **общему вибросостоянию ВЭУ** (среднее средних по датчикам 01–08 за все записи ВЭУ в БД), сортировка по убыванию (худшая ВЭУ сверху, пустые — в конце); в нижней панели — средние значения замеров в точке (мм/с), зона ISO по среднему и доля датчика в общем вибрационном состоянии ВЭУ (%), без текстовых рекомендаций по остановке. Retrospective из Monitor открывается с `wtg_id` и родителем — главным окном приложения. Верхняя строка панели главного окна — 3 равные кнопки; чекбоксы списка архивов — `CHECKBOX_MARKER_SIZE = 42` pt².

---

## 9. Известные ограничения и TODO

- UI построен на matplotlib-виджетах: кнопки навигации — плоские сегменты `Button` с тонкой рамкой `UI['border']` и штатным `hovercolor`; остальные элементы — штатные `CheckButtons`.
- **Кэш растёт неограниченно** в пределах сессии: 8 датчиков × 7 записей × N наборов архивов. При большом числе наборов стоит ограничить размер (LRU).
- **Парсинг отменяется только между файлами**: текущий ZIP дочитывается до конца, затем поток останавливается.
- **Ядро `kubatron/` подключено к UI (M9 закрыт, v1.20.0)**: чтение архивов — M0 `ArchiveReader` + адаптер (старый `MultiSensorRD2Parser` — fallback), `QualityReport` (M1) и режим (M4) — в фоновом воркере, спектр/виброскорость/зоны — M3 (`compute_spectrum`, `velocity_rms`, `zone_for_velocity`), пороги и полоса 10–1000 Гц — из `config/*.json`; `VibrationAnalyzer` оставлен фасадом для совместимости. Осталось вне M9: `ingest.py` дублирует rfft (`_velocity_from_signal`) — унифицировать отдельной задачей; `calculate_rms`/`find_spectrum_peaks` — исторические методы.
- **Baseline по парку (M6, v1.21.0)**: метрика v1 — только `sensor_levels.velocity_mm_s` по датчикам 01–08 (канал `ANY`, окно 8 недель, только `WORKING`, RPM ±1 %, мощность ±10 %); если в окне < 8 записей по датчику (на реальной БД так у 43 из 57 ВЭУ — редкие записи) или MAD=0 — честный отказ (`z=None` + причина), а не выдуманное число. `build_ranking` на большой БД (17 тыс. записей) занимает ~2 с — обновляется только по `change_token`, не каждые 2 с.
- **Датчики 7/8 — подшипники генератора**: частоты BPFO/BPFI пока берутся
  по геометрии подшипника HSS как временная мера; нужна отдельная геометрия
  подшипников генератора (открытый вопрос).
- **`current_rpm` — по первой выбранной записи**: линии частот считаются от
  одного RPM на все отображаемые записи. В 2D (1 запись) это точно; в 3D
  линии не рисуются. Если появятся наборы с разными RPM — считать по записи.
- **Огибающая — только 2D и только один канал**: график строится по
  текущему каналу (HIGH/FILTER/BOTH), при смене датчика, канала или
  переходе в 3D выключается, чтобы не показывать старые данные. Кепстр
  и ШИМ-наблюдаемость посчитаны в M5, но графиков пока нет.
- Возможные направления: сохранение последнего выбора, экспорт графика/данных, вынос UI-констант в конфиг.

---

## 10. Git и релизы

```
origin  https://github.com/Darckcloudman/minimodul_4-7.git
branch  master (отслеживает origin/master)
tag     v1.2 → 924f4c6 «v1.2 docs: обновлены README и CHANGELOG до v1.2»
tag     v1.3 → (см. `git tag -l`)
tag     v1.4 → (см. `git tag -l`)
tag     v1.5 → (см. `git tag -l`)
tag     v1.6 → (см. `git tag -l`)
tag     v1.6.1 → (см. `git tag -l`)
```

История версий:

| Версия | Содержание |
|--------|------------|
| v1.0 | Первый стабильный релиз: 3D-каскад, ISO-зоны, 8 датчиков, тренды |
| v1.1 | Выбор ZIP-архивов, `MultiSensorRD2Parser`, чек-боксы, справка «?», уникальные лейблы |
| v1.2 | UI-редизайн (легенда слева, компактные/закруглённые кнопки), прогресс %, блокировка UI, rpm/kW в лейблах, удалена кнопка 4/7 — **стабильная** |
| v1.3 | 2D-режим (1 запись), прогресс парсинга на кнопке, трёхстрочные подписи оси Y, время в легенде, исчезающая инструкция, автоподстройка отступа легенды, фикс повторного выбора архивов |
| v1.4 | Фоновый парсинг (`threading`), кэш спектров, hover-цвет по состоянию, сообщение об отсутствии датчика |
| v1.5 | Ребрендинг KUBATRON, заголовок окна, Bands скрыты в 2D, pytest-тесты (29) |
| v1.6 | Легенда внутри графика, широкие поля (`_apply_layout`), единая компоновка |
| v1.6.1 | Переносимый BAT (`%~dp0`), `.pytest_cache` в `.gitignore`, инструкция развёртывания |
| v1.7 | Пороги и зоны ISO на графике, индикатор запаса до D, единицы м/с², ось g/мм/с, dB и линии частот, «Снимок» |
| v1.8 | Каналы HIGH/FILTER/BOTH, пакет `analysis/` (огибающая, кепстр, полосные СКЗ), заключение с сигнатурами и прогнозом, экспорт `.md` |
| v1.8.0 | Ядро `kubatron/` M0–M3 (парсеры, качество, частотная модель, разрешимость, спектр), конфиги, 177 тестов |
| v1.9.0 | Карта частот SG3.X по датчикам (`analysis/sensor_map.py`), чекбоксы семейств частот в 2D с полосами ±2 %, линии частот по умолчанию, сигнатура `BEARING_HF` для датчиков 4/7/8, эталонные скриншоты v1.9 (`tools/save_reference_shots.py`), 201 тест |
| v1.10.0 | Спектр огибающей в UI (кнопка «Огиб.», 0–500 Гц, линии BPFO/BPFI из модели M2, плашка ВЧ), M5 (`envelope.py`/`cepstrum.py`/`pwm.py`), M4 (режимы `TEST`/`WORKING`/`STANDSTILL`/`UNKNOWN`, гейт `MODE_UNKNOWN`), подшипник `SG3X_HSS`, эталоны v1.10, 239 тестов |
| v1.11.0 | Кепстр в UI (кнопка «Кепстр», 0–50 мс, линии периодов из модели), строка наблюдаемости ШИМ 2–4 кГц, плашка `BEARING_HF` в обычном 2D, явное допущение HSS для датчиков 7/8 (`assumed_sensors`), подпись «запас до D: ×N», эталоны v1.11, 247 тестов |
| v1.11.1 | Единый источник версии (`kubatron.__version__`), `docs/STATUS.md` (таблица M0–M10), `AGENTS.md`, тест согласованности версий; 255 тестов |
| v1.12.0 | Документы разработки: `KUBATRON_PARSER`, `KUBATRON_QUALITY`, `KUBATRON_GUIDE`, `KUBATRON_DATA_FINDINGS`, `KUBATRON_ANALYSIS_PROMPT`, `KUBATRON_IMPLEMENTATION_PLAN` с проектом SQLite M6; очистка рабочей папки |
| v1.13.0 | M6: локальная БД SQLite `data/kubatron.sqlite3` (3 таблицы, дедупликация по ключу и sha256, автозапись открытых архивов, виброскорость 10–1000 Гц по 01–08), окно Retrospective (8 датчиков, кусочно-линейная шкала A/B/C/D, таблица, сводка, статистика БД), кнопка «Retrospective» вместо «Снимок», RWD-контейнеры через M0 `ArchiveReader`, цвета датчиков под чекбоксами, выбор любой ВЭУ (Tk-переменные с master), 289 тестов |
| v1.14.0 | Окно прогресса `ParseProgressWindow` (полоса, «N из M (P%)», «Отмена», журнал `✓/RWD →/✗/SQLite`), события воркера через `queue.Queue`; Retrospective: 4 чекбокса («По порядку записей» — равномерная шкала X = 0…N−1, «Фикс. шаг + прокрутка» — окно 30 записей + скроллбар и колесо мыши, «Подсветка записи» — мигающие маркеры + вертикальная линия 400 мс, «Статистика зон» — гистограмма A/B/C/D справа от таблицы 65/35), `NOT_COMPUTED` → «—» и «н/д N», разрывы линий и серые `×`, ось Y `>7.8 (D)`, заголовок с периодом, клик по графику → строка таблицы, двойной клик — сброс, фильтр по датам, «Экспорт CSV», сохранение чекбоксов в `~/.kubatron_settings.json`, `markevery` при 500+ записях, 317 тестов |
| v1.15.0 | Окно прогресса уменьшено вдвое (340×230) и центрируется относительно главного окна при каждой загрузке; Retrospective: кнопки «Обновить»/«Экспорт CSV» сразу после датчиков, хронологическая сортировка записей по дате/времени при смешанных форматах (баг WTG7), singleton окна, чекбокс «Статистика зон» удалён (гистограмма всегда видна), легенда цветов под «Датчиками», тултип «N из M записей в БД», пунктирные границы годов 2022…2026 с подписями, полная ширина графика в режиме окна (тики и подписи годов вне xlim скрываются), скрытые инструменты «Огиб.»/«Кепстр»/«Заключение и прогноз» по Ctrl+Alt+Shift+Home, 335 тестов |
| v1.16.0 | KUBATRON – Monitor (24/7): `config/monitor.json`, пакет `kubatron/monitor/` (сканер папки с фильтром по дате запуска и смене суток, сверка с БД по `(WTG, №, дата)` и `source_path`, импорт новых ZIP/`.rd2` с виброскоростью 10–1000 Гц по 01–08, рейтинг 57 ВЭУ по убыванию тяжести, Δ/тренд, `NEW`/`⚠ NEW`, градиентная шкала), окно `monitor_window.py` (путь к архиву, «Проверить сейчас», обратный отсчёт, шкалы с порогами A/B/C/D, нижняя панель 8 датчиков, переход в Retrospective по ВЭУ, системный журнал), три равные кнопки верхней строки («Выбрать архивы»/«Retrospective»/«Monitor») и крупные чекбоксы списка архивов, `docs/KUBATRON_MONITOR.md`, 387 тестов |
| v1.17.0 | Monitor читает только БД (убран путь/сканер/журнал); выбор и фоновый парсинг сетевой папки перенесены в Retrospective (панель «Путь к архивным записям», «Проверить сейчас», статус с обратным отсчётом, окно журнала, `MonitorService` + `close()`); рейтинг 57 ВЭУ по общему вибросостоянию (средние замеров по датчикам 01–08 за все записи ВЭУ в БД, доли %, тренд по половинам хронологического ряда, колонка «Записей», `NEW`/`⚠` из БД); нижняя панель — среднее значение замеров в точке (мм/с), зона ISO и доля датчика в общем вибрационном состоянии ВЭУ (%); 413 тестов |
| v1.18.0 | Monitor: колонки рейтинга перенесены влево, шкала общего вибросостояния растянута вправо; панель статистики зон A/B/C/D по датчикам 01–08 в нижнем правом углу (`build_zone_statistics`, накопительные полосы с процентами, ось 0–100 %); сортировка по клику на заголовки столбцов (первый клик — по возрастанию, повторный — по убыванию, `▼`/`▲`, пустые в конце). Оптимизация БД и разбора: WAL и DDL схемы один раз, батч-коммиты раз в 20 записей с `SAVEPOINT`, пропуск FFT для полного дубля, пропуск `sha256` для известного ключа, `existing_record_keys(conn=...)`, `stats()` без `PRAGMA quick_check`, `Store.change_token()` (`PRAGMA data_version` + `MAX(id)`) и автообновление окон Monitor/Retrospective по токену; 437 тестов |
| v1.19.0 | M9: единый парсер — M0 `ArchiveReader` + адаптер первым, старый `MultiSensorRD2Parser` — fallback (`KUBATRON_LEGACY_PARSER=1` разворачивает порядок); RWD читается одним проходом; метаданные из шапки записи, имя файла — fallback; `QualityReport` (M1) и режим M4 считаются в фоновом воркере; маркер `⚠` в списке архивов для WARNING/BLOCK и строка «Качество: …» для выбранной записи; 456 тестов |
| v1.20.0 | M9 закрыт: `VibrationAnalyzer` — фасад над M3 (`compute_spectrum`, `velocity_rms`, `accel_spectrum_to_velocity`, `to_g`), `main.py` считает через M3 напрямую; пороги зон и полоса 10–1000 Гц — из `config/*.json`; границы зон включительно (`2.3 → A`, `4.5 → B`, `7.8 → C`), в индикаторе D — строгое `>`; исправлено завышение виброскорости в `analyze_channel` в 9.8 раза (вход SMP12C в м/с²); Nyquist-бин не удваивается; строка «Качество: …» — внизу правой панели в две строки, маркер `⚠` — между меткой и зонами; 477 тестов |
| v1.21.0 | M6 закрыт: baseline по парку — `config/baseline.json`, `kubatron/store/baseline.py` (медиана/MAD/p05/p95 по датчикам 01–08, окно 8 недель, только `WORKING`, RPM ±1 %, мощность ±10 %, leave-one-out, `z = (x − медиана)/(1.4826·MAD)`, выброс парка — `|z| ≥ 3.0` по ≥ 2 датчикам, честные отказы); схема БД v2 — `records.operating_mode` (M4, бэкфилл при миграции v1→v2) и кэш `baselines`; baseline обновляется при импорте (`baseline_error` не роняет импорт, один пересчёт на ВЭУ в `import_paths`); в Monitor — `baseline_z`/`fleet_outlier`/`outlier_sensors`, бейдж `FLEET`/`⚠Z`, строка «выброс парка»; миграция реальной БД (17725 записей) — 0.48 с, `integrity_check` ok; 519 тестов |
| v1.22.0 | Журнал сканирования (карточки СЕГОДНЯ/ЗА 7 ДНЕЙ/ЗА 30 ДНЕЙ с диапазонами, подпись «Сутки 00:00–00:00 · ДД.ММ.ГГГГ — ДД.ММ.ГГГГ» — календарные локальные сутки `[00:00, 00:00)`, фильтр «Все ВЭУ»/«WTG…», график 30 суток с teal-«сегодня» и оранжевым выбранным днём, клик по столбцу → детали дня, строка итогов «За 30 дней: N занесено • M дублей • K ошибок (по сканам)», «Всего в БД: N записей», лог событий); схема БД v3 — `scan_runs` (история сканов, `day` — локальная дата завершения) и индексы `idx_records_created`/`idx_records_wtg_created`/`idx_scan_runs_day`; `probe_db_file` (read-only), `db_size_bytes`, `Store.is_connected`, `journal_stats`, `records_added_on`, `scan_runs_on`, `count_added_last_hours`, `local_day_bounds_utc`, `local_to_utc_str`, `record_scan_run`; угловое меню Retrospective — grid 3×3 [⚙][Обновить БД]/[Путь к архивам]/[Журнал] + «обновление через: MM:SS», путь, «за 12 ч записей: N», `db_label` убран; шестерёнка красная при любом предупреждении (нет подключения к БД / не выбран путь к архивам / последний скан с ошибками); диалог БД без KUBATRON с инфоблоком (статус проверки, путь, SQLite + схема, размер/записи/ВЭУ) зелёный `#A5D6A7`/красный `#EF9A9A`, широкая «Выбрать файл…», таймер 1 с, `info_provider`; 599 тестов |
| v1.22.1 | Окно «Настройка подключения БД» по макету: chrome-заголовок «Настройка подключения БД» (без KUBATRON), крупный заголовок «База данных SQLite <версия>» — версия встроенной SQLite (`sqlite_library_version()`, stdlib), окно 460×310 (фоновая пластина `_build_plate_image(width, height)` под свой размер; прогресс-окно 392×262 не тронуто), инфоблок из 4 строк виден целиком (высота по метрикам шрифта, `info_block_height()`), кнопки в один ряд [Выбрать файл…][ОК][Отмена], строка статуса под инфоблоком; `probe_db_file()` отдаёт поле `sqlite_version`; 601 тест |
| v1.22.2 | Журнал сканирования: окно поджато (1180×570, минимум 980×470), «Всего в БД» под кнопками фильтра; скроллбары-«пилюли» со стрелками в логе и «Деталях дня»; тултип столбца в две строки (дата + «N записей»); карточки-виджеты с hover-подсветкой и выбором периода (сутки/7 дней/30 дней) — график перестраивается с адаптивными шкалой X, шириной столбцов и подписями, работает вместе с фильтром «Все ВЭУ»/WTG; автоскрытие журнала при уходе фокуса и клике по окну Retrospective вне журнала; итоги сканов за 1/7/30 суток (`scan_*_1d/7d/30d`); 613 тестов |
| v1.22.3 | Retrospective: цветные бейджи зон в выделенной строке таблицы (оверлей `Canvas` поверх ячейки «Зоны 01–08»: буква и рамка цветом зоны, тёмная плашка, серое «—» для `NOT_COMPUTED`; следует за прокруткой/ресайзом, скрывается вне видимой области); номер ВЭУ в заголовке гистограммы (`WTG1 — Статистика зон A/B/C/D (записей: N)`); вертикальные числа над столбцами гистограммы (`rotation=90`, реальные счётчики, `ylim` до 125 %); 629 тестов |
| v1.22.4 | Retrospective: исправлен баг смещения бейджей зон при прокрутке таблицы (отложенное на idle обновление после пересчёта раскладки `Treeview`, коалесценция прокруток, скрытие на время прокрутки и возврат по новому `bbox` без перерисовки, отмена job в `close()`); отступ цифр над столбцами гистограммы `HIST_BAR_LABEL_PADDING = 2` (≈ 2.8 px); единый стиль кнопок во всех окнах (`ui_buttons.py`: `style_flat_button`/`set_button_base` для `tk.Button` — hover светлее, нажатие темнее; `FlatButton` для matplotlib-кнопок главного окна — press-эффект рисуется синхронно через blit/перерисовку холста); 651 тест |
| v1.23.0 | Мониторинг папки с архивами: в журнале под «Всего в БД» — поле «Интервал, мин» + «Применить» (1–1440 мин, `monitor_poll_interval_minutes`, `MonitorService.set_interval`, пересчёт `next_check_at`) и кнопка «Полный скан» (`check_now(full=True)`); обнаружение новых записей по свежести `file_freshness_ts = max(mtime, время создания)` (свежий файл в старой ветке — кандидат, ветки в режиме `newer_than` не отсекаются), догон `lookback_minutes = 1440`, `settle_seconds = 5` → «отложено» без ошибки, `ignored_outside` + предупреждение о файлах вне PERIODIC/WARNING, счётчики `already_in_db`/`deferred` в логе и `format_scan_summary`, лог цикла «Проверка папки: …» / «Полный скан папки: …»; одна БД для Monitor и Retrospective (`_show_monitor` передаёт путь, `MonitorWindow.set_db_path`, синхронизация в `_apply_db_path`); тестовая инфраструктура: полный прогон ~240 с, `tools/test_affected.py`, маркеры `ui`/`slow`; 675 тестов — **текущая** |

Откат к стабильной версии:

```powershell
git checkout v1.23.0
```

---

## 11. Текущий статус и следующий шаг (2026-12-30)

**Готово и проверено:**

- UI: 2D/3D, две кнопки режимов 50/50, список на 14 строк со скролл-лентой,
  8 букв зон и номер записи в строке, подсветка выбранных строк и строки
  под курсором, окно прогресса `ParseProgressWindow` (полоса, счётчик,
  «Отмена», журнал), лимит 60 архивов за разбор;
- диагностика: каналы HIGH/FILTER/BOTH, методы `analysis/`, заключение
  с сигнатурами и прогнозом, экспорт `.md`;
- частоты: карта SG3.X по датчикам (`analysis/sensor_map.py`), чекбоксы
  семейств в 2D (GMF1/GMF2/GMF3, BPFO, BPFI, 1X/2X, 50/100 Гц, ±GMF3,
  водила), полосы ±2 %, линии включены по умолчанию, `BEARING_HF`
  для датчиков 4/7/8;
- огибающая: кнопка «Огиб.» в 2D — полоса 5–10 кГц (датчики 4/7/8) или
  1–5 кГц, спектр 0–500 Гц, линии BPFO/BPFI/2× из `FrequencyModel`,
  плашка ВЧ-предупреждения; чекбоксы семейств в этом режиме скрыты;
- кепстр: кнопка «Кепстр» в 2D — 0–50 мс, линии периодов `1/GMF3`,
  `1/(2×BPFO)`, `1/BPFI`, `1/BPFO`; взаимоисключающ с огибающей;
- наблюдаемость ШИМ: строка под кнопками канала для датчиков 6–8
  («видна целиком» / «частично N %» / «не видна»);
- ядро `kubatron/`: M0–M5 с конфигами и тестами; M4 — режим работы
  записи и гейт `MODE_UNKNOWN`, M5 — огибающая/кепстр/ШИМ на модели M2;
- M9 закрыт (v1.19.0–v1.20.0): единый парсер — M0 `ArchiveReader` + адаптер
  первым (`_read_records`), старый `MultiSensorRD2Parser` — fallback
  (`KUBATRON_LEGACY_PARSER=1` разворачивает порядок); RWD читается одним
  проходом; метаданные (WTG, №, дата/время, RPM, кВт) — из шапки записи,
  имя файла — fallback; `QualityReport` (M1) и режим (M4) считаются в
  фоновом воркере; в списке архивов у WARNING/BLOCK — маркер `⚠`, для
  выбранной записи — строка «Качество: …» внизу правой панели (две строки:
  режим/гейты и запрещённые методы); спектр, виброскорость и зоны — M3
  (`compute_spectrum`, `velocity_rms`, `zone_for_velocity`), пороги и полоса
  10–1000 Гц — из `config/*.json`;
- эталоны UI: `docs/releases/v1.11/shots/` (18 кадров) + генератор
  `tools/save_reference_shots.py`;
- UI/UX (второй пакет): кнопки навигации главного окна — прежние плоские
  сегменты `Button` (рамка `UI['border']` 0.8, `UI['btn_on'] = '#00897B'`,
  `UI['btn_on_hover'] = '#4DB6AC'`, inactive `#465056`/`#56636A`, ghost
  `#56636A`/`#71838F`; изометрические `IsoButton` откачены по замечанию
  пользователя);
  3D-куб крупнее и по центру (`CASCADE_3D_ZOOM = 1.10`, поля 3D
  `left=0.03, bottom=0.08, top=0.89`); линии 3D-каскада единого цвета
  `CASCADE_3D_COLOR = '#00FF66'` (в т.ч. FILTER в BOTH и тренды Bands),
  в 2D — по зонам ISO; тултип 3D — только «Hz · значение · зона ISO» (без
  даты/WTG/номера и FILTER); рамки легенды, индикатора ISO и чекбоксов
  «Частоты (2D)» — `UI['border']` `#5A6065`; у индикатора ISO поджат низ
  (`ylim = (0.14, 1.02)`, высота 0.088); Retrospective: с графика убраны
  все точки (`marker='o'` и серые `×`), точка появляется при наведении
  (`_hover_marker`, цвет датчика) и фиксируется кликом (`_highlight` +
  `_vline`, без мигания) до клика в другом месте; чекбокс «Подсветка
  записи» удалён — подсветка всегда включена, `BLINK_MS` и ключ
  `retro_highlight` убраны;
- хранилище M6: локальная БД SQLite `data/kubatron.sqlite3` (схема v3:
  5 таблиц — `turbines`, `records` с `operating_mode`, `sensor_levels`,
  `baselines`, `scan_runs`; `records.created_at` — UTC, отчётные сутки —
  локальные `[00:00, 00:00)` через `local_day_bounds_utc`), автозапись при открытии архивов (`_store_archive`), окно Retrospective
  (кнопка вместо «Снимок»): 8 датчиков, кусочно-линейная шкала A/B/C/D,
  таблица, сводка динамики, строка состояния БД; 2 чекбокса (равномерная
  шкала по порядку записей, окно 30 записей + горизонтальный скроллбар),
  подсветка выбранной строки маркерами и вертикальной линией (всегда
  включена; точки на графике только при наведении/клике),
  всегда включённая гистограмма зон A/B/C/D справа от таблицы 65/35 с
  легендой под «Датчиками» и тултипом «N из M записей в БД»,
  хронологическая сортировка записей (год, месяц, день, время),
  пунктирные границы годов с подписями, кнопки «Обновить»/«Экспорт CSV»
  сразу после датчиков, единственное окно Retrospective (singleton),
  `NOT_COMPUTED` → «—» и «н/д N», разрывы линий и серые `×`, ось Y
  `>7.8 (D)`, заголовок с периодом записей, клик по графику → строка
  таблицы, двойной клик — сброс, фильтр по датам, «Экспорт CSV»,
  сохранение чекбоксов в `~/.kubatron_settings.json`, `markevery` при
  500+ записях; окно прогресса — 340×230 по центру главного окна;
  в выделенной строке таблицы буквы зон «Зоны 01–08» — цветными плашками
  (оверлей `Canvas` поверх ячейки: буква и рамка цветом зоны, тёмный фон
  `#263238`, серое «—» для `NOT_COMPUTED`, следует за прокруткой/ресайзом
  и скрывается вне видимой области); заголовок гистограммы —
  `WTG1 — Статистика зон A/B/C/D (записей: N)`; числа над столбцами
  гистограммы — вертикальные (`rotation=90`), из реальных счётчиков,
  `ylim` до 125 %;
- KUBATRON – Monitor: окно мониторинга 57 ВЭУ (кнопка «Monitor» в верхней
  строке панели из 3 равных кнопок) читает только БД; выбор и фоновый парсинг
  сетевой папки — в Retrospective («Путь к архивным записям», «Проверить
  сейчас», статус с обратным отсчётом, окно журнала, фоновая служба каждые
  30 минут с 4 подкаталогами, датой запуска и сменой суток, сверкой с SQLite
  по `(WTG, №, дата)` и `source_path`, импортом новых ZIP/`.rd2` с
  виброскоростью 10–1000 Гц по датчикам 01–08); рейтинг по общему
  вибросостоянию ВЭУ (средние замеров по датчикам 01–08 за все записи ВЭУ,
  доли %, сортировка по убыванию) с градиентными шкалами, пунктирными
  порогами A/B/C/D, Δ и трендом ↑/↓/=, бейджами `NEW`/`⚠ NEW`, колонкой
  «Записей»; колонки рейтинга перенесены влево, шкала общего вибросостояния
  растянута вправо; клик по заголовку столбца сортирует таблицу (первый
  клик — по возрастанию, повторный — по убыванию, `▼`/`▲`, пустые в конце);
  в нижнем правом углу — панель статистики зон A/B/C/D по датчикам 01–08
  (`build_zone_statistics`: накопительные полосы с процентами, ось 0–100 %,
  сводка); нижняя панель 8 датчиков — среднее значение замеров в точке
  (мм/с), зона ISO и доля датчика в общем вибрационном состоянии ВЭУ (%),
  переход в Retrospective по ВЭУ; автообновление Monitor и Retrospective по
  `Store.change_token()` (`PRAGMA data_version` + `MAX(id)`) вместо
  `Store.stats()` каждые 2 с; путь — `monitor_path` в
  `~/.kubatron_settings.json`; `docs/KUBATRON_MONITOR.md`;
- baseline по парку (M6 закрыт, v1.21.0): `config/baseline.json` (окно 8
  недель, RPM ±1 %, мощность ±10 %, `min_records=8`, `z_threshold=3.0`,
  `min_metrics=2`, `mad_scale=1.4826`, p05/p95); `kubatron/store/baseline.py`:
  `load_baseline_config`, `robust_stats`, `z_score`, `filter_reference_records`,
  `compute_baseline`, `update_baselines`, `evaluate_record`,
  `fleet_outliers`; миграция v1→v2 с бэкфиллом `operating_mode` (M4);
  baseline обновляется при импорте (ошибка — в `baseline_error`, импорт не
  падает; `import_paths` — один пересчёт на ВЭУ); в Monitor — `baseline_z`,
  `fleet_outlier`, `outlier_sensors`, бейдж `FLEET`/`⚠Z` и строка «выброс
  парка: |z|=… (Д..)»;
- оптимизация БД и разбора архивов (v1.18.0): `PRAGMA journal_mode = WAL` и
  DDL схемы один раз при применении схемы; пакетные коммиты раз в 20 записей
  (`_PARSE_COMMIT_BATCH` в `main.py`, `_COMMIT_BATCH` в сканере) с `BEGIN` +
  `SAVEPOINT kubatron_upsert`; полный дубль не запускает `extract_levels`
  (FFT), частичный — дозаполняет датчики; для известного ключа `sha256`
  файла не считается; `existing_record_keys(store, conn=...)`;
  `Store.stats()` без `PRAGMA quick_check` (целостность — в
  `check_connection()`);
- список архивов: чекбоксы увеличены примерно вдвое (`CHECKBOX_MARKER_SIZE = 42`),
  колонки строки пересчитаны без наложений;
- версия и статус: `kubatron.__version__` (единый источник) + `docs/STATUS.md`
  (таблица M0–M10) + `tests/test_version_consistency.py`;
- скрытые инструменты: «Огиб.», «Кепстр», «Заключение и прогноз» скрыты
  по умолчанию и показываются по Ctrl+Alt+Shift+Home (повторно — скрыть),
  работают после показа как положено;
- тесты: 675, все зелёные; полный прогон ~240 с (`python -m pytest`),
  быстрый цикл — `python tools/test_affected.py` / `--lf` / `--ff -x` /
  `-m ui -x`; `draw_idle` в тестах no-op (рендер только явным
  `canvas.draw()`); `pytest-xdist` с Tk на Windows не рекомендуется.

**Что осталось (приоритет):**

1. **M8** — CLI и пакетный отчёт (`python -m kubatron.report`, CSV, PDF).
2. **M7** — перенос сигнатур на M2–M3, дифдиагностика «преднатяг TRB vs EDM».
3. **M10 (остаток)** — RPM по каждой записи (сейчас один на набор) и
   подтверждённая геометрия подшипников генератора для датчиков 7/8
   (сейчас — явное допущение HSS).
4. **Кэш спектров/статистик** — необязательное ускорение M6.
5. **Мелкое** — унифицировать `ingest.py: _velocity_from_signal` на M3
   `compute_spectrum` (сейчас дублирует rfft).

Актуальный статус каждого этапа — `docs/STATUS.md`.

**Открытые вопросы для следующей итерации:**

- геометрия подшипников генератора (датчики 7/8): сейчас BPFO/BPFI считаются
  по геометрии HSS — нужна сверка с чертежом;
- геометрия подшипников: часть `verified: false` — в выводы не попадает;
- расширение baseline (v2): другие метрики/каналы, учёт мощности как
  метрики, а не только фильтра — по мере накопления данных;
- формат хранилища записей и правила дедупликации по `record_num`.
