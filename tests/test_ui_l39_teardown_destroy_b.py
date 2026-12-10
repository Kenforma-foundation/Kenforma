"""
tests/test_ui_l39_teardown_destroy_b.py
=======================================
Main-window teardowns in chunk b of the bare-``closing`` sweep destroy the
window in the test that built it (l35_07 class, after l38_02).

``closing(window)`` closes but does not destroy. A window left in a
reference cycle then stays alive and Python-owned until the cyclic GC
frees it at an arbitrary point in a later test, which is how hardware
worker gw7 died at the entry of the revolve undo test (l35_07). Every
teardown in the files below now passes ``destroy=True``.

Two pins. The static pin parses each listed file (test_ui_frf_wiring.py .. test_ui_sketch_auto_normal_exit.py,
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
    'tests/test_ui_frf_wiring.py',
    'tests/test_ui_fs_wiring.py',
    'tests/test_ui_ftl_wiring.py',
    'tests/test_ui_ftp_wiring.py',
    'tests/test_ui_fub_wiring.py',
    'tests/test_ui_fud_wiring.py',
    'tests/test_ui_fudo_wiring.py',
    'tests/test_ui_grouped_menu_display.py',
    'tests/test_ui_hcs_wiring.py',
    'tests/test_ui_history_toolbar.py',
    'tests/test_ui_history_toolbar_focus.py',
    'tests/test_ui_hole_wiring.py',
    'tests/test_ui_ind_wiring.py',
    'tests/test_ui_insert_part_dialog.py',
    'tests/test_ui_insert_part_display.py',
    'tests/test_ui_interference_pool.py',
    'tests/test_ui_interference_wiring.py',
    'tests/test_ui_l11_seam_adoption.py',
    'tests/test_ui_l12_cosmetic_thread_seam.py',
    'tests/test_ui_l12_driven_pattern_seam.py',
    'tests/test_ui_l13_revolve_library_copy.py',
    'tests/test_ui_l13_seam_adoption_a.py',
    'tests/test_ui_l13_seam_adoption_b.py',
    'tests/test_ui_l14_rollback_copy_pins.py',
    'tests/test_ui_l15_configuration_rename_delete.py',
    'tests/test_ui_l15_rollback_restore_copy.py',
    'tests/test_ui_l15_snap_hook.py',
    'tests/test_ui_l16_configuration_keys.py',
    'tests/test_ui_l17_mate_hinge_midplane.py',
    'tests/test_ui_l20_delete_mate.py',
    'tests/test_ui_le_wiring.py',
    'tests/test_ui_lim_wiring.py',
    'tests/test_ui_lnf_wiring.py',
    'tests/test_ui_lsp_wiring.py',
    'tests/test_ui_mdt_wiring.py',
    'tests/test_ui_mmc_wiring.py',
    'tests/test_ui_msz_wiring.py',
    'tests/test_ui_named_face_hud.py',
    'tests/test_ui_named_views.py',
    'tests/test_ui_new_document.py',
    'tests/test_ui_nts_wiring.py',
    'tests/test_ui_nx_wiring.py',
    'tests/test_ui_oah_wiring.py',
    'tests/test_ui_odn_wiring.py',
    'tests/test_ui_ofs_wiring.py',
    'tests/test_ui_ori_wiring.py',
    'tests/test_ui_ors_wiring.py',
    'tests/test_ui_pm_wiring.py',
    'tests/test_ui_pmi_wiring.py',
    'tests/test_ui_present_wiring.py',
    'tests/test_ui_presentation_wiring.py',
    'tests/test_ui_prj_wiring.py',
    'tests/test_ui_quick_mates_wiring.py',
    'tests/test_ui_rad_wiring.py',
    'tests/test_ui_radial_menu_wiring.py',
    'tests/test_ui_ref_wiring.py',
    'tests/test_ui_rml_wiring.py',
    'tests/test_ui_rollback_camera.py',
    'tests/test_ui_rounding_wiring.py',
    'tests/test_ui_safe_camera.py',
    'tests/test_ui_section_wiring.py',
    'tests/test_ui_sf_wiring.py',
    'tests/test_ui_shell_g5_display.py',
    'tests/test_ui_shortcuts.py',
    'tests/test_ui_sketch_auto_normal_exit.py',
)

LIVE_FILES = (
    'tests/test_ui_l14_rollback_copy_pins.py',
    'tests/test_ui_l12_cosmetic_thread_seam.py',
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
    (tmp_path / 'l39_gc_probe_b.py').write_text(PROBE, encoding='utf-8')
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = env.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        p for p in (str(tmp_path), str(REPO), env.get('PYTHONPATH', '')) if p)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-s', '-p', 'no:cacheprovider',
         '-p', 'no:randomly', '-p', 'no:xdist', '-p', 'l39_gc_probe_b',
         *LIVE_FILES],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]
    assert ' passed' in out, out[-4000:]
    live = [line for line in out.splitlines() if 'L39-LIVE-WINDOW' in line]
    assert live == [], '\n'.join(live)
