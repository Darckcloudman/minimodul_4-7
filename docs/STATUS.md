# KUBATRON — статус разработки (единый источник истины)

> **Этот файл — единственный канонический статус проекта.**
> Если README, KODA.md, CHANGELOG или любой другой документ противоречит
> этой таблице — прав этот файл, а документ нужно исправить.
>
> Версия и число тестов проверяются автоматически:
> `tests/test_version_consistency.py`.

---

## 1. Что это за проект (и чем он НЕ является)

| Параметр | Значение |
|---|---|
| Продукт | **KUBATRON** (Cascade Spectrum Viewer) |
| Репозиторий | `https://github.com/Darckcloudman/minimodul_4-7` |
| Локальная папка | `D:\Coding\minimodul_4-7` (историческое имя, продукт — KUBATRON) |
| Ветка | `master` |
| Версия приложения | **1.14.0** — источник: `kubatron/__init__.py: __version__` |
| Дата релиза | 2026-12-16 |
| Тег | `v1.14.0` |
| Python | 3.8+ (разрабатывается и проверяется на **3.11.9**, Windows 11) |
| Зависимости | `numpy`, `matplotlib` (TkAgg), `tkinter`. **Без scipy, pandas, PyQt** |
| Тестов | **317** (14 файлов, включая тест согласованности версий) |

### ⚠️ Не путать с другим проектом

В `D:\Coding\pyton_pro` (KWF Prometheus) лежат документы со словом KUBATRON
в имени: `docs/KUBATRON_ANALYSIS_PROMPT.md`, `KUBATRON_IMPLEMENTATION_PLAN.md`,
`KUBATRON_GUIDE.md`, `KUBATRON_DATA_FINDINGS.md`, `KUBATRON_PARSER.md`,
`KUBATRON_QUALITY.md`, а также пакет `kwf_prometheus`.

**Это другой репозиторий и другая кодовая база.** Оттуда нельзя брать
ни нумерацию этапов, ни оценки трудозатрат, ни статусы, ни число тестов.
Правило 19 в `KODA.md` прямо запрещает импорт кода, данных и конфигов
из чужих проектов без разрешения пользователя.

Признаки, что агент читает не тот проект:
- упоминает пакет `kwf_prometheus` или CLI `python -m kubatron` — в KUBATRON CLI нет;
- называет 81 тест, 3667 ZIP / 205.9 ГБ, Service Panel, MetalScan, Onix-p8 как часть кода — этого в репозитории нет;
- говорит «M3 не начат» или «M5 нет» — оба этапа реализованы (см. §3).

Если работа идёт над KUBATRON, workspace должен быть
`D:\Coding\minimodul_4-7`, а не `D:\Coding\pyton_pro`.

---

## 2. Как проверить состояние за 3 команды

```powershell
cd D:\Coding\minimodul_4-7
python -c "import kubatron; print(kubatron.__version__)"   # версия
python -m pytest -q --no-header -p no:cacheprovider        # тесты
python main.py                                             # запуск GUI
```

Ожидается: версия `1.14.0`, все тесты зелёные, окно `KUBATRON v1.14.0`.

> Примечание: на Windows pytest иногда печатает
> `PermissionError: [WinError 5] … pytest-current` в atexit — это дефект
> очистки временных папок pytest, а не падение тестов. Смотреть на строку
> с процентами и на `passed`, а не на код возврата процесса.

---

## 3. Этапы M0–M10: что реализовано и что осталось

Обозначения: ✅ готово · 🟡 частично · ⛔ не начато.

| Этап | Статус | Где в коде | Тесты | Что осталось |
|---|---|---|---|---|
| **M0** — парсер и модель данных | ✅ | `kubatron/parsers/` (`archive_reader.py`, `channel_data.py`, `header_parser.py`) | `test_kubatron_parser.py` (23) | — |
| **M1** — контроль качества и гейты | ✅ | `kubatron/quality/` (`checker.py`, `gates.py`, `zone_audit.py`) | `test_quality_gates.py` (32) | — |
| **M2** — частотная модель и разрешимость | ✅ | `kubatron/analysis/frequency_model.py`, `resolvability.py` | `test_resolvability.py` (26) | — |
| **M3** — статистики и спектры | ✅ | `kubatron/analysis/analysis_stat_spectrum.py` | `test_stat_spectrum.py` (18) | — |
| **M4** — режим работы записи | ✅ | `kubatron/quality/operating_mode.py`, гейт `MODE_UNKNOWN` в `gates.py` | `test_operating_mode.py` (19) | — |
| **M5** — огибающая, кепстр, ШИМ | ✅ | `kubatron/analysis/envelope.py`, `cepstrum.py`, `pwm.py` + UI | `test_m5_methods.py` (16), UI-тесты | — |
| **M6** — хранилище и baseline | 🟡 | `kubatron/store/` (SQLite: `store.py`, `scales.py`, `ingest.py`), `retrospective_window.py`, `progress_window.py`, `parsers/archive_adapter.py` (RWD) | `test_store.py` (25), `test_retrospective.py` (33) | baseline по парку (окно 8 недель, z-score), кэш спектров/статистик |
| **M7** — сигнатуры и дифдиагностика | 🟡 | старый слой `analysis/diagnosis.py` (сигнатуры, прогноз) | `test_diagnosis.py` (21) | перенос сигнатур на модель M2–M3, дифдиагностика «преднатяг TRB vs EDM» |
| **M8** — отчёт и CLI | 🟡 | текст заключения и экспорт `.md` в UI (`analysis/report.py`) | — | CLI `python -m …`, пакетный прогон, PDF |
| **M9** — UI на ядре `kubatron.*` | 🟡 | `main.py` уже использует M2/M5 (`FrequencyModel`, `envelope`, `cepstrum`, `pwm`), окно прогресса `ParseProgressWindow` | `test_ui_smoke.py` (62) | парсинг и качество всё ещё на старом пути `parsers/rd2_parser.py` |
| **M10** — карта частот SG3.X в UI | 🟡 | `analysis/sensor_map.py` + чекбоксы семейств | `test_ui_smoke.py` | RPM по каждой записи (сейчас один на набор); подтверждённая геометрия подшипников генератора для датчиков 7/8 (сейчас — явное допущение HSS) |

**Итого:** 6 этапов готово (M0–M5), 5 частично (M6, M7, M8, M9, M10), 0 не начато.

### Что это значит на практике

- Пользователь **может** строить 2D/3D спектры, включать зоны ISO, линии
  семейств частот, спектр огибающей (0–500 Гц), кепстр (0–50 мс),
  видеть наблюдаемость ШИМ и плашки ВЧ-предупреждения.
- **M6 (частично):** история записей уже хранится в локальной БД SQLite
  (`data/kubatron.sqlite3`), окно Retrospective показывает виброскорость по
  ВЭУ и датчикам (равномерная шкала по порядку записей, окно 30 записей
  с прокруткой, подсветка выбранной строки, гистограмма зон A/B/C/D справа
  от таблицы, фильтр дат, экспорт CSV); baseline по парку ещё не реализован.
- **Чего ещё нет:** baseline по парку (остаток M6),
  полного CLI/PDF-отчёта (M8), работы UI целиком на `kubatron.*` (M9).
- **Честные отказы — это фича, а не баг:** `NOT_COMPUTED`, `NOT_RESOLVABLE`,
  `OUT_OF_BAND`, `MODE_UNKNOWN` вместо выдуманных чисел.

---

## 4. Следующий этап (приоритет)

1. **M9 — подключить UI к `kubatron.parsers` и `kubatron.quality`.**
   Сейчас UI парсит старым `parsers/rd2_parser.py` и не показывает
   `QualityReport`. Это главный разрыв: ядро M0/M1 готово и протестировано,
   но пользователь его не видит.
2. **M6 (остаток)** — baseline по парку и кэш спектров/статистик (локальная БД SQLite и Retrospective уже реализованы).
3. **M8 — CLI и пакетный отчёт.**
4. **M10 (остаток)** — RPM по каждой записи, геометрия генератора для 7/8.

Подробное описание этапов и их критериев готовности — `docs/KUBATRON_CORE.md`.

---

## 5. Структура репозитория (кратко)

```
main.py                      # UI CascadeSpectrumViewer (единственный исполняемый)
progress_window.py           # окно прогресса разбора (ParseProgressWindow)
retrospective_window.py      # M6: окно Retrospective (Tk + matplotlib)
kubatron/                    # ядро M0–M6, без UI, только numpy/stdlib
  parsers/                   #   M0
  quality/                   #   M1, M4
  analysis/                  #   M2, M3, M5
  store/                     #   M6: SQLite-хранилище (store.py, scales.py, ingest.py)
config/
  kubatron_frequencies.json  # частоты, полосы, подшипники (версия 3)
  quality_gates.json         # пороги гейтов и режимов
analysis/                    # старый слой диагностики (methods, diagnosis, report, sensor_map)
parsers/rd2_parser.py        # старый парсер + VibrationAnalyzer для UI
tests/                       # 317 тестов, backend Agg
docs/
  STATUS.md                  # ЭТОТ ФАЙЛ — статус
  KUBATRON_CORE.md           # этапы M0–M10 и правила ядра
  KUBATRON_IMPLEMENTATION_PLAN.md  # детальный план M0–M10 + проект SQLite (M6)
  KUBATRON_PARSER.md         # M0: формат записи, ArchiveReader, ChannelData
  KUBATRON_QUALITY.md        # M1/M4: гейты, статусы, режимы работы
  KUBATRON_GUIDE.md          # инженерная справка: частоты, формулы, наблюдаемость
  KUBATRON_DATA_FINDINGS.md  # измеренные факты по SMP12C
  KUBATRON_ANALYSIS_PROMPT.md # инженерный промт анализа SMP12C (v2.0)
  ARCHITECTURE.md            # структура и поток данных
  DIAGNOSTICS.md             # каталог сигнатур и пороги
  ALGORITHMS.md, ISO_10816.md
  releases/v1.11/            # 18 эталонных скриншотов + README
tools/save_reference_shots.py # offscreen-рендер эталонов (Agg)
KODA.md                      # правила разработки и контекст для агентов
AGENTS.md                    # короткая точка входа для сторонних агентов
```

---

## 6. Правила, которые нельзя нарушать (краткая версия)

Полный список — `KODA.md` §8 (28 правил). Критичные:

1. **Нет модели — нет вывода.** Нет подтверждённой геометрии — частота не считается.
2. **Частоты только в конфиге.** В `main.py` и `diagnosis.py` числовых частот нет.
3. **Версия — только `kubatron.__version__`.** Статус — только этот файл.
4. **Эталоны UI не ломать молча** — перегенерировать и обновлять README релиза в том же коммите.
5. **Проверка без GUI** — `Agg` + `fig.savefig`, а не перезапуски TkAgg.
6. **Git** — `commit`/`push` только по явной просьбе пользователя.

---

## 7. Журнал версий (последние)

| Версия | Дата | Главное |
|---|---|---|
| **1.14.0** | 2026-12-16 | Окно прогресса `ParseProgressWindow` (`progress_window.py`: полоса, «N из M (P%)», «Отмена», журнал `✓/RWD →/✗/SQLite`), события воркера через `queue.Queue`; Retrospective: 4 чекбокса (равномерная шкала по порядку записей, окно 30 записей + скроллбар, подсветка записи 400 мс, гистограмма зон справа от таблицы 65/35), `NOT_COMPUTED` → «—»/«н/д N», разрывы линий и серые `×`, ось Y `>7.8 (D)`, заголовок с периодом, клик по графику → строка таблицы, фильтр дат, «Экспорт CSV», сохранение настроек в `~/.kubatron_settings.json`, `markevery` при 500+ записях; 317 тестов. |
| **1.13.0** | 2026-12-15 | M6: локальная БД SQLite `data/kubatron.sqlite3` (3 таблицы, дедупликация, автозапись открытых архивов, виброскорость по датчикам 01–08), окно Retrospective (8 датчиков, кусочно-линейная шкала A/B/C/D, таблица, сводка, статистика БД), кнопка «Retrospective» вместо «Снимок», 289 тестов. |
| **1.12.0** | 2026-12-13 | Документы разработки (`KUBATRON_PARSER`, `KUBATRON_QUALITY`, `KUBATRON_GUIDE`, `KUBATRON_DATA_FINDINGS`, `KUBATRON_ANALYSIS_PROMPT`, `KUBATRON_IMPLEMENTATION_PLAN` с проектом SQLite M6), очистка рабочей папки. Функциональность не менялась. |
| 1.11.1 | 2026-12-13 | Единый источник версии (`kubatron.__version__`), этот файл статуса, `AGENTS.md`, тест согласованности версий. Функциональность не менялась. |
| 1.11.0 | 2026-12-13 | Кепстр в UI (0–50 мс), строка наблюдаемости ШИМ, плашка `BEARING_HF` в обычном 2D, явное допущение HSS для 7/8, «запас до D: ×N», эталоны v1.11 |
| 1.10.0 | 2026-12-13 | Спектр огибающей в UI, M5 (`envelope`/`cepstrum`/`pwm`), M4 (режимы записи + `MODE_UNKNOWN`), подшипник `SG3X_HSS` |
| 1.9.0 | 2026-12-10 | Карта частот SG3.X по датчикам, чекбоксы семейств с полосами ±2 % |

Полная история — `CHANGELOG.md`.
