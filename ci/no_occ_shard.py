#!/usr/bin/env python3
"""The no-OCC shard: the tests that only run without pythonocc-core.

    python ci/no_occ_shard.py run --list ci/no_occ_tests.txt --junit noocc.xml
    python ci/no_occ_shard.py find tests          # print what the tree has

Owned by the QA seat (Lead 2, 2026-09-29 06:26 CT). Some tests skip
themselves wherever pythonocc-core is installed: they pin the no-OCC path
(a loud refusal, an empty result, no leaked ImportError). Every occ runner
has OCC, so without this shard they never run anywhere. pr-tier.yml and
release.yml run them in a Python-only job venv (``pip install -e '.[dev]'``,
no conda, no pythonocc) on a [self-hosted, linux, cpu] runner, not a gate
runner.

``run`` refuses when ``OCC`` is importable (the shard would only record
skips), runs exactly the listed nodeids with pytest (xunit1 JUnit, which
the release judge reads as shard ``noocc``), and exits 1 unless every
listed id PASSED: a skip, failure, error or missing id is red. pytest-qt
is not loaded: none of these tests needs Qt, and ``.[dev]`` carries the
plugin without a Qt binding.

``find`` is the mechanical definition the list is pinned against
(tests/test_no_occ_shard.py). A test is no-OCC-only when, statically:

* it or its class has ``@pytest.mark.skipif(<cond>)`` where ``<cond>``
  is a plain name, attribute or call naming OCC (``skipif(HAS_OCC, ...)``;
  not ``not X``, ``X is None`` or ``X and Y``), or
* a top-level ``if <cond>: pytest.skip(...)`` in its body, ``<cond>``
  plain in the same way (``if occ_available():``,
  ``if stl._occ_available():``, ``if have_occ:``), or
* ``pytest.skip`` in the ``else`` of a ``try: import OCC...`` whose
  handler catches ImportError.

Stdlib only.
"""
from __future__ import annotations

import argparse
import ast
import importlib.util
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PYTEST_ARGS = ('-p', 'no:cacheprovider', '-p', 'no:pytest-qt', '-rfEs', '-q',
               '-o', 'junit_family=xunit1')


def read_list(path: Path) -> list:
    ids = []
    for raw in Path(path).read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if line and not line.startswith('#'):
            ids.append(line)
    return ids


def _names_occ(node: ast.AST) -> bool:
    """True when an expression mentions OCC and is not a negation."""
    # Only a plain name, attribute or call: `not X`, `X is None`, `X and Y`
    # are not a plain "OCC is present" (`_SPEC is None` means OCC is absent).
    if not isinstance(node, (ast.Name, ast.Attribute, ast.Call)):
        return False
    text = ast.unparse(node)
    return 'occ' in text.lower()


def _is_pytest_skip(stmt: ast.stmt) -> bool:
    return (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
            and ast.unparse(stmt.value.func) in ('pytest.skip', 'skip'))


def _skipif_occ(decorators: list) -> bool:
    for d in decorators:
        if (isinstance(d, ast.Call) and ast.unparse(d.func).endswith('mark.skipif')
                and d.args and _names_occ(d.args[0])):
            return True
    return False


def _imports_occ(body: list) -> bool:
    for s in body:
        if isinstance(s, ast.Import) and any(a.name.split('.')[0] == 'OCC' for a in s.names):
            return True
        if isinstance(s, ast.ImportFrom) and (s.module or '').split('.')[0] == 'OCC':
            return True
    return False


def _body_skips_with_occ(fn: ast.AST) -> bool:
    body = fn.body
    for i, s in enumerate(body):
        if isinstance(s, ast.If) and _names_occ(s.test) and s.body and _is_pytest_skip(s.body[0]):
            return True
        if isinstance(s, ast.Try) and _imports_occ(s.body):
            catches = any(h.type is not None and 'ImportError' in ast.unparse(h.type) for h in s.handlers)
            if catches and s.orelse and any(_is_pytest_skip(x) for x in s.orelse):
                return True
    return False


def find(tests_dir: Path, root: Path = None) -> list:
    """Nodeids (relative to root) of the no-OCC-only tests under tests_dir."""
    tests_dir = Path(tests_dir)
    root = Path(root) if root is not None else tests_dir.parent
    found = []
    for path in sorted(tests_dir.rglob('test_*.py')):
        rel = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))

        def walk(nodes, prefix, class_skip):
            for n in nodes:
                if isinstance(n, ast.ClassDef) and n.name.startswith('Test'):
                    walk(n.body, prefix + [n.name], class_skip or _skipif_occ(n.decorator_list))
                elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test'):
                    if class_skip or _skipif_occ(n.decorator_list) or _body_skips_with_occ(n):
                        found.append('::'.join([rel] + prefix + [n.name]))
        walk(tree.body, [], False)
    return found


def junit_outcomes(path: Path) -> dict:
    """nodeid -> passed/skipped/failed/error, from an xunit1 JUnit."""
    out = {}
    for tc in ET.parse(path).getroot().iter('testcase'):
        f = tc.get('file') or ''
        cls = tc.get('classname') or ''
        mod = f[:-3].replace('/', '.') if f.endswith('.py') else ''
        rest = cls[len(mod):].lstrip('.') if mod and cls.startswith(mod) else ''
        nid = f + '::' + (rest.replace('.', '::') + '::' if rest else '') + (tc.get('name') or '')
        state = 'passed'
        for tag in ('failure', 'error', 'skipped'):
            if tc.find(tag) is not None:
                state = {'failure': 'failed', 'error': 'error', 'skipped': 'skipped'}[tag]
                break
        out[nid] = state
    return out


def verdict(listed: list, outcomes: dict) -> list:
    """Problems (empty when every listed id passed)."""
    problems = []
    if not listed:
        problems.append('the list is empty: the shard would prove nothing')
    for nid in listed:
        got = outcomes.get(nid)
        if got is None:
            problems.append(f'missing: {nid} (not in the JUnit)')
        elif got != 'passed':
            problems.append(f'{got}: {nid} (must pass without OCC)')
    for nid in sorted(set(outcomes) - set(listed)):
        problems.append(f'unlisted: {nid} ran but is not on the list')
    return problems


def occ_importable() -> bool:
    return importlib.util.find_spec('OCC') is not None


def run(list_path: Path, junit: Path, python: str) -> int:
    if occ_importable():
        print('::error::pythonocc (OCC) is importable in this venv; the no-OCC shard would only record skips')
        return 1
    listed = read_list(list_path)
    if not listed:
        print(f'::error::{list_path} lists no test')
        return 1
    cmd = [python, '-m', 'pytest', *PYTEST_ARGS, f'--junitxml={junit}', *listed]
    print('+', ' '.join(cmd), flush=True)
    rc = subprocess.run(cmd, check=False).returncode
    if not Path(junit).is_file():
        print(f'::error::pytest wrote no JUnit (exit {rc})')
        return 1
    problems = verdict(listed, junit_outcomes(Path(junit)))
    for p in problems:
        print(f'::error::no-OCC shard: {p}')
    if rc and not problems:
        problems.append(f'pytest exit {rc}')
        print(f'::error::no-OCC shard: pytest exit {rc}')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    line = (f'no-OCC shard: {len(listed)} listed, '
            + ('all passed without pythonocc' if not problems else f'{len(problems)} problems'))
    print(line)
    if summary:
        with open(summary, 'a', encoding='utf-8') as fh:
            fh.write(f'### {line}\n\n' + ''.join(f'- {p}\n' for p in problems))
    return 1 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('run')
    p.add_argument('--list', type=Path, default=Path('ci/no_occ_tests.txt'))
    p.add_argument('--junit', type=Path, required=True)
    p.add_argument('--python', default=sys.executable)
    p = sub.add_parser('find')
    p.add_argument('tests', type=Path, nargs='?', default=Path('tests'))
    a = ap.parse_args(argv)
    if a.cmd == 'run':
        return run(a.list, a.junit, a.python)
    for nid in find(a.tests):
        print(nid)
    return 0


if __name__ == '__main__':
    sys.exit(main())
