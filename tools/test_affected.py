# -*- coding: utf-8 -*-
"""Запуск только тестов, затронутых изменениями (git diff).

Экономит время: правка одного окна не требует полного прогона 675 тестов.
При изменениях в общих файлах (conftest, pytest.ini, main.py, store, config,
ui_buttons) запускается весь набор — безопаснее, чем гадать.

Примеры:
    python tools/test_affected.py              # незакоммиченные изменения (HEAD)
    python tools/test_affected.py --base HEAD~1  # изменения последнего коммита
    python tools/test_affected.py --list       # только показать выбранные тесты
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / 'tests'

# Файлы, изменения в которых затрагивают весь набор.
ALWAYS_ALL = {
    'tests/conftest.py',
    'pytest.ini',
    'requirements.txt',
    'requirements-dev.txt',
    'kubatron/__init__.py',
    'ui_buttons.py',
    'tests/ui_helpers.py',
    'tests/retro_helpers.py',
    'tools/test_affected.py',
}
ALWAYS_ALL_PREFIXES = ('config/', 'kubatron/store/')

# Общие модули приложения: их правка требует полного прогона.
BROAD_MODULES = {'kubatron/store.py', 'kubatron/monitor.py', 'kubatron/__init__.py'}


def _git(*args):
    out = subprocess.run(
        ['git', *args], cwd=ROOT, capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    return [line.strip() for line in out.stdout.splitlines() if line.strip()]


def changed_files(base):
    files = set(_git('diff', '--name-only', base))
    files |= set(_git('diff', '--name-only', '--cached'))
    files |= set(_git('ls-files', '--others', '--exclude-standard'))
    return sorted(f for f in files if f)


def test_files():
    return sorted(p.name for p in TESTS.glob('test_*.py'))


def _referencing_tests(module_file):
    """Тестовые файлы, в которых упоминается модуль приложения."""
    rel = Path(module_file)
    if rel.suffix != '.py':
        return []
    if rel.parts[0] == 'kubatron':
        stem = '.'.join(rel.with_suffix('').parts)
        pattern = re.compile(r'\b' + re.escape(stem) + r'\b')
    else:
        stem = rel.stem
        pattern = re.compile(r'\b' + re.escape(stem) + r'\b')
    hits = []
    for p in TESTS.glob('test_*.py'):
        if pattern.search(p.read_text(encoding='utf-8')):
            hits.append(p.name)
    return hits


def select_tests(changed):
    """Вернуть (список тестовых файлов, причина/флаг полного прогона)."""
    all_tests = test_files()
    selected = set()
    for path in changed:
        if path in ALWAYS_ALL or path.startswith(ALWAYS_ALL_PREFIXES):
            return all_tests, 'общий файл: %s' % path
        if path.startswith('tests/test_') and path.endswith('.py'):
            name = Path(path).name
            if name in all_tests:
                selected.add(name)
            continue
        if path in BROAD_MODULES:
            return all_tests, 'общий модуль: %s' % path
        if path.endswith('.md') or path.startswith('docs/'):
            if 'test_version_consistency.py' in all_tests:
                selected.add('test_version_consistency.py')
            continue
        if path.endswith('.py'):
            hits = _referencing_tests(path)
            if not hits:
                return all_tests, 'нет явных тестов для %s' % path
            selected.update(hits)
            continue
        # Прочие файлы (данные, скрипты) — полный прогон.
        return all_tests, 'неизвестный файл: %s' % path
    if not selected:
        return [], 'нет изменений'
    if len(selected) >= max(1, len(all_tests) // 2):
        return all_tests, 'затронуто много файлов (%d)' % len(selected)
    return sorted(selected), 'выбраны по изменениям'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', default='HEAD', help='база сравнения git (по умолчанию HEAD)')
    parser.add_argument('--list', action='store_true', help='только показать тесты')
    args = parser.parse_args(argv)

    changed = changed_files(args.base)
    selected, reason = select_tests(changed)
    print('Изменено файлов: %d (%s)' % (len(changed), reason))
    for path in changed:
        print('  ~', path)
    if not selected:
        print('Запускать нечего.')
        return 0
    print('Тесты: %d файл(ов)' % len(selected))
    for name in selected:
        print('  +', name)
    if args.list:
        return 0
    return subprocess.call([sys.executable, '-m', 'pytest', *[str(TESTS / n) for n in selected]])


if __name__ == '__main__':
    sys.exit(main())
