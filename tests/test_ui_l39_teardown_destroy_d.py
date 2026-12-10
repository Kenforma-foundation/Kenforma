"""
tests/test_ui_l39_teardown_destroy_d.py
=======================================
Main-window teardowns in the files the l39 sweep had to drop (set d)
destroy the window in the test that built it (l35_07 class).

``closing(window)`` closes but does not destroy. A window left in a
reference cycle then stays alive and Python-owned until the cyclic GC
frees it at an arbitrary point in a later test, which is how hardware
worker gw7 died at the entry of the revolve undo test (l35_07). Every
teardown in the files below now passes ``destroy=True``. These files had
been dropped from the l39_01..03 sweep because each teardown also called
``<name>.deleteLater()`` after ``closing(<name>)``; once ``closing``
destroys the window that second call hits a deleted C++ object
(``RuntimeError: wrapped C/C++ object ... has been deleted``). The
redundant call is removed, and a child widget's ``deleteLater()`` is
queued before ``closing`` so the flush deletes it first.

Two pins. The static pin parses each listed file (test_assembly_context_menu.py .. test_ui_sketch_on_plane_pick.py,
6 files) and fails on any ``closing(...)`` call with one argument
and no keyword. The live pin runs a few of the files in a subprocess
with automatic GC off and a probe that, after each test, collects with
``gc.DEBUG_SAVEALL`` and reports any ``KenformaMainWindow`` in the
garbage whose C++ object is still alive. Offscreen, no grab.

Behaviour mutant table:

=====  ===================================================  =============================================
id     mutant                                               pin
=====  ===================================================  =============================================
S1     any listed teardown back to ``closing(window)``      ``test_listed_teardowns_pass_destroy_true``
S2     static scan that finds no ``closing`` call           ``test_every_listed_file_has_a_closing_call``
S3     re-add ``<name>.deleteLater()`` after closing          ``test_no_delete_after_destroying_close``
D1     a live-pinned file's teardown back to bare           ``test_live_files_leave_no_window_for_gc``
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
    'tests/test_assembly_context_menu.py',
    'tests/test_runner_open_readonly.py',
    'tests/test_ui_assembly_bbox_fit.py',
    'tests/test_ui_axis_triad.py',
    'tests/test_ui_code_editor_pane.py',
    'tests/test_ui_sketch_on_plane_pick.py',
)

LIVE_FILES = (
    'tests/test_ui_axis_triad.py',
    'tests/test_ui_assembly_bbox_fit.py',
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
            if len(call.args) == 1 and not call.keywords:
                bare.append(f'{rel}:{call.lineno}')
    assert bare == []


def test_no_delete_after_destroying_close():
    after = []
    for rel in FILES:
        lines = (REPO / rel).read_text(encoding='utf-8').splitlines()
        for call in _closing_calls(rel):
            if not call.args or not isinstance(call.args[0], ast.Name):
                continue
            name = call.args[0].id
            nxt = lines[call.end_lineno].strip() if call.end_lineno < len(lines) else ''
            if nxt == f'{name}.deleteLater()':
                after.append(f'{rel}:{call.end_lineno + 1}')
    assert after == []


@pytest.mark.xdist_group('app_chrome')
def test_live_files_leave_no_window_for_gc(tmp_path):
    (tmp_path / 'l39_gc_probe_d.py').write_text(PROBE, encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), str(REPO), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-s', '-p', 'no:cacheprovider',
         '-p', 'no:randomly', '-p', 'no:xdist', '-p', 'l39_gc_probe_d',
         *LIVE_FILES],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ' passed' in out, out[-4000:]
    live = [line for line in out.splitlines() if 'L39-LIVE-WINDOW' in line]
    assert live == [], '\n'.join(live)
