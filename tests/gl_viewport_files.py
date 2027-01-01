"""GPU-owned list of test files that construct the real Qt/GL viewport.

The laptop workflow runs these under ``xvfb-run -a`` with
``QT_QPA_PLATFORM=xcb`` and Mesa llvmpipe, selected with
``-m 'display and not occ and not gpu'``. Hardware quick's xvfb step
collects :func:`quick_xvfb_files` (real constructors plus every
display-marked stubbed-GL importer, plus :data:`QUICK_XVFB_EXTRA`)
and runs it in one serial ``xvfb-run`` pytest. Unmarked excluded files
already run in the pure-Python tier and are not collected again. Full's xvfb
step still collects only :data:`GL_VIEWPORT_FILES`. A test file that
imports
``KenformaGLViewport`` and is not in :data:`GL_VIEWPORT_FILES` has to
be named in :data:`EXCLUDED_GL_WIDGET_IMPORTERS` or match
:data:`EXCLUDED_GL_WIDGET_PREFIXES`, with a reason. The pure-Python
pin is ``tests/test_gl_viewport_files.py``.

Owned by the GPU seat. The list is data: importing this module does
not import PyQt6 or OpenGL.
"""

from __future__ import annotations

import ast
from pathlib import Path


#: pytest ``-m`` expression the xvfb step runs over the collected files.
DISPLAY_MARKER = 'display and not occ and not gpu'

#: Files whose display-marked tests call ``KenformaGLViewport()``.
#: Offscreen Qt skips these; xcb + llvmpipe is what runs them.
GL_VIEWPORT_FILES: tuple[str, ...] = (
    'tests/test_bvh_leaf_box_guard.py',
    'tests/test_dense_part_feature_bvh_display.py',
    'tests/test_gl_explode_display.py',
    'tests/test_gl_loft_viewport_coverage.py',
    'tests/test_gl_texture_rebind.py',
    'tests/test_gpu_single_part_select_tint.py',
    'tests/test_sdf_rounding_matches_brep.py',
    'tests/test_sketch_picture_display.py',
    'tests/test_ui_datum_plane.py',
    'tests/test_ui_face_highlight_wiring.py',
    'tests/test_ui_sketch_normal_to.py',
    'tests/test_ui_sketch_smart_dimension_display.py',
    'tests/test_ui_triad_paint.py',
)

#: ``(prefix, reason)``. A test path starting with the prefix is not
#: on the xvfb list. The generated 1M polish files all import the
#: class to read source or call an unbound method.
EXCLUDED_GL_WIDGET_PREFIXES: tuple[tuple[str, str], ...] = (
    (
        'tests/test_gpu_1m_',
        'generated polish reads viewport source or calls unbound '
        'methods; it does not construct QOpenGLWidget',
    ),
)

#: One reason per hand-written importer that does not construct the widget.
EXCLUDED_GL_WIDGET_IMPORTERS: dict[str, str] = {
    'tests/test_dense_part_feature_bvh.py':
        'unbound _pick_resolver_key / _edit_feature on a stub; does '
        'not construct QOpenGLWidget',
    'tests/test_draft_analysis_ui.py':
        'offscreen Draft Analysis panel; without_gl / StubGL, plus one '
        'optional KenformaGLViewport() that skips when the widget cannot '
        'build offscreen',
    'tests/test_frame_profile_verdict.py':
        'unbound debug_paint_ms and _record_frame_time; does not '
        'construct QOpenGLWidget',
    'tests/test_gl_camera_basis.py':
        'unbound pick and cull on a stub; does not construct QOpenGLWidget',
    'tests/test_gl_compiler_loft_polyline.py':
        'unbound _show_undrawn_notice on a plain host and __new__; '
        'does not construct QOpenGLWidget',
    'tests/test_gl_empty_assembly.py':
        'builds the viewport with __new__ so an empty scene can compile; '
        'QOpenGLWidget is not constructed',
    'tests/test_gl_extrude_undrawn_profiles.py':
        'offscreen notice tests construct KenformaGLViewport with '
        'QT_QPA_PLATFORM=offscreen; they are not on the xvfb display '
        'list. The hardware quick run covers them',
    'tests/test_gl_adaptive_scale.py':
        'adaptive-scale shade-mask tests on _ViewportApi; does '
        'not construct QOpenGLWidget',
    'tests/test_gl_dense_interactive_paint.py':
        'dense-part interactive paint gate on _ViewportApi; does '
        'not construct QOpenGLWidget',
    'tests/test_gl_large_scene.py':
        'large-scene gate on _ViewportApi; does not construct '
        'QOpenGLWidget',
    'tests/test_gl_fit_scene.py':
        'builds the viewport with __new__ and no GL context',
    'tests/test_gl_load_part_opening.py':
        'builds the viewport with __new__ and no GL context',
    'tests/test_gl_loft_fallback.py':
        'builds the viewport with __new__ and unbound methods; '
        'QOpenGLWidget is not constructed',
    'tests/test_gl_render_benchmark.py':
        'benchmark arithmetic and source pins; does not construct '
        'QOpenGLWidget',
    'tests/test_gl_section_display.py':
        'reads BACKGROUND_RGBA and unbound methods on a host stub; '
        'does not construct QOpenGLWidget',
    'tests/test_gl_turbojet_airfoil_section.py':
        'llvmpipe child paints KenformaGLViewport; the parent does '
        'not construct QOpenGLWidget',
    'tests/test_gl_resident_bindings.py':
        'GL is stubbed; the module says it does not construct QOpenGLWidget',
    'tests/test_gl_viewport.py':
        'compiler tests and unbound methods; the file says nothing '
        'constructs the widget',
    'tests/test_gl_zoom_to_cursor.py':
        'CPU sphere-trace of cursor_hit_point; no QOpenGLWidget',
    'tests/test_gpu_brick_viewport.py':
        'unbound stage-3 arithmetic on a stub',
    'tests/test_gpu_clip_plane.py':
        'section clip without a GL context',
    'tests/test_gpu_edge_pick_wiring.py':
        'bound methods on stand-ins; the widget is not constructed',
    'tests/test_gpu_face_highlight.py':
        'class and shader template; the constructor is not called',
    'tests/test_gpu_face_highlight_set.py':
        'bound methods on a stub; the widget is not constructed',
    'tests/test_gpu_face_pick.py':
        'offscreen pick math; the widget is not constructed',
    'tests/test_gpu_first_paint_lod.py':
        'first-paint LOD decisions on a stub; no QOpenGLWidget',
    'tests/test_gpu_hidden_march.py':
        'unbound visibility methods on a stub; the widget is not constructed',
    'tests/test_gpu_hover_pick_perf.py':
        'offscreen pick-FBO and hover pins; GL is monkeypatched and '
        'the widget is not constructed',
    'tests/test_gpu_leaf_histogram.py':
        'unbound leaf_count_stats on a host stub; no QOpenGLWidget',
    'tests/test_gpu_live_tlas.py':
        'cloud-tier TLAS host path; no card and no QOpenGLWidget',
    'tests/test_gpu_lod_cut_texture.py':
        'LOD cut rows without constructing QOpenGLWidget',
    'tests/test_gpu_lod_default_large.py':
        'cloud-tier LOD default; no card and no QOpenGLWidget',
    'tests/test_gpu_material_tex_tile.py':
        'material tile packing without constructing QOpenGLWidget',
    'tests/test_gpu_material_texture.py':
        'material texture rows; the GL upload is not built here',
    'tests/test_gpu_orbit_cube_stuck.py':
        'cloud-tier orbit host path; no card and no QOpenGLWidget',
    'tests/test_gpu_orbit_select.py':
        'orbit and select wiring without constructing QOpenGLWidget',
    'tests/test_gpu_pickable_ceiling.py':
        'pick-id ceiling without constructing QOpenGLWidget',
    'tests/test_gpu_refit.py':
        'load_assembly refit without a GL context',
    'tests/test_gpu_tier_skip_shadow.py':
        'unbound hide stamp and CPU scene_distance on a stub; '
        'the widget is not constructed',
    'tests/test_gpu_viewport_lod_orbit.py':
        'LOD orbit decisions without constructing QOpenGLWidget',
    'tests/test_gpu_w380_hygiene.py':
        'instance_tiers source pins; the widget is not constructed',
    'tests/test_gpu_xform_tex_tile.py':
        'transform tile packing without constructing QOpenGLWidget',
    'tests/test_assembly_explode.py':
        'builds the viewport with __new__ to pin live placement sync; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue160_assembly_viewport_occ.py':
        'calls unbound load_part/load_assembly on a stub host; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue164_viewport_nested_subassemblies.py':
        'calls unbound load_assembly/_draw_imported_meshes on a stub host; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue168_imported_frag_depth.py':
        'calls unbound _fallback_frag on a stub/__new__ viewport; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue186_assembly_overlay_clean.py':
        'inspects load_assembly source via inspect.getsource; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue191_skip_occ_sdf_fps.py':
        'calls unbound viewport methods on a stub host; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue201_203_mesh_cache_and_angled_cut.py':
        'calls unbound load_assembly on a stub host; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue207_orbit_60fps_and_fast_load.py':
        'calls unbound _upload_material_texture/_material_rows on a stub; '
        'QOpenGLWidget is not constructed',
    'tests/test_issue216_asm_undrawn_filter.py':
        'calls unbound load_assembly/_part_pose_inverse on a stub host; '
        'QOpenGLWidget is not constructed',
    'tests/test_orbit_zoom_no_internal_box_impostors.py':
        'calls unbound _lod_cut_pack on a stub; '
        'QOpenGLWidget is not constructed',
    'tests/test_part_set_pose.py':
        'builds the viewport with __new__ and calls unbound methods; '
        'QOpenGLWidget is not constructed',
    'tests/test_picking.py':
        'hasattr probe of partSelected; does not construct the widget',
    'tests/test_shade_attribution.py':
        'shade-mask methods on an object that is not a QOpenGLWidget',
    'tests/test_shader_error_wiring.py':
        'hasattr probe of the shader signals; does not construct the widget',
    'tests/test_sketch_picture.py':
        'picture underlay pins use __new__ and unbound methods; '
        'does not construct QOpenGLWidget',
    'tests/test_transparent_slab.py':
        'reads BACKGROUND_RGBA; does not construct the widget',
    'tests/test_ui_box_select_overlay.py':
        'box-select overlay clear with a stubbed GL widget',
    'tests/test_ui_box_select_wiring.py':
        'box-select wiring with a stubbed GL widget',
    'tests/test_ui_command_spec.py':
        'Ctrl+K palette and pre-palette Undo focus; without_gl stub, '
        'does not construct QOpenGLWidget',
    'tests/test_ui_datum_sketch_reenter.py':
        'builds the viewport with __new__ and no GL context',
    'tests/test_ui_emphasis_settings.py':
        'reads DEFAULT_EMPHASIS_COLORS; does not construct the widget',
    'tests/test_ui_emphasis_settings_wiring.py':
        'monkeypatches KenformaGLViewport with a fake; does not construct it',
    'tests/test_ui_history_toolbar.py':
        'Undo/Redo beside Run; StubGL + without_gl, does not construct '
        'QOpenGLWidget',
    'tests/test_ui_l39_feature_face_set.py':
        'binds set_highlight_faces / set_selected_instance on a stub and '
        'reads _FRAG_TEMPLATE; does not construct QOpenGLWidget',
    'tests/test_ui_orbit_bind.py':
        'real mouse handlers on a recorder camera; the widget is not '
        'constructed',
    'tests/test_ui_rollback_camera.py':
        'calls KenformaGLViewport.load_part unbound on a QWidget host '
        'with a real OrbitCamera; does not construct QOpenGLWidget',
    'tests/test_ui_sketch_convert_display.py':
        'binds unbound mouse handlers on a QWidget stub; does not '
        'construct QOpenGLWidget',
    'tests/test_ui_sketch_entity_feedback_wiring.py':
        'reads DEFAULT_EMPHASIS_COLORS; does not construct the widget',
    'tests/test_ui_sketch_hv_snap_display.py':
        'StubGL / without_gl window; does not construct QOpenGLWidget',
    'tests/test_ui_sketch_on_plane_pick.py':
        'unbound mouse handlers on a QWidget stand-in; QOpenGLWidget '
        'is not constructed',
    'tests/test_ui_sketch_tools_after_entry_display.py':
        'StubGL + without_gl; does not construct QOpenGLWidget',
    'tests/test_ui_triad.py':
        'builds the viewport with __new__ and calls unbound methods; '
        'QOpenGLWidget is not constructed',
    'tests/test_w30_assembly_load_speed.py':
        'calls unbound load_assembly on a stub host; '
        'QOpenGLWidget is not constructed',
    'tests/test_w44_trackpad_orbit.py':
        'calls unbound wheelEvent and mouse handlers on a __new__ stub; '
        'QOpenGLWidget is not constructed',
    'tests/test_w45_large_assembly_sdf_cap_and_wheel.py':
        'calls unbound load_assembly and wheelEvent on a __new__ stub; '
        'QOpenGLWidget is not constructed',
}

#: Display-marked files that do not import ``KenformaGLViewport``
#: (so the GL audit does not list them) but must still run on
#: hardware quick's xvfb step. Hardware full is skipped on PRs;
#: without this list those tests never run in a PR job.
#: ``test_ui_dmmc_wiring`` / ``test_ui_ori_wiring`` are the #3109 /
#: #3108 crash files (display-marked). ``test_drawing_menu`` stays
#: off this list so ``test_drawing_menus_show_tooltips`` remains in
#: the ``-n 8`` pool (#3101). ``test_dense_part_feature_bvh_display``
#: also constructs ``KenformaGLViewport()`` and is listed in
#: :data:`GL_VIEWPORT_FILES`; it stays here so hardware quick xvfb
#: keeps the G26 one-instance pick pin if the constructor list
#: drifts. Last merge of a QUICK_XVFB_EXTRA change must keep one
#: sorted literal covering every entry.
QUICK_XVFB_EXTRA: tuple[str, ...] = (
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


def has_display_marker(source: str) -> bool:
    """True when ``source`` marks a test ``pytest.mark.display``."""
    return 'pytest.mark.display' in source


def stubbed_gl_display_files(repo: Path | None = None) -> tuple[str, ...]:
    """Excluded importers whose tests the xvfb ``display`` marker selects.

    Names still come from :data:`EXCLUDED_GL_WIDGET_IMPORTERS`. Unmarked
    excluded files already run in the pure-Python tier; collecting them
    here only adds wall time.
    """
    root = Path(__file__).resolve().parent.parent if repo is None else repo
    found: list[str] = []
    for rel in EXCLUDED_GL_WIDGET_IMPORTERS:
        text = (root / rel).read_text(encoding='utf-8')
        if has_display_marker(text):
            found.append(rel)
    return tuple(sorted(found))


def quick_xvfb_files(repo: Path | None = None) -> tuple[str, ...]:
    """Files hardware quick's xvfb step collects.

    Real ``KenformaGLViewport()`` constructors plus every display-marked
    stubbed-GL importer, plus :data:`QUICK_XVFB_EXTRA`. Prefix-excluded
    generated polish files stay off this list.
    """
    return tuple(sorted({
        *GL_VIEWPORT_FILES,
        *stubbed_gl_display_files(repo),
        *QUICK_XVFB_EXTRA,
    }))


_WIDGET = 'KenformaGLViewport'
_WIDGET_MODULES = frozenset({
    'kenforma.ui.gl.viewport',
    'kenforma.ui.gl_viewport',
})


def imports_gl_widget(source: str) -> bool:
    """True when ``source`` imports ``KenformaGLViewport``.

    A ``from kenforma.ui.gl.viewport import KenformaGLViewport`` counts,
    including a star import of that module. So does binding the viewport
    module and then using the class as an attribute or as the string a
    ``monkeypatch`` replaces.
    """
    tree = ast.parse(source)
    imported_name = False
    module_bound = False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ''
            if mod in _WIDGET_MODULES:
                for alias in node.names:
                    if alias.name in (_WIDGET, '*'):
                        imported_name = True
            if mod == 'kenforma.ui.gl':
                for alias in node.names:
                    if alias.name == 'viewport':
                        module_bound = True
            if mod == 'kenforma.ui':
                for alias in node.names:
                    if alias.name == 'gl_viewport':
                        module_bound = True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in _WIDGET_MODULES:
                    module_bound = True
    if imported_name:
        return True
    if not module_bound:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == _WIDGET:
            return True
        if isinstance(node, ast.Constant) and node.value == _WIDGET:
            return True
    return False


def exclusion_reason(rel: str) -> str | None:
    """Why ``rel`` is not on the xvfb list, or ``None`` if it is not excluded."""
    for prefix, reason in EXCLUDED_GL_WIDGET_PREFIXES:
        if rel.startswith(prefix):
            return reason
    reason = EXCLUDED_GL_WIDGET_IMPORTERS.get(rel)
    if reason is None:
        return None
    return reason


def gl_widget_importers(repo: Path) -> list[str]:
    """Repo-relative ``tests/test_*.py`` paths that import the GL widget."""
    found: list[str] = []
    tests = repo / 'tests'
    for path in sorted(tests.glob('test_*.py')):
        source = path.read_text(encoding='utf-8')
        if imports_gl_widget(source):
            found.append(f'tests/{path.name}')
    return found


def gl_widget_audit(
    repo: Path,
    files: tuple[str, ...] | None = None,
    excluded: dict[str, str] | None = None,
    prefixes: tuple[tuple[str, str], ...] | None = None,
) -> list[str]:
    """Problems with the xvfb file list. Empty means the pin holds.

    ``files``, ``excluded`` and ``prefixes`` default to the module
    constants. A test passes a mutated copy to show the pin fails.
    """
    listed = GL_VIEWPORT_FILES if files is None else files
    excluded_map = (
        EXCLUDED_GL_WIDGET_IMPORTERS if excluded is None else excluded)
    prefix_rules = (
        EXCLUDED_GL_WIDGET_PREFIXES if prefixes is None else prefixes)
    problems: list[str] = []
    if list(listed) != sorted(listed):
        problems.append('GL_VIEWPORT_FILES is not sorted')
    if len(listed) != len(set(listed)):
        problems.append('GL_VIEWPORT_FILES has a duplicate')
    importers = set(gl_widget_importers(repo))
    listed_set = set(listed)
    for rel in listed:
        path = repo / rel
        if not path.is_file():
            problems.append(f'{rel} is listed but does not exist')
            continue
        text = path.read_text(encoding='utf-8')
        if 'KenformaGLViewport()' not in text:
            problems.append(
                f'{rel} is listed but never calls KenformaGLViewport()')
        if not imports_gl_widget(text):
            problems.append(f'{rel} is listed but does not import the widget')
    for rel, reason in excluded_map.items():
        if not str(reason).strip():
            problems.append(f'{rel} is excluded with an empty reason')
        if rel in listed_set:
            problems.append(f'{rel} is both listed and excluded')
        if rel not in importers:
            problems.append(
                f'{rel} is excluded but does not import the widget')
    for prefix, reason in prefix_rules:
        if not str(reason).strip():
            problems.append(f'prefix {prefix!r} has an empty reason')
        if not any(rel.startswith(prefix) for rel in importers):
            problems.append(f'prefix {prefix!r} excludes no importer')
    for rel in sorted(importers):
        if rel in listed_set:
            continue
        reason = None
        for prefix, prefix_reason in prefix_rules:
            if rel.startswith(prefix):
                reason = prefix_reason
                break
        if reason is None:
            reason = excluded_map.get(rel)
        if reason is None or not str(reason).strip():
            problems.append(
                f'{rel} imports KenformaGLViewport and is neither listed '
                f'nor excluded with a reason')
    return problems
