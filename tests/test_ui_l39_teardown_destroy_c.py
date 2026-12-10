"""
tests/test_ui_l39_teardown_destroy_c.py
=======================================
Main-window teardowns in chunk c of the bare-``closing`` sweep destroy the
window in the test that built it (l35_07 class, after l38_02).

``closing(window)`` closes but does not destroy. A window left in a
reference cycle then stays alive and Python-owned until the cyclic GC
frees it at an arbitrary point in a later test, which is how hardware
worker gw7 died at the entry of the revolve undo test (l35_07). Every
teardown in the files below now passes ``destroy=True``.

Two pins. The static pin parses each listed file (test_ui_sketch_construction_display.py .. test_ui_window_reuse_display.py,
66 files) and fails on any ``closing(...)`` call with one argument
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
    'tests/test_ui_sketch_construction_display.py',
    'tests/test_ui_sketch_corner_display.py',
    'tests/test_ui_sketch_dimension_contrast.py',
    'tests/test_ui_sketch_dimension_wiring.py',
    'tests/test_ui_sketch_dof_nav.py',
    'tests/test_ui_sketch_draw_persist.py',
    'tests/test_ui_sketch_entity_feedback_wiring.py',
    'tests/test_ui_sketch_entity_select_display.py',
    'tests/test_ui_sketch_exit_refit_display.py',
    'tests/test_ui_sketch_flyouts_display.py',
    'tests/test_ui_sketch_hv_snap_display.py',
    'tests/test_ui_sketch_idle_visibility.py',
    'tests/test_ui_sketch_mirror_display.py',
    'tests/test_ui_sketch_normal_to.py',
    'tests/test_ui_sketch_offset_display.py',
    'tests/test_ui_sketch_on_plane_wiring.py',
    'tests/test_ui_sketch_origin_pick_display.py',
    'tests/test_ui_sketch_overlay_two_sketches_display.py',
    'tests/test_ui_sketch_point_centerline_display.py',
    'tests/test_ui_sketch_point_snap_display.py',
    'tests/test_ui_sketch_px_per_m_display.py',
    'tests/test_ui_sketch_relation_panel_display.py',
    'tests/test_ui_sketch_relations_display.py',
    'tests/test_ui_sketch_repair.py',
    'tests/test_ui_sketch_run_keeps_state_display.py',
    'tests/test_ui_sketch_shape_tools_display.py',
    'tests/test_ui_sketch_sitting_window.py',
    'tests/test_ui_sketch_smart_dimension_callout_qt.py',
    'tests/test_ui_sketch_smart_dimension_display.py',
    'tests/test_ui_sketch_snap_wiring.py',
    'tests/test_ui_sketch_tools_after_entry_display.py',
    'tests/test_ui_sketch_trim_preview_display.py',
    'tests/test_ui_sketch_typed_dimension_display.py',
    'tests/test_ui_sketch_undo.py',
    'tests/test_ui_sketch_viewport_undo.py',
    'tests/test_ui_sl_wiring.py',
    'tests/test_ui_slo_wiring.py',
    'tests/test_ui_smart_dimension_notice.py',
    'tests/test_ui_smart_dimension_p0.py',
    'tests/test_ui_smart_dimension_right_click.py',
    'tests/test_ui_sos_wiring.py',
    'tests/test_ui_sph_wiring.py',
    'tests/test_ui_sq_wiring.py',
    'tests/test_ui_st_wiring.py',
    'tests/test_ui_statusbar.py',
    'tests/test_ui_sth_wiring.py',
    'tests/test_ui_subassembly.py',
    'tests/test_ui_thr_wiring.py',
    'tests/test_ui_tld_wiring.py',
    'tests/test_ui_tolerance_wiring.py',
    'tests/test_ui_tp_wiring.py',
    'tests/test_ui_tpl_wiring.py',
    'tests/test_ui_triad.py',
    'tests/test_ui_trl_wiring.py',
    'tests/test_ui_typ_wiring.py',
    'tests/test_ui_u2_emphasis.py',
    'tests/test_ui_ub_wiring.py',
    'tests/test_ui_udo_wiring.py',
    'tests/test_ui_udp_wiring.py',
    'tests/test_ui_unbuilt_wiring.py',
    'tests/test_ui_undo_auto_off_no_save.py',
    'tests/test_ui_undo_focus_lifetime.py',
    'tests/test_ui_undo_resync_save.py',
    'tests/test_ui_view_drag_wiring.py',
    'tests/test_ui_window_reuse.py',
    'tests/test_ui_window_reuse_display.py',
)

LIVE_FILES = (
    'tests/test_ui_undo_auto_off_no_save.py',
    'tests/test_ui_undo_focus_lifetime.py',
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


@pytest.mark.xdist_group('app_chrome')
def test_live_files_leave_no_window_for_gc(tmp_path):
    (tmp_path / 'l39_gc_probe_c.py').write_text(PROBE, encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), str(REPO), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-s', '-p', 'no:cacheprovider',
         '-p', 'no:randomly', '-p', 'no:xdist', '-p', 'l39_gc_probe_c',
         *LIVE_FILES],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ' passed' in out, out[-4000:]
    live = [line for line in out.splitlines() if 'L39-LIVE-WINDOW' in line]
    assert live == [], '\n'.join(live)
