"""
tests/test_ui_l39_teardown_destroy_f.py
=======================================
Main-window teardowns in two UI test files no other sweep covers (set f)
destroy the window in the test that built it (l35_07 class).

``closing(window)`` closes but does not destroy. A window left in a
reference cycle then stays alive and Python-owned until the cyclic GC
frees it at an arbitrary point in a later test. This is teardown
hygiene, not a crash fix: the gw7 SIGSEGV in the revolve undo test
(l35_07) is the QsciAPIs prepare() worker race fixed in #4040. Every
teardown in the files below now passes ``destroy=True``; none of them
deletes the window again afterwards.

Two pins. The static pin parses each listed file
(test_ui_l16_knit.py, test_ui_sketch_flyouts_offscreen.py) and fails
on any ``closing(...)`` call without a literal ``destroy=True`` keyword.
The live pin runs both listed files in a subprocess
with automatic GC off and a probe that, after each test, collects with
``gc.DEBUG_SAVEALL`` and reports any ``KenformaMainWindow`` in the
garbage whose C++ object is still alive. Offscreen, no grab.

Behaviour mutant table:

=====  ===================================================  =============================================
id     mutant                                               pin
=====  ===================================================  =============================================
S1     any listed teardown back to ``closing(window)``      ``test_listed_teardowns_pass_destroy_true``
S2     static scan that finds no ``closing`` call           ``test_every_listed_file_has_a_closing_call``
S3     a listed teardown passes ``destroy=False``           ``test_listed_teardowns_pass_destroy_true``
S4     ``<name>.deleteLater()`` added after closing          ``test_no_delete_after_destroying_close``
D1     a live-pinned file's teardown back to bare           ``test_live_files_leave_no_window_for_gc``
D2     a Knit teardown called under an alias or helper      ``test_live_files_leave_no_window_for_gc``
=====  ===================================================  =============================================
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

FILES = (
    'tests/test_ui_l16_knit.py',
    'tests/test_ui_sketch_flyouts_offscreen.py',
)

LIVE_FILES = (
    'tests/test_ui_l16_knit.py',
    'tests/test_ui_sketch_flyouts_offscreen.py',
)

PROBE = textwrap.dedent('''
    import gc
    import pytest

    def pytest_configure(config):
        gc.disable()

    def _live_windows():
        from PyQt6 import sip
        gc.set_debug(gc.DEBUG_SAVEALL)
        gc.collect()
        gc.set_debug(0)
        live = 0
        for obj in gc.garbage:
            if type(obj).__name__ == 'KenformaMainWindow':
                try:
                    if not sip.isdeleted(obj):
                        live += 1
                except TypeError:
                    pass
        del gc.garbage[:]
        gc.collect()
        return live

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(item, nextitem):
        yield
        live = _live_windows()
        if live:
            print('\\nL39-LIVE-WINDOW %s %d' % (item.nodeid, live))
''')


def _closing_calls(rel):
    tree = ast.parse((REPO / rel).read_text(encoding='utf-8'), filename=rel)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, 'attr', None)
        if name == 'closing':
            yield node


def test_every_listed_file_has_a_closing_call():
    empty = [rel for rel in FILES if not list(_closing_calls(rel))]
    assert empty == []


def test_listed_teardowns_pass_destroy_true():
    bare = []
    for rel in FILES:
        for call in _closing_calls(rel):
            destroy = [k for k in call.keywords if k.arg == 'destroy']
            if not (len(destroy) == 1
                    and isinstance(destroy[0].value, ast.Constant)
                    and destroy[0].value.value is True):
                bare.append(f'{rel}:{call.lineno}')
    assert bare == []


def _is_delete_of(stmt, name: str) -> bool:
    if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
        return False
    func = stmt.value.func
    return (isinstance(func, ast.Attribute) and func.attr == 'deleteLater'
            and isinstance(func.value, ast.Name) and func.value.id == name)


def test_no_delete_after_destroying_close():
    after = []
    for rel in FILES:
        tree = ast.parse((REPO / rel).read_text(encoding='utf-8'), filename=rel)
        for node in ast.walk(tree):
            for field in ('body', 'orelse', 'finalbody'):
                stmts = getattr(node, field, None)
                if not isinstance(stmts, list):
                    continue
                for i, stmt in enumerate(stmts):
                    call = getattr(stmt, 'value', None)
                    if not (isinstance(stmt, ast.Expr) and isinstance(call, ast.Call)):
                        continue
                    func = call.func
                    name = func.id if isinstance(func, ast.Name) else getattr(func, 'attr', None)
                    if name != 'closing' or not call.args:
                        continue
                    if not isinstance(call.args[0], ast.Name):
                        continue
                    target = call.args[0].id
                    if any(_is_delete_of(s, target) for s in stmts[i + 1:]):
                        after.append(f'{rel}:{stmt.lineno}')
    assert after == []


@pytest.mark.xdist_group('app_chrome')
def test_live_files_leave_no_window_for_gc(tmp_path):
    (tmp_path / 'l39_gc_probe_f.py').write_text(PROBE, encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), str(REPO), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-s', '-p', 'no:cacheprovider',
         '-p', 'no:randomly', '-p', 'no:xdist', '-p', 'l39_gc_probe_f',
         '-m', 'not occ and not gpu and not display and not latex',
         *LIVE_FILES],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ' passed' in out, out[-4000:]
    live = [line for line in out.splitlines() if 'L39-LIVE-WINDOW' in line]
    assert live == [], '\n'.join(live)
