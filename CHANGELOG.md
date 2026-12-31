# Changelog KUBATRON

Все значимые изменения в проекте.

---

## [1.23.0] — 2026-12-31

### 📡 Мониторинг папки с архивами: интервал опроса, новые записи, полный скан

- **Интервал опроса в журнале** (окно Retrospective, под «Всего в БД»):
  поле «Интервал, мин» + кнопка «Применить» (Enter тоже применяет),
  диапазон 1–1440 мин (`min_poll_interval_minutes` /
  `max_poll_interval_minutes` в `config/monitor.json`). Значение
  сохраняется в `~/.kubatron_settings.json` под ключом
  `monitor_poll_interval_minutes` (`load_monitor_poll_interval` /
  `save_monitor_poll_interval`) и переживает перезапуск; приоритет
  интервала в `MonitorService`: явный `interval_seconds` → настройка →
  `config/monitor.json` (30 мин). `set_interval(minutes)` валидирует
  значение (`validate_poll_interval`), пересчитывает `next_check_at` от
  текущего момента и будит поток — отсчёт «обновление через: MM:SS»
  обновляется сразу; неверный ввод → строка `✗ Интервал опроса: …` в
  журнале, интервал не меняется.
- **Обнаружение новых записей по свежести файла**: `file_freshness_ts` =
  max(`st_mtime`, `st_birthtime`/`st_ctime`). При копировании в Windows
  `mtime` сохраняется от исходника, а время создания новое — поэтому
  скопированная запись с любой датой (даже старой) считается появившейся
  сейчас. В режиме мониторинга (`newer_than`) ветки по дате не отсекаются:
  свежий файл в старой ветке (`fresh_by_mtime`) импортируется независимо
  от даты записи (`allow_old` в `_import_parser`). При первом скане после
  выбора папки/запуска догоняется окно `lookback_minutes = 1440` (файлы,
  появившиеся пока приложение было закрыто), далее порог —
  `last_check_at − max(60 с, 2×settle_seconds)`.
- **Защита от недописанного ZIP**: свежий файл моложе `settle_seconds = 5`,
  который не удалось разобрать, откладывается (`ScanResult.deferred`,
  строка `⏳ … повторим в следующем цикле`) без ошибки; импорт — на
  следующем цикле.
- **Полный скан**: кнопка «Полный скан» в журнале → `check_now(full=True)`
  (`include_old=True`: обход всей папки без фильтра дат и без отсечения
  веток — импортируются все записи, которых ещё нет в БД). Лог цикла:
  «Проверка папки: …» / «Полный скан папки: …»; `scan_started` передаёт
  `{'root', 'full'}`.
- **Прозрачность объёма и структуры**: `ScanResult` дополнен
  `already_in_db`, `deferred`, `ignored_outside`, `ignored_examples`;
  лог цикла — «Файлов просмотрено …, кандидатов …, вне структуры …»,
  при архивах вне 4 маркерных папок — предупреждение «⚠ Вне папок
  PERIODIC/WARNING найдено архивов: N — они не обрабатываются (например:
  …)»; итог — «… дублей …, уже в БД …, отложено …, ошибок …»;
  `format_scan_summary` — «… дублей …, в БД уже …, отложено …, ошибок …».
- **Monitor и Retrospective — одна БД**: `main._show_monitor` передаёт
  `load_db_path() or default_db_path()` в `open_monitor_window`;
  `MonitorWindow.set_db_path(path)` пересоздаёт `Store`, сбрасывает токен
  и перестраивает рейтинг; `open_monitor_window` при другом пути
  переключает уже открытое окно; `RetrospectiveWindow._apply_db_path`
  синхронизирует открытое окно Monitor (`_sync_monitor_db_path`). Новая
  запись получает бейдж `NEW`/`⚠ NEW` по `created_at` за 24 ч (UTC) —
  сразу после коммита импорта, автообновление Monitor по `change_token`
  ≤ 2 с.
- **Конфиг**: опциональные ключи `min_poll_interval_minutes = 1`,
  `max_poll_interval_minutes = 1440`, `lookback_minutes = 1440`,
  `settle_seconds = 5` (дефолты в `kubatron/monitor/config.py` — старые
  конфиги работают); функции `poll_interval_bounds`,
  `validate_poll_interval`, `lookback_seconds`, `settle_seconds`.
- **Тесты** (+24, всего 675): конфиг/валидация, свежесть файла, свежий
  файл в старой ветке, `include_old`, `settle` → `deferred`,
  `ignored_outside`, `already_in_db`, `set_interval` (валидация,
  сохранение, пересчёт отсчёта, приоритет настроек), `check_now(full=True)`,
  режимы `_scan_once`, сценарий оператора (новая запись → БД → `NEW` в
  рейтинге и смена `change_token`), поле интервала и «Полный скан» в
  журнале, смена БД в Monitor (`set_db_path`, singleton).
- Документы: `KODA.md` (правило 31 и таблицы Monitor/Retrospective),
  `AGENTS.md`, `README.md`, `docs/STATUS.md`, `docs/KUBATRON_MONITOR.md`,
  `docs/ARCHITECTURE.md`, `docs/KUBATRON_IMPLEMENTATION_PLAN.md`.

### 🧪 Тестовая инфраструктура: ускорение полного прогона и запуск по изменениям

- **Полный прогон ускорен ~390 → ~240 с** без сокращения числа проверок
  (651 тест, все зелёные): в `tests/conftest.py` `draw_idle` для
  `FigureCanvasAgg`/`FigureCanvasTkAgg` стал no-op — реальный рендер только по
  явному `canvas.draw()` (раскладка, пиксели, тултипы); session-фикстура
  `_isolate_default_db` не даёт тестам писать в реальную `data/kubatron.sqlite3`
  (`KUBATRON_SQLITE_DB` изолируется).
- **Кэш разобранного `sample_zip`** (`tests/ui_helpers.py: _PARSER_CACHE`,
  `_parse_cached`), ожидания фонового парсинга `0.02 → 0.005 с`.
- **Фикстуры Tk**: `main_root` (Retrospective) и `tk_root` (Monitor, кнопки) —
  module-scope с очисткой детей; `retro_root`, `window`, `viewer`,
  `monitor_window` — по-прежнему свежие на каждый тест. `_ranking_store` в
  `test_monitor.py` — эталонная БД module-scope, тесту отдаётся копия через
  `sqlite3.Connection.backup()` (корректно с WAL).
- **Разбиение монолитов**: `test_ui_smoke.py` (102) → `test_ui_window/modes/plot/
  archive_list/conclusion/3d/progress.py` + `ui_helpers.py`; `test_retrospective.py`
  (123) → `test_retro_core/badges_hist/journal/db.py` + `retro_helpers.py`.
  Всего 28 тестовых файлов + 2 хелпера, `--collect-only` = 651.
- **Маркеры** `ui` (240 тестов) и `slow` (3 тяжёлых) в `pytest.ini`
  (`--strict-markers`).
- **`tools/test_affected.py`** — запуск только тестов, затронутых `git diff`;
  при изменениях в общих файлах (`conftest.py`, `pytest.ini`, `main.py`,
  `kubatron/store.py`, `ui_buttons.py`, `config/*`) — полный прогон.
- `pytest-xdist` проверен и **не внедрён**: на Windows с Tk-тестами
  параллельные воркеры иногда не находят Tcl/Tk и пропускают тесты.
- Документы: `AGENTS.md`, `KODA.md`, `README.md`, `docs/STATUS.md`,
  `docs/ARCHITECTURE.md`, `docs/KUBATRON_MONITOR.md` — актуальная структура
  тестов и правила запуска.

### 🎨 UI/UX: зелёный 3D-каскад, Retrospective без точек, рамки и индикатор ISO

- **3D-куб крупнее и по центру** (`_apply_layout`): для 3D-осей поля
  уменьшены (`top=0.89, right=0.71, left=0.03, bottom=0.08`), сцена
  масштабируется `ax.set_box_aspect(None, zoom=CASCADE_3D_ZOOM)` при
  `CASCADE_3D_ZOOM = 1.10`; в 2D компоновка прежняя (`0.08/0.11`).
- **Линии 3D-каскада** — единый ярко-зелёный `CASCADE_3D_COLOR = '#00FF66'`
  (вместо `ZONE_LINE_COLORS` по зонам), включая вторую линию FILTER в
  режиме BOTH и пунктирные тренды Bands; толщина `CASCADE_3D_LINEWIDTH = 0.9`,
  прозрачность `CASCADE_3D_ALPHA = 0.95`. В 2D цвета по-прежнему по зонам ISO.
- **Тултип 3D** (`_format_cube_tooltip`): только измерение и зона —
  «частота (Hz) · значение (g / мм/с / dB) · зона ISO»; запись
  (дата/WTG/номер) и канал FILTER убраны (они есть на оси Records).
- **Кнопки навигации главного окна — прежние** (откат изометрических
  `IsoButton` из резервной копии по замечанию пользователя): плоские
  сегменты `Button` с тонкой рамкой `UI['border']` (`linewidth=0.8`),
  палитра `UI['btn_on'] = '#00897B'`, `UI['btn_on_hover'] = '#4DB6AC'`,
  `btn_ghost`/`btn_ghost_hover`; `_make_button` и ручные
  `ax.patch.set_facecolor(...)` в обработчиках восстановлены;
  `_set_ui_blocked` снова гасит `ax.patch` и `label`.
- **Рамки**: легенда «Записи (ISO зоны)», индикатор ISO и чекбоксы
  «Частоты (2D)» — светло-серая рамка `UI['border']` (`#5A6065`), как у
  поля списка архивов (не чёрная). У индикатора ISO поджата нижняя рамка:
  `ylim = (0.14, 1.02)` и высота `gauge_ax` 0.105 → 0.088 — пустое поле
  под подписями порогов убрано.
- **Retrospective**: с графика убраны все точки (`marker='o'` и серые `×`
  разрывов) — линии чистые. Точка появляется при наведении на линию
  (`_hover_marker`, цвет датчика, белая обводка) и скрывается при уходе
  курсора. Клик по точке фиксирует подсветку записи (`_highlight` +
  `_vline`) без мигания — она остаётся, пока не кликнуть в другом месте
  (клик в пустом месте графика снимает выделение) или не сбросить двойным
  кликом. Чекбокс «Подсветка записи» удалён: подсветка всегда включена;
  `SETTINGS_KEYS`/`DEFAULT_OPTIONS`/`OPTION_TOOLTIPS` без `highlight`,
  таймер мигания `BLINK_MS` удалён, старый ключ `retro_highlight` в JSON
  игнорируется.
- Тесты: `test_nav_buttons_are_flat_segments`,
  `test_nav_button_click_calls_callback`, `test_3d_cube_larger_and_centered`,
  `test_legend_and_gauge_frames_light_gray`,
  `test_iso_gauge_bottom_frame_compact`, обновлены
  `test_3d_tooltip_on_hover` (без даты/WTG/номера), `test_3d_lines_brighter_and_thinner`
  (`#00FF66`, в 2D — по зонам); в Retrospective —
  `test_highlight_always_enabled_without_checkbox`,
  `test_click_empty_area_clears_highlight`,
  `test_hover_shows_point_only_under_cursor`, обновлены `TestHighlight`,
  `TestOptions`, `TestNotComputed`; 546 тестов.

### 🎨 UI/UX: 3D-куб и тултип, список архивов, верхний ряд, Retrospective

- **3D-куб** (`main.py`): плоскости светло-серые (`UI['pane'] = #B4BABF`),
  разметочная сетка слегка серая (`UI['pane_grid'] = #8E9499`, толщина 0.6) —
  цвета поменяны местами; тики и подписи осей Records/Frequency/Amplitude —
  белые (`UI['pane_tick'] = #FFFFFF`, `axis.label.set_color(UI['fg'])`).
  Линии каскада ярче (`ZONE_LINE_COLORS`: `#7CFF9B/#FFE566/#FFA94D/#FF6B6B`)
  и тоньше (`CASCADE_3D_LINEWIDTH = 0.9`, `CASCADE_3D_ALPHA = 0.95`).
- **Тултип 3D-каскада** (`_on_3d_motion`, `_project_3d_lines`,
  `_format_cube_tooltip`, `_hide_cube_tooltip`): при наведении курсора на
  линию (ближайшая точка проекции в радиусе 25 px) показывается плашка
  «запись · частота (Hz) · значение (g / мм/с / dB) · FILTER · зона ISO»;
  проекции кэшируются по матрице `ax.get_proj()`, тултип скрывается при
  уходе курсора с линии/осей и при перерисовке.
- **Список архивов**: ширина поля равна кнопке «Обработать» (`0.26`,
  `ARCHIVE_LIST_RECT = (0.72, 0.45, 0.26, 0.275)`) с рамкой `UI['border']`;
  колонки строк пересчитаны под новую ширину (метка x=0.045, `⚠` x=0.435,
  8 зон x=0.47 + шаг 0.024, `#номер` x=0.665, `мм/с` x=0.945). Скроллбар —
  как в окне прогресса: стрелки ▲/▼ (полигоны, `SCROLL_ARROW` / hover
  `SCROLL_ARROW_HOVER` / приглушённые `SCROLL_ARROW_DIM`, если листать
  нечего), серый ползунок-«пилюля» `SCROLL_THUMB` / hover
  `SCROLL_THUMB_HOVER` (`_draw_archive_scrollbar`, `_scroll_axes_metrics`);
  клик по стрелке листает на строку, трек — перетаскивание, колесо мыши
  работает и над скроллбаром. `scroll_thumb` (`Rectangle`) по-прежнему
  хранит геометрию ползунка для тестов.
- **Верхний ряд**: надписи `Sensor:`, `Bands:`, `Peaks:`, `Y:` опущены на
  уровень кнопок (`va='center'`, y = 0.910 = центр кнопок), кнопки идут
  сразу справа от своей надписи; кнопки датчиков ужаты (шаг 0.0255),
  Bands/Peaks — шаг 0.029, скрытые «Огиб.» и «Кепстр» умещаются до правой
  панели (x1 = 0.697 < 0.712); «Заключение и прогноз» под списком той же
  ширины 0.26.
- **Правая панель**: единый шрифт кнопок (`rp_font = 8`, без bold):
  «Выбрать архивы», «Retrospective», «Monitor», «2D/3D анализ», «Очистить
  список», «Обработать», «Заключение и прогноз», «дата», HIGH/FILTER/BOTH;
  пропорции и позиции не менялись.
- **Retrospective, таблица**: поле в рамке как список архивов, тёмная тема
  (`Retro.Treeview`), выделение `#4C5A63`; колонки компактные и сгруппированы
  слева (`number 64`, `recorded_at 140`, `rpm 48`, `power 48`, `zones 116`,
  `velocities 336`, `stretch=False`), справа — пустая колонка `trends`
  (`stretch=True`) под будущие тренды по 8 датчикам. Скроллбар —
  `_PillScrollbar` (tk.Canvas): стрелки ▲/▼, ползунок-«пилюля» и колесо
  мыши как в окне прогресса.
- **Retrospective, гистограмма зон**: тёмная палитра индикатора Monitor —
  фон `HIST_BG = #2F3337`, поле шкал `HIST_AX_BG = #2A2E31`, сетка
  `#5A6065`, белый шрифт `FG = #ECEFF1` (заголовок, подписи осей, тики,
  значения столбцов, легенда), `ZONE_COLORS` = `ZONE_BAR_COLORS` Monitor
  (`#4CAF50/#FDD835/#FB8C00/#E53935`), «н/д N» серым `#9E9E9E`.
- Тесты: `test_3d_tooltip_on_hover`, `test_3d_axes_white_ticks_gray_grid`,
  `test_3d_lines_brighter_and_thinner`,
  `test_archive_list_width_matches_process_btn`,
  `test_archive_scrollbar_has_arrows`,
  `test_top_row_labels_level_with_buttons`,
  `test_right_panel_buttons_same_font`,
  `TestTableAndHistDesign` (компактные колонки, `_PillScrollbar`, тёмная
  гистограмма); обновлён `test_quality_marker_between_label_and_zones`
  (относительные проверки под компактную раскладку); 539 тестов.

### 🔧 Читаемость 2D: индикатор ISO, чекбоксы частот, подписи частот, окно прогресса

- Индикатор зон ISO (`_draw_iso_gauge`): цветная полоса поднята (y = 0.55–0.81),
  подписи порогов `2.3 / 4.5 / 7.8` вынесены под неё отдельной строкой
  (y = 0.28), шрифт 6 → 8.5 pt полужирный, цвет `UI['fg']`; заголовок
  «X.X мм/с · зона · запас до D» 7.5 → 9.5 pt, маркер уровня крупнее (8 pt).
- Чекбоксы «Частоты (2D)» (`_rebuild_freq_checks`): как в списке архивов —
  шрифт 7 → 8.5 pt (`FREQ_CHECK_FONT_SIZE`), маркер 56 pt²
  (`FREQ_CHECK_MARKER_SIZE`), рамка 1.6, галочка 2.2; заголовок «Частоты (2D):»
  8 → 9 pt акцентом `UI['accent']`; высота колонок пересчитана под крупные
  маркеры (шаг 0.028).
- Подписи характерных частот на 2D-графике (`_draw_char_freqs`): перенесены
  с нижней кромки (перекрывались спектром) в верхнюю часть графика
  (y = 0.985, `va='top'`, ступенчатое смещение вниз при конфликте, подложка
  `UI['bg']`), шрифт 7 → 7.5 pt; подписи обходят плашку ВЧ справа.
- Чекбоксы частот гарантированно скрываются вне 2D: `_update_freq_checks_visibility`
  гасит не только оси, но и artists `CheckButtons` (`labels`, `_frames`,
  `_buttons`/`_checks` — `PathCollection` в matplotlib 3.11), вызывается из
  `plot_cascade`, `_show_empty_state`, `_show_sensor_missing` и `_set_mode`.
- Окно прогресса `ParseProgressWindow` (`progress_window.py`) переведено из
  темы «Полярная+» в тёмно-серую палитру главного окна: фон `#3C4043`,
  панель `#2F3337`, поле журнала `#2A2E31` с рамкой `#5A6065`, текст
  `#ECEFF1`, акцент `#90CAF9`, статусные ok `#81C784` / warn `#FFB74D` /
  err `#EF5350`; полоса прогресса — бирюзово-голубой перелив
  `#00897B → #4DB6AC → #90CAF9` (вместо фиолетово-малиновой Aurora), трек
  `#262A2D`; кнопка «Отмена» — серая ghost-кнопка `#56636A` / hover
  `#71838F`; скроллбар журнала — серый ползунок `#71838F`. Информативность
  сохранена: полоса, счётчик «N из M (P%)», метрики, журнал, «Отмена».
- Тесты: `test_iso_gauge_labels_clear_of_bar`, `test_freq_checks_enlarged`,
  `test_freq_checks_hidden_in_3d_with_artists`, `test_char_freq_labels_at_top`,
  `test_progress_window_gray_palette`; обновлён `test_progress_window_widgets`
  (серый `SCROLL_THUMB`). Эталоны перегенерированы.

### ☀️ Светло-серая тема, крупный список архивов, автопостроение 2D

- Общая палитра всех окон осветлена: `UI['bg'] = #3C4043`, панели `#2F3337`,
  кнопки `#465056`/`#56636A`, границы `#5A6065`; окна Monitor
  (`monitor_window.py`) и Retrospective (`retrospective_window.py`) и
  Tk-окна справки/заключения переведены на те же значения.
- 3D-график: плоскости светло-серые (`UI['pane'] = #8E9499`), сетка
  `#B4BABF`, тики тёмные (`pane_fg`), подписи осей снаружи куба светлые;
  инструкция «Нет данных» на светлой плоскости — тёмным текстом.
- Список архивов: шрифт чекбоксов 6 → 8 pt, маркер 42 → 68 pt², зоны 8 pt,
  `#номер` и мм/с 7 pt, `ARCHIVE_ROWS` 14 → 11; метка строки без `rpm/kW`
  (`_archive_list_label`), чтобы не наезжать на колонки зон.
- Легенда «Записи (ISO зоны)»: шрифт 7 → 8.5 pt, заголовок 9.5 pt; при
  скрытых чекбоксах частот (3D, огибающая, кепстр) легенда занимает
  большую высоту панели.
- 2D: график строится автоматически при выборе одной записи
  (`_load_selected`), кнопка «Обработать» в 2D неактивна
  («Обработать (не требуется в 2D)») и снова активна в 3D; снятие выбора
  в 2D возвращает пустое состояние.
- Тесты: обновлены проверки прокрутки списка под `ARCHIVE_ROWS`; добавлены
  тесты автопостроения 2D, неактивной кнопки «Обработать» в 2D, светлых
  3D-плоскостей и короткой метки списка. Эталоны перегенерированы.

### 🎨 Тёмно-серая тема главного окна (в духе Monitor и Retrospective)

- Палитра `UI` / `STATUS_COLORS` / `ZONE_COLORS` в `main.py`: фон `#2B2B2B`,
  правая панель и поля списков `#1E1E1E`, текст `#E0E0E0`, подписи и оси
  `#B0BEC5`, акцент заголовков секций `#90CAF9`, активный элемент `#00897B`,
  второстепенные кнопки `#455A64`, недоступные `#2E3438`.
- Кнопки — плоские прямоугольные сегменты (без скруглений и окантовки
  `FancyBboxPatch`): датчики 1–8, диапазоны Low/Med/High, пики, единицы
  g/мм/с/dB/Hz, канал HIGH/FILTER/BOTH, режимы 2D/3D, «Выбрать архивы» /
  «Retrospective» / «Monitor», «Очистить список», «Обработать», «?»,
  скрытые «Огиб.» / «Кепстр» / «Заключение и прогноз».
- График: тёмное полотно, приглушённая сетка, серые оси и подписи, тёмные
  плоскости 3D (`_style_3d_axes`), легенда и индикатор ISO на панели `#1E1E1E`,
  светлые цвета зон ISO на тёмном (`#81C784` / `#FFD54F` / `#FFB74D` / `#EF5350`).
- Список архивов: тёмное поле, крупные чекбоксы с бирюзовой галочкой,
  подсветка выбранной строки `#37474F` и строки под курсором `#2F3B40`,
  буквы зон, номер записи и уровень мм/с читаемы на тёмном фоне.
- Цвета групп датчиков SG3.X (`analysis/sensor_map.py`) и диапазонов пиков
  переведены на светлые оттенки для тёмного фона.
- Окно «Заключение и прогноз» (Tk) — на палитре `UI`, плоские кнопки.
- Эталонные скриншоты `docs/releases/v1.11/shots/` перегенерированы под
  новый вид; `tests/test_ui_smoke.py` сверяет цвета с `main.UI` /
  `main.ZONE_COLORS` / `main.STATUS_COLORS` вместо хардкода hex.

---

## [1.22.4] — 2026-12-30

### 🐞 Retrospective: бейджи зон при прокрутке, отступ цифр гистограммы, единый стиль кнопок

#### Retrospective (`retrospective_window.py`)

- **Исправлен баг смещения бейджей зон при прокрутке таблицы**: `ttk.Treeview`
  пересчитывает раскладку строк отложенно (на idle), поэтому синхронный
  `tree.bbox()` сразу после `yview`/`yview_scroll` возвращал старые координаты
  и оверлей вставал на строку выше/ниже выделенной.
  - прокрутка идёт через `_scroll_tree(scroll)`: позиция `tree.yview()`
    замеряется до и после; если она не изменилась — оверлей не трогается;
    если изменилась — оверлей сразу скрывается без потери кэша
    (`_hide_zone_badges_keep_cache`), а обновление планируется на idle
    (`_schedule_zone_badges_update` → `after_idle`);
  - коалесценция: серия событий колеса/драга скроллбара даёт один вызов
    `_update_zone_badges` (предыдущий `after` отменяется через
    `_cancel_zone_badges_job`);
  - `_on_tree_wheel`, `_on_table_scroll`, `_on_tree_configure`,
    `_select_record_in_table` используют отложенное планирование; при той же
    записи и размере ячейки оверлей только переставляется (`place`/`place_configure`
    + `tk.Misc.tkraise`) по новому `bbox` без перерисовки;
  - `_hide_zone_badges` и `close()` отменяют отложенный job
    (`self._zone_badges_job`), сброс в `None`.
- **Цифры над столбцами гистограммы**: `HIST_BAR_LABEL_PADDING = 2`
  (2 pt ≈ 2.8 px при dpi=100) передаётся в `ax.bar_label(..., padding=...)` —
  подписи больше не прилипают к шкале/столбцу.
- **Единый стиль кнопок** — новый модуль `ui_buttons.py`:
  - `lighten`/`darken` — осветление/затемнение hex-цвета (с обрезкой 0…1);
  - `style_flat_button(btn, hover=None, active=None)` — для `tk.Button`:
    `relief=FLAT`, `bd=0`, `highlightthickness=0`, `cursor='hand2'`,
    `activebackground=active`; биндинги `<Enter>/<Leave>/<ButtonPress-1>/
    <ButtonRelease-1>` через `add='+'`: hover → `hover` (светлее), нажатие →
    `active` (темнее), отпускание внутри кнопки → hover, вне/после ухода →
    базовый цвет; `state == 'disabled'` не реагирует; сохраняет
    `_base_bg/_hover_bg/_active_bg/_flat_pressed/_flat_handlers/_flat_style`;
  - `set_button_base(btn, color, hover=None, active=None)` — программная
    смена базового цвета (шестерёнка, фильтр журнала): пересчитывает
    hover/press (`hover or lighten(color)`, `active or darken(color)`) и
    обновляет `bg`/`activebackground` (если курсор над кнопкой — hover-фон);
  - `FlatButton(matplotlib.widgets.Button)` — press-эффект для кнопок
    главного окна: при нажатии фон `darken(color)`, при отпускании — hover
    (если курсор над кнопкой) или базовый; при `eventson=False` эффекта нет.
    Смена цвета рисуется **синхронно** (blit области кнопки, а без blit —
    полная перерисовка холста), а не через `draw_idle`: при обычном клике
    press и release приходят подряд, idle-задача выполняется уже после
    отпускания, и тёмный фон нажатия не был бы виден; `useblit=True` по
    умолчанию — как у `matplotlib.widgets.Button` (hover через blit).
  - Стилизованы все `tk.Button`: Retrospective (`gear_btn`, `check_btn`,
    `path_btn`, `scan_log_btn`, `refresh_btn`, `export_btn`, «Применить»,
    «Сброс», `all_wtg_btn`, `wtg_btn`), диалог БД (`db_dialog._flat_button`
    через `style_flat_button`), Monitor (`refresh_btn`, `retro_btn`),
    окно «Заключение и прогноз» (`export_btn`, `copy_btn`, `close_btn`);
    `main._make_button` создаёт `FlatButton`. Кнопка «Отмена» окна прогресса
    сохраняет свои картинки normal/hover/active/disabled. Размеры, тексты и
    базовые цвета кнопок не менялись.

#### Тесты

- `tests/test_retrospective.py` — обновлён `test_zone_badges_update_on_scroll`
  (отложенное обновление) и `test_table_scrollbar_command_scrolls_tree`;
  добавлены `test_scroll_hides_badges_until_idle`,
  `test_scroll_coalesces_updates`, `test_badge_position_follows_new_bbox`,
  `test_clear_highlight_cancels_pending_badges_job`,
  `test_close_cancels_badges_job`, `test_hist_bar_label_padding` (2 pt ≈
  2.8 px), `test_hist_vertical_labels_fit_under_title`.
- Новый `tests/test_ui_buttons.py` (15 тестов): `lighten`/`darken`,
  `style_flat_button` (hover/press/release/disabled, значения по умолчанию),
  `set_button_base`, `FlatButton` (press-эффект, отпускание вне кнопки,
  `eventson=False`, motion при нажатии, синхронная отрисовка press-эффекта
  через `draw`/`blit` без `draw_idle`), стилизация кнопок Retrospective,
  диалога БД, Monitor, `FlatButton` в главном окне.
- Всего — **651 тест** (19 файлов).

---

## [1.22.3] — 2026-12-30

### 🎨 Retrospective: цветные бейджи зон, ВЭУ в заголовке гистограммы, вертикальные числа

#### Окно Retrospective (`retrospective_window.py`)

- Цветные бейджи зон в выделенной строке таблицы (колонка «Зоны 01–08»):
  `ttk.Treeview` не умеет красить часть текста ячейки, поэтому поверх ячейки
  размещается `tk.Canvas` (`self._zone_badges`) с 8 плашками:
  - буква и рамка — цветом зоны (`ZONE_BADGE_COLORS`: A `#66BB6A`,
    B `#FDD835`, C `#FFA726`, D `#EF5350`), фон плашки тёмный
    (`ZONE_BADGE_BG = '#263238'`), `NOT_COMPUTED` — серое «—»
    (`ZONE_BADGE_NOT_COMPUTED = '#9E9E9E'`); шрифт `Consolas 8 bold`;
  - плашки со скошенными углами (`_rounded_rect` без `smooth`, иначе
    кривая вылезала за зазор), идут слева направо с зазором 1 px и не
    выходят за ячейку (`ZONE_BADGE_GAP`, `ZONE_BADGE_PAD`);
  - фон Canvas под цвет строки: выделенная — `ZONE_BADGE_SELECTED_BG =
    '#4C5A63'`, иначе — фон тега `zone_B/C/D` (`ZONE_TAG_BG`) или
    `PANEL_BG`;
  - оверлей показывается только для выбранной записи и только если строка
    видна целиком (`_zone_badge_bbox`: `tree.bbox(iid, 'zones')`,
    `identify_region` не `heading`/`nothing`); при прокрутке строки за
    пределы области — скрывается;
  - обновление позиции без перерисовки при той же записи и размере ячейки
    (кэш `_zone_badge_record_id` / `_zone_badge_size`), перерисовка — при
    смене записи или размера;
  - триггеры: `_start_highlight`, `_clear_highlight` (скрытие),
    `_fill_table` (скрытие), `_redraw_chart`, `_select_record_in_table`
    (`after_idle` после `tree.see()`), прокрутка колесом
    (`_on_tree_wheel`), скроллбар (`_on_table_scroll` — новая команда
    `_PillScrollbar`), ресайз (`<Configure>` → `_on_tree_configure`);
  - клик по оверлею возвращает фокус таблице (`tree.focus_set()`).
- Заголовок гистограммы зон — с номером ВЭУ (`_zone_hist_title`):
  `WTG1 — Статистика зон A/B/C/D (записей: N)`; в пустом состоянии —
  `WTG1 — Статистика зон A/B/C/D`; без выбранной ВЭУ — `— — ...`.
- Числа над столбцами гистограммы — вертикальные (`HIST_BAR_LABEL_ROTATION
  = 90`, `fontsize=6.5`, `padding=1`), чтобы не перекрывать шкалы и соседние
  столбцы; подписи берутся из реальных счётчиков (`labels=[str(count) ...]`),
  а не обратным пересчётом из процентов (при доле 1 из 300 ≈ 0.33 %
  обратный пересчёт давал «0»); `ylim(0, 125)` (`HIST_YLIM_TOP`) и явные
  тики `[0, 20, 40, 60, 80, 100]` — запас под вертикальные подписи.

#### Тесты

- `tests/test_retrospective.py` — 116 тестов (+16): класс `TestZoneBadges`
  (цвета плашек, серое «—», показ/скрытие оверлея, проверка видимости
  строки, фон выделения, кэш без перерисовки, обновление при прокрутке,
  команда скроллбара) и новые тесты гистограммы (ВЭУ в заголовке, пустое
  состояние, вписывание заголовка в панель, вертикальные подписи, подписи
  по реальным счётчикам, `ylim`/тики, отсутствие наложений подписей).
- Всего — **629 тестов** (18 файлов).

---

## [1.22.2] — 2026-12-30

### 📊 Журнал сканирования: компактное окно, пилюльные скроллбары, периоды графика, автоскрытие

#### Окно журнала (`retrospective_window.py`)

- Размер окна уменьшен по высоте: `JOURNAL_WINDOW_SIZE = '1180x570'`,
  `JOURNAL_WINDOW_MIN = (980, 470)`; нижние отступы поджаты
  (`pady=(2, 4)`), стартовая высота `scan_log_text` и `details_tree`
  уменьшена с 8 до 6 строк.
- «Всего в БД: N записей» перенесено из строки итогов в левую панель
  `stats_panel` под кнопки «Все ВЭУ» / «WTG…» (выравнивание по левому
  краю); в строке итогов остались только сводка периода и подсказка.
- Лог событий и таблица «Детали дня» используют `_PillScrollbar`
  (ползунок-«пилюля», стрелки ▲/▼, hover, приглушение при отсутствии
  прокрутки, колесо мыши) — как таблица Retrospective и список архивов;
  ссылки сохранены в `scan_log_scroll` и `details_scroll`.
- Тултип столбца графика — компактный, в две строки:
  `ДД.ММ.ГГГГ\nN записей` (`linespacing=1.05`, `xytext=(6, 6)`);
  вне диапазона столбцов тултип скрывается, а не прижимается к крайнему.
- Карточки-виджеты «СЕГОДНЯ» / «ЗА 7 ДНЕЙ» / «ЗА 30 ДНЕЙ»:
  - hover — фон светлеет (`JOURNAL_CARD_HOVER = '#3A4046'`, у активной
    `JOURNAL_CARD_ACTIVE_HOVER = '#41545E'`), уход возвращает фон;
    `<Leave>` на подписи не сбрасывает hover, пока курсор над карточкой
    (`_journal_card_contains` по `winfo_containing`);
  - клик по карточке (или её подписи) выбирает период графика
    (`_select_journal_period`): `'day'` / `'week'` / `'month'`;
    активная карточка — фон `JOURNAL_CARD_ACTIVE_BG = '#37474F'` и
    рамка `JOURNAL_CARD_ACTIVE_BORDER = '#4DB6AC'`;
  - период по умолчанию — `'month'` (30 суток), как раньше.
- График перестраивается под период (`JOURNAL_PERIOD_DAYS`,
  `JOURNAL_PERIOD_TITLES`, `JOURNAL_PERIOD_EMPTY`,
  `JOURNAL_PERIOD_BAR_WIDTH`):
  - «сутки» — 1 столбец (`width=0.45`), `xlim=(-0.6, 0.6)`, подпись оси
    полной датой `ДД.ММ.ГГГГ`, пустое состояние «за сутки записей нет»;
  - «7 дней» — 7 столбцов (`width=0.6`), все 7 дат на оси, «за 7 дней
    записей нет»;
  - «30 дней» — 30 столбцов (`width=0.72`), тики каждые 5 дней + последний,
    «за 30 дней записей нет»;
  - заголовок и подпись `period_note` показывают диапазон видимого среза
    (`_journal_range_text`: одна дата или `ДД.ММ.ГГГГ — ДД.ММ.ГГГГ`).
- Период и фильтр ВЭУ работают совместно: `_set_journal_filter` не
  сбрасывает период; смена периода не делает новый запрос в БД (статистика
  из `_journal_cache`); выбранный день вне видимого среза сбрасывается,
  «Детали дня» очищаются; клик/наведение на столбцы работают в пределах
  видимого среза.
- Строка итогов формируется по выбранному периоду: «За сутки» / «За 7
  дней» / «За 30 дней» с диапазоном и сутками `00:00–00:00`; для «Все ВЭУ»
  дубли/ошибки берутся из `scan_*_1d/7d/30d`, для выбранной ВЭУ —
  «дубли/ошибки: —»; количество записей — сумма видимого среза.
- Автоскрытие журнала:
  - `win.bind('<FocusOut>', _on_journal_focus_out)` ставит отложенную
    проверку `_check_journal_focus` (задержка `JOURNAL_FOCUS_DELAY_MS = 80`):
    фокус вне окна журнала или `None` → `_hide_scan_log()`;
  - клик по окну Retrospective вне журнала (`_on_root_click_hide_journal`)
    скрывает журнал; клик по кнопке `scan_log_btn` — исключение (отменяет
    отложенную проверку, кнопка сама переключает журнал);
  - при показе `_toggle_scan_log` активирует окно (`focus_force`);
  - `_hide_scan_log` отменяет `_journal_focus_job` и скрывает тултипы
    журнала; `close()` отменяет `_journal_focus_job` вместе с прочими
    таймерами.

#### Хранилище (`kubatron/store/store.py`)

- `Store.journal_stats()` считает итоги `scan_runs` по срезам
  `GROUP BY day` и возвращает новые ключи `scan_added_1d`,
  `scan_duplicates_1d`, `scan_errors_1d`, `scan_added_7d`,
  `scan_duplicates_7d`, `scan_errors_7d`; ключи `scan_*_30d` сохранены
  (обратная совместимость). При фильтре по ВЭУ агрегаты сканов нулевые,
  как и раньше.

#### Тесты

- `tests/test_retrospective.py` — 100 тестов (+11): обновлены
  `test_journal_window_layout` (пилюльные скроллбары, расположение
  «Всего в БД») и `test_journal_hover_tooltip` (две строки, без
  `(00:00–00:00)`, скрытие вне столбцов); добавлены
  `test_journal_period_switch_changes_bars_and_xlim`,
  `test_journal_period_empty_state`,
  `test_journal_period_resets_out_of_range_day`,
  `test_journal_period_filter_combination`,
  `test_journal_period_switch_uses_cache`,
  `test_journal_card_hover_and_active_style`,
  `test_journal_auto_hide_on_focus_out`,
  `test_journal_focus_out_schedules_check`,
  `test_journal_auto_hide_on_root_click`,
  `test_journal_close_cancels_focus_job`,
  `test_journal_pill_scrollbars_scroll`.
- `tests/test_store.py` — 57 тестов (+1):
  `test_journal_stats_scan_runs_periods` (срезы 1/7/30 суток).
- Всего — **613 тестов** (18 файлов).

---

## [1.22.1] — 2026-12-29

### 🪟 Окно «Настройка подключения БД» по макету (460×310, версия SQLite, кнопки в один ряд)

#### Ядро (`kubatron/store/`)

- `sqlite_library_version() -> str` — версия встроенной в Python библиотеки
  SQLite (`sqlite3.sqlite_version`), экспортирована из `kubatron.store`;
  в `probe_db_file()` добавлено поле `sqlite_version` (клиентская
  библиотека), `schema_version` — по-прежнему версия схемы KUBATRON из
  `PRAGMA user_version`.
- `tests/test_store.py` — 56 тестов (+1): `sqlite_library_version()`
  совпадает с `sqlite3.sqlite_version`, `probe_db_file()['sqlite_version']`.

#### Фон (`progress_window.py`)

- `_build_plate_image(width=WINDOW_WIDTH, height=WINDOW_HEIGHT)` —
  параметризована по размеру (дефолты сохраняют окно прогресса 392×262 и
  эталоны v1.11 без изменений); диалог БД строит пластину 460×310.

#### Диалог БД (`db_dialog.py`)

- Новый размер: `DIALOG_WIDTH = 460`, `DIALOG_HEIGHT = 310` (было
  392×262, как окно прогресса); прогресс-окно не тронуто.
- Chrome-заголовок — «Настройка подключения БД» (`DEFAULT_TITLE`), без
  «KUBATRON»; крупный заголовок — «База данных SQLite <версия>»
  (`engine_version` / `sqlite_library_version()`).
- Инфоблок: 4 строки шрифтом `INFO_FONT = ('Consolas', -12)`,
  высота считается по метрикам шрифта (`info_block_height(widget, font,
  lines) -> (height, linespace)` = `linespace × lines + 6`) — 4-я строка
  («размер • записей: N • ВЭУ: M») больше не обрезается и не перекрывается.
- Кнопки — один ряд внизу: «Выбрать файл…» (x=14, 240×28), «ОК»
  (x=262, 88×28), «Отмена» (x=358, 88×28) при `y=272`; строка статуса
  действий — `y=202` (под инфоблоком, выше кнопок); поле пути —
  432×26; «✕» — у правого края (`DIALOG_WIDTH - 28`).
- Обновлён докстринг; `__all__` дополнен `info_block_height`,
  `DIALOG_WIDTH`, `DIALOG_HEIGHT`, `DEFAULT_TITLE`, `INFO_FONT`, `INFO_LINES`.

#### Интеграция и тесты

- `retrospective_window.py`: `_open_db_dialog` открывает окно с заголовком
  по умолчанию «Настройка подключения БД»; докстринги обновлены.
- `tests/test_retrospective.py` — 89 тестов (+1):
  `test_db_dialog_matches_progress_window` проверяет заголовки, версию
  SQLite, кнопки в один ряд (x/y/width), непересечение инфоблока, статуса
  и кнопок, высоту инфоблока ≥ 4 × linespace; новый
  `test_db_dialog_engine_version_and_plate` — подмена `engine_version`,
  высота инфоблока, размеры пластины прогресс-окна (392×262) и диалога
  (460×310).
- Всего — **601 тест** (18 файлов).

---

## [1.22.0] — 2026-12-29

### 📊 Журнал сканирования, угловое меню Retrospective, диалог БД и схема v3

#### Схема БД v3 (`kubatron/store/store.py`)

- `SCHEMA_VERSION = 3`; новая таблица `scan_runs` — история сканов папки
  (`started_at`, `finished_at`, `day`, `root`, `files_seen`, `candidates`,
  `new_files`, `added`, `duplicates`, `errors_count`, `elapsed_seconds`,
  `errors_text` — первые 20 ошибок); `day` — локальная дата завершения
  скана (скан, пересёкший полночь, относится к суткам завершения).
- Новые индексы: `idx_records_created` (по `records.created_at`),
  `idx_records_wtg_created` (по `turbine_id, created_at`),
  `idx_scan_runs_day` (по `day`).
- Миграция v1/v2 → v3 — существующим `ensure_schema`/`_apply_schema`
  (таблицы `scan_runs` и индексы создаются без потери данных).
- `records.created_at` — UTC; отчётные сутки — календарные локальные
  `[00:00, 00:00)`, границы переводятся в UTC функциями
  `local_to_utc_str(local_dt)` и `local_day_bounds_utc(day)` (через
  `datetime.timestamp()`/`timezone.utc`, формат `'%Y-%m-%d %H:%M:%S'`);
  фильтр по `created_at` использует индекс, группировка —
  `date(created_at, 'localtime')`.
- Новые функции/методы:
  - `probe_db_file(path)` — read-only проба файла БД через
    `sqlite3.connect('file:…?mode=ro', uri=True, timeout=5.0)` (fallback
    `PRAGMA query_only=ON`), файл не создаётся; возвращает
    `exists/connected/db_path/size_bytes/records_total/turbines_total/
    schema_version/error`;
  - `db_size_bytes(path)`, `Store.db_size_bytes()`, `Store.is_connected()`;
  - `Store.record_scan_run(result)` — сохраняет итог скана (duck typing
    `ScanResult`: `added_count` или `len(new_records)`);
  - `Store.journal_stats(*, now=None, wtg_id=None)` — `today`, `today_date`,
    `week`, `month`, `total`, `by_day` (30 точек `today-29…today`),
    `range_7d`, `range_30d`, `today_span='00:00–00:00'`,
    `scan_added_30d`, `scan_duplicates_30d`, `scan_errors_30d`; с фильтром
    ВЭУ дубли/ошибки = 0;
  - `Store.records_added_on(day, *, wtg_id=None, limit=500)` — детали дня
    (`added_at` — локальное `HH:MM:SS` через `astimezone()`);
  - `Store.scan_runs_on(day)` — `{runs, added, duplicates, errors}`;
  - `Store.count_added_last_hours(hours=12.0, *, wtg_id=None, now=None)` —
    скользящее окно «за 12 ч» (не календарные сутки).
- `MonitorService._scan_once` сохраняет историю сканов
  (`record_scan_run` в try/except до `scan_finished`); `set_root` сбрасывает
  `last_check_at`, `next_check_at`, `last_result`.

#### Диалог выбора БД (`db_dialog.py`)

- Заголовок рамки — «База данных SQLite» (без «KUBATRON»).
- Инфоблок (4 строки, Consolas 8, обновляется раз в секунду и при
  `<FocusOut>`/выборе файла): статус проверки архива, сокращённый путь,
  «SQLite: подключена • схема vN», «размер • записей: N • ВЭУ: M»;
  зелёный `INFO_OK = '#A5D6A7'` когда всё в порядке, красный
  `INFO_WARN = '#EF9A9A'` при проблеме (файл не найден/повреждён, скан
  с ошибками, путь к архиву не выбран); текст «Файл будет создан при
  подтверждении» для нового файла.
- Провайдер `info_provider(path) -> (lines, ok)` (по умолчанию
  `default_info_provider`), `shorten_path(path, limit=56)` — сокращение по
  центру (`head…tail`); в Retrospective — `_db_dialog_info(path)` с кэшем
  пробы 2 с по `(mtime_ns, size)`.
- Широкая кнопка «Выбрать файл…» (164 px) над «ОК»/«Отмена»; таймер
  `INFO_PERIOD_MS = 1000` отменяется в `_close()`; `<Return>` — принять,
  `<Escape>` — отмена.

#### Угловое меню Retrospective (`retrospective_window.py`)

- `db_label` убран с главного окна; в правом верхнем углу — grid 3×3:
  `gear_btn` (row 0, col 0), `check_btn` «Обновить БД» (row 0, col 1),
  `path_btn` «Путь к архивам» (row 1, col 1), `scan_log_btn` «Журнал»
  (row 2, col 1) — все шириной 16; справа (col 2) —
  `scan_status_label` («обновление через: MM:SS», «проверка…»,
  «путь не выбран», «последняя проверка: HH:MM:SS»),
  `path_label` (путь, обрезка до 42 символов с ведущим «…»),
  `added_label` («за 12 ч записей: N»).
- `_db_panel_warning()` → `None`, если `store.is_connected()` и
  `root_path is not None` и нет `last_result.errors`; иначе причина
  (нет подключения к БД / не выбран путь к архивам / последний скан с
  ошибками) — шестерёнка `GEAR_DISCONNECTED_BG = '#B5544A'` и тултип
  «Предупреждение: … — нажмите, чтобы открыть окно БД».
- `_scan_status_full()` — полный текст статуса (для тултипа).

#### Окно «Журнал сканирования»

- Toplevel 1180×640 (minsize 980×520), без «KUBATRON» в заголовке;
  singleton-поведение как раньше (скрытие по `WM_DELETE_WINDOW`).
- Карточки «СЕГОДНЯ» / «ЗА 7 ДНЕЙ» / «ЗА 30 ДНЕЙ» с датами-диапазонами,
  подпись «Сутки 00:00–00:00 · ДД.ММ.ГГГГ — ДД.ММ.ГГГГ»; фильтр
  «Все ВЭУ» / «WTG…» (активная кнопка `#00897B`/`#4DB6AC`, неактивная
  `#455A64`/`#607D8B`; при включённом фильтре следует за выбранной ВЭУ).
- Столбчатый график за 30 суток (`JOURNAL_BAR_COLOR = '#5C6BC0'`,
  сегодня `JOURNAL_BAR_TODAY = '#26A69A'`, выбранный
  `JOURNAL_BAR_SELECTED = '#FFB74D'`), заголовок «Занесения в БД по
  суткам · range · 00:00–00:00», целочисленная ось Y, сетка, пустое
  состояние «за 30 дней записей нет»; клик по столбцу выбирает день
  (повторный — сброс), hover-тултип «DD.MM.YYYY (00:00–00:00): N записей».
- Строка итогов: «За 30 дней (range, сутки 00:00–00:00): N занесено •
  M дублей • K ошибок (по сканам)» + «Всего в БД: N записей» (с
  фильтром ВЭУ — «дубли/ошибки: —» и «Всего в БД (WTG): N записей»);
  подсказка «Клик по столбцу — подробности дня».
- «Детали дня» (справа внизу): заголовок «Детали за DD.MM.YYYY
  (00:00–00:00) · N записей · сканов: K (дублей D, ошибок E)», колонки
  `Занесено`, `ВЭУ`, `№`, `Дата записи`, `Файл`; лог событий (слева
  внизу) с тегами `time/new/warn/error`, лимит 1000 строк.
- Кэш `_journal_cache` по `(change_token, wtg, today)`; обновление только
  при показанном окне, автообновление раз в 60 с (`JOURNAL_REFRESH_MS`);
  смена БД сбрасывает фильтр/выбранный день/кэш.

#### Тесты

- `tests/test_store.py` — 55 тестов (+13): `TestJournalAndProbe` —
  read-only проба (ok/нет файла/каталог/битый файл/схема v2 без записи),
  `local_day_bounds_utc`, границы суток в `journal_stats`, фильтр ВЭУ,
  `scan_runs` за 30 дней, детали дня, `record_scan_run` (скан через
  полночь), скользящее окно 12 ч, `is_connected`.
- `tests/test_baseline.py` — 41 тест (+1): миграция v2→v3 с сохранением
  данных; `SCHEMA_VERSION == 3`, `'scan_runs' in tables`.
- `tests/test_monitor.py` — 63 теста (+1): `record_scan_run` в
  `_scan_once`, сброс статуса в `set_root`.
- `tests/test_retrospective.py` — 88 тестов (+35): `TestScanPanel` (угловое
  меню 3×3, ширины, «за 12 ч записей», полный статус), `TestDbPanel`
  (красная/зелёная шестерёнка по 4 причинам, инфоблок диалога 4 строки,
  зелёный/красный, провайдер, таймер, `shorten_path`), `TestScanJournal`
  (раскладка, карточки и итоги, 30 столбцов, пустое состояние, фильтр ВЭУ,
  клик/сброс, тултип, обновление по скану/смене БД, скрытое окно не
  запрашивает БД).
- Всего — **599 тестов** (18 файлов).

---

## [1.21.0] — 2026-12-22

### ✅ M6 закрыт: baseline по парку, схема БД v2 (`operating_mode`, `baselines`)

#### Конфиг (`config/baseline.json`)

- Все параметры baseline вынесены в `config/baseline.json` (версия 1):
  окно `window_weeks = 8` (56 суток), `rpm_tolerance_pct = 1.0`,
  `power_tolerance_pct = 10.0`, `min_records = 8`, `z_threshold = 3.0`,
  `min_metrics = 2`, `mad_scale = 1.4826`, `p_low = 5.0`, `p_high = 95.0`,
  `metric = "velocity_mm_s"`, `channel = "ANY"`, `operating_mode = "WORKING"`.
- Загрузчик `kubatron/store/baseline.py`: `load_baseline_config(path=None)`,
  `find_baseline_config_path()` (явный путь → env `KUBATRON_BASELINE_CONFIG`
  → `config/baseline.json`), `reload_baseline_config()`, валидация значений
  (`BaselineConfigError`).

#### Baseline по парку (`kubatron/store/baseline.py`)

- Метрика v1 — `sensor_levels.velocity_mm_s` (10–1000 Гц, мм/с) по датчикам
  01–08 (`channel='ANY'`, `metric='velocity_mm_s'`).
- Референс: только `WORKING`, та же ВЭУ, окно 56 суток до опорной записи
  включительно, `|rpm − ref_rpm| ≤ 1 %`, `|power − ref_power| ≤ 10 %`
  (если у опорной записи есть мощность; иначе фильтр по мощности
  пропускается), leave-one-out — сама оцениваемая запись исключается.
- `robust_stats` — медиана, MAD, p05/p95 (`np.percentile`, linear), n;
  нечисловые/NaN/inf отбрасываются.
- `z_score = (x − медиана) / (1.4826·MAD)`; `n < 8` или медиана None → `None`;
  `MAD == 0` → `0.0` только если `x == медиана`, иначе `None` (честный отказ).
- `FLEET_OUTLIER` — `|z| ≥ 3.0` по ≥ 2 датчикам (`outlier_sensors` — список).
- `update_baselines(store, wtg_id=None, ...)` — кэш в таблице `baselines`
  (опорная точка — последняя `WORKING` запись ВЭУ; при n < 8 строка датчика
  удаляется; `INSERT … ON CONFLICT DO UPDATE` — идемпотентно; `commit=False`
  через `SAVEPOINT kubatron_baseline`).
- `compute_baseline`, `evaluate_record(store, record_id)`,
  `fleet_outliers(store, latest_only=True/False, wtg_id=None)`.

#### Схема БД v2 (`kubatron/store/store.py`)

- `SCHEMA_VERSION = 2`, `PRAGMA user_version = 2`.
- `records.operating_mode TEXT` — режим M4, заполняется при импорте
  (`upsert_record(..., operating_mode=...)`) и бэкфиллом при миграции v1→v2
  (`ALTER TABLE records ADD COLUMN`, пересчёт по `rpm`/`power_kw` через
  `classify_operating_mode`; конфиг качества читается один раз — миграция
  17725 записей реальной БД занимает ~0.48 с).
- Таблица `baselines` (PK `wtg_id, sensor_id, channel, metric, window_weeks`):
  `median, mad, p05, p95, n_records, updated_at` + индекс `idx_baselines_wtg`.
- `RecordRow.operating_mode` в `to_dict()`.

#### Импорт (`kubatron/store/ingest.py`)

- `record_metadata` возвращает `operating_mode`; `import_parsed_archive`
  обновляет baseline затронутой ВЭУ после upsert (ошибка baseline не роняет
  импорт — `baseline_error` в отчёте).
- `import_paths` пересчитывает baseline один раз на затронутую ВЭУ после
  пакета (`update_baseline=False` внутри пакетного импорта).

#### Monitor (`kubatron/monitor/ranking.py`, `monitor_window.py`)

- `TurbineRank`: `baseline_z`, `baseline_z_sensors`, `fleet_outlier`,
  `outlier_sensors` — оценка последней записи ВЭУ по норме парка.
- Бейдж `FLEET` (красный `#C62828`), для свежей записи-выброса — `⚠Z`;
  в детали выбранной ВЭУ — «выброс парка: |z|=… (Д01, Д02)».

#### Тесты и проверка на реальной БД

- `tests/test_baseline.py` (40 тестов): конфиг, robust_stats/z, границы
  фильтра (окно, RPM, мощность), миграция v1→v2 с бэкфиллом, update_baselines
  (идемпотентность, удаление устаревших, savepoint), оценка записи
  (leave-one-out, порог, честные отказы), fleet_outliers (latest_only/all),
  интеграция с импортом (baseline_error не роняет импорт, один пересчёт на ВЭУ).
- `tests/test_monitor.py` (+2 теста): поля baseline в рейтинге, бейджи
  `⚠Z`/`FLEET` и строка «выброс парка».
- Проверка на копии реальной БД (`data/kubatron.sqlite3`: 17725 записей,
  141800 уровней, 56 ВЭУ): миграция v1→v2 — 0.48 с, `update_baselines` —
  2.36 с (111 строк, 14 ВЭУ с достаточным окном), `fleet_outliers` — 0,
  `PRAGMA integrity_check` — ok, данные не потеряны. `build_ranking` на
  реальной БД — 2.1 с.
- Всего тестов: 519 (18 файлов).

---

## [1.20.0] — 2026-12-22

### ✅ M9 закрыт: `VibrationAnalyzer` переведён на ядро M3, расчёты UI — из M3 и конфига

#### Ядро M3 (`kubatron/analysis/analysis_stat_spectrum.py`)

- Добавлены публичные `accel_spectrum_to_velocity(frequencies, amplitudes,
  unit_scale=1.0)` (интегрирование `v = a / (2πf)`, мм/с) и `to_g(values)`
  (м/с² → g); `velocity_rms` теперь использует ту же функцию.
- **Исправлен баг:** `analyze_channel` вызывал `velocity_rms` без
  `unit_scale`, хотя сырые данные SMP12C уже в м/с² — виброскорость
  завышалась в 9.8 раза (46.76 вместо 4.77 мм/с на датчике 4 HIGH_W).
  Добавлен параметр `unit_scale: float = 1.0` (для входа в g — `G_TO_MS2`).
- `analyze_channel` на `test_data/m2_record` (датчик 4 HIGH_W): 4.7677 мм/с
  (Hann) — закреплено тестом.

#### `VibrationAnalyzer` — фасад над M3 (`parsers/rd2_parser.py`)

- `calculate_spectrum` → `compute_spectrum(window='none', detrend=False)`
  без нулевого бина; все бины, кроме Nyquist, совпадают с прежним расчётом
  бит-в-бит. Nyquist-бин M3 не удваивает (исправление: `|X[N/2]| / N`).
- `iso_velocity_rms` → `velocity_rms(unit_scale=1.0, enbw=1.0)` с полосой
  10–1000 Гц из `config/kubatron_frequencies.json` (`velocity_band_hz`);
  `accel_spectrum_to_velocity` / `to_g` → M3.
- `determine_zone` → `zone_for_velocity` из `kubatron.store.scales` (пороги
  из `config/quality_gates.json`, границы зон включительно: `2.3 → A`,
  `4.5 → B`, `7.8 → C`; раньше `determine_zone` использовал `<` и давал
  `B/C/D` на границе).
- `calculate_rms` и `find_spectrum_peaks` оставлены как исторические
  (в UI не используются); `ISO_BOUNDS`/`ISO_BAND` — legacy-атрибуты.
- Проверка эквивалентности на всех 16 каналах HIGH/FILTER записи
  `test_data/m2_record` (датчики 01–08): длина спектра, максимум амплитуды,
  ISO-уровень (golden 5.093562397020037 мм/с для датчика 4 HIGH_W) и зона
  совпали до правок и после — 0 расхождений.

#### UI (`main.py`)

- `VibrationAnalyzer` из `main.py` убран: спектр — `_spectrum_points`
  (`compute_spectrum`, прямоугольное окно, без DC), ISO-уровень и зона —
  `_iso_from_points` (`velocity_rms(unit_scale=1.0, enbw=1.0)` +
  `zone_for_velocity`), общий для `_iso_for` и `_sensor_zone`; переводы
  единиц — `accel_spectrum_to_velocity(unit_scale=1.0)` и `to_g`.
- Пороги зон (2.3 / 4.5 / 7.8), их подписи и полоса виброскорости
  (10–1000 Гц) берутся из конфига (`zone_thresholds()`, `velocity_band()`),
  а не из констант; подписи порогов — через `f'{x:g}'` вместо захардкоженных
  строк.
- Индикатор ISO: зона D — при `level > 7.8` (строгое `>`), как в
  `zone_for_velocity`; на границе `7.8` — зона C.
- `_load_legacy_files`: `fs or 25600` (защита от нулевого Fs) и M3-спектр.
- Раскладка строки качества (M1): строка «Качество: …» перенесена вниз
  правой панели (под легенду, `y = 0.030`, `va='top'`) и разбита на две
  строки — «уровень · режим · гейты (2 + N)» и «запрещено: (3 + N)»:
  длинный отчёт BLOCK больше не вылезает за правую границу окна.
- Маркер `⚠` в списке архивов сдвинут на `x = 0.590` (между концом длинной
  метки записи и буквами зон, зоны — с `x = 0.61` с шагом `0.021`).

#### Тесты и визуальная проверка

- `tests/test_stat_spectrum.py` (+3): `accel_spectrum_to_velocity`, `to_g`,
  `analyze_channel` на реальном канале (`4.7677 мм/с`, а не `46.7`).
- `tests/test_analyzer.py`: граничные зоны `2.3 → A`, `4.5 → B`, `7.8 → C`,
  добавлено `7.81 → D`.
- Новый `tests/test_m9_m3_ui.py` (14): эквивалентность фасада и M3 (кроме
  Nyquist-бина), golden 5.093562397020037 мм/с, зоны на границах, синтетика
  (3 м/с² @ 50 Гц → 6.75 мм/с, зона C); UI: `_spectrum_for`, `_iso_for`,
  `_sensor_zone` через M3, пороги/полоса из конфига, строгое `>` в
  индикаторе.
- `tests/test_m9_core_ui.py` (+3): две строки качества с усечением `+N`,
  позиция строки качества под легендой, маркер `⚠` не пересекает метку
  записи и буквы зон (проверка по bbox рендерера).
- Всего **477 тестов** (17 файлов).
- Визуальная проверка: `tools/save_reference_shots.py` — 17 из 18 эталонов
  v1.11 совпали пиксель-в-пиксель, в `06_sensor7_filter_accel.png` изменён
  1 пиксель (правый край — Nyquist-бин), внешний вид не изменился;
  эталоны не перегенерировались. Главное окно (2D, g и мм/с, реальная
  запись), окна Monitor и Retrospective сняты и проверены визуально.

---

## [1.19.0] — 2026-12-20

### 🔌 M9: единый парсер (M0) и качество данных (M1) в UI

#### Единый путь чтения архива (`main.py`, `parsers/archive_adapter.py`)

- Добавлен `CascadeSpectrumViewer._read_records(fp)` — единая точка входа:
  сначала ядро M0 `ArchiveReader().read(fp)` + `adapt_archive_result()`
  (адаптер `KubatronRecordAdapter`), а старый `MultiSensorRD2Parser`
  остаётся **fallback'ом**, если M0 ничего не прочитал.
- RWD-контейнеры (`SMP_RWD_*.zip`) и смешанные архивы больше не читаются
  дважды: раньше сначала делалась неудачная попытка старым парсером, теперь
  M0 читает их одним проходом (в журнале — прежняя строка `RWD →`).
- Аварийный возврат на старый парсер без правок кода — переменная окружения
  `KUBATRON_LEGACY_PARSER=1` (сначала `MultiSensorRD2Parser`, затем M0).
- Каталог с 24 файлами `.rd2` (например, `test_data/m2_record`) читается M0
  как одна запись с 24 каналами.
- Битый архив (CRC-32/структура) даёт в журнале `✗ <имя>: архив повреждён
  (CRC/структура)` вместо общего «формат не распознан».

#### Метаданные из шапки записи (`main.py: _build_archive`)

- Номер записи, дата/время, ВЭУ, RPM и мощность берутся из шапки записи
  (M0 `RecordData` / `turbine_metadata`); имя файла
  `SMP_YYYYMMDD_NNNNN` и `mtime` — только fallback, если в шапке данных нет.
  Имя файла больше не перебивает шапку.

#### Качество данных и режим работы (`parsers/archive_adapter.py`, `main.py`)

- `KubatronRecordAdapter.check_quality(checker=None)` — ленивый
  `QualityReport` (M1) с кэшированием; `get_quality_report()` возвращает уже
  посчитанный отчёт; `get_operating_mode()` — режим работы записи (M4:
  `TEST`/`WORKING`/`STANDSTILL`/`UNKNOWN`).
- `QualityChecker` создаётся один раз на пакет и считается в фоновом
  воркере `_parse_worker` (UI не подвешивается); результат кладётся в
  `archive['quality']`.
- В списке архивов у записей с `WARNING`/`BLOCK` — маркер `⚠` (цвет по
  серьёзности: `#EF6C00` / `#C62828`); для выбранной записи в правой панели
  выводится строка `Качество: <SEVERITY> · режим <MODE> · гейты: … ·
  запрещено: …` (`quality_note`, `_quality_info`, `_quality_note_text`,
  `_update_quality_note`).
- Старый путь (`KUBATRON_LEGACY_PARSER=1` или fallback) качество не считает:
  `archive['quality'] = None`, интерфейс работает как раньше.

#### Тесты и документы

- Новый файл `tests/test_m9_core_ui.py` — 19 тестов: M0 первым для ZIP,
  RWD и каталога; принудительный старый парсер по env; fallback при пустом
  результате M0; `ARCHIVE_CORRUPTED`; эквивалентность метаданных и отсчётов
  каналов старым и новым путём; приоритет шапки над именем файла;
  `QualityReport` в воркере; маркер `⚠` в строке и строка «Качество: …» для
  выбранной записи.
- Всего **456 тестов** (было 437).
- Обновлены `README.md`, `KODA.md`, `AGENTS.md`, `docs/STATUS.md`,
  `docs/KUBATRON_CORE.md`, `docs/KUBATRON_IMPLEMENTATION_PLAN.md`,
  `docs/ARCHITECTURE.md`, `docs/KUBATRON_ANALYSIS_PROMPT.md`.

---

## [1.18.0] — 2026-12-20

### 🎛️ Monitor: колонки слева, статистика зон и сортировка по заголовкам

#### Таблица рейтинга (`monitor_window.py`)

- **Колонки перенесены в левую часть** (слева направо): `ВЭУ` (номер +
  бейдж `NEW`/`⚠ NEW`) · `Среднее, мм/с · датчик` · `Записей` · `Тренд` ·
  `Общее вибросостояние ВЭУ, мм/с (среднее замеров по датчикам 01–08)`.
  Шкала общего вибросостояния растягивается на всё оставшееся место вправо
  (`bar_x1 = max(BAR_X + 60, width - 10)`), а не занимает узкую полосу
  справа от колонок.
- **Клик по заголовку столбца — сортировка**: первый клик — по возрастанию,
  повторный по тому же столбцу — по убыванию (например, ВЭУ 1→57, затем
  57→1). Работает по всем колонкам: `ВЭУ` (`wtg_number`), `Среднее`
  (`overall_velocity`), `Записей` (`record_count`), `Тренд` (`delta`),
  `Общее вибросостояние` (`overall_velocity`). Пустые значения (`None`)
  всегда в конце; активный столбец помечен `▼`/`▲` цветом `#FFD54F`;
  курсор над заголовком — `hand2`. Без сортировки порядок прежний — по
  убыванию общего вибросостояния.
- **Панель статистики зон A/B/C/D** в нижнем правом углу (`zone_canvas`
  560×236): заголовок «Статистика зон вибрации A / B / C / D по датчикам
  (всего записей: N)», легенда, 8 накопительных полос (датчики 01–08) с
  подписями `count (pct%)` внутри сегментов, сводка справа
  `A: n | B: n | C: n | D: n | н/д: n` и ось 0 %…100 %. Левая часть
  нижней панели (заголовок выбранной ВЭУ, кнопка «Открыть в Retrospective»,
  8 карточек датчиков) осталась без изменений.

#### Зоны по датчикам (`kubatron/monitor/ranking.py`)

- Добавлены `ZONE_ORDER = ('A', 'B', 'C', 'D')`, датакласс
  `ZoneStatistics(total_records, by_sensor)` и `build_zone_statistics(store)`:
  SQL `GROUP BY sensor_id, zone`, `NOT_COMPUTED = total - computed`,
  `store.ensure_schema(conn)`. Экспортированы из `kubatron.monitor`.
- `MonitorWindow.refresh_ranking()` строит статистику зон и перерисовывает
  панель при каждом обновлении.

### ⚡ Оптимизация БД и разбора архивов

#### Хранилище (`kubatron/store/store.py`)

- `PRAGMA journal_mode = WAL` выполняется один раз при применении схемы
  (`_apply_schema`), а не на каждом `connect()`; DDL (`executescript(SCHEMA)`)
  выполняется только при `user_version != SCHEMA_VERSION` или отсутствии
  таблицы `records` — повторные открытия БД больше не гоняют
  `CREATE TABLE IF NOT EXISTS`.
- `upsert_record(..., commit=False)` работает через `BEGIN` + `SAVEPOINT
  kubatron_upsert`: запись не коммитится до конца пакета, ошибка одной
  записи откатывается до savepoint (`_finish_write`/`_abort_write`) и не
  рушит остальные записи пакета.
- `stats()` больше не вызывает `check_connection()` / `PRAGMA quick_check`
  (он читает все страницы БД): подключение проверяется лёгким `SELECT 1`,
  полная проверка целостности осталась в `check_connection()`.
- Добавлены `change_token()` → `(data_version, max_record_id)` (постоянное
  соединение на поток, `PRAGMA data_version` + `MAX(id)`) и `close()` —
  служебное соединение закрывается при закрытии окна.

#### Импорт (`kubatron/store/ingest.py`)

- `_find_complete_duplicate(store, conn, meta, file_hash)`: полный дубль
  (запись с тем же ключом/`file_hash` и всеми 8 посчитанными датчиками)
  возвращает `record_id` без вызова `extract_levels` (FFT по каналам
  HIGH/FILTER); частичный дубль обрабатывается обычным путём и дозаполняет
  недостающие датчики через `_merge_missing_levels`.
- `import_parsed_archive(..., conn=None, commit=True)`: `source_path` и
  `file_hash` считаются до проверки дубля; при полном дубле возвращается
  `{'inserted': False, 'record_id': ..., 'levels': [], 'error': None}`.

#### Главное окно и сканер (`main.py`, `kubatron/monitor/scanner.py`)

- `_parse_worker`: `known_keys` загружаются из БД на том же соединении
  (`existing_record_keys(store, conn=conn)`); для уже известного ключа
  `sha256` файла не считается; запись идёт пакетными коммитами раз в
  `_PARSE_COMMIT_BATCH = 20` записей, финальный коммит — в `finally`.
- `scan_and_import`: то же общее соединение и пакетные коммиты
  (`_COMMIT_BATCH = 20`), `_import_parser` вызывает
  `import_parsed_archive(..., commit=conn is None)`.
- `build_ranking` / `build_zone_statistics` используют
  `store.ensure_schema(conn)` вместо отдельного `store.migrate()`.

#### Автообновление окон (`monitor_window.py`, `retrospective_window.py`)

- `_auto_refresh` раз в 2 секунды сравнивает `Store.change_token()` вместо
  полного `Store.stats()`: в покое окна не читают таблицы и не гоняют
  `quick_check`; при изменении БД (коммит другого соединения) токен
  меняется, и окна перестраиваются как раньше.
- Замер на БД 1.44 МБ (3000 записей, 20 итераций): `check_connection()` —
  92.0 мс, `stats()` без `quick_check` — 5.9 мс, `change_token()` —
  0.044 мс.

#### Замеры разбора (синтетика: 8 датчиков × 3 фильтра, медиана 3 прогонов)

| Сценарий | До | После | Ускорение |
|---|---|---|---|
| 6 архивов × 4000 отсчётов (3.1 МБ), первый разбор | 0.98 с | 0.94 с | ≈ 4 % |
| те же архивы, повторный разбор (дубли) | 0.94 с | 0.79 с | ≈ 16 % |
| 4 архива × 16000 отсчётов (7.8 МБ), повторно | 1.97 с | 1.85 с | ≈ 6 % |
| 24 мелких архива (512 отсчётов), первый разбор | 1.76 с | 1.71 с | ≈ 3 % |

Основное время разбора — распаковка ZIP, разбор `.rd2` и FFT, поэтому
выигрыш скромный; максимальный эффект даёт повторный разбор уже
загруженных архивов (пропуск `sha256` и FFT).

#### Тесты и документы

- `tests/test_store.py` — 42 теста (добавлены: пропуск DDL при актуальной
  схеме, `commit=False` до батч-коммита, сохранение записей при ошибке в
  savepoint, пропуск `extract_levels` для полного дубля, дозаполнение
  частичного дубля, `stats()` без `quick_check`, `check_connection()` с
  `quick_check`, `change_token()` при изменениях и недоступной БД);
  `tests/test_monitor.py` — 60 тестов (статистика зон, перенос колонок,
  сортировка по всем заголовкам, панель зон в нижнем правом углу, батч-коммит
  сканера, автообновление по токену); `tests/test_retrospective.py` — 53
  теста (автообновление по токену); всего **437 тестов**.
- Обновлены `README.md`, `KODA.md`, `AGENTS.md`, `docs/STATUS.md`,
  `docs/KUBATRON_MONITOR.md`, `docs/KUBATRON_IMPLEMENTATION_PLAN.md`,
  `docs/ARCHITECTURE.md`.

---

## [1.17.0] — 2026-12-16

### 🔄 Monitor читает только БД, сканирование папки — в Retrospective

#### Выбор и парсинг сетевой папки перенесён в Retrospective (`retrospective_window.py`)

- Вверху окна Retrospective — панель сканирования: кнопка **«Путь к
  архивным записям»** (диалог выбора папки), текущий путь с подсказкой,
  **«Проверить сейчас»**, кнопка **«Журнал»** и статус с обратным отсчётом
  до следующей проверки (`Последняя проверка: ЧЧ:ММ:СС · следующая через
  ММ:СС`).
- Фоновая служба `MonitorService` запускается из окна Retrospective:
  интервал 30 минут из `config/monitor.json`, дата запуска — `date.today()`
  при старте/смене пути, далее по смене суток; путь хранится в
  `~/.kubatron_settings.json` (`monitor_path`, прочие ключи не затираются).
- События службы (`log`, `scan_started`, `scan_finished`) идут через
  `queue.Queue` и `root.after(150, _drain_scan_events)`; по завершении
  скана список ВЭУ и график обновляются автоматически.
- Журнал сканирования — отдельное сворачиваемое окно (`Toplevel`), чтобы не
  отнимать высоту у графика и сводки; теги `error`/`new`/`warn`/`time`.
- `close()` / `close_retrospective_window()` / `_on_close` / `mainloop`
  останавливают фоновую службу и отменяют таймеры.

#### Окно Monitor — только БД (`monitor_window.py`)

- Убраны кнопка «Путь к архивным записям», путь, «Проверить сейчас»,
  статус, системный журнал и зависимость от `MonitorService`; Monitor
  читает только SQLite (`Store`).
- Верхняя панель: заголовок «KUBATRON – Monitor · рейтинг 57 ВЭУ по БД»,
  кнопка «Обновить», автообновление раз в 2 секунды при изменении БД
  (`_auto_refresh`, сравнение подписи `Store.stats()`).
- Заголовки колонок: «Общее вибросостояние ВЭУ, мм/с (среднее замеров по
  датчикам 01–08)» · «Среднее, мм/с · датчик» · «Записей» · «Тренд».
- Нижняя панель выбранной ВЭУ: «WTGxx • записей в БД: N • период •
  общее среднее: X.XX мм/с», по каждому датчику 01–08 — зона ISO по
  среднему, среднее значение замеров в точке (мм/с) и доля датчика в
  общем вибрационном состоянии ВЭУ (%); поясняющая строка «Среднее
  значение замеров в точке (мм/с) и зона ISO по среднему · % — доля
  датчика в общем вибрационном состоянии ВЭУ (по всем замерам ВЭУ в БД)».
- Бейджи `NEW` / `⚠ NEW`: свежесть по `created_at` за последние 24 часа,
  WARNING — по пути импорта (`WARNING RAWDATA` / `WARNING SPECTRA`).

#### Общее вибросостояние ВЭУ (`kubatron/monitor/ranking.py`)

- По каждой ВЭУ агрегируются **все** её записи в БД: для датчиков 01–08
  считаются средние значения виброскорости (мм/с), зоны ISO по среднему
  и доли датчиков (`shares`, %) — среднее датчика / сумма средних по 8
  датчикам × 100 %.
- **Общее вибросостояние** (`overall_velocity`) = среднее арифметическое
  средних по датчикам 01–08; по нему строится шкала, цвет и сортировка
  (строго по убыванию, пустые ВЭУ — в конце). `max_velocity` оставлен как
  свойство-совместимость.
- Тренд общего состояния: хронологический ряд записей ВЭУ делится пополам,
  сравниваются средние уровни второй и первой половины (`up` ↑ ухудшение,
  `down` ↓ улучшение, `flat` =, `none` — меньше двух записей).
- `TurbineRank` расширен полями `record_count`, `overall_velocity`,
  `shares`, `first_recorded_at`, `last_recorded_at`; `_mean` округляет до
  1e-6, чтобы границы зон (2.3 / 4.5 / 7.8) не смещались шумом float.
- `build_ranking(..., fresh_ids=None, warning_ids=None, fresh_hours=24.0,
  now=None)`: явные наборы ID имеют приоритет, иначе свежесть/WARNING
  определяются по БД.

#### Производительность разбора и импорта (шаги 1–2)

- **Векторизация парсинга каналов** (`kubatron/parsers/channel_data.py`):
  `parse_numeric_rows()` разбирает числовые строки через `np.loadtxt`
  (`usecols=(0,1,2)`, `dtype=float`, `comments=None`); при пустом/нечисловом
  поле, разном числе столбцов, `nan`/`inf` или переполнении int64 —
  откат на прежний построчный цикл с точными `dropped_rows`/`invalid_rows`.
  Используется в `parse_channel_text`, `RD2Parser`, `RD2ParserFromContent`.
- **Один Store и одно соединение на пакет**: `Store.ensure_schema(conn)`
  вместо повторного `executescript(SCHEMA)`; `Store.upsert_record(...,
  conn=None)` и `import_parsed_archive(..., conn=None)` принимают общее
  соединение; `_parse_worker` в `main.py` открывает `Store.open()` и
  `store.connect()` один раз на пакет; `scan_and_import` — одно соединение
  на скан. Обратная совместимость вызовов без `conn` сохранена.
- **Однократный sha256 на физический файл**: `main.py` и
  `kubatron/monitor/scanner.py` (`hash_cache`, `hash_used`) считают
  `file_sha256` один раз; первой записи файла передаётся хэш, последующим
  (RWD-контейнер) — пустой, чтобы не ломать дедупликацию по `file_hash`
  (`Store.upsert_record` нормализует пустую строку в `None`).
- **Потоки на каналы внутри архива** (`ArchiveReader._read_zip_handle`,
  `MultiSensorRD2Parser._parse_zip`): пул `ThreadPoolExecutor` при
  `PARALLEL_MIN_CHANNELS = 4` каналах, `MAX_PARSE_WORKERS = 4`, `cpu_count > 1`;
  каждый воркер открывает свой `ZipFile`, результаты применяются в исходном
  порядке (каналы, ошибки, метаданные).
- **Потоки на FFT** (`kubatron/store/ingest.py: extract_levels`): расчёт
  виброскорости по датчикам 01–08 в пуле до 4 потоков при ≥ 100 000
  отсчётов; `get_sensor_data` вызывается в главном потоке, порядок
  `SensorLevel` — 01…08.
- **`executemany` для уровней датчиков** (`Store._upsert_record`): 8 отдельных
  `conn.execute` в цикле заменены одним `conn.executemany` по списку строк
  (тот же SQL, тот же порядок, `commit()` на месте; `_merge_missing_levels`
  не изменён).
- Замер на реальных архивах (`D:\RAW_DATA`, 6 CPU): плоский ZIP 7.7 МБ —
  1.40 → 0.84 с (1.7×), RWD-контейнер 38.7 МБ (5 записей) — 12.15 → 3.81 с
  (3.2×), `extract_levels` — 53 → 21 мс (2.6×), полный `scan_and_import`
  RWD с записью в БД — 4.33 с (ранее ≈ 13.5 с с учётом sha256 на каждую
  запись).

#### Тесты и документы

- `tests/test_monitor.py` — 48 тестов (средние по всем записям, общее
  состояние, доли %, тренд по половинам, свежесть/WARNING из БД, окно без
  сканера, колонка «Записей», нижняя панель с %, один sha256 на RWD и общее
  соединение); `tests/test_retrospective.py` — 52 теста (панель сканирования,
  путь, статус, журнал, завершение скана); `tests/test_kubatron_parser.py` —
  36 тестов (быстрый путь/fallback, параллельный и последовательный разбор
  идентичны, порядок ошибок); `tests/test_store.py` — 31 тест (ленивая
  схема, общее соединение, один Store/хэш на файл, потоки FFT, `executemany`
  для уровней); всего **413 тестов**.
- Обновлены `docs/KUBATRON_MONITOR.md`, `README.md`, `KODA.md`,
  `AGENTS.md`, `docs/STATUS.md`, `docs/ARCHITECTURE.md`,
  `docs/KUBATRON_IMPLEMENTATION_PLAN.md`.

---

## [1.16.0] — 2026-12-16

### 📡 KUBATRON – Monitor: оперативный мониторинг 57 ВЭУ (24/7)

#### Главное окно (`main.py`)

- **Три равные по ширине кнопки** в верхней строке правой панели
  (`_add_right_panel`): «Выбрать архивы» | «Retrospective» | «Monitor»
  (область 0.72…0.98, ширина ≈0.084, зазор 0.004, высота 0.03).
  Кнопка «Monitor» (`monitor_btn`, `_show_monitor`) открывает окно
  мониторинга `open_monitor_window(master=self._progress_master())`;
  `monitor_btn` добавлен в `_iter_buttons()` (блокировка на время разбора).
- **Чекбоксы списка архивов крупнее (~×2 по стороне):** маркер
  `CHECKBOX_MARKER_SIZE = 42` pt² (было 9 при шрифте 6 — сторона 6.5 pt
  против 3 pt), `CHECKBOX_FRAME_LINE_WIDTH = 1.5`,
  `CHECKBOX_CHECK_LINE_WIDTH = 2.0`, `frame_props`/`check_props` в
  `_update_checkboxes`. Колонки строки пересчитаны, чтобы подписи, зоны
  датчиков, `#номер` и `мм/с` не перекрывались (`_layout_archive_rows`):
  маркер x=0.018, подпись x=0.045, зоны x=0.60 + шаг 0.022, номер x=0.785,
  `мм/с` x=0.998.

#### Конфигурация и ядро мониторинга (`config/monitor.json`, `kubatron/monitor/`)

- **`config/monitor.json`** — все параметры опроса: интервал 30 минут,
  4 подкаталога (`PERIODIC RAWDATA`, `PERIODIC SPECTRA`, `WARNING RAWDATA`,
  `WARNING SPECTRA`), расширения `.zip/.rd2/.rw2`, 57 ВЭУ, шкала 0…10 мм/с,
  `delta_epsilon = 0.01`. Пороги зон A/B/C/D берутся только из
  `config/quality_gates.json`.
- **`kubatron/monitor/config.py`** — `load_monitor_config`, `poll_interval_seconds`,
  `find_monitor_config_path` (env `KUBATRON_MONITOR_CONFIG`, репозиторий, пакет),
  `MonitorConfigError`, `reload_monitor_config`.
- **`kubatron/monitor/scanner.py`** — быстрый обход огромной папки:
  `os.walk` с `onerror` (ошибки доступа к сетевой папке не роняют скан),
  пропуск веток `YYYYMM/DD`, `YYYY-MM-DD`, `DD.MM.YYYY` старше даты запуска,
  только 4 маркерных папки (нормализация `WARNING_RAWDATA` → `WARNING RAWDATA`),
  метаданные из имени/пути без открытия архива (`WTGxx`,
  `SMP_YYYYMMDD_NNNNN`, `SMP_RWD_YYYYMMDD`), сверка с БД по ключу
  `(WTG, № записи, дата)` и `source_path` до парсинга, группировка 24 файлов
  `.rd2` одной записи в один кандидат, импорт через `import_parsed_archive`
  (виброскорость 10–1000 Гц по датчикам 01–08, зоны A/B/C/D), флаги WARNING,
  пропуск старых записей, ошибки отдельных файлов копятся в `ScanResult.errors`.
- **`kubatron/monitor/ranking.py`** — рейтинг 57 ВЭУ (WTG01…WTG57):
  последние 2 записи ВЭУ хронологически, тяжесть = максимальная виброскорость
  среди датчиков 01–08, худший датчик, `Δ` и тренд (`up` ↑ ухудшение,
  `down` ↓ улучшение, `flat` =, `none` —), флаги `is_new`/`is_warning`,
  сортировка `(max is None, -max, wtg_number)` — худшая ВЭУ сверху, пустые
  в конце; многоцветная шкала `GRADIENT_STOPS` (бирюзовый → зелёный → жёлтый
  → оранжевый → красный → пурпурный), `gradient_color`, `scale_fraction`,
  `format_trend`, `format_velocity`.
- **`kubatron/monitor/service.py`** — `MonitorService`: фоновый поток-демон
  с интервалом 30 минут, `startup_date = date.today()` при старте/смене пути,
  «Проверить сейчас» (`check_now`, флаг `_force`), события `log`,
  `scan_started`, `scan_finished` через callback → очередь UI, путь хранится
  в `~/.kubatron_settings.json` под ключом `monitor_path` (прочие ключи не
  затираются).

#### Окно Monitor (`monitor_window.py`)

- Тёмная стилистика Retrospective; верхняя панель: «Путь к архивным записям»
  (диалог выбора папки), текущий путь с подсказкой, «Проверить сейчас»,
  статус «Последняя проверка: ЧЧ:ММ:СС · следующая через ММ:СС».
- Скроллируемый дашборд 57 ВЭУ: строка `[ВЭУ] | [бейдж NEW / ⚠ NEW] |
  [градиентная шкала 48 сегментов] | [макс. мм/с · худший датчик] |
  [время последней записи] | [тренд ↑/↓/= и Δ]`; на шкале — вертикальные
  пунктирные линии порогов A/B/C (2.3 / 4.5 / 7.8 мм/с); сортировка
  автоматически пересчитывается после каждого скана.
- Клик по строке открывает нижнюю панель по всем 8 датчикам (зона и мм/с
  последней записи, заголовок с № записи, датой, RPM, кВт) и кнопку
  «Открыть в Retrospective» — переход к выбранной ВЭУ (без текстовых
  рекомендаций и советов по остановке).
- Внизу — сворачиваемый системный журнал: время сканирования, новые файлы
  (`+ WTG35 #36106 …`), предупреждения `⚠ WARNING`, ошибки доступа к сетевой
  папке; фоновый парсинг не блокирует интерфейс.
- Окно Monitor — единственное (singleton `open_monitor_window` /
  `close_monitor_window`), повторный вызов поднимает существующее.

#### Retrospective и переход из Monitor (`retrospective_window.py`)

- `open_retrospective_window(..., wtg_id=...)` и `RetrospectiveWindow.select_wtg(wtg_id)`:
  выбор ВЭУ по точному id или номеру (`WTG5` = `WTG05`) при создании окна и
  в уже открытом singleton-окне; Monitor передаёт родителем главное окно
  приложения, поэтому Retrospective не закрывается вместе с Monitor.

#### Тесты и документы

- Новый `tests/test_monitor.py` — 46 тестов: конфигурация, метаданные,
  сбор кандидатов (фильтр дат, старые ветки, WARNING, группировка `.rd2`),
  импорт ZIP/каталога `.rd2`, дубли и ошибки, рейтинг 57 ВЭУ (сортировка,
  дельта/тренд, свежие/аварийные записи, цвета), настройка пути и
  `MonitorService`, окно Monitor (строки, пороги, бейджи, детали, переход
  в Retrospective, статус, журнал, singleton).
- `tests/test_ui_smoke.py` — 72 теста: 3 равные кнопки, кнопка Monitor,
  крупные чекбоксы; `tests/test_retrospective.py` — 47 тестов: `select_wtg`,
  `initial_wtg`, переключение ВЭУ в singleton-окне.
- Всего 387 тестов; `docs/KUBATRON_MONITOR.md` — описание модуля; версия
  1.16.0, документы актуализированы.

---

## [1.15.0] — 2026-12-16

### 🪟 Компактное окно прогресса и доработки Retrospective

#### Окно прогресса (`progress_window.py`, `main.py`)

- **`ParseProgressWindow` уменьшено вдвое:** `340×230` (минимум `300×190`)
  вместо `640×420`; уменьшены шрифты, отступы и журнал (`Consolas 8`).
- **Центрирование:** `_center_on_parent()` ставит окно по центру главного
  окна KUBATRON (если его размеры ещё не известны — по центру экрана),
  позиция сохраняется в `_placement`; окно поднимается (`lift`).
- Окно создаётся заново при каждой новой загрузке архивов
  (`_show_progress` закрывает предыдущее и открывает новое).

#### Retrospective (`retrospective_window.py`, `main.py`)

- **Кнопки «Обновить» и «Экспорт CSV»** перенесены из правого края в строку
  датчиков — сразу после чекбоксов 01–08 (`refresh_btn`, `export_btn`).
- **Хронологическая сортировка:** `sort_records_chronologically()` и
  `chronological_key()` упорядочивают записи по дате/времени (год, месяц,
  день, время) независимо от формата `recorded_at` (ISO и `ДД.ММ.ГГГГ`) и
  порядка строк в БД; `_refresh_records` всегда применяет её, сортировка
  колонки «Дата и время» также сравнивает `datetime`. Исправлен баг WTG7,
  где ноябрьские записи 2026 года оказывались после декабрьских.
- **Окно Retrospective — единственное:** `open_retrospective_window()`
  (singleton `_retro_window`/`_retro_root`) при повторном вызове поднимает
  уже открытое окно; `main._show_retrospective` передаёт `master` главного
  окна (`Toplevel` в его цикле событий); добавлена `close_retrospective_window()`.
- **Статистика зон всегда включена:** чекбокс «Статистика зон» удалён
  (`_zones_var`, `_set_zones_visible`, ключ `retro_zones` в настройках);
  гистограмма A/B/C/D справа от таблицы строится всегда.
- **Легенда гистограммы** перенесена под слово «Датчики» (`xlabel` с
  `labelpad=2`, `bbox_to_anchor=(0.5, -0.24)`, `subplots_adjust`), больше не
  перекрывает шкалы и подписи «н/д N».
- **Тултип зон:** `format_zone_tooltip` поясняет, что это записи в БД —
  «Датчик 06 | Зона B: 12 из 51 записей в БД (23.5 %)», для `NOT_COMPUTED` —
  «нет данных: 5 из 51 записей в БД», при пустой выборке — «нет записей в БД».
- **Границы годов на графике:** `_draw_year_boundaries()` рисует
  полупрозрачный пунктир (`YEAR_LINE_COLOR`, `alpha=0.45`) с подписями годов
  («2025», «2026», автоматически 2022…2024 и любые другие годы из данных) в
  обоих режимах оси X: по датам — на 1 января (первый год — на первой дате),
  в равномерном режиме — на первой записи года.
- `AutoDateLocator(minticks=3, maxticks=8)` — убран warning на диапазонах
  в несколько лет.
- **Фикс «Фикс. шаг + прокрутка» сжимал график:** `_update_uniform_ticks()`
  ставит тики только внутри `xlim` (крайняя подпись `№…` больше не вылезает
  за ось), `_update_year_visibility()` скрывает линии и подписи годов вне
  окна 30 записей — `tight_layout` больше не резервирует пустое поле справа,
  ширина осей одинакова во всех режимах.

#### Скрытые инструменты (`main.py`)

- **Кнопки «Огиб.», «Кепстр», «Заключение и прогноз» скрыты по умолчанию**
  (`_tools_visible = False`, `_hidden_tool_buttons`).
- **Ctrl+Alt+Shift+Home** (и `Ctrl+Alt+Shift+KP_Home`) показывает их и
  снова скрывает: в TkAgg — `bind_all('<Control-Alt-Shift-Home>')` на
  виджете окна (работает независимо от фокуса), для не-Tk backend'ов и
  тестов — резервный `mpl_connect('key_press_event')`
  (`_on_key_press` → `_is_hidden_tools_hotkey`, порядок модификаторов
  любой, `control` = `ctrl`). Двойного срабатывания нет: при активной
  Tk-привязке mpl-обработчик игнорирует событие.
- Методы: `_setup_hidden_tools()` (скрыть + привязать клавишу),
  `_toggle_hidden_tools()` / `_set_tools_visible(visible)`,
  `_on_hidden_tools_hotkey(event)`, `_bind_hidden_tools_hotkey()`.
- После показа кнопки работают как положено: «Заключение и прогноз» —
  в 2D и 3D; «Огиб.» / «Кепстр» — по правилам 24/26 (только 2D).
  Переключение 2D/3D и блокировка UI видимость не сбрасывают.
  `env_btn` и `cep_btn` добавлены в `_iter_buttons()` для блокировки на
  время разбора.

#### Тесты и документы

- `tests/test_retrospective.py` — 44 теста: `TestChronologicalOrder` (3),
  `TestYearBoundaries` (4, включая скрытие подписей вне окна),
  `TestToolbarAndSingleton` (2), регрессия ширины графика в режиме окна,
  легенда под «Датчиками», постоянная видимость гистограммы, обновлённый
  тултип.
- `tests/test_ui_smoke.py` — 69 тестов: компактное окно прогресса и
  центрирование, повторное создание окна при каждой загрузке; скрытые
  инструменты (по умолчанию скрыты, разбор комбинации, mpl-событие,
  Tk `bind_all`, работа после показа, сохранение видимости в 2D/3D).
- Всего 335 тестов; версия 1.15.0, документы актуализированы.

---

## [1.14.0] — 2026-12-16

### 🪟 Окно прогресса разбора и доработки Retrospective (M6/M9)

#### Новое

- **`progress_window.py` — `ParseProgressWindow`** (`tk.Toplevel`):
  - `ttk.Progressbar` (0…100 %), счётчик «N из M (P%)» и заголовок
    «Загрузка архивов: N из M»;
  - кнопка «Отмена» (закрытие крестиком тоже трактуется как отмена);
  - журнал `tk.Text` с цветными строками: `✓` — архив разобран,
    `RWD →` — контейнер прочитан через M0 `ArchiveReader`,
    `✗` — ошибка, `SQLite: +1 запись` / `SQLite: дубль` — запись в БД.
- **`main.py`:**
  - верхняя полоса прогресса и кнопка «Отмена» на matplotlib (`progress_ax`,
    `_progress_fill`, `_progress_text`, `cancel_btn`, `_add_progress_bar`)
    удалены — прогресс показывает отдельное окно `ParseProgressWindow`;
  - `_parse_worker` не трогает Tk: события идут через `queue.Queue`
    (`_emit_progress`), главный поток забирает их в `_poll_parsing`
    (`_drain_progress_events`);
  - `_store_archive` возвращает отчёт импорта, `_store_report_text`
    формирует строку журнала (+1 запись / дубль / ошибка);
  - `_save_last_dir` не затирает прочие ключи `~/.kubatron_settings.json`
    (общий файл с настройками Retrospective).
- **`retrospective_window.py` — 4 чекбокса в полосе режимов** (короткие
  подписи + tooltip, состояние сохраняется в `~/.kubatron_settings.json`):
  - «По порядку записей» (выкл.) — равномерная шкала X = 0…N−1 вместо дат,
    тики `№43865 / 05.11 08:27` через `FuncFormatter`, `MultipleLocator`;
  - «Фикс. шаг + прокрутка» (выкл., активен только при «По порядку записей») —
    окно 30 записей (`ax.set_xlim(start, start+30)`), `ttk.Scrollbar`
    под графиком и прокрутка колесом мыши по X;
  - «Подсветка записи» (вкл.) — клик по строке таблицы → маркеры по
    включённым датчикам и вертикальная линия, мигание с таймером 400 мс;
  - «Статистика зон» (вкл.) — `tk.PanedWindow(HORIZONTAL)`: таблица 65 % /
    гистограмма 35 %; снятие — правая панель скрывается.
- **Гистограмма зон A/B/C/D справа от таблицы:** 8 групп × 4 столбца
  цветов `ZONE_COLORS`; доли от общего числа записей ВЭУ; подписи —
  количество записей над столбцом; `NOT_COMPUTED` — серой подписью
  «н/д N» под группой; tooltip при наведении: «Датчик 06 | Зона B:
  12 из 51 (23.5 %)».
- **Улучшения Retrospective:**
  - `NOT_COMPUTED` в колонке зон → «—» (серая строка, если зон нет вовсе);
  - разрывы линий на графике (`nan`) и серые маркеры `×` на уровне 0
    для пропусков;
  - ось Y: верхняя подпись `>7.8 (D)` вместо `D`;
  - заголовок с периодом записей: `01.10.2025 – 12.12.2025` + число записей;
  - обратная связь «график → таблица»: клик по точке выделяет строку
    и прокручивает к ней; двойной клик по графику — сброс выделения/масштаба;
  - фильтр по датам «с / по» (ДД.ММ.ГГГГ) и кнопка «Сброс»;
  - кнопка «Экспорт CSV» — текущая таблица и статистика зон (`;`, utf-8-sig);
  - прореживание маркеров `markevery` при 500+ записях.
- **Тесты:** `tests/test_retrospective.py` — 33 теста (чекбоксы, равномерная
  шкала, окно 30 записей и скроллбар, подсветка/мигание/клик, гистограмма
  и tooltip, `NOT_COMPUTED`, подписи осей и заголовок, фильтр дат, CSV,
  сохранение настроек, `markevery`, регрессия шкалы дат до 1970 года);
  `tests/test_ui_smoke.py` — 62 теста (прогресс-окно, журнал, `_save_last_dir`
  без потери `retro_*`, строки отчёта SQLite); `tests/conftest.py` —
  изолированная БД для UI-тестов (`KUBATRON_SQLITE_DB`).
- **Документы:** `docs/KUBATRON_ANALYSIS_PROMPT.md` — шапка приведена к
  v1.14.0; `KODA.md`, `docs/STATUS.md`, `README.md`, `AGENTS.md`,
  `docs/KUBATRON_IMPLEMENTATION_PLAN.md`, `docs/ARCHITECTURE.md` —
  актуализированы (317 тестов).

---

## [1.13.0] — 2026-12-15

### 🗄 M6: локальная БД SQLite и окно Retrospective

#### Новое

- **`kubatron/store/`** — локальное хранилище SQLite (только stdlib `sqlite3`):
  - `store.py` — `Store`, `SensorLevel`, `RecordRow`, `default_db_path()`,
    `format_db_stats()`, `format_size()`, `wtg_sort_key()`;
  - `scales.py` — пороги зон из `config/quality_gates.json` (`2.3/4.5/7.8`),
    `zone_for_velocity()`, кусочно-линейная шкала `velocity_to_level()` (0…4);
  - `ingest.py` — `record_metadata()`, `extract_levels()`, `import_parsed_archive()`,
    `import_archive()`, `import_paths()`, `file_sha256()`.
- **Схема БД (3 таблицы):** `turbines`, `records`, `sensor_levels` + индексы;
  WAL, `foreign_keys=ON`, `synchronous=NORMAL`. Файл — `data/kubatron.sqlite3`.
- **Дедупликация:** `UNIQUE (wtg_id, record_number, recorded_at)` и `file_hash`
  (sha256 архива); повторное открытие архива не создаёт дублей.
- **Автозапись при открытии архивов:** фоновый разбор в `main.py`
  (`_parse_worker` → `_store_archive`) записывает каждую запись в БД.
- **Виброскорость в БД:** по датчикам 01–08 максимум из каналов HIGH и FILTER
  (полоса 10–1000 Гц, `v = a/(2πf)`, прямоугольное окно — как в UI);
  канал LOW запрещён (ниже 10 Гц); нет данных → `NOT_COMPUTED`.
- **`retrospective_window.py`** — окно Retrospective: выбор ВЭУ (WTG1 … WTG57),
  чекбоксы датчиков 01–08, график виброскорости с кусочно-линейной шкалой
  зон A/B/C/D равной высоты, таблица записей (№, дата/время, RPM, кВт, зоны
  и мм/с по 01–08), сводка динамики (последнее, мин/макс, Δ, наклон мм/с/нед),
  строка состояния БД (подключение, путь, вес, всего записей, ВЭУ).
- **Кнопка «Снимок» заменена на «Retrospective»** в правой панели главного
  окна; `_save_snapshot()` сохранён для ручного вызова из кода.
- **RWD-контейнеры (`SMP_RWD_*.zip`):** `parsers/archive_adapter.py` —
  адаптер `RecordData` (M0 `ArchiveReader`) к API `MultiSensorRD2Parser`;
  `main._parse_worker` при ошибке старого парсера читает архив через M0,
  поэтому записи WTG56 из RWD-контейнеров открываются и попадают в БД.
- **Окно Retrospective:** тёмные стили `Combobox`/`Checkbutton` (читаемые
  значения), автообновление раз в 2 с при появлении новых записей в БД.
- **Выбор любой ВЭУ из списка:** все переменные Tk (`StringVar`/`BooleanVar`)
  создаются с `master=root` окна Retrospective. В главном окне KUBATRON уже
  есть Tk-корень (TkAgg), и переменные без `master` привязывались к чужому
  интерпретатору — список «залипал» на WTG1. Дополнительно изменение
  переменной обрабатывается через `trace_add` (надёжнее события
  `<<ComboboxSelected>>`), а `refresh()` сохраняет выбранную ВЭУ и
  перечитывает её записи.
- **Цвета датчиков под чекбоксами:** под каждым чекбоксом 01–08 — цветная
  полоса цвета датчика (та же палитра, что у линии на графике), подпись
  чекбокса — светлым оттенком того же цвета. Полоса остаётся видимой и при
  снятой галочке. Легенда внутри графика убрана (не перекрывает данные,
  цвета читаются в панели датчиков).
- **`tests/test_store.py`** — 25 тестов: шкала зон, хранилище, дедупликация
  с дозаполнением датчиков, импорт архивов, RWD-контейнеры, помощники
  Retrospective.
- **`tests/test_retrospective.py`** — 9 тестов: два Tk-корня (как в
  приложении), выбор другой ВЭУ через combobox и через переменную,
  возврат к первой ВЭУ, `refresh()` с новой записью, цветные полосы
  под чекбоксами и их сохранение при снятии галочки, отсутствие легенды
  в графике.

---

## [1.12.0] — 2026-12-13

### 📚 Документы разработки и автономность от чужого проекта

Функциональность не менялась: добавлен полный комплект инженерной
документации, чтобы разработку можно было продолжить без чтения
посторонних репозиториев, и проведена очистка рабочей папки.

#### Новое

- **`docs/KUBATRON_PARSER.md`** — M0: путь данных от ZIP до `ChannelData`,
  два формата архива, шапка записи, отброшенные строки, объекты,
  CRC-32, пример API и список тестов.
- **`docs/KUBATRON_QUALITY.md`** — M1/M4: гейты, статусы
  `PASSED/FIRED/NOT_EVALUATED/ERROR`, матрица запрещённых методов,
  режимы `TEST/WORKING/STANDSTILL/UNKNOWN`, аудит зон ISO.
- **`docs/KUBATRON_GUIDE.md`** — инженерная справка: частотный план
  каналов, физическая модель SG3.X, формулы кинематики и подшипников,
  статусы чисел зубьев, разрешимость и коллизии, M5, карта датчиков,
  конфиги, 19 категорических запретов.
- **`docs/KUBATRON_DATA_FINDINGS.md`** — измеренные факты: структура
  выборки, телеметрия (Layout 8, Config 188, Wind Speed 0, RPM 1114–1128),
  наблюдаемость спектральных компонент, Service Panel, формат `.med`,
  открытые вопросы. В репозитории — только `test_data/m2_record/`.
- **`docs/KUBATRON_ANALYSIS_PROMPT.md`** — инженерный промт анализа SMP12C
  (версия 2.0): роль, формат, качество, частоты, сигнатуры,
  дифдиагностика, отчёт, запреты. Все ссылки — на этот репозиторий.
- **`docs/KUBATRON_IMPLEMENTATION_PLAN.md`** — детальный план M0–M10
  с критериями приёмки и **проект M6**: схема SQLite, индексы,
  дедупликация, оценка объёма (~180 МБ/год на 57 турбин), baseline,
  риски.

#### Изменено

- **`docs/STATUS.md`** — версия 1.12.0, новые документы в структуре,
  исправлено имя `zones.py` → `zone_audit.py`.
- **`KODA.md`** — шапка v1.12.0, структура `docs/` с новыми файлами.
- **`README.md`**, **`AGENTS.md`** — версия 1.12.0.
- **`docs/KUBATRON_CORE.md`**, **`docs/ARCHITECTURE.md`** — ссылки на
  новые документы.

#### Очищено

- Удалены пользовательские артефакты вне git: `kubatron_*.png`,
  `kubatron_conclusion_*.md`, `cascade_spectrum.png`, `stdout.txt`,
  `stderr.txt`, кэши `__pycache__` и `.pytest_cache`.

---

## [1.11.1] — 2026-12-13

### 🧭 Единый источник версии и статуса

Функциональность не менялась — исправлены расхождения в метаданных,
из-за которых разные агенты и разработчики видели разную картину проекта.

#### Новое

- **`docs/STATUS.md`** — единственный канонический статус: версия, число
  тестов, таблица этапов **M0–M10** (что готово, что частично, что не
  начато), следующий приоритет, команды проверки и предупреждение о том,
  чем проект **не** является.
- **`AGENTS.md`** — короткая точка входа для сторонних агентов: где
  находится проект, что читать в каком порядке, жёсткие правила,
  предупреждение о чужом репозитории `D:\Coding\pyton_pro` (KWF Prometheus).
- **`tests/test_version_consistency.py`** — 8 тестов: версия пакета,
  `APP_VERSION`, README, CHANGELOG, KODA.md, `docs/STATUS.md` и `AGENTS.md`
  обязаны совпадать; в статусе присутствуют все этапы M0–M10; в шапках
  документов нет устаревших версий.

#### Исправлено

- **`kubatron/__init__.py`**: `__version__` был `'1.0.0'` при приложении
  1.11.0 — теперь `'1.11.1'`; docstring описывает слои M0–M5, а не M0–M3.
- **`main.py`**: `APP_VERSION` больше не задаётся строкой, а берётся из
  `kubatron.__version__` — дублирование версии устранено.
- **`KODA.md`**: шапка показывала v1.8.0 и `APP_VERSION = '1.8.0'`, ядро
  называлось «M0–M3» — приведено к v1.11.1 и M0–M5; добавлено правило 28
  («единый источник версии и статуса»), обновлена структура проекта.
- **`README.md`**: добавлен блок идентификации проекта и ссылка на
  `docs/STATUS.md`; уточнено, что разработка и проверка — на Python 3.11.9.
- **`docs/KUBATRON_CORE.md`**: в шапку добавлен статус «M0–M5 готово,
  M6–M10 — план» со ссылкой на `docs/STATUS.md`.
- **`tests/test_ui_smoke.py`**: проверка `APP_TITLE` больше не хардкодит
  версию — сверяет с `main.APP_VERSION`, чтобы релиз не ломал тест.

---

## [1.11.0] — 2026-12-13

### 🌀 Кепстр на экране (2D)

#### Новое

- **Кнопка «Кепстр»** рядом с «Огиб.»: кепстр текущего канала прямо
  в главном окне. По X — кефренция 0–50 мс, по Y — знакопеременная
  амплитуда кепстра (не g и не мм/с).
- **Линии периодов повторения из модели M2**: 1/GMF3 ≈ 1.8 мс,
  1/(2×BPFO) ≈ 3.8 мс, 1/BPFI ≈ 4.8 мс, 1/BPFO ≈ 7.7 мс при 1125 об/мин
  с подписями и ступенчатым понижением при конфликте.
- **Пики кепстра в консоли**: `cepstrum_peaks` печатает до трёх пиков
  в диапазоне 1–50 мс с частотой повторения и кефренцией.

#### Изменено

- Режимы «Огиб.» и «Кепстр» взаимоисключающие; оба выключаются при смене
  датчика/канала, переходе в 3D и в пустом состоянии.
- В кепстре кнопки «dB» и «g/мм/с» не переключают шкалу (сообщение
  в консоль), зоны ISO не рисуются, чекбоксы семейств скрыты.

### ⚡ Наблюдаемость ШИМ (2D)

- **Строка «ШИМ 2–4 кГц»** под кнопками канала для датчиков генератора
  (6–8): «видна целиком» (Fs 25.6 кГц), «частично 28 %» (Fs 5.12 кГц),
  «не видна» (Fs 2.56 кГц) — через `pwm_observability` ядра M5.
  Цвет строки: зелёный / оранжевый / красный.

### ⚠️ Предупреждение о подшипниках в обычном 2D

- **Плашка `BEARING_HF`**: для датчиков 4/7/8 при `HF/ref > 1` в спектре
  обычного 2D появляется «ВЧ 5–10 кГц: HF/ref = … — включите „Огиб.“
  для проверки подшипников». Отношение HF/ref кэшируется по записи.

### 🧭 Явное допущение по геометрии HSS

- **`assumed_sensors: [7, 8]`** у подшипника `SG3X_HSS`: для датчиков
  генератора линии BPFO/BPFI строятся по геометрии HSS как допущение.
- **Плашка в огибающей**: у датчиков 7/8 внизу графика — «BPFO/BPFI —
  допущение по геометрии HSS (геометрия генератора не подтверждена)».
  У датчика 4 (подтверждённая геометрия) плашки нет.

### 🖥 Индикатор ISO

- Подпись индикатора уточнена: «N.N мм/с · зона X · **запас до D: ×K**
  (M мм/с)» — вместо неоднозначного «до D: ×K».

### 🧾 Тесты и эталоны

- **+8 UI-тестов** (247 всего): кепстр (`test_cepstrum_toggle`,
  `test_cepstrum_requires_2d`, `test_cepstrum_disabled_on_3d_switch`,
  `test_cepstrum_blocks_db_and_velocity`,
  `test_cepstrum_and_envelope_mutually_exclusive`), ШИМ
  (`test_pwm_note_generator_sensors`), плашка ВЧ
  (`test_hf_badge_in_regular_2d`), допущение HSS
  (`test_hss_assumption_badge`).
- **Эталонные скриншоты v1.11**: `docs/releases/v1.11/shots/` — 18 кадров:
  13 базовых + 3 кадра огибающей + 2 кадра кепстра (датчики 4, 7).
- Версия приложения — **1.11.0**.

---

## [1.10.0] — 2026-12-13

### 📈 Спектр огибающей на экране (2D)

#### Новое

- **Кнопка «Огиб.»** рядом с «Hz»: спектр огибающей текущего канала
  прямо в главном окне. По X — 0–500 Гц, по Y — амплитуда огибающей
  в g (или dB re 1 mg при включённой логарифмической шкале).
- **Полоса демодуляции по датчику и Fs**: для датчиков 4/7/8
  (`HF_SENSORS`) — 5–10 кГц; для остальных — 1–5 кГц; при низком
  Найквисте — частичная полоса; если несущая не видна или разрешение
  `df > 1 Гц`, кнопка честно сообщает причину отказа.
- **Линии подшипников из модели M2**: BPFO/BPFI и 2×BPFO/2×BPFI
  подтверждённого подшипника SG3.X HSS (18 роликов, D=310, d=70)
  с подписями и значениями в Гц; для датчиков без подтверждённой
  геометрии выводится пояснение, а не выдуманные линии.
- **Плашка ВЧ-предупреждения**: при `HF/ref > 1` в полосе 5–10 кГц
  над графиком появляется строка с BPFO/BPFI для проверки.
- **Автозаголовок**: «огибающая 5–10 кГц, 0–500 Гц» в заголовке 2D-графика.

#### Изменено

- Чекбоксы семейств частот скрываются в режиме огибающей
  (там действуют линии подшипников); при переходе в 3D и при смене
  датчика огибающая выключается, чтобы не показывать старые данные.
- Кнопки «Y:», «dB», «Hz», «Огиб.» уплотнены, чтобы не заходить
  на правую панель.
- Версия приложения — **1.10.0**.

### 🧪 M5: методы анализа на модели частот M2

#### Новое

- **`kubatron/analysis/envelope.py`**: `select_envelope_band`,
  `compute_envelope` (полоса → Гильберт → модуль → rfft),
  `envelope_features` (BPFO/BPFI из `FrequencyModel`, только
  подтверждённые геометрии), `match_envelope_peaks` (поиск пика
  в окне ±max(2·df, неопределённость) со SNR и отклонением в %).
- **`kubatron/analysis/cepstrum.py`**: `compute_cepstrum`,
  `cepstrum_peaks` — кефренция → частота повторения 1/τ.
- **`kubatron/analysis/pwm.py`**: `pwm_observability` — какая часть
  полосы 2–4 кГц видна при данной Fs (полностью / частично / нет).
- **Секция `envelope` в `config/kubatron_frequencies.json`** и
  **подшипник `SG3X_HSS`** (verified, 18 роликов, D=310, d=70).

### 🚦 M4: режим работы записи

#### Новое

- **`kubatron/quality/operating_mode.py`**: `classify_operating_mode`
  → `TEST` / `WORKING` / `STANDSTILL` / `UNKNOWN` по порогам
  `quality_gates.json` (без подстановки номинала при отсутствии RPM).
- **Гейт `MODE_UNKNOWN`**: при неопределённом режиме тренды, сравнение
  с парком и базовой линией блокируются; в отчёте M1 появилось поле
  `operating_mode` (и в `summary()`).
- **`_record_wind_speed`** — скорость ветра из заголовка для отчёта
  о режиме.

### 🧾 Тесты и эталоны

- **+38 тестов**: `tests/test_m5_methods.py` (огибающая на синтетике,
  пик на частоте модуляции, кепстр, ШИМ), `tests/test_operating_mode.py`
  (все режимы и гейт), UI-тесты огибающей (`test_envelope_toggle`,
  `test_envelope_requires_2d`, `test_envelope_disabled_on_3d_switch`).
  Всего **239 тестов**.
- **Эталонные скриншоты v1.10**: `docs/releases/v1.10/shots/` — 16 кадров:
  13 базовых (пустое окно, датчики 3–8 в g и мм/с) + 3 кадра огибающей
  (датчики 4, 7 — 5–10 кГц; датчик 2 — 1–5 кГц).

---

## [1.9.0] — 2026-12-10

### 🔎 Чекбоксы семейств частот на 2D-спектре

#### Новое

- **Чекбоксы семейств частот** в правой панели (видны только в 2D):
  GMF1, GMF2, GMF3, BPFO, BPFI, 1X/2X, 50/100 Гц, ±GMF3, водила.
  Список свой для каждого датчика; галочка мгновенно перерисовывает спектр.
- **Полосы ±2 % вокруг характерных частот** (минимум ±0.4 Гц) —
  полупрозрачная заливка цвета группы датчика, поверх неё пунктирная линия
  с подписью.
- **Линии частот включены по умолчанию** при 2D-обработке (кнопка «Hz»
  горит зелёным); в 3D чекбоксы и линии скрыты.
- **Эталонные скриншоты v1.9**: `docs/releases/v1.9/shots/` — 13 кадров
  (пустое окно + датчики 3–8 в g и в мм/с) из реальной записи
  `test_data/m2_record`; генератор `tools/save_reference_shots.py`
  (offscreen `Agg`, без запуска GUI).

#### Изменено

- Легенда записей в правой панели уменьшена по высоте (0.11 вместо 0.20),
  чтобы освободить место чекбоксам частот.
- Версия приложения — **1.9.0** (`APP_VERSION`, заголовок окна, README).

### 🧭 Карта частот SG3.X по датчикам и подсказка по подшипникам

#### Новое

- **Модуль `analysis/sensor_map.py`**: кинематика SG3.X (GMF1/GMF2/GMF3,
  водила, подшипники HSS, промежуточного вала и опоры Солнца 1) с опорой
  1125 об/мин и пересчётом `K = rpm / 1125` от RPM записи.
- **Линии характерных частот привязаны к датчику**: кнопка «Hz» рисует
  частоты текущего датчика (1–3 — главный вал, 4–5 — быстроходный вал,
  6–8 — генератор) своим цветом группы; подписи кластеризуются и
  поднимаются ступенями, чтобы не перекрываться.
- **Сигнатура `BEARING_HF`** для датчиков 4, 7, 8: при росте СКЗ в полосе
  5–10 кГц выдаётся подсказка «Внимание! Рост высокочастотной вибрации…»
  с BPFO/BPFI подшипника HSS (130.6 / 206.9 Гц при 1125 об/мин),
  пересчитанными от RPM записи.
- **Ограничения канала HIGH** для датчиков 4/7/8 дополнены напоминанием,
  что подшипниковый контроль (5–10 кГц и огибающая) доступен только
  в FILTER.

#### Изменено

- Жёсткий список `CHAR_FREQS` (100 Гц, 541, 1082) удалён — вместо него
  карта датчиков; тест `test_char_freq_lines` проверяет привязку к датчику
  и пересчёт от RPM.

### 🎨 Косметика панели: режимы 50/50, скролл-лента, подсветка строк

#### Новое

- **Две кнопки режима 50/50** вместо одной переключающей: «2D анализ (N/1)»
  и «3D анализ (N/7)». Активный режим подсвечен синим (`#2196F3`),
  неактивный — серым (`#546E7A`); в скобках — число выбранных записей.
  Переход в 2D требует ровно одну отмеченную запись.
- **Скролл-лента списка архивов** справа от чек-боксов: ползунок
  пропорционален видимой части списка, перетаскивается мышью,
  при пустом/коротком списке скрывается.
- **8 букв зон ISO в строке списка** — по датчикам 1–8 в порядке номеров,
  цветом зоны (A/B/C/D), «·» для отсутствующего датчика. Номер записи
  вынесен отдельной колонкой `#NNNNN`, уровень `мм/с` — к правому краю.
- **Подсветка строк списка**: выбранные строки — бледно-голубой фон
  (`#BBDEFB`), строка под курсором — светлее (`#CFE8FB`): видно,
  куда нажимаешь и что уже отмечено.
- **Полоса «Загрузка архивов» вверху главного окна** с кнопкой «Отмена»
  в едином стиле приложения: заполнение, счётчик «N из M (P%)»,
  отмена прерывает фоновый разбор.
- **Лимит архивов за один разбор — 60** (`ARCHIVE_LIMIT`): если выбрано
  больше ZIP-файлов, лишние отбрасываются, чтобы ограничить буфер
  и время разбора. В заголовке списка видно действующее ограничение:
  «Архивы [limit: 60]: N».

#### Изменено

- Заголовок списка — только общее число принятых архивов: «Архивов: 27».
  При заданном лимите (`ARCHIVE_LIMIT`) — «Архивы [limit: 100]: 21».
  Диапазон вида «Архивы: 15 · 2-15» убран.
- Строка списка больше не дублирует номер записи в метке — он рисуется
  отдельной колонкой.
- Строка списка архивов показывает время записи:
  `01.09.2025 00:43:39 (WTG35) 1121rpm/2202kW`.
- Список архивов выровнен по левому краю и верху; шаг строк уменьшен вдвое
  (окно 14 строк вместо 7).
- Прокрутка списка — колесом мыши над областью списка или ползунком;
  кнопки ▲▼ удалены.
- Буква зоны в списке — жирная и в цвете зоны; уровень `мм/с` прижат
  к правому краю.
- Верхняя панель (датчики, Bands, Peaks, Y/dB/Hz) опущена под полосу
  загрузки, чтобы прогресс не перекрывал подписи.

#### Удалено и почищено

- Удалён каталог `test_data/cascade_extracted` — 384 файла `.rd2`
  (340 МБ), не использовавшиеся тестами. Для тестов M2/M3 остаётся
  `test_data/m2_record/` (24 файла).
- Убраны внешние ссылки и примеры импорта из сторонней кодовой базы:
  примеры в `kubatron/parsers/archive_reader.py` и `kubatron/quality/__init__.py`
  переведены на `kubatron.*`, битые ссылки в `analysis/diagnosis.py`,
  `config/*.json` и `kubatron/parsers/channel_data.py` заменены на
  актуальные разделы `docs/KUBATRON_CORE.md` и `docs/DIAGNOSTICS.md`.
- KUBATRON зафиксирован как автономный проект: правило 19 в `KODA.md`
  запрещает перенос кода и данных из других проектов без явного разрешения.

#### Тесты

- 195 тестов: проверки двух кнопок режима (подсветка, переход в 2D только
  с одной записью), заголовка «Архивов: N», колонки из 8 букв зон, номера
  записи отдельной колонкой, подсветки выбранных строк и строки под
  курсором, скролл-ленты (видимость, пропорции ползунка, перетаскивание),
  лимита архивов (60 по умолчанию, обрезка выбора, отключение нулём).

### 🎨 Косметика панели: зоны датчиков, прогресс разбора с отменой

#### Новое

- **Цветные полосы зон под кнопками датчиков (2D).** В 2D-режиме под каждой
  кнопкой датчика 1–8 рисуется полоса зоны ISO той записи, что выбрана:
  A зелёная, B жёлтая, C оранжевая, D красная. Полоса видна до построения
  графика — диагност сразу оценивает состояние всех датчиков.
- **Нейтральные кнопки датчиков в 3D.** В каскадном режиме кнопки серые
  (выбранный датчик тёмный, остальные светло-серые), цвет ничего не значит —
  чтобы раскраска не путалась с зонами.
- **Прогресс разбора в главном окне.** Полоса выполнения со счётчиком
  «N из M (P%)» и кнопка **«Отмена»** (в текущей версии — вверху окна).
- **Блокировка всех кнопок главного окна** на время разбора: они гаснут
  (alpha 0.35) и не реагируют на нажатия. Активна только «Отмена».
- **Отмена разбора**: прерывает фоновый поток, список архивов остаётся
  пустым, после чего можно сразу выбрать другие архивы.

### 🧩 Ядро анализа M0–M3 и конспект в документации

#### Новое

- **Пакет `kubatron/`** — ядро анализа, независимое от интерфейса
  (только `numpy`):
  - `kubatron/parsers/` (M0) — `ArchiveReader` для ZIP, RWD, каталога
    и одиночного `.rd2`, CRC-32, `ARCHIVE_CORRUPTED`, единый разбор
    5-строчной шапки (`HeaderParserMixin`), модели `ChannelData`,
    `RecordData`, `ArchiveResult`;
  - `kubatron/quality/` (M1) — 10 базовых проверок, 11 гейтов,
    серьёзности INFO/WARNING/BLOCK, матрица блокировки методов,
    зоны ISO с `NOT_COMPUTED` при неподтверждённых единицах;
  - `kubatron/analysis/frequency_model.py` (M2) — частоты от RPM
    конкретной записи, подшипники, ШИМ, наблюдаемость;
  - `kubatron/analysis/resolvability.py` (M2) — `RESOLVED` /
    `AMBIGUOUS` / `NOT_RESOLVABLE` / `OUT_OF_BAND`, коллизии,
    правило «неподтверждённая геометрия подшипника не даёт вывода»;
  - `kubatron/analysis/analysis_stat_spectrum.py` (M3) — статистики,
    спектр с окном Ханна и ENBW, поиск пиков без `scipy`,
    виброскорость в полосе 10–1000 Гц.
- **Конфиги** `config/quality_gates.json` и
  `config/kubatron_frequencies.json`: все пороги, полосы, допуски,
  геометрия подшипников и передаточное число вынесены из кода.
- **Конспект** `docs/KUBATRON_CORE.md` — назначение, правила,
  статусы, конфиги, пример использования и ограничения M0–M3.
- **Справка «?»** — раздел «Ядро анализа (M0–M3)» с пояснениями
  по чтению записей, контролю качества, частотной модели и статистике.

#### Изменено

- `parsers/rd2_parser.py` переведён на общий `HeaderParserMixin`:
  две копии `_parse_header` удалены, файл сократился с 434 до 366 строк.

#### Тесты

- `tests/test_kubatron_parser.py` (M0, 23), `tests/test_quality_gates.py`
  (M1, 32), `tests/test_resolvability.py` (M2, 26),
  `tests/test_stat_spectrum.py` (M3, 18). Полный набор — **177 тестов**.
- Тестовая запись `test_data/m2_record/` (24 файла `.rd2`) для проверки
  разрешимости на реальных данных.

---

## [1.8.0] - 2026-12-06

### 🔬 Каналы HIGH/FILTER/BOTH, методы анализа и автоматическое заключение

#### Новое

- **Переключатель каналов HIGH / FILTER / BOTH** (правая панель). HIGH — роторная
  и редукторная диагностика (Fs 2560/5120/10240 Гц), FILTER — ВЧ-диагностика
  (Fs 25600 Гц, Nyquist 12800 Гц: резонансы подшипников, смазка 5–10 кГц,
  электроэрозия 10–12.5 кГц), BOTH — наложение HIGH сплошной линией и FILTER
  пунктиром. Зона ISO и индикатор запаса **всегда считаются по HIGH**.
- **Пакет `analysis/`** — диагностика вынесена из `main.py`:
  - `methods.py` — огибающая (полоса → Гильберт → спектр модуляции), кепстр
    (IFFT log|FFT|, квефренси в мс), полосовые СКЗ, пик-фактор, эксцесс
    (только numpy, без scipy);
  - `diagnosis.py` — характерные частоты из RPM записи (1X/2X HSS, 3P LSS,
    GMF3 и гармоники, подшипники 32038/32238), классификация пиков с допуском
    max(2·df, 1.5 %), сигнатуры IMPACT / HF_RISE / EDM_SUSPECT /
    GMF3_SIDEBANDS / ELECTRICAL_100HZ / LSS_3P, линейный прогноз;
  - `report.py` — текст заключения и экспорт в Markdown.
- **Окно «Заключение и прогноз»** — чекбоксы методов (FFT, огибающая, кепстр,
  полосные СКЗ, пик-фактор/эксцесс, тренд) и блоки: СОСТОЯНИЕ, ПРИЗНАКИ
  В ЗАПИСИ, ПРЕДПОЛАГАЕМЫЕ НЕИСПРАВНОСТИ, ПРОГНОЗ РАЗВИТИЯ, ОГРАНИЧЕНИЯ.
  Кнопки «Экспорт .md» и «Копировать».
- **Прогноз развития** — линейная регрессия ISO-уровня по датам (нужно ≥ 3
  записей): наклон мм/с за неделю, R², срок до порога D. Тренд с R² < 0.30
  или отрицательным наклоном помечается как незначимый.
- **Панель архивов**: окно 7 строк с прокруткой ▲▼, сортировка «дата ⇄ зона»,
  бейдж зоны и уровня ISO в каждой метке (`· C 5.2 мм/с`).

#### Изменено

- Полоса High-маркеров в FILTER/BOTH расширена с 5000 до 12800 Гц.
- `_channel_label()` в заголовке графика: `HIGH (0.1–5120 Hz)`, `FILTER (…)`,
  `HIGH + FILTER`.
- Кэш спектров — по тройке (запись, датчик, канал); HIGH грузится всегда,
  даже когда отображается FILTER.
- Справка «?» дополнена разделами «Каналы», «Методы анализа»,
  «Заключение и прогноз», «Ограничения каналов»; исправлены устаревшие
  описания фильтров (FILTER — 25.6 кГц, LOW — 64/128/256 Гц).

#### Исправлено

- `detect_signatures`: медиана по пустому срезу 0.2–5 Гц больше не даёт
  `RuntimeWarning` (низкочастотная запись без бинов в полосе).

#### Тесты

- **78 тестов** (было 44): `tests/test_methods.py` (огибающая 25 Гц AM на
  2 кГц, кепстр импульсов 0.01 с, полосовые СКЗ, пик-фактор, эксцесс),
  `tests/test_diagnosis.py` (GMF3 при 1120 rpm = 541.3 Гц, классификация
  пиков, все сигнатуры, прогноз, отчёт), расширенный `tests/test_ui_smoke.py`
  (кнопки каналов, ISO по HIGH в FILTER, две линии в BOTH, скролл, сортировка,
  бейдж зоны, блоки заключения, экспорт .md).

---

## [1.7.0] - 2026-12-06

### 🎯 Пороги ISO, запас до критического уровня, читаемый график

#### Исправлено (критично)

- **Единицы сырых данных — м/с², а не g.** RMS `SENSOR_04_HIGH_W` = 5.85 м/с²
  (0.6 g, норма); трактовка как g давала физически невозможные 5.85 g ≈ 57 м/с².
  Введён `VibrationAnalyzer.INPUT_UNITS = 'm/s2'`, добавлен `to_g()` для подписи оси.
- **Зонирование ISO по физике, а не `max(amp) * 10`.** Старый `_get_zone` умножал
  максимум спектра ускорения на 10 и сравнивал с порогами мм/с — результат зависел
  от того, в какой полосе оказался максимум, и не учитывал интегрирование.
  Теперь: `accel_spectrum_to_velocity()` (v = a / 2πf) + `iso_velocity_rms()`
  (СКЗ в полосе 10–1000 Гц) → `determine_zone()`.

#### Новое

- **Кнопка Y: g / мм/с** — переключение величины оси. В режиме мм/с:
  линии порогов 2.3 / 4.5 / 7.8 с подписями, заливка зон A/B/C/D,
  ось X по полосе 10–1100 Гц (ниже 10 Гц интегрирование даёт рост 1/f),
  ось Y всегда включает порог 7.8 — запас до D виден целиком.
- **Индикатор ISO в правой панели** — цветная шкала с маркером уровня и подписью
  `5.2 мм/с · зона C · до D: 2.6 мм/с (x1.5)`; в 3D — худшая запись из выбранных;
  при > 7.8 мм/с — «зона D (критично)».
- **Кнопка dB** — логарифмическая шкала амплитуды, 0 dB = 1 mg.
- **Кнопка Hz** — линии характерных частот парка: 100 Гц, GMF3 = 541 Гц, 2xGMF3 = 1082 Гц.
- **Кнопка «Снимок»** — PNG сохраняется только по запросу (раньше `plt.savefig`
  вызывался при каждой перерисовке, включая клики по датчикам).

#### Интерфейс

- **Легенда вынесена из области графика** в правую панель (под индикатор ISO) —
  больше не закрывает пики в левом верхнем углу.
- **Автомасштаб по 99.5-му перцентилю**: одиночный выброс (> x10 над полом)
  не сжимает шумовую дорожку, сверху появляется подпись «▲ пик … вне шкалы».
- **Правая панель перестроена**: список архивов сжат по высоте, добавлены
  индикатор ISO и блок легенды; подписи Sensor/Bands/Peaks/Y сдвинуты,
  чтобы освободить место новым кнопкам.

#### Тесты

- **44 теста** (было 41): единицы входа, `to_g`, интегрирование в виброскорость,
  ISO-СКЗ и полоса, пороги и заливка зон, индикатор запаса, dB-шкала,
  линии характерных частот, автомасштаб (клиппинг и полоса ISO),
  сохранение только по кнопке, легенда в правой панели.

---

## [1.6.1] - 2026-12-02

### 🚚 Переносимость и гигиена репозитория

- **BAT-файл больше не содержит абсолютных путей** — вместо `cd /d D:\Coding\minimodul_4-7`
  используется `cd /d "%~dp0"`, поэтому запуск работает из любой папки и на любом рабочем месте.
- **`.pytest_cache/` добавлен в `.gitignore`** — артефакты тестов не попадают в репозиторий.
- **README: раздел «Развёртывание на новом рабочем месте»** — clone, checkout тега,
  установка зависимостей, запуск.

---

## [1.6.0] - 2026-12-02

### 📐 Легенда внутри графика и широкие поля

- **Легенда «Записи (ISO зоны)» перенесена внутрь осей** — в левый верхний
  угол, как ключ к схеме (`ax.legend`, полупрозрачный белый фон, рамка).
  Раньше она стояла отдельным блоком слева от графика и отнимала ширину.
- **Рамка графика шире** — левое поле уменьшено до 0.08 (было 0.15–0.20),
  правое расширено до 0.71. График занимает почти всю доступную ширину.
- **Единый метод компоновки** `_apply_layout()` вместо разрозненных
  `subplots_adjust` в четырёх местах; `_fit_axes_left()` удалён.
- **Подпись Bands** скрывается вместе с кнопками в 2D-режиме.

---

## [1.5.0] - 2026-12-02

### 🏷️ Ребрендинг, тесты и чистота 2D-режима

#### Ребрендинг
- **MINIMODUL 4-7 → KUBATRON** — название продукта заменено во всём интерфейсе,
  документации и справке. Версия вынесена в константы `APP_NAME` / `APP_VERSION`.
- **Заголовок окна** — вместо «Figure 1» теперь `KUBATRON v1.5`.
- **Файл настроек** — `~/.kubatron_settings.json`; старый
  `~/.minimodul_4-7_settings.json` читается как fallback (папка не теряется).
  Папка репозитория и URL GitHub сохраняют историческое имя `minimodul_4-7`.

#### Интерфейс
- **Bands скрываются в 2D** — трендовые линии не имеют смысла без оси записей,
  поэтому подпись «Bands:» и кнопки Low/Med/High показываются только в режиме 3D.
- **Рамка графика шире** — зазор до фрейма легенды уменьшен с 15 до 4 px
  (доля ширины фигуры), правая граница расширена с 0.70 до 0.71.

#### Тесты
- **pytest: 29 тестов** — парсер `.rd2`/ZIP (`tests/test_parser.py`),
  анализатор FFT/RMS/зоны/пики (`tests/test_analyzer.py`),
  smoke-тесты UI (`tests/test_ui_smoke.py`).
- **Регрессии под защитой** — повторное создание `CheckButtons`, переключение
  2D⇄3D, скрытие Bands, сообщение об отсутствии датчика, кэш спектров,
  фоновый парсинг, hover-цвета.
- **Безголовый прогон** — `conftest.py` фиксирует backend Agg, `pytest.ini`
  задаёт `testpaths`, `requirements-dev.txt` добавляет pytest.

---

## [1.4.0] - 2026-12-02

### ⚡ Отзывчивый UI и устойчивость к неполным данным

#### Производительность
- **Фоновый парсинг архивов** — разбор ZIP выполняется в отдельном потоке
  (`threading.Thread`), главный поток опрашивает прогресс таймером каждые 150 мс.
  Окно остаётся отзывчивым, прогресс виден на кнопке «Выбрать архивы (N%)».
- **Кэш спектров** — результаты FFT сохраняются по ключу
  `(label, sensor_id, filter_type)`. Повторное переключение датчиков выполняется
  мгновенно (0.016 с → 0.000 с на 4 записях), кэш сбрасывается при новом выборе
  архивов и по кнопке «Очистить список».

#### Интерфейс
- **Hover-цвет по состоянию кнопок** — «2D/3D анализ» и «Обработать» больше
  не зеленеют при наведении, если условие не выполнено: серый hover для
  недоступного действия, зелёный — для доступного.

#### Новое поведение
- **Отсутствующий датчик** — если в записях нет выбранного датчика, кнопки 1-8
  остаются доступными, но вместо графика выводится сообщение
  «Датчик N — Запись по этому датчику отсутствует». Заголовок меняется на
  «Sensor N (HIGH) - нет данных».

#### Исправления
- Удаление инструкции «Нет данных…» перенесено в `_draw_lines()` — надпись
  не остаётся при перерисовке после смены датчика.

---

## [1.3.0] - 2026-12-02

### ✨ 2D-режим, прогресс парсинга и читаемые подписи

#### Новые возможности
- **2D-режим анализа** — кнопка «2D анализ (N/1)» / «3D анализ (N/7)» под «Выбрать архивы».
  В 2D-режиме выбирается ровно 1 запись, оси двумерные (частота × амплитуда),
  тренды диапазонов отключены. В 3D-режиме — от 4 до 7 записей, как раньше.
- **Подсветка условия** — кнопка режима зеленеет, когда условие выполнено
  (1 запись для 2D, 4-7 для 3D), и остаётся серой иначе.
- **Прогресс парсинга** — кнопка «Выбрать архивы (N%)» показывает процент
  разобранных ZIP-архивов, приложение больше не выглядит «зависшим».
- **Время записи в легенде** — формат `03.10.2025 00:43:39 (WTG35) 1120rpm/3416kW #36106 (C)`.

#### Интерфейс
- **Трёхстрочные подписи оси Y** — `03.10.2025, 00:43` / `WTG35` / `#36106`
  вместо однострочных, которые наезжали друг на друга на 3D-проекции.
- **Автоподстройка отступа** — `_fit_axes_left()` измеряет фактическую ширину
  фрейма легенды и сдвигает график вправо (зазор 24 px в 2D и 3D).
- **Хронологическая сортировка** — дата → время → номер записи (ранее порядок
  зависел от строки лейбла и мог идти по rpm).

#### Исправления
- **Инструкция «Нет данных…»** — `fig.text` теперь сохраняется в `empty_text`
  и удаляется при построении графика (раньше оставалась поверх каскада).
- **Повторный выбор архивов** — старый `CheckButtons` отписывается от `draw_event`
  (`disconnect_events()`), устранён краш `AttributeError: 'NoneType' object has no attribute 'dpi'`.
- **Память последней папки** — диалог открывается в папке прошлого выбора
  (`~/.kubatron_settings.json`).

---

## [1.2.0] - 2026-01-30

### ✨ Стабильная версия — UI редизайн и улучшения

#### Интерфейс
- **Легенда слева** — легенда с цветовыми полосами по ISO зонам перемещена в левую часть окна под «Sensor:»
- **Компактные кнопки** — кнопки Sensor 1-8 и Bands Low/Med/High уменьшены и сгруппированы
- **Закруглённые углы** — все кнопки используют `FancyBboxPatch` со скруглением
- **Прогресс в %** — кнопка «Обработать» показывает процент выбора архивов (0% → 100% ✓)
- **Блокировка UI** — все элементы блокируются во время загрузки/обработки
- **Компактная правая панель** — сжата до 0.26 ширины

#### Данные архивов
- **Generator Speed (rpm)** — скорость генератора в лейбле архива
- **Active Power (kW)** — активная мощность в лейбле архива
- **Формат лейбла:** `03.10.2025 (WTG35) 1120rpm/3416kW #36106`
- **Короткие подписи оси Y** — на 3D графике: `03.10.2025 (WTG35) #36106`

#### Удалено
- **Кнопка «4/7 graphs»** — удалена полностью, заменена счётчиком на «Обработать»

#### Исправления
- Остановка таймеров анимации перед перерисовкой (нет краша при повторной обработке)
- Нет дублирования кнопок при повторном вызове `plot_cascade()`
- Уникальные лейблы архивов с номером записи (#36106)

---

## [1.1.0] - 2026-01-29

### ✨ Выбор архивов и обработка

#### Новые возможности
- **Уникальные лейблы** — поддержка нескольких записей по одной турбине с одинаковой датой (разные номера записей)
- **Выбор архивов** — кнопка «Выбрать архивы» открывает диалог выбора ZIP-файлов ВЭУ
- **Парсинг ZIP-архивов** — `MultiSensorRD2Parser` извлекает данные 8 датчиков × 3 фильтра из ZIP
- **Список архивов с чек-боксами** — отображение даты, турбины и номера записи
- **Ограничение выбора** — от 4 до 7 архивов (кнопка «Обработать» блокируется при <4)
- **Обработка выбранных архивов** — построение 3D каскада по выбранным данным
- **Очистка списка** — кнопка «Очистить список» сбрасывает выбранные архивы
- **Кнопка «?»** — открывает окно справки с описанием алгоритмов, ISO 10816 и управления

#### Архитектура
- Правая панель интерфейса: кнопки управления архивами + список чек-боксов
- `RD2ParserFromContent` — парсер .rd2 из строкового содержимого (для ZIP)
- `MultiSensorRD2Parser` — мульти-сенсорный парсер ZIP-архивов и одиночных .rd2
- Поддержка двух режимов: файловая система (test_data) и ZIP-архивы

#### Парсинг
- Извлечение `wtg_id` из метаданных файла .rd2 (поле WTG)
- Извлечение даты из имени файла/архива: `SMP_YYYYMMDD`
- Автоматическое определение датчика и фильтра из имени файла

---

## [1.0.0] - 2026-01-28

### ✨ Первый стабильный релиз

#### Основные возможности
- **3D каскад спектров** — одновременное отображение 4 или 7 спектров разных дат
- **ISO 10816-21:2015 зонирование** — цветовая индикация состояния (A/B/C/D)
- **8 датчиков** — поддержка датчиков 1-8 с фильтром HIGH
- **Трендовые линии** — отслеживание пиков по 3 частотным диапазонам:
  - Low (0-50 Гц) — фиолетовый
  - Med (50-500 Гц) — розовый
  - High (500-5000 Гц) — оранжевый
- **Анимация маркеров** — мигающие индикаторы пиков (500ms интервал)
- **Хронологический порядок** — данные отображаются по возрастанию дат

#### Алгоритмы
- **FFT (быстрое преобразование Фурье)** — спектральный анализ через `np.fft.rfft`
- **RMS (среднеквадратичное значение)** — интегральная оценка вибрации
- **Поиск пиков** — определение максимумов в каждом частотном диапазоне
- **Зонирование** — оценка состояния по порогам ISO 10816

#### Интерфейс
- Кнопки датчиков 1-8 с цветовой индикацией активного
- 3 кнопки трендовых линий (Low/Med/High)
- 3D график с интерактивным вращением и масштабированием

#### Данные
- Формат: .rd2 (SMP12C)
- Парсер: поддержка двух форматов заголовка (с названиями полей и без)
- Извлечение даты из имени файла: `SMP_YYYYMMDD`

#### Документация
- README.md — полное описание модуля
- docs/ISO_10816.md — стандарт ISO 10816-21:2015
- docs/ALGORITHMS.md — описание алгоритмов (FFT, RMS, пики)
- docs/ARCHITECTURE.md — структура и компоненты

---

## Формат версий

Проект использует семантическое версионирование: `MAJOR.MINOR.PATCH`

- **MAJOR** — несовместимые изменения API
- **MINOR** — новые функции (обратная совместимость)
- **PATCH** — исправления багов (обратная совместимость)

---

## 👥 Авторы

**NLP-Core-Team**

Репозиторий: https://github.com/Darckcloudman/minimodul_4-7
