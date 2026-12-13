# KUBATRON — контроль качества и режим работы (M1 / M4)

> **Проект:** KUBATRON, репозиторий `D:\Coding\minimodul_4-7`.
> **Статусы:** M1 ✅, M4 ✅. Канон — `docs/STATUS.md`.
> **Код:** `kubatron/quality/` (`gates.py`, `basic_checks.py`, `checker.py`,
> `operating_mode.py`, `zone_audit.py`, `config.py`).
> **Тесты:** `tests/test_quality_gates.py` (32), `tests/test_operating_mode.py` (19).
> **Происхождение документа:** адаптирован из спецификации SMP12C
> с явного разрешения пользователя; API и статусы — этого репозитория.

M1 отвечает на один вопрос: **можно ли вообще что-то утверждать по этим данным
и каким методом?** M4 добавляет второй: **в каком режиме работала турбина?**
Оба слоя работают до спектров и не зависят от UI.

---

## 1. Главный принцип: гейт не «ошибка», а запрет вывода

`GateResult` — это запись вида:

```text
код (GateCode) | статус (PASSED / FIRED / NOT_EVALUATED / ERROR)
| серьёзность (INFO / WARNING / BLOCK) | сообщение
| что проверяли | что нашли | какие методы запрещены
```

`QualityReport.is_method_allowed(Method.ENVELOPE)` — единственный
правильный способ узнать, можно ли рисовать огибающую. Если гейт
`ENVELOPE_RESOLUTION_INSUFFICIENT` сработал, метод `ENVELOPE` запрещён,
и приложение обязано честно написать «огибающая не является диагнозом»,
а не рисовать красивую картинку.

Три статуса важны одинаково:

- `PASSED` — проверка выполнена, нарушений нет;
- `FIRED` — нарушение найдено (смотри `severity`);
- `NOT_EVALUATED` — проверить не удалось (нет поля, нет данных).
  Это **не** «всё хорошо»: в отчёт попадает строка «не проверено».

---

## 2. Базовые проверки (§2.1)

`check_channel_basics()` и `check_record_basics()`:

| Код | Что проверяется | Порог |
| --- | --- | --- |
| `IDX_GAP` | `idx` возрастает на 1 без пропусков | строго |
| `TIME_STEP_MISMATCH` | шаг `t_s` ≈ `1/Fs` | ±0.1 % |
| `LENGTH_MISMATCH` | `len(values) == N` из шапки | ±1 |
| `DURATION_MISMATCH` | `abs(N/Fs − T)` | < 1e-3 с |
| `NON_FINITE` | NaN / Inf | нет |
| `CLIPPING_ABSOLUTE` | максимум по модулю | < 50 g (FILTER_W), < 20 g (HIGH_W/LOW_W) |
| `CLIPPING_PLATEAU` | доля отсчётов в ±0.99·max и повторы | ≤ 1 % |
| `RMS_TOO_LOW` | RMS сигнала | > 0.001 g |
| `DEVICE_ID_INCONSISTENT` | Serial / MAC / Layout / Config | постоянны в рамках ВЭУ |
| `RPM_MISSING` | `Generator Speed` | присутствует |

Пороги — в `config/quality_gates.json`, не в коде.

---

## 3. Специальные гейты (§2.2)

| Код | Условие | Что запрещает |
| --- | --- | --- |
| `ARCHIVE_CORRUPTED` | CRC-32 не сошёлся | `CROSS_CHANNEL` |
| `SPEED_TEST_MODE` | 400 < RPM < 600 | `TRENDS`, `FLEET`, `BASELINE` |
| `WIND_SPEED_NOT_POPULATED` | WindSpeed = 0 при Power > 200 кВт | ничего (информация) |
| `STATIONARY_PROBABLY` | WindSpeed = 0, Power < 50 кВт, RPM < 30 | все методы |
| `CONFIG_EXCEPTION_ACTIVE` | Exception Applied ≠ 0 | `FLEET`, `BASELINE` |
| `LAYOUT_INCOMPLETE` | Layout ≠ 8 или < 8 датчиков | `BEARING`, `GEAR` |
| `ENVELOPE_RESOLUTION_INSUFFICIENT` | `df_envelope > 1 Гц` | `ENVELOPE`, `BEARING` |
| `PWM_BAND_NOT_OBSERVABLE` | f_PWM выше Найквиста канала | `PWM` |
| `METALSCAN_BIT_FAIL` | BITStatus ≠ OK | `METALSCAN` |
| `CHANNEL_CONFIG_UNEXPECTED` | Fs/N/T не совпали с планом и запись не Extended | `FFT`, `ENVELOPE`, `CEPSTRUM`, `PWM`, `BEARING`, `GEAR`, `TRENDS` |
| `EXTENDED_RECORD_CONFIG` | Extended/SecondWindow со своим Fs/N/T | `TRENDS`, `FLEET` |
| `MODE_UNKNOWN` | режим работы не определён (M4) | `TRENDS`, `FLEET`, `BASELINE` |

`WIND_SPEED_NOT_POPULATED` — особый случай: в этом парке Wind Speed = 0
практически во всех файлах, поэтому канал ветра нельзя использовать как
признак вращения (см. `KUBATRON_DATA_FINDINGS.md` §4).

---

## 4. M4: режим работы

`classify_operating_mode(record)` возвращает `OperatingModeResult`:

| Режим | Условие | Смысл |
| --- | --- | --- |
| `TEST` | 400 < RPM < 600 | тест по п.6.7.10 мануала, в тренды не идёт |
| `WORKING` | 600 ≤ RPM ≤ 1400 | рабочий режим, пригоден для анализа |
| `STANDSTILL` | RPM ≤ 30 | стоянка |
| `UNKNOWN` | RPM нет или вне диапазонов | режим не определён |

`MODE_UNKNOWN` — это гейт, а не «ну ладно». Если RPM не прочитан,
тренды, межтурбинные сравнения и baseline запрещены: без режима
сравнение амплитуд бессмысленно.

В UI статус режима показывается отдельной строкой; при `UNKNOWN`
включается гейт и в консоль выводится причина.

---

## 5. Как это устроено в коде

```python
from kubatron.parsers import read_archive
from kubatron.quality import QualityChecker, Method

result = read_archive(r'test_data\m2_record')
checker = QualityChecker.from_config()          # config/quality_gates.json
reports = checker.check_archive(result)

report = reports[0]
print(report.summary())
print(report.section_b_markdown())              # таблица «что не проверено»
print(report.is_method_allowed(Method.ENVELOPE))
print(report.is_method_allowed(Method.CEPSTRUM))
```

`QualityChecker` умеет:

- `check_record(record)` — отчёт по одной записи;
- `check_archive(result)` — отчёты по всем записям архива;
- строить `section_b()` — список строк «проблема | влияние | что стало невозможно»
  для отчёта.

Конфиг загружается через `load_quality_config()`; кэш `lru_cache`
возвращает **тот же объект**, поэтому для тестов есть `reload_quality_config()`
и глубокая копия через `json.loads(json.dumps(...))`. Это известная
особенность, она проверяется тестами.

---

## 6. Аудит зон ISO

`zone_audit.py` — небольшие функции, которые не дают отчётности «поехать»:

- `is_valid_zone()` / `display_zone()` — допустимые значения A/B/C/D и
  честное «—», когда зона не определена;
- `normalize_velocity_units()` / `normalize_acceleration_units()` —
  приводят `mm/s`, `мм/с`, `g`, `m/s²` к единому виду.

Правило проекта: **зона всегда по HIGH-каналу**, полоса 10–1000 Гц,
пороги 2.3 / 4.5 / 7.8 мм/с (ISO 10816-21). Если единицы не подтверждены —
зона не выставляется.

---

## 7. Что проверяют тесты

`tests/test_quality_gates.py` (32):

- каждый базовый код срабатывает на своём дефекте;
- `NOT_EVALUATED` не считается `PASSED`;
- матрица `GATE_BLOCKED_METHODS` соблюдается;
- `section_b` содержит влияние и запрещённые выводы;
- CRC-32 → `ARCHIVE_CORRUPTED`;
- конфиг читается, кэш не протекает между тестами.

`tests/test_operating_mode.py` (19):

- TEST / WORKING / STANDSTILL / UNKNOWN на границах 400/600/1400/30;
- `MODE_UNKNOWN` блокирует TRENDS/FLEET/BASELINE;
- режим не подменяется при отсутствии RPM.

---

## 8. Что дальше

M1/M4 готовы. Следующий слой — **M2** (частотная модель и разрешимость):
`KUBATRON_GUIDE.md` §6 и `docs/KUBATRON_CORE.md`. Хранилище и baseline —
этап **M6** (пока не начат), его проект описан в
`docs/KUBATRON_IMPLEMENTATION_PLAN.md` §M6.
