# -*- coding: utf-8 -*-
"""Согласованность версии и статуса во всех документах проекта.

Смысл набора: любой агент или разработчик, открыв README, CHANGELOG, KODA.md,
AGENTS.md или docs/STATUS.md, должен увидеть одну и ту же текущую версию и
одинаковый список этапов M0–M10. Если документ отстал от кода — тест падает
и указывает, какой именно файл нужно поправить.
"""

import re
from pathlib import Path

import kubatron
import main

ROOT = Path(__file__).resolve().parents[1]
VERSION = kubatron.__version__
SEMVER = re.compile(r'^\d+\.\d+\.\d+$')


def _read(name):
    """Прочитать текстовый файл репозитория в UTF-8."""
    return (ROOT / name).read_text(encoding='utf-8')


def test_version_is_semver():
    """Версия пакета — строгий SemVer, а не строка вида '1.0.0-dev'."""
    assert SEMVER.match(VERSION), f'версия {VERSION!r} не SemVer'


def test_package_and_app_versions_match():
    """main.py берёт версию из пакета, а не дублирует её."""
    assert main.APP_VERSION == VERSION
    assert main.APP_TITLE == f'{main.APP_NAME} v{VERSION}'


def test_readme_has_current_version():
    """Первая строка README — заголовок с текущей версией."""
    first_line = _read('README.md').splitlines()[0]
    assert VERSION in first_line, f'README.md: {first_line!r}'


def test_changelog_starts_with_current_version():
    """Свежий раздел CHANGELOG — про текущую версию."""
    versions = re.findall(r'^## \[(\d+\.\d+\.\d+)\]', _read('CHANGELOG.md'),
                          flags=re.MULTILINE)
    assert versions, 'в CHANGELOG.md нет разделов вида ## [x.y.z]'
    assert versions[0] == VERSION, (
        f'CHANGELOG.md начинается с {versions[0]}, а версия {VERSION}'
    )


def test_koda_declares_current_version():
    """KODA.md в шапке объявляет ту же версию, что и пакет."""
    match = re.search(r'\*\*Текущая версия:\*\*\s*\*\*v(\d+\.\d+\.\d+)\*\*',
                      _read('KODA.md'))
    assert match, 'в KODA.md нет строки «**Текущая версия:** **vX.Y.Z**»'
    assert match.group(1) == VERSION


def test_status_file_is_canonical():
    """docs/STATUS.md содержит версию и все этапы M0–M10."""
    text = _read('docs/STATUS.md')
    assert f'**{VERSION}**' in text, 'docs/STATUS.md: нет текущей версии'
    for number in range(11):
        stage = f'M{number}'
        assert f'**{stage}**' in text, f'docs/STATUS.md: нет этапа {stage}'


def test_agents_entry_point_is_current():
    """AGENTS.md указывает на актуальную версию и канонический статус."""
    text = _read('AGENTS.md')
    assert VERSION in text
    assert 'docs/STATUS.md' in text
    assert 'pyton_pro' in text, 'AGENTS.md должен предупреждать о чужом проекте'


def test_no_old_version_in_current_headers():
    """Старые версии остаются только в истории, но не в шапках документов."""
    for name, lines in (('README.md', 1), ('docs/STATUS.md', 20)):
        head = '\n'.join(_read(name).splitlines()[:lines])
        stale = re.findall(r'v?1\.(?:8|9|10)\.\d+', head)
        assert not stale, f'{name}: в шапке устаревшая версия {stale}'
