"""
tests/test_gl_viewport_files.py
===============================
The xvfb file list cannot drift from the files that import the widget.

``tests/gl_viewport_files.py`` owns the lists. Hardware quick's xvfb
step runs :func:`quick_xvfb_files` (real constructors plus every
display-marked stubbed-GL importer, plus :data:`QUICK_XVFB_EXTRA`)
in one serial ``xvfb-run``. Full's xvfb step
still runs only :data:`GL_VIEWPORT_FILES`. Every
listed constructor path has to exist and call
``KenformaGLViewport()``. Every other test file that imports
that class has to be excluded with a reason. Unmarked: this runs in
the pure-Python tier, which is the tier that does not have a display.
"""

from __future__ import annotations

from pathlib import Path

from tests.gl_viewport_files import (
    DISPLAY_MARKER,
    EXCLUDED_GL_WIDGET_IMPORTERS,
    EXCLUDED_GL_WIDGET_PREFIXES,
    GL_VIEWPORT_FILES,
    QUICK_XVFB_EXTRA,
    gl_widget_audit,
    has_display_marker,
    imports_gl_widget,
    quick_xvfb_files,
    stubbed_gl_display_files,
)


REPO = Path(__file__).resolve().parent.parent


def test_the_listed_files_exist_and_every_importer_is_accounted_for():
    assert gl_widget_audit(REPO) == []


def test_the_marker_is_the_xvfb_selection():
    assert DISPLAY_MARKER == 'display and not occ and not gpu'


def test_a_direct_import_counts_and_a_compiler_import_does_not():
    assert imports_gl_widget(
        'from kenforma.ui.gl.viewport import KenformaGLViewport\n')
    assert imports_gl_widget(
        'from kenforma.ui.gl_viewport import KenformaGLViewport\n')
    assert not imports_gl_widget(
        'from kenforma.ui.gl_viewport import GlslSdfCompiler\n')
    assert imports_gl_widget(
        'import kenforma.ui.gl_viewport as gl_mod\n'
        'gl_mod.setattr(gl_mod, "KenformaGLViewport", None)\n')


def test_dropping_a_listed_file_fails_the_audit():
    shorter = GL_VIEWPORT_FILES[1:]
    problems = gl_widget_audit(REPO, files=shorter)
    assert any(GL_VIEWPORT_FILES[0] in problem for problem in problems)


def test_an_importer_without_a_reason_fails_the_audit():
    excluded = dict(EXCLUDED_GL_WIDGET_IMPORTERS)
    dropped = excluded.pop('tests/test_ui_orbit_bind.py')
    assert dropped.strip()
    problems = gl_widget_audit(REPO, excluded=excluded)
    assert any('tests/test_ui_orbit_bind.py' in problem for problem in problems)


def test_an_empty_prefix_reason_fails_the_audit():
    prefixes = tuple(
        (prefix, '') for prefix, _reason in EXCLUDED_GL_WIDGET_PREFIXES)
    problems = gl_widget_audit(REPO, prefixes=prefixes)
    assert any('empty reason' in problem for problem in problems)


def test_quick_xvfb_files_include_every_display_marked_excluded_importer():
    selected = quick_xvfb_files()
    stubbed = stubbed_gl_display_files()
    assert stubbed
    missing = sorted(set(stubbed) - set(selected))
    assert missing == []
    unmarked = [
        rel for rel in EXCLUDED_GL_WIDGET_IMPORTERS
        if not has_display_marker((REPO / rel).read_text(encoding='utf-8'))]
    assert unmarked
    assert set(unmarked).isdisjoint(selected)
    assert 'tests/test_ui_box_select_wiring.py' in selected
    assert 'tests/test_ui_command_spec.py' in selected
    assert 'tests/test_ui_sketch_hv_snap_display.py' in selected
    assert 'tests/test_runner_open_readonly.py' in selected
    assert 'tests/test_ui_axis_triad.py' in selected
    assert 'tests/test_ui_code_editor_pane.py' in selected
    assert 'tests/test_ui_feature_tree.py' in selected
    assert 'tests/test_ui_grouped_menu_display.py' in selected
    assert 'tests/test_ui_insert_part_display.py' in selected
    assert 'tests/test_ui_history_toolbar.py' in selected
    assert 'tests/test_ui_dmmc_wiring.py' in selected
    assert 'tests/test_ui_hole_emit.py' in selected
    assert 'tests/test_ui_ori_wiring.py' in selected
    assert 'tests/test_drawing_menu.py' not in selected
    assert set(GL_VIEWPORT_FILES) <= set(selected)
    assert set(QUICK_XVFB_EXTRA) <= set(selected)
    assert list(selected) == sorted(selected)
    assert len(selected) == len(set(selected))


def test_quick_xvfb_extra_files_exist_and_are_display_marked():
    """#3091 / #3108 / #3109 / #3110 / #3111 / #3147 / G26: extra files must run on hardware quick xvfb."""
    assert QUICK_XVFB_EXTRA == (
        'tests/test_assembly_context_menu.py',
        'tests/test_dense_part_feature_bvh_display.py',
        'tests/test_mate_wiring.py',
        'tests/test_runner_open_readonly.py',
        'tests/test_ui_autoconstrain_display.py',
        'tests/test_ui_axis_triad.py',
        'tests/test_ui_centre_rectangle_display.py',
        'tests/test_ui_clearance_panel.py',
        'tests/test_ui_code_editor_pane.py',
        'tests/test_ui_context_menu_wiring.py',
        'tests/test_ui_dmmc_wiring.py',
        'tests/test_ui_draft_shell_wiring.py',
        'tests/test_ui_drawing_configuration.py',
        'tests/test_ui_dxf_import_display.py',
        'tests/test_ui_explode_panel.py',
        'tests/test_ui_explode_panel_auto.py',
        'tests/test_ui_extrude_conditions_thin_note.py',
        'tests/test_ui_extrude_place.py',
        'tests/test_ui_face_inspect_wiring.py',
        'tests/test_ui_feature_edit_dialog.py',
        'tests/test_ui_feature_edit_wiring.py',
        'tests/test_ui_feature_name.py',
        'tests/test_ui_feature_tree.py',
        'tests/test_ui_grouped_menu_display.py',
        'tests/test_ui_hole_emit.py',
        'tests/test_ui_insert_part_display.py',
        'tests/test_ui_ori_wiring.py',
        'tests/test_ui_section_wiring.py',
        'tests/test_ui_shell_g5_display.py',
        'tests/test_ui_sketch_auto_normal_exit.py',
        'tests/test_ui_sketch_canvas_menu_display.py',
        'tests/test_ui_sketch_construction_display.py',
        'tests/test_ui_sketch_corner_display.py',
        'tests/test_ui_sketch_dof_display.py',
        'tests/test_ui_sketch_entity_feedback_wiring.py',
        'tests/test_ui_sketch_entity_select_display.py',
        'tests/test_ui_sketch_exit_refit_display.py',
        'tests/test_ui_sketch_flyouts_display.py',
        'tests/test_ui_sketch_idle_visibility.py',
        'tests/test_ui_sketch_mirror_display.py',
        'tests/test_ui_sketch_offset_display.py',
        'tests/test_ui_sketch_on_plane_wiring.py',
        'tests/test_ui_sketch_origin_pick_display.py',
        'tests/test_ui_sketch_overlay_two_sketches_display.py',
        'tests/test_ui_sketch_overlay_widget.py',
        'tests/test_ui_sketch_point_centerline_display.py',
        'tests/test_ui_sketch_point_snap_display.py',
        'tests/test_ui_sketch_px_per_m_display.py',
        'tests/test_ui_sketch_relation_panel_display.py',
        'tests/test_ui_sketch_relations_display.py',
        'tests/test_ui_sketch_run_keeps_state_display.py',
        'tests/test_ui_sketch_shape_tools_display.py',
        'tests/test_ui_sketch_sitting_window.py',
        'tests/test_ui_sketch_trim_preview_display.py',
        'tests/test_ui_sketch_typed_dimension_display.py',
        'tests/test_ui_sketch_undo.py',
        'tests/test_ui_sketch_viewport_undo.py',
        'tests/test_ui_subassembly.py',
        'tests/test_ui_sweep_command.py',
        'tests/test_ui_viewport_menu_keyboard_display.py',
        'tests/test_ui_window_reuse_display.py',
    )
    for rel in QUICK_XVFB_EXTRA:
        path = REPO / rel
        assert path.is_file(), rel
        assert has_display_marker(path.read_text(encoding='utf-8')), rel
        if rel in GL_VIEWPORT_FILES:
            continue
        if rel not in EXCLUDED_GL_WIDGET_IMPORTERS:
            assert not imports_gl_widget(path.read_text(encoding='utf-8')), rel
