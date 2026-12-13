# KUBATRON — слой чтения данных (M0)

> **Проект:** KUBATRON, репозиторий `D:\Coding\minimodul_4-7`.
> **Статус этапа:** ✅ реализован. Каноническая таблица статусов — `docs/STATUS.md`.
> **Код:** `kubatron/parsers/header_parser.py`, `channel_data.py`, `archive_reader.py`.
> **Тесты:** `tests/test_kubatron_parser.py` (23).
> **Происхождение документа:** адаптирован из инженерной спецификации SMP12C
> с явного разрешения пользователя; ссылки и API переписаны
> под этот репозиторий.

Этот документ объясняет, **что происходит с данными в самом начале**:
как ZIP-архив SMP12C превращается в понятные объекты, где хранятся
метаданные и почему нельзя переносить параметры одного файла на другой.

---

## 1. Путь данных: от архива до ChannelData

```text
SMP_RWD_20250917.zip                        (RWD-контейнер)
│
├── W1436 WTG35 SMP_20250917_12345_W.zip    (одна запись)
│   ├── SENSOR_01_LOW_W.rd2                 ┐
│   ├── SENSOR_01_HIGH_W.rd2                │ 24 файла:
│   ├── SENSOR_01_FILTER_W.rd2              │ 8 датчиков × 3 канала
│   ├── ...                                 ┘
│   └── SENSOR_08_FILTER_W.rd2
│
▼
ArchiveReader.read()                          архивный слой
│  • определяет формат по содержимому
│  • читает каждый файл, проверяет CRC-32
│  • при ошибке возвращает ARCHIVE_CORRUPTED
▼
parse_channel_text()                          один файл = один канал
│  • первые 5 строк → HeaderParserMixin → словарь метаданных
│  • строки 6+ → idx, t_s, accel_g
│  • пустое 3-е поле → dropped_rows += 1
▼
ChannelData                                   один датчик × один канал
│  • values, idx, timestamps
│  • fs, n, duration, df — по факту прочитанного файла
│  • header, record_id, wtg, timestamp, rpm, power_kw
▼
RecordData                                    одна запись
│  • 24 канала (обычно)
│  • проверка совпадения record_id и wtg
▼
ArchiveResult                                 итог чтения
   • status, records, errors
   • files_total / files_read / dropped_rows_total
```

Ключевая идея: **каждый файл читается независимо**. Даже если рядом лежат
`SENSOR_04_LOW_W.rd2` с Fs = 256 Гц и `SENSOR_04_FILTER_W.rd2` с Fs = 25 600 Гц,
это два разных `ChannelData` с разными `fs`, `n`, `df` и `rpm`. Никакого
«общего» значения на всю запись слой M0 не подставляет.

---

## 2. Два формата архива — определяем по содержимому

В Service Panel есть переключатель `isExportedRWD` (`rwd` / `rd2`), поэтому
в хранилище встречаются две раскладки:

| Формат | Что внутри | Как выглядит |
| --- | --- | --- |
| `rd2` | ZIP → сразу 24 файла `.rd2` | одиночный `SMP_YYYYMMDD_NNNNN_W.zip` |
| `rwd` | ZIP → вложенные ZIP-записи | контейнер `SMP_RWD_YYYYMMDD.zip` |

`detect_archive_format(path)` смотрит **на содержимое**, а не на имя файла:

- есть файлы `.rd2/.rw2/.txt` → `rd2`;
- есть вложенные `.zip` → `rwd`;
- есть и то и другое → `mixed`;
- одиночный файл канала → `single`;
- каталог → `directory`;
- битый ZIP → `corrupted`.

Суффикс `_W` в имени файла **не** используется для определения типа записи —
его смысл не подтверждён (см. `KUBATRON_DATA_FINDINGS.md` §6.3).

---

## 3. Шапка записи: пять строк

Каждый файл канала начинается с пяти строк:

```text
1) ID замера, DD/MM/YYYY HH:MM:SS, Парк, WTGxx, Sensor_XX
2) Sampling Time, <dt>, s, Sampling Frequency, <Fs>, Hz,
   Samples, <N>, sp, Duration, <T>, s
3) Generator Speed, <RPM>, RPM, Active Power, <kW>, KW,
   Wind Speed, <м/с>, m/s, Cumulative Power, <кВт·ч>, KWh
4) Device, <тип>, Serial Number, <SN>, MAC, <MAC>,
   IP, <IP>, FW version, <версия>
5) Number of Configuration, <N>, Configuration Table Version, <N>,
   Layout Version, <N>, Exception Applied, <0/1>, PLC IP Address, <IP>
```

Разбор выполняет `header_parser.parse_header_lines()`. Он поддерживает
и именованные поля (как выше), и старый позиционный формат. Результат —
словарь с ключами, которые использует остальной код:
`record_number`, `record_datetime`, `turbine_id`, `wtg_id`, `sensor_name`,
`sampling_frequency`, `samples`, `generator_speed`, `active_power`,
`config_number`, `layout_version` и т.д.

`RD2Parser` и `RD2ParserFromContent` (старый парсер приложения) наследуют
`HeaderParserMixin`, поэтому дублирования `_parse_header` в проекте нет.

---

## 4. Отсчёты и отброшенные строки

Строки 6+ имеют вид:

```text
idx, t_s, accel_g,
0,   0.0, 2.13593744905666,
1,   3.90625E-05, -1.15521124005318,
```

Правила `parse_channel_text()`:

- пустое 3-е поле (`idx, t_s, ,`) — строка **отбрасывается и считается**
  в `dropped_rows`;
- строка без трёх полей — тоже `dropped_rows`;
- строка с нечисловыми значениями — `invalid_rows`;
- `idx` сохраняется как массив, а не выбрасывается;
- `n`, `duration`, `df` считаются по **фактически прочитанному** массиву:
  `df = fs / len(values)`, `duration = len(values) / fs`.

Поэтому обрезанный хвост не маскируется: у `ChannelData` будет
`n < declared_n` и `is_truncated == True`. Заявленное число отсчётов
из шапки доступно в `declared_n`.

---

## 5. Основные объекты

### ChannelData

| Поле | Смысл |
| --- | --- |
| `sensor_id` | номер датчика 1–8 (из имени файла) |
| `channel` | `LOW_W` / `HIGH_W` / `FILTER_W` |
| `fs` | частота дискретизации, Гц (из шапки) |
| `n` | фактическое число отсчётов |
| `duration` | фактическая длительность, с |
| `df` | разрешение по частоте, Гц (`fs / n`) |
| `values` | массив ускорения (единицы файла, обычно g) |
| `idx` | исходные индексы строк |
| `timestamps` | массив `t_s` |
| `dropped_rows` | сколько строк отброшено (пустое 3-е поле) |
| `invalid_rows` | сколько строк не разобрано |
| `header` | словарь метаданных шапки |
| `source` | архив/путь-источник |
| `archive_member` | имя файла внутри ZIP |
| `record_id`, `wtg`, `timestamp` | ID замера, ВЭУ, дата/время |
| `rpm`, `power_kw` | режим именно этого файла |
| `record_type` | тип записи (`Periodic`, `Warning`, …) |

Полезные свойства: `declared_n`, `is_truncated`, `nyquist`, `rms`,
`summary()`.

### RecordData

Одна запись: `record_id`, `wtg`, `timestamp`, `record_type`, список
`channels`, `errors`. Методы: `channel(sensor_id, channel)`, `sensors()`,
`channel_count`, `missing_channels()`.

### ArchiveResult

Итог чтения: `status` (`OK`, `ARCHIVE_CORRUPTED`, `PARSE_ERROR`, `EMPTY`,
`UNSUPPORTED`), `records`, `errors`, `files_total`, `files_read`,
`dropped_rows_total`. Свойство `channels` — плоский список каналов.

---

## 6. Типы записей

`classify_record_type(path, hint)` распознаёт тип по явной подсказке или
по папке режима в выгрузке `smp12c`:

| Источник | Тип |
| --- | --- |
| `PERIODIC RAWDATA` / `PERIODIC SPECTRA` | `Periodic` |
| `WARNING RAWDATA` / `WARNING SPECTRA` | `Warning` |
| `Extended` / `Ext_Raw_Data` | `Extended` |
| `SecondWindow` | `SecondWindow` |
| `ExtendedSecondWindow` | `ExtendedSecondWindow` |
| ничего не найдено | `UNKNOWN` |

Тип записи — **априорный признак**, а не диагноз. В старом архиве
`SMP_RWD_*.zip` тип может быть не закодирован — тогда честно `UNKNOWN`.

---

## 7. CRC-32 и повреждённые архивы

`zipfile` проверяет CRC-32 при чтении каждого члена архива. Если CRC не
сошёлся, `ArchiveReader`:

1. не выбрасывает исключение;
2. помечает результат `ARCHIVE_CORRUPTED`;
3. добавляет понятную ошибку в `errors`;
4. продолжает читать остальные каналы, если они целы.

Это позволяет одному битому файлу не обрывать прогон по всему парку.

---

## 8. Пример использования

```python
from kubatron.parsers import read_archive

result = read_archive(r'test_data\m2_record')

print(result.summary())
# {'status': 'OK', 'records': 1, 'channels': 24, ...}

record = result.records[0]
channel = record.channel(4, 'FILTER_W')

print(channel.fs, channel.n, channel.df, channel.rms)
print(channel.header['generator_speed'], channel.power_kw)
print(channel.summary()['dropped_rows'])
```

Чтение каталога с 24 файлами одной записи — тот же `read_archive`
с путём к папке: `detect_archive_format` вернёт `directory`.

---

## 9. Что проверяют тесты

`tests/test_kubatron_parser.py`:

- разбор шапки и полей `ChannelData`;
- `dropped_rows` / `invalid_rows`;
- обрезанный файл: `n < declared_n`, `is_truncated`, `df = fs / n`;
- отсутствие переноса Fs/RPM/Power между файлами;
- классификация типов записей;
- `rd2`-ZIP и `rwd`-контейнер определяются по содержимому;
- CRC-32 → `ARCHIVE_CORRUPTED` без исключения;
- реальные 24 файла из `test_data/m2_record/`;
- совпадение нового слоя со старым `RD2Parser` на контрольных файлах.

Запуск:

```powershell
python -m pytest tests\test_kubatron_parser.py -q
```

---

## 10. Что дальше

M0 только читает данные и честно фиксирует их состояние. Следующий слой —
**M1: контроль качества** (`kubatron/quality/`, справка `KUBATRON_QUALITY.md`),
затем **M2: частотная модель и разрешимость** (`KUBATRON_GUIDE.md` §6).

Интеграция M0 в UI — этап **M9** (`docs/STATUS.md`): сейчас `main.py`
продолжает использовать старый `parsers/rd2_parser.py`, а `kubatron.parsers`
доступен через API и тесты.
