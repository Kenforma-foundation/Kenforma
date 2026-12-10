"""
tests/test_ui_l38_gc_live_window_pin.py
=======================================
Teardown and leak cleanup: main windows built by the rebuild-after-edit,
reference-geometry, reference arc-length and l20 set-material tests are
destroyed in their own teardown (``closing(..., destroy=True)``), not
left for a later cyclic GC pass.

Those tests closed their ``KenformaMainWindow`` with ``closing(window)``,
which closes but does not destroy. The window stays in a reference
cycle, alive and Python-owned, until the cyclic GC frees it at an
arbitrary later test. This pin is that teardown hygiene, not a crash
fix: the gw7 SIGSEGV at
``tests/test_ui_revolve_dialog.py::test_one_editor_undo_restores_the_source``
(l35_07) stays open as an outside flake.

The pin runs the affected nodes in a subprocess with a probe plugin.
After each test the plugin collects with ``gc.DEBUG_SAVEALL`` and counts
``KenformaMainWindow`` wrappers in the garbage whose C++ object is still
alive. ``gc.disable`` in the subprocess is defensive only; the explicit
DEBUG_SAVEALL collect is what counts a leak. Any live count fails the
pin. The pin also asserts the probe constructed at least one main
window, so a no-op probe cannot pass. Forced ``QT_QPA_PLATFORM=offscreen``,
no grab.

Behaviour mutant table:

=====  ==========================================================  ===================================
id     mutant                                                      pin
=====  ==========================================================  ===================================
G1     rebuild_after_edit fixture back to ``closing(built)``       ``test_no_live_window_reaches_gc``
G2     one ref_geometry teardown back to ``closing(window)``       ``test_no_live_window_reaches_gc``
G3     reference_arc_length teardown back to ``closing(window)``   ``test_no_live_window_reaches_gc``
G4     l20 set_material fixture back to ``closing(built)``          ``test_no_live_window_reaches_gc``
F3     probe reports 0 constructed main windows                    ``test_no_live_window_reaches_gc``
=====  ==========================================================  ===================================
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.xdist_group('app_chrome')

REPO = Path(__file__).resolve().parents[1]

NODES = (
    'tests/test_ui_rebuild_after_edit.py',
    'tests/test_ui_ref_geometry.py::test_one_undo_restores_byte_identical_source',
    'tests/test_ui_ref_geometry.py'
    '::test_a_non_part_document_disables_the_menu_with_the_pinned_tooltip',
    'tests/test_ui_ref_geometry.py::test_the_palette_harvest_lists_all_five_on_a_part',
    'tests/test_ui_reference_arc_length.py::TestTabCycle',
    'tests/test_ui_l20_set_material.py::test_success_e2e',
)

PROBE = textwrap.dedent('''
    import gc
    import pytest

    _saw = [0]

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

    def _patch_ctor():
        from kenforma.ui.mainwindow import KenformaMainWindow
        if getattr(KenformaMainWindow.__init__, '_l38_saw', False):
            return
        orig = KenformaMainWindow.__init__

        def _init(self, *a, **k):
            orig(self, *a, **k)
            _saw[0] += 1

        _init._l38_saw = True
        KenformaMainWindow.__init__ = _init

    def pytest_configure(config):
        # gc.disable is defensive only: the explicit DEBUG_SAVEALL
        # collect below is what counts a leak.
        gc.disable()

    def pytest_collection_finish(session):
        _patch_ctor()

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(item, nextitem):
        yield
        live = _live_windows()
        if live:
            print('\\\\nL38-LIVE-WINDOW %s %d' % (item.nodeid, live))

    def pytest_sessionfinish(session, exitstatus):
        print('\\nL38-SAW-WINDOWS %d' % _saw[0])
''')


def test_no_live_window_reaches_gc(tmp_path):
    (tmp_path / 'l38_gc_probe.py').write_text(PROBE, encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), str(REPO), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-s', '-p', 'no:cacheprovider',
         '-p', 'no:randomly', '-p', 'no:xdist', '-p', 'l38_gc_probe', *NODES],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ' passed' in out, out[-4000:]
    live = [line for line in out.splitlines() if 'L38-LIVE-WINDOW' in line]
    assert live == [], '\n'.join(live)
    saw_lines = [line for line in out.splitlines() if 'L38-SAW-WINDOWS' in line]
    assert saw_lines, out[-4000:]
    saw = int(saw_lines[-1].split()[-1])
    assert saw >= 1, out[-4000:]
