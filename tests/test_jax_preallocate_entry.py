"""
tests/test_jax_preallocate_entry.py
===================================
Product entry points set XLA_PYTHON_CLIENT_PREALLOCATE=false before JAX
can be imported, and they leave an explicit value alone.

The check is a fresh interpreter. A ``sys.meta_path`` finder records
every attempt to import ``jax`` or ``jaxlib`` and then returns None, so
the attempt is visible even when JAX is not installed (a failed import
does not leave ``jax`` in ``sys.modules``). Each attempt must already
see the variable, and must already see that ``disable_xla_preallocate``
has run. Moving the call to after an import that pulls JAX in fails
that check.

``python -m kenforma.ui`` imports ``kenforma/__init__.py`` and
``kenforma/ui/__init__.py`` before ``__main__`` runs. Those two stay
JAX-free; the finder is installed before either of them loads, so a
JAX import added there fails this test. ``runpy`` executes ``__main__``
with a stubbed ``launch`` so the event loop does not start.

Clash workers are a spawn interpreter. Importing
``kenforma.tools.clash_subprocess`` calls ``disable_xla_preallocate``
before OCC or the runner, and ``setdefault`` keeps a value already in
the environment. The QThread workers in the UI share the app process.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma._jax_env import PREALLOCATE_VAR

REPO_ROOT = Path(__file__).parent.parent

#: ``runner`` and ``app`` are imported. ``ui_main`` is
#: ``runpy.run_module('kenforma.ui')`` with ``launch`` stubbed.
ENTRY_MODES = ('runner', 'ui_main', 'app')

_CHILD = r"""
import importlib.abc
import json
import os
import runpy
import sys

sys.path.insert(0, {root!r})
mode = sys.argv[1]
var = {var!r}
attempts = []

class _RecordJaxImport(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        root_name = fullname.split('.', 1)[0]
        if root_name not in ('jax', 'jaxlib'):
            return None
        env_mod = sys.modules.get('kenforma._jax_env')
        helper = None if env_mod is None else env_mod.jax_was_imported
        attempts.append({{
            'name': fullname,
            'preallocate': os.environ.get(var),
            'helper_called': helper is not None,
        }})
        return None

sys.meta_path.insert(0, _RecordJaxImport())

launch_called = False
import_error = ''

if mode == 'too_late':
    try:
        import jax  # noqa: F401
    except ImportError:
        pass
    from kenforma._jax_env import disable_xla_preallocate
    disable_xla_preallocate()
elif mode == 'runner':
    import kenforma.runner  # noqa: F401
elif mode == 'ui_main':
    import kenforma.ui as ui

    def _stub_launch():
        global launch_called
        launch_called = True

    ui.launch = _stub_launch
    runpy.run_module('kenforma.ui', run_name='__main__')
elif mode == 'app':
    try:
        import kenforma.ui.app  # noqa: F401
    except ImportError as exc:
        import_error = str(exc)
        if 'PyQt6' not in import_error:
            raise
else:
    raise SystemExit('unknown mode ' + mode)

if mode != 'too_late':
    try:
        import jax  # noqa: F401
    except ImportError:
        pass

env_mod = sys.modules.get('kenforma._jax_env')
helper = None if env_mod is None else env_mod.jax_was_imported
print('KFPROBE ' + json.dumps({{
    'preallocate': os.environ.get(var),
    'helper': helper,
    'launch_called': launch_called,
    'import_error': import_error,
    'attempts': attempts,
}}))
"""


def _probe(mode: str, preallocate: str | None) -> dict:
    """Run one entry in a fresh interpreter. Return the probe payload."""
    src = _CHILD.format(root=str(REPO_ROOT), var=PREALLOCATE_VAR)
    env = dict(os.environ)
    if preallocate is None:
        env.pop(PREALLOCATE_VAR, None)
    else:
        env[PREALLOCATE_VAR] = preallocate
    proc = subprocess.run(
        [sys.executable, '-c', src, mode],
        capture_output=True, text=True, timeout=300, env=env,
    )
    assert proc.returncode == 0, proc.stderr
    line = next(
        (ln for ln in proc.stdout.splitlines() if ln.startswith('KFPROBE ')),
        None,
    )
    assert line is not None, proc.stdout + proc.stderr
    import json
    return json.loads(line[len('KFPROBE '):])


def _skip_if_app_import_stopped(payload: dict) -> None:
    """A missing PyQt6 aborts ``import kenforma.ui.app`` after the helper.

    That partial run used to pass. It is not the full module import, so
    it is a skip, not a success.
    """
    err = payload.get('import_error') or ''
    if err:
        pytest.skip(
            'PyQt6 cannot be imported, so kenforma.ui.app did not '
            f'finish loading: {err}'
        )


def _attempts_saw_the_policy(payload: dict, expected: str) -> None:
    """Every jax/jaxlib import attempt already had the policy in place."""
    _skip_if_app_import_stopped(payload)
    assert payload['attempts'], payload
    assert payload['helper'] is not None
    assert payload['preallocate'] == expected
    for attempt in payload['attempts']:
        assert attempt['helper_called'] is True, attempt
        assert attempt['preallocate'] == expected, attempt


class TestClashWorkersDisablePreallocate:
    """A spawn worker imports this module before OCC or the runner."""

    def test_importing_the_pool_sets_preallocate_false(self):
        payload = _probe_pool(None)
        assert payload == 'false'

    def test_importing_the_pool_leaves_an_explicit_true_alone(self):
        payload = _probe_pool('true')
        assert payload == 'true'


def _probe_pool(preallocate: str | None) -> str:
    code = (
        'import sys\n'
        f'sys.path.insert(0, {str(REPO_ROOT)!r})\n'
        'import os\n'
        f'os.environ.pop({PREALLOCATE_VAR!r}, None)\n'
        + (
            f'os.environ[{PREALLOCATE_VAR!r}] = {preallocate!r}\n'
            if preallocate is not None else ''
        )
        + 'import kenforma.tools.clash_subprocess\n'
        + f'print(os.environ.get({PREALLOCATE_VAR!r}))\n'
    )
    env = dict(os.environ)
    env.pop(PREALLOCATE_VAR, None)
    if preallocate is not None:
        env[PREALLOCATE_VAR] = preallocate
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True, text=True, timeout=60, env=env,
        cwd=str(REPO_ROOT),
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip().splitlines()[-1]


class TestEntryPointsDisablePreallocate:

    @pytest.mark.parametrize('mode', ENTRY_MODES)
    def test_import_sets_preallocate_before_any_jax_attempt(self, mode):
        payload = _probe(mode, None)
        _attempts_saw_the_policy(payload, 'false')
        if mode == 'ui_main':
            assert payload['launch_called'] is True

    @pytest.mark.parametrize('mode', ENTRY_MODES)
    def test_import_leaves_an_explicit_true_alone(self, mode):
        payload = _probe(mode, 'true')
        _attempts_saw_the_policy(payload, 'true')

    def test_an_attempt_before_the_helper_is_visible_without_jax(self):
        """The finder, not ``'jax' in sys.modules``, is what makes this fail.

        A machine without JAX never puts ``jax`` in ``sys.modules``, so
        that flag stays false even when ``import jax`` ran first.
        """
        payload = _probe('too_late', None)
        assert payload['attempts']
        first = payload['attempts'][0]
        assert first['name'] == 'jax'
        assert first['helper_called'] is False
        assert first['preallocate'] is None


def _imports_jax(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        names = [alias.name for alias in node.names]
    elif isinstance(node, ast.ImportFrom) and node.module:
        names = [node.module]
    else:
        return False
    return any(name.split('.', 1)[0] in ('jax', 'jaxlib') for name in names)


def _module_level_helper_lineno(tree: ast.AST) -> int | None:
    for stmt in tree.body:
        call = stmt.value if isinstance(stmt, ast.Expr) else None
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        if isinstance(func, ast.Name) and func.id == 'disable_xla_preallocate':
            return stmt.lineno
    return None


def _is_future_import(node: ast.AST) -> bool:
    return isinstance(node, ast.ImportFrom) and node.module == '__future__'


def _is_helper_import(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.ImportFrom)
        and node.module == 'kenforma._jax_env'
        and any(alias.name == 'disable_xla_preallocate' for alias in node.names)
    )


class TestHelperCallPrecedesJaxImports:
    """Source order, without matching a comment that happens to say import jax."""

    def test_the_runner_call_precedes_every_other_import(self):
        """``disable_xla_preallocate()`` is above ``import argparse``.

        ``from __future__`` stays first. The helper's own import is the
        only other one allowed above the call. This file is unmarked, so
        it stays in the pure-Python tier
        (``not occ and not gpu and not display and not latex``).
        """
        tree = ast.parse((REPO_ROOT / 'kenforma/runner.py').read_text(encoding='utf-8'))
        call_idx = None
        for i, stmt in enumerate(tree.body):
            call = stmt.value if isinstance(stmt, ast.Expr) else None
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == 'disable_xla_preallocate'
            ):
                call_idx = i
                break
        assert call_idx is not None
        saw_helper_import = False
        for i, stmt in enumerate(tree.body):
            if not isinstance(stmt, (ast.Import, ast.ImportFrom)):
                continue
            if _is_future_import(stmt) or _is_helper_import(stmt):
                assert i < call_idx, ast.dump(stmt)
                saw_helper_import = saw_helper_import or _is_helper_import(stmt)
                continue
            assert i > call_idx, ast.dump(stmt)
        assert saw_helper_import

    @pytest.mark.parametrize('rel', (
        'kenforma/runner.py',
        'kenforma/ui/__main__.py',
        'kenforma/ui/app.py',
    ))
    def test_the_module_level_call_precedes_every_jax_import(self, rel):
        tree = ast.parse((REPO_ROOT / rel).read_text(encoding='utf-8'))
        helper_at = _module_level_helper_lineno(tree)
        assert helper_at is not None, rel
        jax_lines = [
            node.lineno for node in ast.walk(tree) if _imports_jax(node)
        ]
        assert all(helper_at < line for line in jax_lines), (rel, jax_lines)
