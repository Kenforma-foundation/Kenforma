"""
tests/test_ui_l39_teardown_destroy_a.py
=======================================
Main-window teardowns in chunk a of the bare-``closing`` sweep destroy the
window in the test that built it (l35_07 class, after l38_02).

``closing(window)`` closes but does not destroy. A window left in a
reference cycle then stays alive and Python-owned until the cyclic GC
frees it at an arbitrary point in a later test, which is how hardware
worker gw7 died at the entry of the revolve undo test (l35_07). Every
teardown in the files below now passes ``destroy=True``.

Two pins. The static pin parses each listed file (test_curvature_analysis_ui.py .. test_ui_feature_reorder_wiring.py,
65 files) and fails on any ``closing(...)`` call with one argument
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
    'tests/test_curvature_analysis_ui.py',
    'tests/test_draft_analysis_ui.py',
    'tests/test_mate_wiring.py',
    'tests/test_suggest_dimensions_panel.py',
    'tests/test_u3_fillet_chamfer_ui_display.py',
    'tests/test_ui_aa_wiring.py',
    'tests/test_ui_aar_wiring.py',
    'tests/test_ui_afl_wiring.py',
    'tests/test_ui_al_wiring.py',
    'tests/test_ui_alias_wiring.py',
    'tests/test_ui_ao_wiring.py',
    'tests/test_ui_apm_wiring.py',
    'tests/test_ui_aro_wiring.py',
    'tests/test_ui_ars_wiring.py',
    'tests/test_ui_auto_off_no_save_edit_paths.py',
    'tests/test_ui_autoconstrain_display.py',
    'tests/test_ui_avg_wiring.py',
    'tests/test_ui_bas_wiring.py',
    'tests/test_ui_bsl_wiring.py',
    'tests/test_ui_btw_wiring.py',
    'tests/test_ui_btwe_wiring.py',
    'tests/test_ui_cb_wiring.py',
    'tests/test_ui_centre_rectangle_display.py',
    'tests/test_ui_cf_wiring.py',
    'tests/test_ui_cfc_wiring.py',
    'tests/test_ui_cfh_wiring.py',
    'tests/test_ui_chf_wiring.py',
    'tests/test_ui_chn_wiring.py',
    'tests/test_ui_clearance_panel.py',
    'tests/test_ui_color_wiring.py',
    'tests/test_ui_command_spec.py',
    'tests/test_ui_context_menu_wiring.py',
    'tests/test_ui_cr_wiring.py',
    'tests/test_ui_crl_wiring.py',
    'tests/test_ui_cs_wiring.py',
    'tests/test_ui_datum_wiring.py',
    'tests/test_ui_dc_wiring.py',
    'tests/test_ui_dia_wiring.py',
    'tests/test_ui_dimension_drag_wiring.py',
    'tests/test_ui_dimension_wiring.py',
    'tests/test_ui_dlf_wiring.py',
    'tests/test_ui_dln_wiring.py',
    'tests/test_ui_dmmc_wiring.py',
    'tests/test_ui_dp_wiring.py',
    'tests/test_ui_draft_shell_wiring.py',
    'tests/test_ui_drawing_configuration.py',
    'tests/test_ui_drv_wiring.py',
    'tests/test_ui_dsz_wiring.py',
    'tests/test_ui_dtt_wiring.py',
    'tests/test_ui_dxf_import_display.py',
    'tests/test_ui_edit_debug_wiring.py',
    'tests/test_ui_env_wiring.py',
    'tests/test_ui_eqsp_wiring.py',
    'tests/test_ui_explode_panel.py',
    'tests/test_ui_extrude_place.py',
    'tests/test_ui_face_highlight_wiring.py',
    'tests/test_ui_face_inspect_wiring.py',
    'tests/test_ui_face_ops_wiring.py',
    'tests/test_ui_fav_wiring.py',
    'tests/test_ui_fba_wiring.py',
    'tests/test_ui_fdv_wiring.py',
    'tests/test_ui_feature_edit_wiring.py',
    'tests/test_ui_feature_gizmo_wiring.py',
    'tests/test_ui_feature_name.py',
    'tests/test_ui_feature_reorder_wiring.py',
)

LIVE_FILES = (
    'tests/test_curvature_analysis_ui.py',
    'tests/test_ui_auto_off_no_save_edit_paths.py',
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
    (tmp_path / 'l39_gc_probe_a.py').write_text(PROBE, encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), str(REPO), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-s', '-p', 'no:cacheprovider',
         '-p', 'no:randomly', '-p', 'no:xdist', '-p', 'l39_gc_probe_a',
         *LIVE_FILES],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ' passed' in out, out[-4000:]
    live = [line for line in out.splitlines() if 'L39-LIVE-WINDOW' in line]
    assert live == [], '\n'.join(live)
