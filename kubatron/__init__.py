# -*- coding: utf-8 -*-
"""KUBATRON: ядро чтения, контроля качества и частотного анализа.

Пакет не зависит от UI и от Prometheus: только stdlib, numpy и scipy.

Слои:
- ``kubatron.parsers``  — M0: чтение записей SMP12C (ZIP, RWD, каталог);
- ``kubatron.quality``  — M1: базовые проверки и гейты пригодности;
- ``kubatron.analysis`` — M2: частотная модель и разрешимость линий.

Все числа (передаточное число, зубья, подшипники, допуски) живут в
``config/kubatron_frequencies.json``; пороги гейтов — в
``config/quality_gates.json``. В коде констант частот нет.
"""

__version__ = '1.0.0'
