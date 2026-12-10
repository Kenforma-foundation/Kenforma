"""l36_06: two UI #4009 F-2 gaps in the clear-dialog base identity pins.

1. ``test_ui_l34_clear_base_identity.py::test_hygiene_tests_leave_the_base_module_in_place``
   runs four bind tests; the l22_component_linear_pattern and
   l23_component_linear_grid bind tests (converted to
   ``monkeypatch.delitem`` by #4009) are not in it. They run here.
2. l26 takes ``ClearDialogBase`` from ``product_clear_tolerance_dialog``
   (the module the dialog subclasses), not a fresh import of the base.
   Mutant O1 (re-import from ``product_clear_dialog_base``) survived the
   l34 pins. Here a poisoner pops and re-imports the base after the
   tolerance dialog is bound, then the l26 tests must still pass.

Both run in a subprocess, so the poison never reaches this worker.

Behaviour mutant table:

====  ==============================================================  ==========================================================
id    mutant                                                          pin
====  ==============================================================  ==========================================================
H1    l22_component_linear_pattern bind back to a bare pop            ``test_more_bind_tests_leave_the_base_module_in_place``
H2    l23_component_linear_grid bind back to a bare pop               ``test_more_bind_tests_leave_the_base_module_in_place``
O1    l26 imports ``ClearDialogBase`` from ``product_clear_dialog_base``  ``test_l26_identity_survives_a_stale_base_reimport``
====  ==============================================================  ==========================================================
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

_HYGIENE = r'''
import sys, pytest
import kenforma.ui.product_clear_dialog_base as base
import kenforma.ui.product_clear_tolerance_dialog as tol
rc = pytest.main(['-q', '-p', 'no:randomly', '-p', 'no:cacheprovider', '-p', 'no:xdist', *sys.argv[1:]])
assert rc == 0, rc
assert sys.modules['kenforma.ui.product_clear_dialog_base'] is base
assert getattr(sys.modules['kenforma.ui'], 'product_clear_dialog_base') is base
assert issubclass(tol.ClearToleranceDialog, sys.modules['kenforma.ui.product_clear_dialog_base'].ClearDialogBase)
print('IDENTITY-OK')
'''

_POISON = r'''
import sys, pytest
import kenforma.ui.product_clear_tolerance_dialog as tol
old = sys.modules['kenforma.ui.product_clear_dialog_base']
sys.modules.pop('kenforma.ui.product_clear_dialog_base')
import kenforma.ui.product_clear_dialog_base as fresh
sys.modules['kenforma.ui.product_clear_dialog_base'] = fresh
assert fresh.ClearDialogBase is not old.ClearDialogBase
assert tol.ClearDialogBase is old.ClearDialogBase
rc = pytest.main(['-q', '-p', 'no:randomly', '-p', 'no:cacheprovider', '-p', 'no:xdist', *sys.argv[1:]])
assert rc == 0, rc
print('POISON-SURVIVED')
'''


def _env():
    return dict(os.environ, QT_QPA_PLATFORM='offscreen')


def _bind_node(rel):
    text = (REPO / rel).read_text(encoding='utf-8')
    cls = None
    for line in text.split('\n'):
        m = re.match(r'class (\w+)', line)
        if m:
            cls = m.group(1)
        if 'def test_bind_does_not_import_dialog' in line:
            return rel + '::' + (cls + '::' if cls and line.startswith('    ') else '') + 'test_bind_does_not_import_dialog'
    raise AssertionError('no bind test in ' + rel)


def test_more_bind_tests_leave_the_base_module_in_place():
    nodes = [_bind_node(rel) for rel in (
        'tests/test_ui_l22_component_linear_pattern.py',
        'tests/test_ui_l23_component_linear_grid.py',
    )]
    proc = subprocess.run(
        [sys.executable, '-c', _HYGIENE, *nodes], cwd=str(REPO), env=_env(),
        capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0 and 'IDENTITY-OK' in proc.stdout, proc.stdout[-2000:] + proc.stderr[-2000:]


def test_l26_identity_survives_a_stale_base_reimport():
    proc = subprocess.run(
        [sys.executable, '-c', _POISON, 'tests/test_ui_l26_clear_tolerance_copy.py'],
        cwd=str(REPO), env=_env(), capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0 and 'POISON-SURVIVED' in proc.stdout, proc.stdout[-2000:] + proc.stderr[-2000:]
