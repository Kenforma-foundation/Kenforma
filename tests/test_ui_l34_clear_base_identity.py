"""l34_01: import-hygiene tests must leave kenforma.ui.product_clear_dialog_base
as the module object every *_dialog subclass was built on.

A bare sys.modules.pop() of the base, with no restore, makes the next
`from kenforma.ui.product_clear_dialog_base import ClearDialogBase` a new
class. Under xdist, a dialog module imported earlier in the same worker then
fails isinstance(dlg, ClearDialogBase) (l26 clear_tolerance_copy, 4 nodes).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TESTS = REPO / 'tests'
BASE = 'kenforma.ui.product_clear_dialog_base'
RAW_POP = "sys.modules.pop('%s'" % BASE
RESTORE = "sys.modules['%s'] = " % BASE
# No bare pop of the base is left on main: l19 clear_dimension and l22
# delete_component were the last two (they drifted the base class under
# xdist: isinstance(dialog, ClearDialogBase) False in l21/l22/l23).
ALLOWED_BARE_POP: set[str] = set()


def _bare_pop_files():
    found = set()
    for path in sorted(TESTS.glob('test_*.py')):
        if path.name == Path(__file__).name:
            continue
        text = path.read_text(encoding='utf-8')
        if RAW_POP in text and RESTORE not in text:
            found.add(path.name)
    return found


def test_no_new_bare_pop_of_the_clear_dialog_base():
    assert _bare_pop_files() == ALLOWED_BARE_POP


def test_converted_sites_use_monkeypatch_delitem():
    pattern = re.compile(
        r"monkeypatch\.delitem\(sys\.modules, '%s', raising=False\)" % re.escape(BASE))
    names = (
        'test_ui_l20_delete_mate.py', 'test_ui_l20_set_material.py',
        'test_ui_l22_component_linear_pattern.py', 'test_ui_l23_component_linear_grid.py',
        'test_ui_l23_delete_feature.py', 'test_ui_l26_fix_component.py',
        'test_ui_l19_clear_dimension.py', 'test_ui_l22_delete_component.py',
    )
    for name in names:
        text = (TESTS / name).read_text(encoding='utf-8')
        assert pattern.search(text), name
        assert RAW_POP not in text, name


_PROBE = r'''
import sys, pytest
import kenforma.ui.product_clear_dialog_base as base
import kenforma.ui.product_clear_tolerance_dialog as tol
rc = pytest.main(['-q', '-p', 'no:randomly', '-p', 'no:cacheprovider', '-p', 'no:xdist', *sys.argv[1:]])
assert rc == 0, rc
assert sys.modules['kenforma.ui.product_clear_dialog_base'] is base
assert getattr(sys.modules['kenforma.ui'], 'product_clear_dialog_base') is base
assert issubclass(tol.ClearToleranceDialog, sys.modules['kenforma.ui.product_clear_dialog_base'].ClearDialogBase)
import kenforma.ui.product_inside_mate_dialog as ins
assert ins.ClearDialogBase is base.ClearDialogBase
assert issubclass(ins.InsideMateDialog, base.ClearDialogBase)
print('IDENTITY-OK')
'''


def test_hygiene_tests_leave_the_base_module_in_place():
    nodes = [
        'tests/test_ui_l20_delete_mate.py', 'tests/test_ui_l20_set_material.py',
        'tests/test_ui_l23_delete_feature.py', 'tests/test_ui_l26_fix_component.py',
        'tests/test_ui_l19_clear_dimension.py', 'tests/test_ui_l22_delete_component.py',
    ]
    nodes = [n + '::' + _bind_node(n) for n in nodes]
    nodes.append('tests/test_ui_l24_inside_facing.py::test_open_dialog_reloads_stale_clear_dialog_base')
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
    proc = subprocess.run(
        [sys.executable, '-c', _PROBE, *nodes], cwd=str(REPO), env=env,
        capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0 and 'IDENTITY-OK' in proc.stdout, proc.stdout[-2000:] + proc.stderr[-2000:]


def _bind_node(rel):
    text = (REPO / rel).read_text(encoding='utf-8')
    cls = None
    for line in text.split('\n'):
        m = re.match(r'class (\w+)', line)
        if m:
            cls = m.group(1)
        if 'def test_bind_does_not_import_dialog' in line:
            return (cls + '::' if cls and line.startswith('    ') else '') + 'test_bind_does_not_import_dialog'
    raise AssertionError('no bind test in ' + rel)


_FAIL_PLUGIN = r'''
import sys

import pytest

BASE = 'kenforma.ui.product_clear_dialog_base'


class _FailBaseImport:
    """Fail the test's own re-import of the popped base (the F-3 window)."""

    def find_spec(self, name, path=None, target=None):
        if name == BASE:
            raise ImportError('forced l24 open failure')
        return None


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item):
    sys.meta_path.insert(0, _FailBaseImport())


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item):
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _FailBaseImport)]
'''

_FAIL_PROBE = r'''
import sys, pytest
import kenforma.ui.product_clear_dialog_base as base
rc = pytest.main(['-q', '-p', 'no:randomly', '-p', 'no:cacheprovider', '-p', 'no:xdist',
                  '-p', 'l34_fail_open', *sys.argv[1:]])
assert rc == 1, rc
assert sys.modules['kenforma.ui.product_clear_dialog_base'] is base
assert getattr(sys.modules['kenforma.ui'], 'product_clear_dialog_base') is base
import kenforma.ui.product_inside_mate_dialog as ins
assert ins.ClearDialogBase is base.ClearDialogBase
print('RESTORED-ON-FAILURE')
'''


def test_l24_reload_restores_the_base_when_the_test_fails(tmp_path):
    """UI #4009 F-3 / O3: the l24 restore must run on the failure path too."""
    (tmp_path / 'l34_fail_open.py').write_text(_FAIL_PLUGIN, encoding='utf-8')
    node = 'tests/test_ui_l24_inside_facing.py::test_open_dialog_reloads_stale_clear_dialog_base'
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-c', _FAIL_PROBE, node], cwd=str(REPO), env=env,
        capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert 'forced l24 open failure' in out, out[-2000:]
    assert proc.returncode == 0 and 'RESTORED-ON-FAILURE' in proc.stdout, out[-2000:]


_REBIND_PROBE = r'''
import sys, pytest
import kenforma.ui.product_clear_dialog_base as base
import kenforma.ui.product_inside_mate_dialog as ins
rc = pytest.main(['-q', '-p', 'no:randomly', '-p', 'no:cacheprovider', '-p', 'no:xdist', *sys.argv[1:]])
assert rc == 0, rc
assert ins.ClearDialogBase is base.ClearDialogBase
print('REBOUND-ON-SUCCESS')
'''


def test_l24_reload_rebinds_inside_mate_after_the_test():
    """UI #4022 F-2 / R2: finally must reload product_inside_mate_dialog onto the restored base."""
    node = 'tests/test_ui_l24_inside_facing.py::test_open_dialog_reloads_stale_clear_dialog_base'
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
    proc = subprocess.run(
        [sys.executable, '-c', _REBIND_PROBE, node], cwd=str(REPO), env=env,
        capture_output=True, text=True, timeout=600)
    out = proc.stdout[-2000:] + proc.stderr[-2000:]
    assert proc.returncode == 0 and 'REBOUND-ON-SUCCESS' in proc.stdout, out
