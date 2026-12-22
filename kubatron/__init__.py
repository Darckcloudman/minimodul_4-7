# -*- coding: utf-8 -*-
"""KUBATRON: ядро чтения, контроля качества и частотного анализа.

Пакет не зависит от UI: только стандартная библиотека и numpy.

Слои:
- ``kubatron.parsers``  — M0: чтение записей SMP12C (ZIP, RWD, каталог);
- ``kubatron.quality``  — M1/M4: базовые проверки, гейты, режим работы;
- ``kubatron.analysis`` — M2/M3/M5: частотная модель, разрешимость,
  статистики и спектры, огибающая, кепстр, ШИМ;
- ``kubatron.store``    — M6: SQLite-хранилище, импорт архивов, baseline
  по парку (медиана/MAD, окно 8 недель, только WORKING).

Все числа (передаточное число, зубья, подшипники, допуски) живут в
``config/kubatron_frequencies.json``; пороги гейтов — в
``config/quality_gates.json``; параметры baseline — в
``config/baseline.json``. В коде констант частот нет.

Единый источник версии продукта — ``__version__`` ниже. ``main.APP_VERSION``
берёт значение отсюда, а тест ``tests/test_version_consistency.py``
проверяет, что README, CHANGELOG, KODA.md и docs/STATUS.md не разошлись.
"""

__version__ = '1.21.0'
