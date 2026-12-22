# AGENTS.md — точка входа для сторонних агентов

Этот файл нужен, чтобы любой ассистент (Koda, Claude, Cursor, Copilot и др.)
за один шаг понял, где находится и что читать дальше.

## Проект

- **KUBATRON** — 2D/3D просмотрщик спектров вибрации ветрогенераторов (SMP12C).
- Репозиторий: `D:\Coding\minimodul_4-7` → https://github.com/Darckcloudman/minimodul_4-7 (ветка `master`).
- Точка входа: `main.py`. Ядро анализа: пакет `kubatron/`. Тесты: `tests/`.

## ⚠️ Не перепутать

`D:\Coding\pyton_pro` (KWF Prometheus) — **другой проект**. Там есть файлы
`docs/KUBATRON_*.md` и пакет `kwf_prometheus`; их нумерация этапов, оценки,
статусы и число тестов к KUBATRON **не относятся**. Работая над KUBATRON,
открывайте workspace `D:\Coding\minimodul_4-7`.

## Что читать в каком порядке

1. **`docs/STATUS.md`** — единственный канонический статус: версия, число тестов, таблица M0–M10, что готово и что осталось.
2. **`KODA.md`** — 30 правил разработки, архитектура, ключевые поля и методы UI.
3. **`docs/KUBATRON_CORE.md`** — описание этапов M0–M10 и критериев готовности.
4. **`docs/ARCHITECTURE.md`** — структура и поток данных.
5. **`docs/DIAGNOSTICS.md`** — каталог сигнатур, пороги, карта датчиков.

## Проверка состояния

```powershell
cd D:\Coding\minimodul_4-7
python -c "import kubatron; print(kubatron.__version__)"
python -m pytest -q --no-header -p no:cacheprovider
```

Ожидается версия **1.21.0** и 519 зелёных тестов.

## Жёсткие правила

- Версия — только `kubatron/__init__.py: __version__`. `main.APP_VERSION` берёт её оттуда.
- Статус этапов — только `docs/STATUS.md`.
- Частоты и пороги — только в `config/*.json`; в коде числовых частот нет.
- Нет подтверждённой модели — нет вывода: `NOT_COMPUTED` / `NOT_RESOLVABLE` / `OUT_OF_BAND` / `MODE_UNKNOWN`.
- UI-правки проверяются offscreen (`Agg` + `fig.savefig`), эталоны — `tools/save_reference_shots.py`.
- `git commit` / `push` — только по явной просьбе пользователя.
- Не импортировать код, данные и конфиги из `D:\Coding\pyton_pro` без разрешения.
- Monitor: интервал и папки — только `config/monitor.json`, пороги A/B/C/D — `config/quality_gates.json`; окно Monitor читает только БД (сканирование сетевой папки и фоновая служба — в Retrospective), UI только телеметрия без рекомендаций по остановке; рейтинг — по общему вибросостоянию ВЭУ (средние замеров по датчикам 01–08 за все записи ВЭУ в БД).
- Baseline по парку: окно, допуски RPM/мощности, порог z, минимум записей/датчиков и масштаб MAD — только в `config/baseline.json`; при малом n, MAD=0, не-WORKING или без RPM — честный отказ (`z=None` + причина).
