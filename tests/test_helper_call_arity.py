"""
tests/test_helper_call_arity.py
===============================
Calls to shared test helpers must bind to the helper's signature.

An ``occ``-marked test only runs where OpenCASCADE is installed (the
laptop). When a helper's signature changes (#2600 gave ``_exec_beside``
a ``tmp_path`` argument) and a caller inside an ``occ`` test is missed
(#2581), the pure-Python tier never executes that body, so nothing
fails until the laptop's full run on main.

This test reads every ``tests/test_*.py`` with :mod:`ast` (it imports
nothing, so it needs no OCC, Qt, JAX or GPU) and binds each call to a
module-level helper against that helper's signature, including helpers
imported with ``from tests.<module> import <name>``. Unmarked: it runs
in the pure-Python tier, which is the tier every seat and CI runs.

Deliberately narrow, to keep false positives at zero:

* Only plain ``name(...)`` calls, where ``name`` is a module-level
  ``def`` bound once, and not rebound in the calling function
  (parameter, assignment, import, nested ``def``, ``global``).
* Decorated helpers are skipped (a decorator may change the call
  signature; ``pytest.fixture`` must not be called at all).
* Calls that use ``*args`` or ``**kwargs`` are skipped.

Not covered: a signature change in ``kenforma/`` production code that
an ``occ`` body calls. That needs a real OCC run (the QA ``-m occ``
rule on touched test files, and the laptop's full run).

Not on ``TARGETED_SUBSET`` (``tests/ci_targeted_subset.py``): that list
is exactly the tests that read paths outside ``hardware.yml``'s
allowlist, and this file reads only ``tests/``. A change that can break
a helper call touches ``tests/**``, which always wakes hardware
``quick``, and ``quick``'s pure-Python tier collects this file.

Owned by the QA seat.
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TESTS = REPO / 'tests'

_EMPTY = inspect.Parameter.empty


def _signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> inspect.Signature:
    """An :class:`inspect.Signature` built from the ``def`` line alone."""
    a = fn.args
    params: list[inspect.Parameter] = []
    positional = [*a.posonlyargs, *a.args]
    first_default = len(positional) - len(a.defaults)
    for index, arg in enumerate(positional):
        kind = (inspect.Parameter.POSITIONAL_ONLY if index < len(a.posonlyargs)
                else inspect.Parameter.POSITIONAL_OR_KEYWORD)
        default = None if index >= first_default else _EMPTY
        params.append(inspect.Parameter(arg.arg, kind, default=default))
    if a.vararg is not None:
        params.append(inspect.Parameter(
            a.vararg.arg, inspect.Parameter.VAR_POSITIONAL))
    for arg, default in zip(a.kwonlyargs, a.kw_defaults):
        params.append(inspect.Parameter(
            arg.arg, inspect.Parameter.KEYWORD_ONLY,
            default=_EMPTY if default is None else None))
    if a.kwarg is not None:
        params.append(inspect.Parameter(
            a.kwarg.arg, inspect.Parameter.VAR_KEYWORD))
    return inspect.Signature(params)


def _module_helpers(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    """Undecorated module-level ``def``s whose name is bound exactly once."""
    bound: dict[str, int] = {}
    defs: dict[str, ast.FunctionDef] = {}
    for node in tree.body:
        names: list[str] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [n.id for t in targets for n in ast.walk(t)
                     if isinstance(n, ast.Name)]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [(al.asname or al.name).split('.')[0] for al in node.names]
        for name in names:
            bound[name] = bound.get(name, 0) + 1
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and not node.decorator_list):
            defs[node.name] = node
    return {name: fn for name, fn in defs.items() if bound.get(name) == 1}


def _imported_helpers(tree: ast.Module) -> dict[str, tuple[str, str]]:
    """``local name -> (module stem, name)`` for ``from tests.x import y``."""
    found: dict[str, tuple[str, str]] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split('.')
            if node.level == 0 and len(parts) == 2 and parts[0] == 'tests':
                stem = parts[1]
            elif node.level == 1 and len(parts) == 1:
                stem = parts[0]
            else:
                continue
            for alias in node.names:
                found[alias.asname or alias.name] = (stem, alias.name)
    return found


def _locally_rebound(fn: ast.AST) -> set[str]:
    names: set[str] = set()
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        a = fn.args
        for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs]:
            names.add(arg.arg)
        for arg in (a.vararg, a.kwarg):
            if arg is not None:
                names.add(arg.arg)
    for node in ast.walk(fn):
        if node is fn:
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((al.asname or al.name).split('.')[0] for al in node.names)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names.update(node.names)
    return names


def _outermost_scopes(tree: ast.Module):
    """Module-level functions, and methods of module-level classes."""
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node
        elif isinstance(node, ast.ClassDef):
            for item in ast.walk(node):
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    yield item


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(encoding='utf-8'), str(path))
    except (OSError, SyntaxError):
        return None


def _helper_signatures(tree: ast.Module) -> dict[str, inspect.Signature]:
    return {name: _signature(fn) for name, fn in _module_helpers(tree).items()}


def arity_problems(tests_dir: Path) -> list[str]:
    """``path:line: call(...) does not bind to def(...)`` for every mismatch.

    One tree in memory at a time: the suite's sources parse to several GB
    of AST, so only the (small) signatures of imported modules are kept.
    """
    problems: list[str] = []
    imported_cache: dict[str, dict[str, inspect.Signature]] = {}

    def signatures_of(stem: str) -> dict[str, inspect.Signature]:
        if stem not in imported_cache:
            other = _parse(tests_dir / f'{stem}.py')
            imported_cache[stem] = {} if other is None else _helper_signatures(other)
        return imported_cache[stem]

    for path in sorted(tests_dir.rglob('*.py')):
        tree = _parse(path)
        if tree is None:
            continue
        helpers = _helper_signatures(tree)
        for local, (stem, name) in _imported_helpers(tree).items():
            found = signatures_of(stem).get(name)
            if found is not None:
                helpers.setdefault(local, found)
        if not helpers:
            continue
        for scope in _outermost_scopes(tree):
            calls = [
                node for node in ast.walk(scope)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in helpers]
            if not calls:
                continue
            # Conservative: a name rebound anywhere in the scope, nested
            # functions included, is not judged.
            shadowed = _locally_rebound(scope)
            for node in calls:
                name = node.func.id
                if name in shadowed:
                    continue
                if any(isinstance(a, ast.Starred) for a in node.args):
                    continue
                if any(k.arg is None for k in node.keywords):
                    continue
                signature = helpers[name]
                try:
                    signature.bind(
                        *[None] * len(node.args),
                        **{k.arg: None for k in node.keywords})
                except TypeError as error:
                    rel = path.relative_to(tests_dir.parent)
                    problems.append(
                        f'{rel}:{node.lineno}: {name}() called with '
                        f'{len(node.args)} positional '
                        f'{sorted(k.arg for k in node.keywords)} keyword '
                        f'argument(s); def {name}{signature} ({error})')
    return problems


def test_every_helper_call_binds_to_its_signature():
    assert arity_problems(TESTS) == []


def test_a_missing_positional_is_caught(tmp_path):
    (tmp_path / 'test_fake.py').write_text(
        'import pytest\n'
        'def _exec_beside(source, beside, tmp_path):\n'
        '    return source\n'
        '@pytest.mark.occ\n'
        'def test_x(tmp_path):\n'
        '    _exec_beside("s", "b")\n'
        '    _exec_beside("s", "b", tmp_path)\n',
        encoding='utf-8')
    problems = arity_problems(tmp_path)
    assert len(problems) == 1
    assert 'test_fake.py:6: _exec_beside()' in problems[0]


def test_a_shadowed_or_starred_call_is_not_judged(tmp_path):
    (tmp_path / 'test_fake.py').write_text(
        'def _helper(a, b):\n'
        '    return a\n'
        'def test_shadow(_helper):\n'
        '    _helper(1)\n'
        'def test_star():\n'
        '    args = (1, 2)\n'
        '    _helper(*args)\n',
        encoding='utf-8')
    assert arity_problems(tmp_path) == []


@pytest.mark.parametrize('call, ok', [
    ('_h(1)', False), ('_h(1, 2)', True), ('_h(1, 2, 3)', True),
    ('_h(1, 2, 3, 4)', False), ('_h(1, b=2)', True), ('_h(1, z=2)', False),
    ('_h(1, 2, k=3)', True),
])
def test_binding_follows_python(tmp_path, call, ok):
    (tmp_path / 'test_fake.py').write_text(
        f'def _h(a, b, c=0, *, k=1):\n    return a\n'
        f'def test_x():\n    {call}\n', encoding='utf-8')
    assert (arity_problems(tmp_path) == []) is ok
