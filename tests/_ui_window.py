"""
Tearing a ``KenformaMainWindow`` down so the next test can build one.

An xdist worker died during ``tests/test_ui_shortcuts.py`` on the
integration run (``-n 4``, occ env). The file passes alone and the rerun
was green, so it was one process, once. This is what came of looking
into it: two hazards removed, and one finding that is **not** safe to
act on yet and is written down here rather than half-fixed.

What this does
--------------
Stops the single-shot run timer, and waits for the drawing preview's
render thread if one is going, before closing. A timer firing into a
window that is going away, and a ``QThread`` outliving the widget it
reports to, are both ways a test *process* dies rather than a test
failing — which is the shape of the failure that prompted this.
``tests/test_ui_mainwindow.py`` was the only file that stopped its timer
and said why; every other file that builds a window now says it here
instead, and so does that one.

What this does to focus and the C++ window
------------------------------------------
A product dialog's OK/Cancel are C++-created ``QDialogButtonBox``
buttons. sip does not see them die, so deleting the dialog while one
still holds focus leaves ``KenformaMainWindow._undo_focus_widget`` (and
``QApplication.focusWidget()``) pointing at freed memory. The next
``editor.setText`` → ``_refresh_undo_redo_actions`` →
``editor.isAncestorOf(<dangling button>)`` is a segfault. Tests also
wrap ``_replace_feature_source`` / ``load_assembly`` in closures, so
the window sits in a cycle and the cyclic GC frees the C++ object in a
later test's ``runtestprotocol``.

``closing`` therefore hands focus back to the editor (or clears it),
drops those instance closures, ``close()``s, processes events, and
``gc.collect()``s. That is enough to break the cycle so the wrapper
dies with the fixture, not mid-test.

``deleteLater`` and the ``DeferredDelete`` flush travel together.
Default ``closing()`` does neither: a queued-but-unflushed
``deleteLater`` leaves a half-deleted widget in
``QApplication.allWidgets()``, and the next ``set_current_theme``
walks that list (hardware quick, l9 14pt). :func:`dispose_window`
(and ``closing(..., destroy=True)``) queues ``deleteLater`` *and*
flushes ``DeferredDelete`` so the C++ object dies now. Clear-dialog
/ product-dialog fixtures use that path.

Reusable windows still reset instead of destroying.

And there was a third stage, which is **fixed and no longer a reason
for anything**. Adding nothing but ``close()`` to that file's window
fixture used to abort the interpreter, because ``closeEvent`` called
``self._git_commit('session end')`` and closing a window shelled out to
git. **Andrew removed that in #274**, so closing is safe now and every
file that builds a window closes it through this helper.

What this is *not* a fix for
----------------------------
The worker crash in ``docs/flake-register.md``. Seven fixtures wrote
their own ``_dirty = False`` + ``close()`` and so stopped neither the
run timer nor the render worker; routing them through here removes both
hazards, and **it does not change the crash rate**: two git worktrees
pinned to the commit before and the commit after, twelve serial
``QT_QPA_PLATFORM=offscreen pytest tests -k "ui_" -q`` runs each,
**11 of 12 crashed both times**. Not "about the same" — the same
number. That is worth stating rather than leaving to be inferred,
because "tidied the teardown" reads like a fix and this is not one. The
register's items 7 to 9 say where the cause actually is.

The matched pair is the point. An earlier attempt measured 9 of 12 in
the working tree and 8 of 12 in a worktree and read the difference as
noise, which it was — but it was noise between two *setups*, not
between two commits, and 11/12 in both worktrees says the setup was
carrying more of that gap than the change was. A before-and-after on a
flaky number is worth nothing unless both halves are run the same way.

Using it
--------
    from ._ui_window import closing

    @pytest.fixture
    def window(qapp):
        w = KenformaMainWindow()
        yield w
        closing(w)

Reuse (#3198)
-------------
Constructing ``KenformaMainWindow`` is the xvfb quick-tier per-test
cost (QApplication is already module-scoped in most files). When
isolation allows it, build one window per module and
:func:`reset_main_window` between tests. ``closing`` of a window
marked by :func:`mark_reusable` resets instead of tearing the tree
down, so existing ``finally: closing(w)`` call sites keep working.

Files that must stay function-scoped are listed in
:data:`FUNCTION_SCOPED_WINDOW_FILES`.
"""

from __future__ import annotations

import contextlib
import sys
import time


def _install_sip_safe_monkeypatch_undo() -> None:
    """reset_main_window drops instance stubs; pytest undo then delattr.

    sip raises ``AttributeError`` if the instance attr is already gone
    even though the class method remains. That aborts the rest of
    fixture teardown and leaves later tests with live monkeypatches
    (``UnstubbedModalMenu`` after ``test_ui_extrude_place``). Skip
    names that are already missing from ``vars(obj)``.

    Importing this module replaces ``MonkeyPatch.undo`` process-wide
    (N1). The wrapper reads pytest internals ``_setattr`` and ``NOTSET``;
    a pytest upgrade can break that quietly (N2). ``undo._kf_original``
    is the unwrapped method so tests can prove the unwrapped path raises.
    """
    try:
        from _pytest.compat import NOTSET
        from _pytest.monkeypatch import MonkeyPatch
    except ImportError:
        return
    if getattr(MonkeyPatch.undo, '_kf_sip_safe', False):
        return
    original = MonkeyPatch.undo

    def undo(self):
        kept = []
        for obj, name, value in self._setattr:
            if value is NOTSET:
                try:
                    present = name in vars(obj)
                except TypeError:
                    present = True
                if not present:
                    continue
            kept.append((obj, name, value))
        self._setattr[:] = kept
        return original(self)

    undo._kf_sip_safe = True  # type: ignore[attr-defined]
    undo._kf_original = original  # type: ignore[attr-defined]
    MonkeyPatch.undo = undo  # type: ignore[method-assign]


_install_sip_safe_monkeypatch_undo()

#: How long to wait for a render worker that is still going, in ms. The
#: drawing preview starts one on every ``.kendraw`` run. Short on
#: purpose: nothing here should be mid-render at teardown, and a suite
#: that hangs waiting is worse than one that leaves a thread.
_WORKER_WAIT_MS = 2000

#: Attribute set by :func:`mark_reusable`. ``closing`` resets that
#: window instead of destroying it.
_REUSABLE_ATTR = '_kf_reusable'

#: ``viewport._gl_widget`` as it was at construct. Tests stub this;
#: reset puts the built widget back.
_GL_WIDGET_ATTR = '_kf_built_gl_widget'

#: xvfb-tier files that still construct ``KenformaMainWindow`` (or
#: ``KenformaGLViewport``) per test. Isolation, not habit. A file that
#: starts reusing a module-scoped window must leave this map.
FUNCTION_SCOPED_WINDOW_FILES: dict[str, str] = {
    'tests/test_assembly_context_menu.py':
        'one KenformaMainWindow construct inside the export-slot test; '
        'most tests use AssemblyView',
    'tests/test_bvh_leaf_box_guard.py':
        'constructs KenformaGLViewport(); GL initializeGL is the subject',
    'tests/test_dense_part_feature_bvh_display.py':
        'constructs KenformaGLViewport(); one-instance pick needs a fresh GL context',
    'tests/test_gl_explode_display.py':
        'constructs KenformaGLViewport(); explode apply/clear framebuffer is the subject',
    'tests/test_gl_loft_viewport_coverage.py':
        'constructs KenformaGLViewport(); loft shader compile is the subject',
    'tests/test_gl_texture_rebind.py':
        'constructs KenformaGLViewport(); texture rebind times a cold/warm GL context',
    'tests/test_gpu_single_part_select_tint.py':
        'constructs KenformaGLViewport(); part-run select tint framebuffer is the subject',
    'tests/test_mate_wiring.py':
        'per-test KenformaMainWindow; FakeAssembly face lookup is construction-scoped',
    'tests/test_runner_open_readonly.py':
        'function-scoped KenformaMainWindow; Open must not rewrite the file',
    'tests/test_sdf_rounding_matches_brep.py':
        'constructs KenformaGLViewport(); shader compile is the subject',
    'tests/test_sketch_picture_display.py':
        'constructs KenformaGLViewport(); picture underlay framebuffer '
        'readback is the subject',
    'tests/test_ui_axis_triad.py':
        'per-test KenformaViewport / KenformaMainWindow; View menu toggle '
        'reopens a window; triad paint is construction-scoped',
    'tests/test_ui_clearance_panel.py':
        'one KenformaMainWindow construct inside the dock-title test; '
        'most tests use ClearancePanel',
    'tests/test_ui_code_editor_pane.py':
        'QSettings / Path.home / XDG isolation; some tests construct a second window',
    'tests/test_ui_command_spec.py':
        'without_gl + per-test QSettings; palette state is construction-scoped',
    'tests/test_ui_context_menu_wiring.py':
        'per-test window; menu harvest and _choose_from_menu; Next: reuse',
    'tests/test_ui_datum_plane.py':
        'tmp_path QSettings plus a real KenformaGLViewport construct',
    'tests/test_ui_draft_shell_wiring.py':
        'tmp_path QSettings bound at construct; Next: tmp_path_factory reuse',
    'tests/test_ui_drawing_configuration.py':
        'one KenformaMainWindow construct for a refused configuration pick; '
        'without_gl stub; not worth a shared fixture',
    'tests/test_ui_dxf_import_display.py':
        'tmp_path QSettings bound at construct; one KenformaMainWindow '
        'for Import DXF write/undo',
    'tests/test_ui_emphasis_settings_wiring.py':
        'QSettings + projectsDir + XDG isolation at construct',
    'tests/test_ui_explode_panel.py':
        'without_gl + per-test KenformaMainWindow; Exploded Views dock '
        'enablement and source identity are construction-scoped',
    'tests/test_ui_face_highlight_wiring.py':
        'one test constructs a second window; Next: split that test',
    'tests/test_ui_face_inspect_wiring.py':
        'per-test KenformaMainWindow; Named faces click wiring is construction-scoped',
    'tests/test_ui_feature_name.py':
        'per-test window plus FeatureTreePanel; rename is construction-scoped; Next: reuse',
    'tests/test_ui_grouped_menu_display.py':
        'constructs extra windows to pin menu harvest; Next: reuse the host',
    'tests/test_ui_history_toolbar.py':
        'without_gl + QSettings; some tests construct two windows',
    'tests/test_ui_hole_emit.py':
        'constructs inside the test; real_display_focus, no shared fixture',
    'tests/test_ui_insert_part_display.py':
        'per-test KenformaMainWindow; Insert new part panel write/undo '
        'is construction-scoped',
    'tests/test_ui_rollback_camera.py':
        'tmp_path QSettings; camera restore is construction-scoped',
    'tests/test_ui_section_wiring.py':
        'per-test KenformaMainWindow; StubGL clip plane and section QActions '
        'are construction-scoped',
    'tests/test_ui_shell_g5_display.py':
        'tmp_path QSettings bound at construct; Next: tmp_path_factory reuse',
    'tests/test_ui_sketch_auto_normal_exit.py':
        'tmp_path QSettings; entry-look animation outlives a reused window',
    'tests/test_ui_sketch_convert_display.py':
        'one KenformaMainWindow construct for Convert pick/Enter; '
        'unbound mouse handlers + without_gl stub; not worth a shared fixture',
    'tests/test_ui_sketch_corner_display.py':
        'per-test _window() + settings isolate; Next: module reuse',
    'tests/test_ui_sketch_dof_display.py':
        'one KenformaMainWindow construct for Esc highlight; hover tests '
        'stub viewport._gl_widget; not worth a shared fixture',
    'tests/test_ui_sketch_entity_feedback_wiring.py':
        'replace_spans / smart-dimension / trim session is construction-scoped; '
        'reuse left hover, ghost, and write counts dead after reset',
    'tests/test_ui_sketch_exit_refit_display.py':
        'tmp_path QSettings; camera fit is construction-scoped',
    'tests/test_ui_sketch_flyouts_display.py':
        'per-test QSettings isolate for last-used flyout memory',
    'tests/test_ui_sketch_hv_snap_display.py':
        'without_gl; some tests construct a second window',
    'tests/test_ui_sketch_idle_visibility.py':
        'tmp_path QSettings; idle overlay and eye overrides are construction-scoped',
    'tests/test_ui_sketch_mirror_display.py':
        'per-test _window() + settings isolate; Next: module reuse',
    'tests/test_ui_sketch_normal_to.py':
        'tmp_path QSettings plus KenformaGLViewport(); entry animation',
    'tests/test_ui_sketch_on_plane_pick.py':
        'unbound mouse handlers; one KenformaMainWindow construct is incidental',
    'tests/test_ui_sketch_origin_pick_display.py':
        'tmp_path QSettings; origin coincident write is construction-scoped',
    'tests/test_ui_sketch_overlay_two_sketches_display.py':
        'two-sketch Edit Sketch construction dash; overlay pen is the subject',
    'tests/test_ui_sketch_point_centerline_display.py':
        'snap glyph and overlay refresh are construction-scoped; Esc after '
        'reuse sees a leftover None glyph',
    'tests/test_ui_sketch_point_snap_display.py':
        'reopens KenformaMainWindow to pin snap persistence across the store',
    'tests/test_ui_sketch_smart_dimension_display.py':
        'constructs KenformaGLViewport() and several windows; GL + settings isolation',
    'tests/test_ui_sketch_px_per_m_display.py':
        'one test, constructs inside the body; not worth a shared fixture',
    'tests/test_ui_autoconstrain_display.py':
        'per-test KenformaMainWindow; Add Relations Automatically write '
        'must not see a leftover editor buffer',
    'tests/test_ui_sketch_relation_panel_display.py':
        'per-test _window() + settings isolate; Next: module reuse',
    'tests/test_ui_sketch_relations_display.py':
        'reopens KenformaMainWindow to pin persistence across construction',
    'tests/test_ui_sketch_run_keeps_state_display.py':
        'tmp_path QSettings; Run must not see a reset window',
    'tests/test_ui_sketch_sitting_window.py':
        'two-on-XY Edit Sketch isolation; New/Open/Close must not see a leftover pin',
    'tests/test_ui_sketch_tools_after_entry_display.py':
        'without_gl; constructs to pin tool restore after entry',
    'tests/test_ui_sketch_trim_preview_display.py':
        'tmp_path QSettings bound at construct; Next: tmp_path_factory reuse',
    'tests/test_ui_sketch_undo.py':
        'per-test KenformaMainWindow + StubGL; Lead T3/A2 hw-quick pin',
    'tests/test_ui_sketch_viewport_undo.py':
        'tmp_path QSettings; undo stack is construction-scoped',
    'tests/test_ui_subassembly.py':
        'per-test KenformaMainWindow construct; Flexible toggle and '
        'insert-assembly refusals; not worth a shared fixture',
    'tests/test_ui_sweep_command.py':
        'per-test KenformaMainWindow construct; Features menu order and '
        'assembly-refusal pins; not worth a shared fixture',
    'tests/test_ui_triad.py':
        'builds KenformaMainWindow to host triad math; Next: reuse',
    'tests/test_ui_triad_paint.py':
        'constructs KenformaGLViewport(); paint/GL compile is the subject',
    'tests/test_ui_window_reuse_display.py':
        'display pin of reset_main_window; one KenformaMainWindow construct',
}

#: xvfb-tier files this chunk moved to a module-scoped window.
REUSED_WINDOW_FILES: tuple[str, ...] = (
    'tests/test_ui_box_select_wiring.py',
    'tests/test_ui_centre_rectangle_display.py',
    'tests/test_ui_dmmc_wiring.py',
    'tests/test_ui_extrude_place.py',
    'tests/test_ui_feature_edit_wiring.py',
    'tests/test_ui_ori_wiring.py',
    'tests/test_ui_sketch_canvas_menu_display.py',
    'tests/test_ui_sketch_construction_display.py',
    'tests/test_ui_sketch_entity_select_display.py',
    'tests/test_ui_sketch_offset_display.py',
    'tests/test_ui_sketch_on_plane_wiring.py',
    'tests/test_ui_sketch_shape_tools_display.py',
    'tests/test_ui_sketch_typed_dimension_display.py',
    'tests/test_ui_viewport_menu_keyboard_display.py',
)


def mark_reusable(window) -> None:
    """Mark ``window`` so :func:`closing` resets it instead of destroying it."""
    setattr(window, _REUSABLE_ATTR, True)
    remember_built_gl_widget(window)


def remember_built_gl_widget(window) -> None:
    """Snapshot ``viewport._gl_widget`` the first time the window is seen.

    Must run at construct, before a test replaces the widget with a stub.
    """
    if window is None or hasattr(window, _GL_WIDGET_ATTR):
        return
    viewport = getattr(window, '_viewport', None)
    setattr(
        window, _GL_WIDGET_ATTR,
        getattr(viewport, '_gl_widget', None) if viewport is not None else None,
    )


def _shutdown_window_dof(window) -> None:
    """Kill a pre-spawned DOF child. Safe in fixture teardown."""
    if window is None:
        return
    for owner in (window, getattr(window, '_viewport', None)):
        shutdown = getattr(owner, '_shutdown_dof', None)
        if not callable(shutdown):
            continue
        try:
            shutdown()
        except (AttributeError, RuntimeError):
            pass


def exit_sitting_sketches_and_shutdown_dof() -> None:
    """Leave any sitting sketch and kill its DOF child.

    Shared-window and bare-viewport tests often sit a sketch and never
    exit. Teardown calls this before the live-child guard.
    """
    viewport_mod = sys.modules.get('kenforma.ui.viewport')
    live_set = getattr(viewport_mod, '_LIVE_VIEWPORTS', None)
    if live_set is None:
        return
    try:
        from PyQt6 import sip
    except ImportError:
        sip = None
    for vp in list(live_set):
        try:
            if sip is not None and sip.isdeleted(vp):
                continue
        except (TypeError, RuntimeError, ValueError, AttributeError):
            continue
        window = None
        try:
            getter = getattr(vp, 'window', None)
            if callable(getter):
                window = getter()
        except RuntimeError:
            window = None
        if window is not None and is_reusable(window):
            try:
                reset_main_window(window)
            except Exception:
                pass
            continue
        try:
            if getattr(vp, '_sketch_plane', None) is not None:
                vp.clear_sketch_plane()
        except (AttributeError, RuntimeError):
            pass
        shutdown = getattr(vp, '_shutdown_dof', None)
        if callable(shutdown):
            try:
                shutdown()
            except (AttributeError, RuntimeError):
                pass


def _drop_shadowing_instance_attrs(obj) -> None:
    """Drop instance attrs that hide a class attribute (test stubs).

    Runs before reset calls into the window, so a stubbed ``_exit_sketch``
    cannot swallow the real exit.
    """
    if obj is None:
        return
    for name in list(vars(obj)):
        if name.startswith('_kf_') or name.startswith('__'):
            continue
        if not _shadows_class_attr(obj, name):
            continue
        try:
            delattr(obj, name)
        except (AttributeError, RuntimeError):
            pass


def _shadows_class_attr(obj, name: str) -> bool:
    for base in type(obj).__mro__:
        if base is object:
            break
        if name in vars(base):
            return True
    return False


def _stop_window_timers(window) -> None:
    for name in (
            '_run_timer', '_recovery_timer', '_error_panel_sync_timer',
            '_dimension_timer'):
        timer = getattr(window, name, None)
        if timer is None:
            continue
        try:
            timer.stop()
        except RuntimeError:
            pass


def unmark_reusable(window) -> None:
    """Allow :func:`closing` to destroy ``window`` at module teardown."""
    try:
        setattr(window, _REUSABLE_ATTR, False)
    except (AttributeError, RuntimeError):  # pragma: no cover
        pass


def is_reusable(window) -> bool:
    """True when :func:`closing` should reset ``window`` rather than close it."""
    try:
        return bool(getattr(window, _REUSABLE_ATTR, False))
    except (AttributeError, RuntimeError):
        return False


def reset_main_window(window) -> None:
    """Return a reused ``KenformaMainWindow`` to a blank starting state.

    Does not reconstruct the widget tree. Drops test stubs that shadow
    class methods first, then exits any sketch, clears the editor,
    restores the built GL widget, and stops timers after ``setText``
    (which would otherwise restart them). Files that need a fresh
    QSettings or a second window stay in
    :data:`FUNCTION_SCOPED_WINDOW_FILES`.
    """
    if window is None:
        return

    try:
        window._dirty = False
    except (AttributeError, RuntimeError):
        pass
    try:
        window._closing = False
    except (AttributeError, RuntimeError):
        pass

    remember_built_gl_widget(window)
    _drop_shadowing_instance_attrs(window)
    _drop_shadowing_instance_attrs(getattr(window, '_editor', None))
    _drop_shadowing_instance_attrs(getattr(window, '_viewport', None))
    _drop_shadowing_instance_attrs(getattr(window, '_statusbar', None))
    viewport = getattr(window, '_viewport', None)
    if viewport is not None and hasattr(window, _GL_WIDGET_ATTR):
        try:
            viewport._gl_widget = getattr(window, _GL_WIDGET_ATTR)
        except (AttributeError, RuntimeError):
            pass

    try:
        from kenforma.ui.sketch_normal_to import discard_entry
        discard_entry(window)
    except Exception:
        pass

    try:
        mate = getattr(window, '_mate', None)
        if mate is not None and getattr(mate, 'active', False):
            mate.stop()
        action = getattr(window, '_mate_action', None)
        if action is not None:
            action.setChecked(False)
    except Exception:
        pass

    try:
        sketch = getattr(window, '_sketch_on_plane', None)
        if sketch is not None and getattr(sketch, 'active', False):
            window._exit_sketch()
    except Exception:
        pass
    _shutdown_window_dof(window)

    editor = getattr(window, '_editor', None)
    if editor is not None:
        try:
            blocked = editor.blockSignals(True)
        except Exception:
            blocked = None
        try:
            editor.setText('')
        except Exception:
            pass
        if blocked is not None:
            try:
                editor.blockSignals(blocked)
            except Exception:
                pass

    _stop_window_timers(window)

    for name in (
        '_last_part', '_mate_result', '_selected_face_identifier',
        '_selected_feature_name', '_undo_focus_widget',
    ):
        try:
            setattr(window, name, None)
        except (AttributeError, RuntimeError):
            pass
    try:
        window._reran = False
    except (AttributeError, RuntimeError):
        pass
    try:
        window._sketch_undo_depth = 0
    except (AttributeError, RuntimeError):
        pass
    try:
        window._create_dimension = False
        window._typed_length_pending = None
        action = getattr(window, '_create_dimension_action', None)
        if action is not None:
            action.blockSignals(True)
            action.setChecked(False)
            action.blockSignals(False)
    except (AttributeError, RuntimeError):
        pass
    for name in ('_sketch_run', '_sketch_run_source'):
        try:
            setattr(window, name, None)
        except (AttributeError, RuntimeError):
            pass

    try:
        chrome = window._chrome_undo_stack()
        if chrome is not None:
            chrome.clear()
    except Exception:
        pass
    try:
        replace = getattr(window, '_replace_document_history', None)
        if callable(replace):
            replace()
    except Exception:
        pass

    try:
        viewport = getattr(window, '_viewport', None)
        if viewport is not None:
            if getattr(viewport, 'clear_sketch_plane', None):
                viewport.clear_sketch_plane()
            if getattr(viewport, 'set_gizmo_mode', None):
                viewport.set_gizmo_mode(False)
            viewport._last_menu_overlay = None
            if getattr(viewport, 'set_box_filter', None):
                viewport.set_box_filter('auto')
            viewport._last_click_modifiers = None
    except Exception:
        pass

    try:
        window._clear_selection()
    except Exception:
        pass
    try:
        bar = getattr(window, '_selection_toolbar', None)
        if bar is not None and hasattr(bar, 'dismiss'):
            bar.dismiss()
    except Exception:
        pass

    try:
        bus = getattr(window, '_selection_bus', None)
        if bus is not None:
            bus.messages.clear()
            bus._pending = None
            bus._hits = 0
            bus._depth = 0
    except Exception:
        pass
    for name in ('_selection', '_instance_selection', '_selection_bus'):
        if name in vars(window):
            try:
                delattr(window, name)
            except (AttributeError, RuntimeError):
                pass

    try:
        status = getattr(window, '_statusbar', None)
        if status is not None:
            for name in ('show_message', 'show_error'):
                if name in vars(status):
                    delattr(status, name)
    except Exception:
        pass

    try:
        window._dirty = False
    except (AttributeError, RuntimeError):
        pass


@contextlib.contextmanager
def hold_reusable_main_window(
        *, resize=(800, 600), settings_dir=None, home=None):
    """Construct one ``KenformaMainWindow`` and close it at the end.

    ``closing`` resets between tests while the window is marked
    reusable. ``settings_dir`` / ``home`` isolate QSettings and
    ``Path.home`` for the module, not per test.
    """
    from pathlib import Path

    from kenforma.ui.mainwindow import KenformaMainWindow

    patch = None
    if settings_dir is not None or home is not None:
        import pytest
        from PyQt6.QtCore import QSettings

        patch = pytest.MonkeyPatch()
        if settings_dir is not None:
            store = QSettings(
                str(Path(settings_dir) / 'kenforma.ini'),
                QSettings.Format.IniFormat)
            patch.setattr(
                KenformaMainWindow, '_settings', lambda self: store)
        if home is not None:
            patch.setattr(Path, 'home', lambda: Path(home))
    window = KenformaMainWindow()
    if resize is not None:
        window.resize(*resize)
    mark_reusable(window)
    try:
        yield window
    finally:
        unmark_reusable(window)
        closing(window)
        if patch is not None:
            patch.undo()


def profile_window_construction(repeats: int = 1) -> dict[str, float]:
    """Time QApplication, ``KenformaMainWindow``, one event flush, closing.

    Used by ``--kf-profile-fixtures`` sample tests and the PR profile
    summary. Times are seconds. ``repeats`` > 1 returns the last lap;
    the first lap is the cold construct.
    """
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.mainwindow import KenformaMainWindow

    times = {
        'qapplication': 0.0,
        'mainwindow': 0.0,
        'process_events': 0.0,
        'teardown': 0.0,
    }
    started = time.perf_counter()
    app = QApplication.instance() or QApplication([])
    times['qapplication'] = time.perf_counter() - started
    last = times
    for _ in range(max(1, repeats)):
        started = time.perf_counter()
        window = KenformaMainWindow()
        last['mainwindow'] = time.perf_counter() - started
        started = time.perf_counter()
        app.processEvents()
        last['process_events'] = time.perf_counter() - started
        started = time.perf_counter()
        unmark_reusable(window)
        closing(window)
        last['teardown'] = time.perf_counter() - started
    return last


def _qt_widget(obj):
    """``obj`` when it is a live ``QWidget``, else ``None``."""
    try:
        from PyQt6.QtWidgets import QWidget
    except ImportError:                            # pragma: no cover
        return None
    try:
        if isinstance(obj, QWidget):
            return obj
    except (RuntimeError, TypeError):
        return None
    return None


def _clear_app_focus() -> None:
    """Drop Qt focus so a dying dialog button is not the focus widget."""
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:                            # pragma: no cover
        return
    app = QApplication.instance()
    if app is None:
        return
    try:
        focused = app.focusWidget()
        if focused is not None:
            focused.clearFocus()
        app.processEvents()
    except RuntimeError:
        pass


def _hand_focus_to_editor(window, *, wait: bool = False) -> None:
    """Move focus to ``window._editor``, or clear it, before a delete."""
    host = _qt_widget(window)
    if host is None:
        _clear_app_focus()
        return
    try:
        host._undo_focus_widget = None
    except (AttributeError, RuntimeError):
        pass
    editor = getattr(host, '_editor', None)
    if wait and _qt_widget(editor) is not None:
        try:
            focus_for_keys(host, editor)
            return
        except (AssertionError, RuntimeError, AttributeError, TypeError):
            pass
    try:
        live_editor = _qt_widget(editor)
        if live_editor is not None:
            from PyQt6.QtCore import Qt
            from PyQt6.QtWidgets import QApplication
            live_editor.setFocus(Qt.FocusReason.OtherFocusReason)
            app = QApplication.instance()
            if app is not None:
                app.processEvents()
            return
    except (RuntimeError, AttributeError, TypeError):
        pass
    _clear_app_focus()


def _drop_window_closures(window) -> None:
    """Drop instance wrappers that pin the window in a reference cycle."""
    try:
        window.__dict__.pop('_replace_feature_source', None)
    except (AttributeError, RuntimeError, TypeError):
        pass
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return
    try:
        viewport.__dict__.pop('load_assembly', None)
        viewport.__dict__.pop('load_part', None)
    except (AttributeError, RuntimeError, TypeError):
        pass


def _forget_dialog(window, dialog) -> None:
    """Clear window attributes that still point at ``dialog``."""
    if window is None or dialog is None:
        return
    try:
        items = list(vars(window).items())
    except TypeError:
        return
    for name, value in items:
        if value is dialog:
            try:
                setattr(window, name, None)
            except (AttributeError, RuntimeError, TypeError):
                pass


def _flush_deferred_delete() -> None:
    """Run queued ``deleteLater`` now. ``processEvents`` does not."""
    try:
        from PyQt6.QtCore import QCoreApplication, QEvent
        from PyQt6.QtWidgets import QApplication
    except ImportError:                            # pragma: no cover
        return
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def teardown_dialog(dialog, window=None) -> None:
    """Close and delete ``dialog`` without leaving the window a stale focus.

    ``KenformaMainWindow`` remembers the last focused widget for Undo
    (``_undo_focus_widget``). The dialog's OK/Cancel are C++-created
    ``QDialogButtonBox`` buttons, so sip does not see them die: hand
    focus back to the editor *before* the dialog is deleted, or the
    next ``_refresh_undo_redo_actions`` calls into freed memory.
    """
    if dialog is None:
        return
    if window is None:
        window = getattr(dialog, '_window', None)
    host = _qt_widget(window)
    try:
        dialog.hide()
    except RuntimeError:
        pass
    if host is not None:
        try:
            _hand_focus_to_editor(host, wait=True)
        except (AssertionError, RuntimeError, AttributeError, TypeError):
            _clear_app_focus()
        _forget_dialog(host, dialog)
    else:
        _clear_app_focus()
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    _flush_deferred_delete()


def dispose_window(window) -> None:
    """Close, then destroy ``window`` here, not in a later GC pass.

    Tests wrap ``_replace_feature_source`` / ``load_assembly`` in
    closures that keep the window in a reference cycle. Left to the
    cyclic GC, the C++ window is destroyed at an arbitrary point in a
    later test (seen as a segfault in ``runtestprotocol``). Delete it
    now and flush the deferred delete.
    """
    closing(window, destroy=True)


def closing(window, *, destroy: bool = False) -> None:
    """Quiet a main window down and close it.

    Every step is defensive. This runs in fixture teardown, where an
    exception hides whatever the test was really saying. A window
    marked by :func:`mark_reusable` is reset instead of closed.

    Hands focus back to the editor (or clears it) before close, drops
    instance closures that pin the window, processes events, and
    ``gc.collect()``s. Pass ``destroy=True`` (or call
    :func:`dispose_window`) to ``deleteLater`` *and* flush
    ``DeferredDelete`` so the C++ object dies in this teardown, not
    in a later GC pass. Default ``closing`` does not ``deleteLater``:
    a queued delete without the flush leaves a half-dead widget in
    ``allWidgets()``.
    """
    import gc

    if window is None:
        return
    if is_reusable(window):
        reset_main_window(window)
        return

    # The document is not dirty as far as teardown is concerned:
    # closeEvent asks to save an edited one, and that prompt is modal —
    # under the offscreen platform it blocks forever with nobody to
    # answer it. The prompt is right; a test that leaves the document
    # dirty is not.
    try:
        window._dirty = False
    except (AttributeError, RuntimeError):         # pragma: no cover
        pass

    _hand_focus_to_editor(window)
    _drop_window_closures(window)
    _stop_window_timers(window)

    # Hardware quick 37162799603: the 300 ms entry-look QVariantAnimation
    # outlived close(); pytestqt then fired lerp on a torn-down viewport.
    try:
        from kenforma.ui.sketch_normal_to import discard_entry
        discard_entry(window)
    except Exception:                              # pragma: no cover
        pass

    try:
        sketch = getattr(window, '_sketch_on_plane', None)
        if sketch is not None and getattr(sketch, 'active', False):
            window._exit_sketch()
    except Exception:
        pass

    worker = getattr(window, '_draw_worker', None)
    if worker is not None:
        try:
            if worker.isRunning():
                worker.wait(_WORKER_WAIT_MS)
        except RuntimeError:                       # pragma: no cover
            pass

    _shutdown_window_dof(window)

    try:
        window.close()
    except RuntimeError:                           # pragma: no cover
        pass                                       # already gone

    _release_action_wrappers(window)

    if destroy:
        try:
            window.deleteLater()
        except (AttributeError, RuntimeError):
            pass
        _flush_deferred_delete()
    else:
        try:
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.processEvents()
        except ImportError:                            # pragma: no cover
            pass
    gc.collect()


def _release_action_wrappers(window) -> None:
    """Let go of the window's own Qt wrappers, so sip forgets them.

    This is about sip's address book rather than about Qt, and it is
    aimed at the crash in ``docs/flake-register.md`` §1.

    ``findChildren(QAction)`` does not filter on the C++ type: PyQt
    converts each child with sip, which **returns an already registered
    wrapper if one exists for that address**, and type-checks on the
    Python side afterwards. So a ``QAction`` wrapper that outlives its
    C++ object, at an address a later window reuses, comes back from
    *that* window's ``findChildren(QAction)`` — and the next call on it
    reads whatever is really there as a ``QAction``.

    A wrapper only goes stale if something still holds it when its C++
    object dies. The probe names the holders, and there are **three**,
    all of them this window's — each attempt removed one and the report
    moved to the next, which is how the count was found rather than
    guessed:

    * the window's own ``__dict__`` — ``_named_faces_action`` and its
      kind;
    * the **dock wrapper**, because PyQt keeps a reference to the
      action ``toggleViewAction()`` handed out, on the object it was
      asked of. Emptying menus does not touch that one, which is why
      an attempt that cleared the toolbar and the recent-files menu
      moved the holder rather than removing it;
    * the **menu bar**, which is not an attribute at all — the window
      builds it from ``menuBar()`` and lets the local go — but keeps
      every submenu wrapper alive, and each submenu keeps its actions.

    So all three go: every attribute holding one of these wrappers is
    dropped, the bar is emptied, and a collection runs so the released
    wrappers die now,
    while their addresses are still their own, rather than at whatever
    later moment the generational collector chooses.

    **Why by attribute and not by enumeration.** An earlier attempt
    walked ``findChildren(QMenu)`` and emptied each result. That is the
    same corrupted call this defect is about, and it segfaulted inside
    ``metaObject()`` before reaching ``clear()`` — some stale wrappers
    address memory that is not a live object at all. Nothing that
    enumeration returns can be touched, even to ask what it is. The
    live window's own attributes are not from that call.

    **This is a partial fix, measured: 5 crashes in 12 serial
    ``-k "ui_"`` runs, against 11 in 12 on the same commit measured the
    same way.** Most of the way, not all of it. What is left is in the
    register: a *live* ``QMenu``, held by the current window's
    ``QMenuBar``, still holding a stale action wrapper. Do not read a
    green run as proof this is finished.
    """
    import gc

    try:
        from PyQt6.QtGui import QAction
        from PyQt6.QtWidgets import QDockWidget, QMenu, QMenuBar, QToolBar
    except ImportError:                            # pragma: no cover
        return

    holders = (QAction, QDockWidget, QMenu, QMenuBar, QToolBar)
    for attr in list(vars(window)):
        try:
            value = getattr(window, attr)
        except (AttributeError, RuntimeError):     # pragma: no cover
            continue
        if isinstance(value, holders):
            try:
                delattr(window, attr)
            except (AttributeError, RuntimeError):  # pragma: no cover
                pass

    # The menu bar is not an attribute — ``_setup_menu`` builds it from
    # ``self.menuBar()`` and lets the local go — but PyQt keeps every
    # submenu wrapper alive on the bar, and every action wrapper alive
    # on its submenu. So the whole menu tree of wrappers outlives the
    # window through the bar. Emptying it from the live window is the
    # one call that reaches them, and it is not an enumeration: the
    # window hands its own bar over.
    try:
        bar = window.menuBar()
    except (AttributeError, RuntimeError):         # pragma: no cover
        bar = None
    if bar is not None:
        try:
            bar.clear()
        except (RuntimeError, TypeError):          # pragma: no cover
            pass

    del window, bar
    gc.collect()


@contextlib.contextmanager
def without_gl():
    """Build windows with the 3D viewport left out, for this block.

    ``KenformaViewport`` already has a sketch-only fallback for a
    machine with no OpenGL, and this takes it — ``_GL_AVAILABLE`` is
    re-read from ``kenforma.ui.gl_viewport`` at both creation sites, the
    eager one in ``__init__`` and the lazy ``_get_or_create_gl``, so
    flipping it there is the app's own path and not a test-only branch.

    **Why a test would want it.** A ``QOpenGLWidget`` is the one child of
    this window whose lifetime is not Python's: it owns a native surface
    and a context, and closing the window does not free either — the C++
    side goes when Python eventually collects the wrapper, which under
    xdist is some arbitrary later moment in some other test. A file that
    is about ``QAction`` objects, or about which keys reach which slot,
    does not need any of that and should not be paying for it.

    A file that is testing the *viewport* obviously must not use this.
    """
    from kenforma.ui import gl_viewport

    was = gl_viewport._GL_AVAILABLE
    gl_viewport._GL_AVAILABLE = False
    try:
        yield
    finally:
        gl_viewport._GL_AVAILABLE = was


def present_active(window) -> None:
    """Show ``window`` and fail unless it is the active window.

    Offscreen activates immediately. On a real display a locked screen
    or a slow window manager leaves the window inactive, and key events
    then miss it. This fails the test. A skip would hide that.

    Call this immediately before sending keys. After the window manager
    reports the window active, the last step checks again and does not
    activate a second time. If another window took focus in that gap,
    the test stops and names the window that holds focus.
    """
    import pytest
    from PyQt6.QtTest import QTest

    window.show()
    window.raise_()
    window.activateWindow()
    if not QTest.qWaitForWindowActive(window.windowHandle(), 3000):
        pytest.fail(
            'window not active (screen locked or WM slow); '
            f'focus is held by {describe_focus_holder()}'
        )
    assert_active_for_keys(window)


def assert_active_for_keys(window) -> None:
    """Fail unless ``window`` is active. Name whoever holds focus.

    This does not call ``activateWindow`` again. A lost activation is
    a failure. Sending the key anyway is how a stolen focus becomes
    ``session.state == 'empty'`` instead of a named window.
    """
    import pytest
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    try:
        active = bool(window.isActiveWindow())
    except RuntimeError:
        active = False
    if active:
        return
    pytest.fail(
        'activation lost before keys; '
        f'focus is held by {describe_focus_holder()}'
    )


def describe_focus_holder() -> str:
    """Name the window that holds focus, in this process or on X11."""
    parts = []
    qt = _qt_focus_label()
    if qt:
        parts.append(qt)
    x11 = _x11_focus_label()
    if x11:
        parts.append(x11)
    if not parts:
        return 'no focused window'
    return '; '.join(parts)


def _widget_label(widget) -> str:
    if widget is None:
        return 'none'
    try:
        kind = type(widget).__name__
    except RuntimeError:
        return 'deleted'
    object_name = ''
    title = ''
    try:
        object_name = widget.objectName() or ''
    except (AttributeError, RuntimeError):
        object_name = ''
    try:
        title = widget.window().windowTitle() or ''
    except (AttributeError, RuntimeError):
        title = ''
    bits = [kind]
    if object_name:
        bits.append(object_name)
    if title:
        bits.append(repr(title))
    return ' '.join(bits)


def _qt_focus_label() -> str:
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:                            # pragma: no cover
        return ''
    app = QApplication.instance()
    if app is None:
        return 'no QApplication'
    try:
        active = app.activeWindow()
        focus = app.focusWidget()
    except RuntimeError:
        return 'QApplication focus unavailable'
    return (
        f'QApplication.activeWindow={_widget_label(active)}, '
        f'focusWidget={_widget_label(focus)}'
    )


def _x11_focus_label() -> str:
    """The X11 window that holds focus, when ``xdotool`` can see it.

    Another process's window is invisible to ``QApplication``. The
    failure still has to name it.
    """
    import os
    import shutil
    import subprocess

    if not os.environ.get('DISPLAY'):
        return ''
    if shutil.which('xdotool') is None:
        return ''
    try:
        probe = subprocess.run(
            ['xdotool', 'getwindowfocus'],
            capture_output=True, text=True, timeout=2, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ''
    wid = (probe.stdout or '').strip()
    if not wid:
        return ''
    title = _xdotool_text('getwindowname', wid)
    pid = _xdotool_text('getwindowpid', wid)
    return f'X11 focus window {wid} pid {pid} {title!r}'.strip()


def _xdotool_text(command: str, wid: str) -> str:
    import subprocess

    try:
        probe = subprocess.run(
            ['xdotool', command, wid],
            capture_output=True, text=True, timeout=2, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ''
    return (probe.stdout or '').strip()


def focus_for_keys(window, widget, timeout_ms: int = 2000) -> None:
    """Show ``window``, then wait until ``widget`` actually has focus.

    ``activateWindow`` and ``qWaitForWindowActive`` only make the
    window active. ``setFocus`` plus one ``processEvents`` is not
    enough under mutter: the window manager's focus event can land
    after the test has already read ``focusWidget()`` as ``None``.
    This binding has no ``QTest.qWaitFor``, so poll with ``qWait``
    until the intended widget owns focus. A timeout fails here, in
    setup, rather than at the first key assertion.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication

    window.show()
    window.activateWindow()
    if not QTest.qWaitForWindowActive(window, timeout_ms):
        raise AssertionError(
            'window did not become active; '
            f'focus is held by {describe_focus_holder()}'
        )
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    step = 50
    elapsed = 0
    while True:
        QApplication.processEvents()
        if QApplication.focusWidget() is widget:
            assert_active_for_keys(window)
            return
        if elapsed >= timeout_ms:
            break
        QTest.qWait(step)
        elapsed += step
    got = QApplication.focusWidget()
    got_name = type(got).__name__ if got is not None else None
    raise AssertionError(
        f'focus did not settle on {type(widget).__name__} '
        f'within {timeout_ms} ms (got {got_name})')


def live_widget_count() -> int:
    """How many ``QWidget``s the application is holding.

    Exposed so the accumulation described above can be measured rather
    than asserted about, and so a later attempt at destroying windows
    has a number to prove itself against.
    """
    try:
        from PyQt6.QtWidgets import QApplication
    except ImportError:                            # pragma: no cover
        return 0
    app = QApplication.instance()
    return len(app.allWidgets()) if app is not None else 0
