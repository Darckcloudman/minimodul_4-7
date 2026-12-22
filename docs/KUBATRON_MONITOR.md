# KUBATRON – Monitor: оперативный мониторинг 57 ВЭУ (24/7)

Модуль для дежурного персонала: в единой тёмной стилистике с окном
«KUBATRON – Retrospective» показывает рейтинг состояния всех 57 ВЭУ
(WTG01…WTG57) **по данным локальной БД SQLite**. Выбор сетевой папки
архивных записей и фоновый парсинг перенесены в окно Retrospective —
окно Monitor имеет доступ только к БД, где уже собрана статистика.

Интерфейс предоставляет **только объективную телеметрию** — без текстовых
рекомендаций и советов по остановке оборудования.

---

## 1. Запуск и путь к архиву

1. В главном окне KUBATRON нажмите кнопку **«Monitor»** в верхней строке
   правой панели (три равные кнопки: «Выбрать архивы» | «Retrospective» |
   «Monitor»). Окно Monitor открывается одно (singleton): повторное нажатие
   поднимает уже открытое.
2. Выбор папки сервера диагностики — в окне **Retrospective**: кнопка
   **«Путь к архивным записям»** на верхней панели сканирования (пример:
   `D:\RAW_DATA\202509\13`). Путь сохраняется в `~/.kubatron_settings.json`
   под ключом `monitor_path` (остальные ключи файла не затираются) и
   подставляется при следующем запуске.
3. Сразу после выбора папки запускается первая проверка; далее фоновый
   планировщик сканирует папку **каждые 30 минут** (интервал —
   `poll_interval_minutes` в `config/monitor.json`). Кнопка
   **«Проверить сейчас»** в Retrospective запускает внеочередной скан, не
   дожидаясь таймера.
4. Рядом — статус: «Последняя проверка: ЧЧ:ММ:СС · следующая через ММ:СС»
   (обратный отсчёт обновляется раз в секунду) и кнопка **«Журнал»** —
   отдельное сворачиваемое окно системного журнала сканирования.
5. Окно Monitor обновляется автоматически раз в 2 секунды при изменении БД
   по дешёвому токену `Store.change_token()` (`PRAGMA data_version` +
   `MAX(id)`, постоянное соединение на поток) — без полного `stats()` и без
   `PRAGMA quick_check`; то же самое делает окно Retrospective. Кнопка
   **«Обновить»** перестраивает рейтинг принудительно.

### Целевая структура каталогов

Внутри выбранной корневой папки служба диагностики пишет данные в 4
подкаталога (допускаются варианты с `_` и `-`, например
`WARNING_RAWDATA`, — нормализуются в `WARNING RAWDATA`):

1. `PERIODIC RAWDATA`
2. `PERIODIC SPECTRA`
3. `WARNING RAWDATA`
4. `WARNING SPECTRA`

Записи из папок `WARNING …` помечаются флагом WARNING и бейджем `⚠ NEW` /
`⚠` в рейтинге. Даты могут задаваться ветками `YYYYMM/DD`, `YYYY-MM-DD`
или `DD.MM.YYYY`; файлы — `.zip`, `.rd2`, `.rw2` (расширения в конфиге).

---

## 2. Алгоритм фонового опроса

```
RetrospectiveWindow (панель «Путь к архивным записям»)
   │  MonitorService (поток-демон, интервал 30 мин)
   │  события: log / scan_started / scan_finished → queue.Queue
   ▼
scan_and_import(root, store, start_date=startup_date, today=date.today())
   │
   ├── collect_candidates():
   │     • os.walk с onerror — ошибки доступа к сетевой папке в журнал
   │     • ветки старше даты запуска не обходятся (быстро на огромном архиве)
   │     • только 4 маркерных подкаталога и разрешённые расширения
   │     • метаданные без открытия архива: WTGxx, SMP_YYYYMMDD_NNNNN,
   │       SMP_RWD_YYYYMMDD, дата из пути, запасной вариант — mtime
   │     • фильтр: start_date ≤ дата записи ≤ сегодня
   │     • 24 файла .rd2 одной записи группируются в один кандидат
   │
   ├── сверка с SQLite до парсинга:
   │     • ключ (WTG, № записи, дата ISO)
   │     • source_path (normcase) — уже импортированные файлы пропускаются
   │
   ├── новые записи: MultiSensorRD2Parser (.zip) или ArchiveReader
   │     + adapt_archive_result (.rd2-каталог / RWD / прочее)
   │
   └── import_parsed_archive(store, ...):
         • виброскорость 10–1000 Гц по каналам 01–08
         • зоны ISO A/B/C/D по config/quality_gates.json
         • запись в data/kubatron.sqlite3 (turbines, records, sensor_levels)
         • старые записи (дата шапки < даты запуска) пропускаются
         • дубли считаются, ошибки одного файла не роняют скан
```

Дата запуска (`startup_date`) фиксируется как `date.today()` при старте
службы и при смене пути; при каждом следующем скане `today` вычисляется
заново, поэтому смена суток автоматически расширяет окно поиска.

Фоновый поток не обращается к Tk: он кладёт события в `queue.Queue`, а окно
Retrospective разбирает их в главном потоке
(`root.after(150, _drain_scan_events)`), поэтому парсинг не блокирует
интерфейс. По завершении скана Retrospective обновляет список ВЭУ и график,
а окно Monitor подхватывает изменения БД при автообновлении.

Журнал сканирования (`scan_log_window`) — отдельное окно `Toplevel`,
скрытое по умолчанию; строки с тегами: `+ …` (новая запись), `⚠ …`
(WARNING), `✗ …` (ошибка доступа/файла), итог `Скан N.N с: файлов …,
новых …, записей +…, дублей …, ошибок …`.

---

## 3. Рейтинг 57 ВЭУ (главный экран)

Скроллируемый список-дашборд всех 57 ВЭУ (`WTG01`…`WTG57`). Строка:

```
[Номер ВЭУ] | [бейдж NEW / ⚠ NEW / FLEET / ⚠Z] | [Среднее, мм/с · датчик] |
[Записей] | [Тренд ↑/↓/= и Δ] | [градиентная шкала общего состояния]
```

- **Колонки перенесены в левую часть**, шкала общего вибросостояния
  растягивается на всё оставшееся место вправо (`bar_x1 = max(BAR_X + 60,
  width - 10)`).
- **Общее вибросостояние ВЭУ** (`overall_velocity`) вычисляется по **всем**
  записям ВЭУ в БД: для каждого датчика 01–08 считается среднее значение
  виброскорости (мм/с) по всем записям, затем берётся среднее арифметическое
  этих восьми средних. Именно оно задаёт длину/цвет шкалы и сортировку.
- **Сортировка по умолчанию** — строго по убыванию общего вибросостояния:
  худшая ВЭУ всегда сверху, лучшая — внизу; ВЭУ без записей — в конце по
  возрастанию номера. Список пересортировывается при каждом изменении БД.
- **Сортировка кликом по заголовку столбца**: первый клик — по возрастанию,
  повторный клик по тому же столбцу — по убыванию (например, ВЭУ 1→57, затем
  57→1). Доступно для всех столбцов: `ВЭУ` (номер), `Среднее, мм/с · датчик`
  и `Общее вибросостояние` (`overall_velocity`), `Записей` (`record_count`),
  `Тренд` (`delta`). Пустые значения (`None`) всегда в конце; активный
  столбец помечен `▼`/`▲` цветом `#FFD54F`; курсор над заголовком — `hand2`.
- **Худший датчик** — датчик с максимальным средним значением.
- **Многоцветная шкала** (48 сегментов, `GRADIENT_STOPS`): бирюзовый →
  зелёный → жёлтый → оранжевый → красный → пурпурный; длина и цвет
  заполнения отражают уровень относительно шкалы 0…10 мм/с
  (`scale_max_mm_s` в `config/monitor.json`).
- **Пороги зон A / B / C / D** — вертикальные пунктирные линии на шкале:
  2.3 / 4.5 / 7.8 мм/с (значения берутся из `config/quality_gates.json`,
  не дублируются в коде).
- **Колонка «Записей»** — сколько записей ВЭУ учтено в БД.
- **Динамика:** хронологический ряд записей ВЭУ делится пополам, сравниваются
  средние уровни второй и первой половины: `↑ +0.42` (ухудшение), `↓ −0.15`
  (улучшение), `= 0.00` (в пределах `delta_epsilon`), `—` (меньше двух
  записей). Оператор сразу видит ухудшение или улучшение состояния.
- **Свежие записи:** ВЭУ, у которых последняя запись добавлена в БД за
  последние 24 часа (`created_at`), подсвечиваются фоном и бейджем `NEW`;
  записи из папок WARNING (по `source_path`) — бейджем `⚠ NEW` (или `⚠`,
  если запись не новая, но последняя из WARNING-папки).
- **Выброс парка по baseline (M6, v1.21.0):** последняя запись ВЭУ
  оценивается относительно её же нормы (`config/baseline.json`,
  `kubatron/store/baseline.py`: окно 8 недель, только `WORKING`, RPM ±1 %,
  мощность ±10 %, leave-one-out, медиана/MAD по датчикам 01–08). Если
  `|z| ≥ 3.0` по ≥ 2 датчикам — `TurbineRank.fleet_outlier = True`,
  `outlier_sensors` — список датчиков, `baseline_z` — максимальный `|z|`;
  в строке — красный бейдж `FLEET` (`#C62828`), для свежей записи-выброса —
  `⚠Z` (приоритет выше `NEW`/`⚠`). В заголовке нижней панели добавляется
  `• выброс парка: |z|=… (Д01, Д02)`. Если записей в окне < 8, MAD=0,
  запись не `WORKING` или нет RPM — `fleet_outlier = False` и `baseline_z`
  может быть `None` (честный отказ).

### Нижняя панель по выбранной ВЭУ

Клик по строке ВЭУ открывает/обновляет компактную нижнюю панель:

- заголовок: `WTG28 • записей в БД: 2 • 30.06.2026 – 01.07.2026 • общее
  среднее: 2.82 мм/с` (для выброса парка — `• выброс парка: |z|=… (Д01, Д02)`);
- поясняющая строка: «Среднее значение замеров в точке (мм/с) и зона ISO по
  среднему · % — доля датчика в общем вибрационном состоянии ВЭУ (по всем
  замерам ВЭУ в БД)»;
- разбивка по всем 8 датчикам (01–08): зона ISO по среднему, **среднее
  значение замеров в этой точке** в мм/с и **доля датчика** в общем
  вибрационном состоянии ВЭУ в % (`среднее датчика / сумма средних по
  8 датчикам × 100 %`; сумма долей = 100 %); `н/д` / `—`, если данных нет;
- кнопка **«Открыть в Retrospective»** — открывает (или переключает уже
  открытое) окно Retrospective на этой ВЭУ для детального анализа тренда.

### Панель статистики зон A / B / C / D (нижний правый угол)

Справа в нижней панели (`zone_canvas`, 560×236) — статистика зон по всем
записям БД (`build_zone_statistics(store)`):

- заголовок «Статистика зон вибрации A / B / C / D по датчикам (всего
  записей: N)» и легенда (A — норма, B — допустимо, C — предупреждение,
  D — опасно, н/д — нет данных);
- 8 накопительных горизонтальных полос (датчики 01–08): сегменты A/B/C/D/н/д
  в процентах от всех записей; внутри сегмента при достаточной ширине —
  подпись `count (pct%)`;
- справа от полос — сводка `A: n | B: n | C: n | D: n | н/д: n`;
- ось 0 %…100 % под полосами;
- `NOT_COMPUTED = total − computed` (записи, где датчик не посчитан).

---

## 4. Программный интерфейс

| Модуль | Назначение |
|---|---|
| `config/monitor.json` | интервал, 4 папки, WARNING-папки, расширения, 57 ВЭУ, шкала, `delta_epsilon` |
| `kubatron/monitor/config.py` | `load_monitor_config`, `poll_interval_seconds`, `find_monitor_config_path`, `MonitorConfigError` |
| `kubatron/monitor/scanner.py` | `extract_metadata`, `collect_candidates`, `existing_record_keys`, `scan_and_import`, `format_scan_summary`, `ScanResult`, `ArchiveCandidate` |
| `kubatron/monitor/ranking.py` | `build_ranking`, `TurbineRank` (в т.ч. `baseline_z`, `baseline_z_sensors`, `fleet_outlier`, `outlier_sensors`), `gradient_color`, `scale_fraction`, `format_trend`, `format_velocity`, `ZONE_ORDER`, `ZoneStatistics`, `build_zone_statistics` |
| `kubatron/store/baseline.py` | `load_baseline_config`, `robust_stats`, `z_score`, `filter_reference_records`, `compute_baseline`, `update_baselines`, `evaluate_record`, `fleet_outliers` |
| `config/baseline.json` | окно 8 недель, RPM ±1 %, мощность ±10 %, `min_records=8`, `z_threshold=3.0`, `min_metrics=2`, `mad_scale=1.4826`, p05/p95 |
| `kubatron/monitor/service.py` | `MonitorService`, `load_monitor_path`, `save_monitor_path` (используется Retrospective) |
| `kubatron/store/store.py` | `Store.change_token()` → `(data_version, max_record_id)` (автообновление окон), `Store.close()`, `stats()` без `PRAGMA quick_check` |
| `monitor_window.py` | `MonitorWindow` (только БД): колонки слева, шкала справа, сортировка по заголовкам, панель зон A/B/C/D, `open_monitor_window`, `close_monitor_window` |
| `retrospective_window.py` | панель сканирования: `path_btn`, `check_btn`, `scan_log_window`, `set_scan_root`, `_check_scan_now`, `close` |

Пакет `kubatron/monitor/` не зависит от Tk и matplotlib — только stdlib,
`numpy` и `kubatron.store` / `kubatron.parsers`.

Пример синхронного скана и рейтинга без UI:

```python
from datetime import date
from kubatron.store import Store
from kubatron.monitor import scan_and_import, build_ranking

store = Store.open('data/kubatron.sqlite3')
result = scan_and_import(r'D:\RAW_DATA\smp12c', store,
                         start_date=date(2026, 12, 16))
print(result.added_count, result.errors)
for rank in build_ranking(store)[:10]:
    print(rank.wtg_label, rank.overall_velocity, rank.record_count,
          rank.worst_sensor, rank.shares[0], rank.delta, rank.trend,
          rank.is_new, rank.is_warning, rank.fleet_outlier, rank.baseline_z)
```

---

## 5. Конфигурация

`config/monitor.json`:

```json
{
  "version": 1,
  "poll_interval_minutes": 30,
  "folders": ["PERIODIC RAWDATA", "PERIODIC SPECTRA",
              "WARNING RAWDATA", "WARNING SPECTRA"],
  "warning_folders": ["WARNING RAWDATA", "WARNING SPECTRA"],
  "archive_suffixes": [".zip", ".rd2", ".rw2"],
  "turbine_count": 57,
  "scale_max_mm_s": 10.0,
  "delta_epsilon": 0.01
}
```

- Пороги зон A/B/C/D **не** хранятся в `monitor.json` — они берутся из
  `config/quality_gates.json` (`zones.velocity_mm_s`) через
  `kubatron.store.zone_thresholds()`.
- Другой путь к конфигу можно задать переменной окружения
  `KUBATRON_MONITOR_CONFIG` или явным аргументом `load_monitor_config(path)`.
- Параметры baseline по парку — в `config/baseline.json` (см.
  `kubatron/store/baseline.py`, env `KUBATRON_BASELINE_CONFIG`).

---

## 6. Тесты

`tests/test_monitor.py` (62 теста):

- `TestMonitorConfig` — значения по умолчанию, интервал 1800 с, ошибки
  неполного конфига, сброс кэша;
- `TestMetadata` / `TestCollectCandidates` — разбор имени и пути, WARNING,
  фильтр дат, пропуск старых веток, группировка 24 файлов `.rd2`;
- `TestScanAndImport` — импорт ZIP и `.rd2`-каталога, дубли, WARNING-метка,
  старые записи, битый архив, отсутствующая папка, журнал;
- `TestRanking` — сортировка 57 ВЭУ по общему вибросостоянию, средние по
  всем записям, доли датчиков %, худший датчик и зоны, тренд по половинам,
  `flat` в пределах `delta_epsilon`, `fresh`/`warning` (явные ID и из БД),
  градиент и шкала, поля baseline (`baseline_z`, `baseline_z_sensors`,
  `fleet_outlier`, `outlier_sensors`);
- `TestMonitorSettings` / `TestMonitorService` — сохранение `monitor_path`,
  фоновый скан, события, `next_check_at`, «Проверить сейчас»;
- `TestMonitorWindow` / `TestMonitorSingleton` — строки и пороги, колонки
  «Записей»/«Тренд», бейджи `NEW`/`⚠ NEW`/`⚠Z`/`FLEET` и строка «выброс
  парка» в детали, выбор ВЭУ и детали по 8 датчикам
  (среднее мм/с, зона, доля %), пояснение, отсутствие сканера в окне,
  автообновление при изменении БД (по `change_token`), переход в
  Retrospective с `wtg_id`, singleton окна; статистика зон
  (`test_zone_statistics_counts_by_sensor`, `test_zone_statistics_empty_db`),
  перенос колонок влево и растянутая шкала, сортировка по всем заголовкам
  (ВЭУ 1→57 / 57→1, `Среднее`, `Записей`, `Тренд`, `Общее вибросостояние`,
  пустые в конце), панель зон в нижнем правом углу и её обновление,
  батч-коммит сканера, автообновление по токену.

`tests/test_retrospective.py` (53 теста) дополнительно проверяет панель
сканирования: кнопки «Путь к архивным записям» / «Проверить сейчас» /
«Журнал», сохранение пути, статус с обратным отсчётом, окно журнала и
обновление списка ВЭУ после завершения скана, а также автообновление по
`change_token` (`TestAutoRefreshByToken`).

UI-тесты требуют Tk; при недоступном Tk они пропускаются (`pytest.skip`).
Остальные тесты работают без GUI.
