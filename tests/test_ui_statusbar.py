"""
tests/test_ui_statusbar.py
==========================
#3149: a sketch tool's message survives the automatic Run.

The hold is one-shot. ``update_from_result`` still applies errors,
warnings, and assembly lines. A plain F5 with no tool message still
shows ``OK``. Real ``_run_now`` covers the window path.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.runner import Classification, RunResult        # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_constraint import (                  # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_draw import SketchStroke             # noqa: E402
from kenforma.ui.sketch_corner import CornerPlan             # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit               # noqa: E402
from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M  # noqa: E402
from kenforma.ui.sketch_offset import OffsetPlan             # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard    # noqa: E402
from kenforma.ui.sketch_snap import (                        # noqa: E402
    KIND_HORIZONTAL, KIND_VERTICAL, EndpointDrag, LinkCheck,
    hv_snap, set_link_check, snap_target_at,
)
from kenforma.ui.statusbar import KenformaStatusBar          # noqa: E402
from tests.test_ui_sketch_construction import (              # noqa: E402
    DRIFTED_CONSTRUCTION_STATUS,
    DRIFTED_DRAW_KERNEL_NAME,
    DRIFTED_KERNEL_NAME,
    assert_kernel_display_agrees,
)
from tests.test_ui_sketch_corner import DRIFTED              # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402


HHV = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    E = sk.point(10.0 * mm, 5.0 * mm, name='E')
    F = sk.point(20.0 * mm, 5.0 * mm, name='F')
    L5 = sk.line(E, F, name='L5')
    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), sk.vertical(L4))
    return sk
'''

CLEAN = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''

LINE_SKETCH = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(5.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

LINK_ERROR = "Line 'L1' already exists in sketch"

EXPLICIT_L1_UNNAMED = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    E = sk.point(10.0 * mm, 10.0 * mm, name='E')
    F = sk.point(20.0 * mm, 12.0 * mm, name='F')
    sk.line(E, F)
    return sk
'''

MIRROR_SKETCH = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(100.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 40.0 * mm, name='C')
    L1 = sk.line(A, B, name='L1')
    L5 = sk.line(A, C, name='L5')
    sk.construction(L5, name='CL')
    return sk
'''

RECT_SKETCH = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def bar(qapp):
    return KenformaStatusBar()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'statusbar.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    yield built
    set_link_check(None)
    closing(built, destroy=True)


def _result(**kwargs):
    fields = dict(
        file_path='plate.kenforma',
        classification=Classification.UNCONTROLLED,
        success=True,
        run_time=0.012,
    )
    fields.update(kwargs)
    return RunResult(**fields)


def _status(window_or_bar):
    bar = getattr(window_or_bar, '_statusbar', window_or_bar)
    return bar._msg_label.text()


def _sit_xy(window, source):
    window._editor.setText(source)
    window._last_part = object()
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None


def _draw_line(window, start=(0.01, 0.0), end=(0.03, 0.02)):
    window._on_sketch_drawn(SketchStroke('line', start, end))


def _select_named_lines(window, source, *names):
    placed = place_on_standard('xy')
    found = [
        item for item in overlay_entities(source, placed)
        if isinstance(item, OverlayLine) and item.name in names
    ]
    window._viewport.set_overlay_lines(tuple(found))
    window._viewport.set_selected_overlay_lines(tuple(found))
    return found


class TestHoldMessage:

    def test_a_clean_run_does_not_replace_a_held_message(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'Drew a line on XY.'

    def test_errors_overwrite_a_held_message(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.update_from_result(_result(
            success=False, errors=['sketch exploded']))
        assert bar._msg_label.text() == 'sketch exploded'

    def test_warnings_overwrite_a_held_message(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.update_from_result(_result(warnings=['loose sketch']))
        assert bar._msg_label.text() == '⚠ loose sketch'

    def test_a_deleted_hold_survives_warnings(self, bar):
        """#3464 N1: panel Delete stays over the DOF / overconstrained line."""
        bar.show_message('Deleted 2 relations. Ctrl+Z to undo.')
        bar.hold_message(over_warnings=True)
        bar.update_from_result(_result(warnings=['Sketch may be overconstrained']))
        assert bar._msg_label.text() == 'Deleted 2 relations. Ctrl+Z to undo.'
        assert bar._dof_label.text() == ''
        bar.update_from_result(_result(warnings=['Sketch may be overconstrained']))
        assert bar._msg_label.text() == '⚠ Sketch may be overconstrained'

    def test_a_restored_hold_survives_overconstrained_error(self, bar):
        bar.show_message('Restored 1 relation. Ctrl+Z to undo.')
        bar.hold_message(over_warnings=True)
        bar.update_from_result(_result(
            success=False, errors=['Sketch may be overconstrained']))
        assert bar._msg_label.text() == 'Restored 1 relation. Ctrl+Z to undo.'

    def test_deleted_over_dof_hold_expires(self, bar):
        """#3464 N1: the Deleted clock hold expires, then DOF may replace."""
        from kenforma.ui.sketch_relations import PANEL_DELETED_HOLD_S

        bar.show_message('Deleted 1 relation. Ctrl+Z to undo.')
        bar.hold_message(
            over_warnings=True, over_dof_s=PANEL_DELETED_HOLD_S, now=100.0)
        assert bar.holds_over_dof(now=102.9) is True
        assert bar.holds_over_dof(now=103.0) is False
        bar.release_hold()
        assert bar.holds_over_dof(now=102.9) is True
        assert bar.holds_over_dof(now=103.0) is False

    def test_release_over_dof_hold_restores_dof_not_deleted(self, window):
        """#3495: hold expiry recomputes the DOF line, not a stale Deleted."""
        from kenforma.ui.sketch_relations import panel_deleted_status

        edited = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    E = sk.point(10.0 * mm, 5.0 * mm, name='E')
    F = sk.point(20.0 * mm, 5.0 * mm, name='F')
    L5 = sk.line(E, F, name='L5')
    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), sk.vertical(L4))
    return sk
'''
        window._editor.setText(edited)
        bar = window._statusbar
        summary = panel_deleted_status(1)
        bar.show_message(summary)
        bar.hold_message(over_warnings=True, over_dof_s=3.0)
        bar.update_from_result(_result())
        assert bar._msg_label.text() == summary
        bar._release_over_dof_hold()
        text = bar._msg_label.text()
        assert text != summary
        assert 'Deleted' not in text
        from kenforma.ui.sketch_relations import dof_remaining_status
        assert text == dof_remaining_status(9)

    def test_release_over_dof_hold_replaces_ok_and_empty(self, window):
        """#3495 N1: hold expiry also replaces a leftover OK or empty label."""
        from kenforma.ui.sketch_relations import dof_remaining_status

        edited = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    E = sk.point(10.0 * mm, 5.0 * mm, name='E')
    F = sk.point(20.0 * mm, 5.0 * mm, name='F')
    L5 = sk.line(E, F, name='L5')
    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), sk.vertical(L4))
    return sk
'''
        window._editor.setText(edited)
        bar = window._statusbar
        expected = dof_remaining_status(9)
        for leftover in ('OK', ''):
            bar.show_message(leftover)
            bar.hold_message(over_warnings=True, over_dof_s=3.0)
            bar.update_from_result(_result())
            assert bar._msg_label.text() == leftover
            bar._release_over_dof_hold()
            assert bar._msg_label.text() == expected

    def test_release_over_dof_hold_nameerror_falls_back_without_raising(
            self, window):
        """#3495 B1: a NameError in the buffer must not escape the QTimer."""
        from kenforma.ui.sketch_relations import (
            dof_remaining_status, panel_deleted_status,
        )

        broken = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(missing_name, 0.0 * mm, name='B')
    return sk
'''
        window._editor.setText(broken)
        bar = window._statusbar
        summary = panel_deleted_status(1)
        bar.show_message(summary)
        bar.hold_message(over_warnings=True, over_dof_s=3.0)
        bar.update_from_result(_result(
            sketch_results=[SimpleNamespace(dof=9)],
        ))
        assert bar._msg_label.text() == summary
        bar._release_over_dof_hold()
        text = bar._msg_label.text()
        assert text != summary
        assert 'Deleted' not in text
        assert text == dof_remaining_status(9)

    def test_an_assembly_line_overwrites_a_held_message(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        asr = SimpleNamespace(
            converged=True, residual=1e-8, n_iter=3, solve_time_ms=4.0)
        bar.update_from_result(_result(assembly_solve_result=asr))
        text = bar._msg_label.text()
        assert text.startswith('Assembly solved')
        assert 'Drew a line' not in text

    def test_dof_time_and_badge_still_update_when_held(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.update_from_result(_result(
            sketch_results=[SimpleNamespace(dof=2)],
        ))
        assert bar._msg_label.text() == 'Drew a line on XY.'
        assert bar._dof_label.text() == 'DOF: 2'
        assert 'Run:' in bar._time_label.text()
        assert 'UNCONTROLLED' in bar._badge_label.text()

    def test_unknown_entities_mark_a_zero_dof_label(self, bar):
        """#3586: a leftover of 0 with UNKNOWN entities is not 'DOF: 0'."""
        bar.update_from_result(_result(
            sketch_results=[SimpleNamespace(
                dof=0, fully_defined=False, unknown_entities=1,
            )],
        ))
        assert bar._dof_label.text() == 'DOF: 0 · 1 unknown'

    def test_locked_sketch_keeps_a_bare_zero_dof_label(self, bar):
        bar.update_from_result(_result(
            sketch_results=[SimpleNamespace(
                dof=0, fully_defined=True, unknown_entities=0,
            )],
        ))
        assert bar._dof_label.text() == 'DOF: 0'

    def test_the_hold_is_one_shot(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'Drew a line on XY.'
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'OK'

    def test_a_plain_ok_run_without_a_hold_shows_ok(self, bar):
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'OK'

    def test_show_error_clears_a_held_tool_message(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.show_error('run exploded')
        assert bar._held is False
        assert 'Drew a line' not in bar._msg_label.text()
        bar.update_from_result(_result())
        assert 'run exploded' in bar._msg_label.text()
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'OK'

    def test_show_error_survives_a_warning_run(self, bar):
        bar.show_error('Create dimension: not created (no target).')
        assert bar._msg_label.text() == (
            '✗ Create dimension: not created (no target).')
        bar.update_from_result(_result(warnings=['loose sketch']))
        assert bar._msg_label.text() == (
            '✗ Create dimension: not created (no target).')
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'OK'

    def test_run_errors_outrank_a_held_show_error(self, bar):
        bar.show_error('Create dimension: not created (no target).')
        bar.update_from_result(_result(errors=['Sketch may be overconstrained']))
        # #3506 one-string-source: overconstrained Run errors carry ⚠.
        assert bar._msg_label.text() == '⚠ Sketch may be overconstrained'

    def test_assembly_nonconvergence_outranks_a_held_show_error(self, bar):
        bar.show_error('Create dimension: not created (no target).')
        asr = SimpleNamespace(converged=False, residual=1.2e-3)
        bar.update_from_result(_result(assembly_solve_result=asr))
        assert bar._msg_label.text() == (
            '⚠ Assembly solve did not converge  RMS=1.20e-03')

    def test_release_hold_lets_the_next_run_show_ok(self, bar):
        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        bar.release_hold()
        assert bar._held is False
        bar.update_from_result(_result())
        assert bar._msg_label.text() == 'OK'

    def test_hold_message_bumps_the_generation(self, bar):
        first = bar._hold_generation
        bar.hold_message()
        assert bar._hold_generation == first + 1
        bar.hold_message()
        assert bar._hold_generation == first + 2
        bar.release_hold()
        assert bar._hold_generation == first + 2

    def test_an_error_message_gets_the_mark(self, bar):
        bar.show_message(
            'Drew a line on XY. — relation not added: already exists',
            error=True,
        )
        assert bar._msg_label.text() == (
            '✗ Drew a line on XY. — relation not added: already exists')
        assert '#f38ba8' in bar._msg_label.styleSheet()


class TestRealRunNow:
    """The window path. ``_run_now`` is the product Run, not a stub."""

    def test_a_drawn_line_leaves_the_tool_summary(self, window):
        _sit_xy(window, CLEAN)
        _draw_line(window)
        text = _status(window)
        assert text == 'Drew a line on XY.'
        assert text != 'OK'

    def test_a_link_check_error_survives_the_run(self, window):
        _sit_xy(window, LINE_SKETCH)
        placed = place_on_standard('xy')
        entities = overlay_entities(LINE_SKETCH, placed)
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.name == 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, error=LINK_ERROR))
        window._viewport._snap_start_target = None
        window._viewport._snap_end_target = target
        _draw_line(window, (0.010, 0.010), target.uv)
        text = _status(window)
        assert text == '✗ Drew a line on XY. — relation not added: ' + LINK_ERROR
        assert '#f38ba8' in window._statusbar._msg_label.styleSheet()
        body = window._editor.text().split('def profile')[1]
        assert 'sk.constrain' not in body

    def test_coincident_only_refusal_still_reads_relation_not_added(self, window):
        _sit_xy(window, LINE_SKETCH)
        placed = place_on_standard('xy')
        entities = overlay_entities(LINE_SKETCH, placed)
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.name == 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, error=LINK_ERROR))
        window._viewport._snap_start_target = None
        window._viewport._snap_end_target = target
        _draw_line(window, (0.010, 0.010), target.uv)
        assert _status(window) == (
            '✗ Drew a line on XY. — relation not added: ' + LINK_ERROR)

    def _hv_not_added(self, window, kind, letter):
        _sit_xy(window, LINE_SKETCH)
        start = (0.010, 0.010)
        end = (0.030, 0.010) if kind == KIND_HORIZONTAL else (0.010, 0.030)
        target = hv_snap(start, end)
        assert target is not None
        assert target.kind == kind
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, error=LINK_ERROR))
        window._viewport._snap_start_target = None
        window._viewport._snap_end_target = target
        seen = []
        real = window._run_now_after_sketch_edit

        def wrapped():
            seen.append(_status(window))
            real()
            seen.append(_status(window))

        window._run_now_after_sketch_edit = wrapped
        before = window._editor.text().split('def profile')[1].count('sk.line(')
        _draw_line(window, start, target.uv)
        expected = f'✗ Drew a line on XY. — {letter} not added: ' + LINK_ERROR
        assert seen == [expected, expected]
        assert _status(window) == expected
        assert '#f38ba8' in window._statusbar._msg_label.styleSheet()
        body = window._editor.text().split('def profile')[1]
        assert body.count('sk.line(') - before == 1
        assert 'sk.horizontal(' not in body
        assert 'sk.vertical(' not in body

    def test_vertical_not_added_reason_survives_the_run(self, window):
        self._hv_not_added(window, KIND_VERTICAL, 'V')

    def test_horizontal_not_added_reason_survives_the_run(self, window):
        self._hv_not_added(window, KIND_HORIZONTAL, 'H')

    def test_endpoint_start_and_vertical_end_says_relations_not_added(
            self, window):
        _sit_xy(window, LINE_SKETCH)
        placed = place_on_standard('xy')
        entities = overlay_entities(LINE_SKETCH, placed)
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.name == 'L1')
        start_target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        end = (line.end_uv[0], line.end_uv[1] + 0.025)
        end_target = hv_snap(line.end_uv, end)
        assert start_target is not None
        assert end_target is not None
        assert end_target.kind == KIND_VERTICAL
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, error=LINK_ERROR))
        window._viewport._snap_start_target = start_target
        window._viewport._snap_end_target = end_target
        _draw_line(window, line.end_uv, end_target.uv)
        assert _status(window) == (
            '✗ Drew a line on XY. — relations not added: ' + LINK_ERROR)
        assert '#f38ba8' in window._statusbar._msg_label.styleSheet()

    def test_explicit_L1_then_unnamed_line_then_vertical_stroke_writes_the_relation(
            self, window):
        from kenforma.runner import KenformaRunner

        _sit_xy(window, EXPLICIT_L1_UNNAMED)
        start = (0.010, 0.010)
        target = hv_snap(start, (0.010, 0.030))
        assert target is not None
        assert target.kind == KIND_VERTICAL
        set_link_check(None)
        window._viewport._snap_start_target = None
        window._viewport._snap_end_target = target
        _draw_line(window, start, target.uv)
        text = window._editor.text()
        assert 'sk.constrain(sk.vertical(' in text
        result = KenformaRunner().run_source(text)
        assert result.errors == []

    def test_endpoint_drag_hv_error_is_not_overwritten_by_ok(self, window):
        origin_line = LINE_SKETCH.replace(
            "A = sk.point(5.0 * mm, 0.0 * mm, name='A')",
            "A = sk.point(0.0 * mm, 0.0 * mm, name='A')",
        )
        _sit_xy(window, origin_line)
        placed = place_on_standard('xy')
        entities = overlay_entities(origin_line, placed)
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.name == 'L1')
        target = hv_snap(line.start_uv, (line.start_uv[0], 0.025))
        assert target is not None
        assert target.kind == KIND_VERTICAL
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, error=LINK_ERROR))
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        seen = []
        real = window._run_now_after_sketch_edit

        def wrapped():
            seen.append(_status(window))
            real()
            seen.append(_status(window))

        window._run_now_after_sketch_edit = wrapped
        window._on_sketch_snap_dragged((drag, False))
        expected = '✗ Snapped an endpoint. — V not added: ' + LINK_ERROR
        assert seen == [expected, expected]
        assert _status(window) == expected
        assert _status(window) != 'OK'
        assert '#f38ba8' in window._statusbar._msg_label.styleSheet()
        body = window._editor.text()
        assert 'B = sk.point(0.0 * mm, 25.0 * mm' in body
        assert 'sk.vertical(' not in body.split('def profile')[1]

    def test_a_run_with_errors_still_shows_the_error(self, window):
        _sit_xy(window, CLEAN)
        _draw_line(window)
        assert _status(window) == 'Drew a line on XY.'
        window._editor.setText('this is not a kenforma part')
        window._statusbar.hold_message()
        window._run_now()
        text = _status(window)
        assert text != 'OK'
        assert text != 'Drew a line on XY.'
        assert text

    def test_f5_with_no_tool_message_still_shows_ok(self, window):
        window._editor.setText(CLEAN)
        window._run_now()
        assert _status(window) == 'OK'

    def test_f5_on_underconstrained_hhv_matches_dof_remaining_status(
            self, window):
        """#3504: Run (F5) must not print OK when entity_dof is 9."""
        from kenforma.solver import entity_dof
        from kenforma.ui.sketch_relations import dof_remaining_status
        from kenforma.units import execute_kenforma_source

        _sit_xy(window, HHV)
        window._run_now()
        text = _status(window)
        assert text != 'OK'
        assert text == dof_remaining_status(9)
        runnable = window._editor.text().rstrip() + '\n\nprofile()\n'
        sketch = execute_kenforma_source(runnable)['part'].get_feature(
            'profile').params['sketch']
        report = entity_dof(sketch)
        assert report.total_dof == 9

    def test_the_hold_is_one_shot_on_the_next_f5(self, window):
        _sit_xy(window, CLEAN)
        _draw_line(window)
        assert _status(window) == 'Drew a line on XY.'
        window._run_now()
        text = _status(window)
        assert text != 'Drew a line on XY.'
        assert text != 'OK'
        from kenforma.ui.sketch_relations import sketch_status_after_relation_edit
        expected = sketch_status_after_relation_edit(window)
        assert expected
        assert text == expected

    def test_after_sketch_write_holds_the_tool_summary(self, window):
        _sit_xy(window, CLEAN)
        before = window._editor.text()
        after = before.replace(
            '    return sk',
            "    C = sk.point(10.0 * mm, 10.0 * mm, name='C')\n    return sk",
        )
        assert after != before
        edit = SourceEdit(
            text=after, call_line=None, summary='Offset the line.',
            edits=(), base=before)
        assert window._after_sketch_write(before, edit, 'Offset') is True
        assert _status(window) == 'Offset the line.'
        window._run_now()
        from kenforma.ui.sketch_relations import sketch_status_after_relation_edit
        text = _status(window)
        assert text != 'Offset the line.'
        assert text != 'OK'
        expected = sketch_status_after_relation_edit(window)
        assert expected
        assert text == expected

    def test_mirror_summary_survives_the_auto_run(self, window):
        _sit_xy(window, MIRROR_SKETCH)
        _select_named_lines(window, window._editor.text(), 'L1', 'CL')
        window._start_sketch_mirror()
        text = _status(window)
        assert text == 'Mirror L1 about L5.'
        assert text != 'OK'

    def test_construction_summary_survives_the_auto_run(self, window):
        _sit_xy(window, LINE_SKETCH)
        _select_named_lines(window, window._editor.text(), 'L1')
        window._toggle_sketch_construction()
        text = _status(window)
        assert text == 'Marked cl as construction.'
        assert text != 'OK'

    def test_construction_status_on_a_drifted_file_names_the_kernel_entity(
            self, window):
        _sit_xy(window, DRIFTED)
        _select_named_lines(window, window._editor.text(), 'L3')
        window._toggle_sketch_construction()
        text = _status(window)
        assert text == DRIFTED_CONSTRUCTION_STATUS
        assert text != 'OK'
        source = window._editor.text()
        entities = overlay_entities(source, place_on_standard('xy'))
        original = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.write_name == 'L3')
        alias = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.write_name == 'cl')
        assert original.write_name == 'L3'
        assert alias.write_name == 'cl'
        assert_kernel_display_agrees(original, status_name=DRIFTED_KERNEL_NAME)
        assert_kernel_display_agrees(alias, status_name=DRIFTED_KERNEL_NAME)

    def test_drifted_file_draw_names_the_kernel_entity(self, window):
        _sit_xy(window, DRIFTED)
        _draw_line(window, (0.050, 0.0), (0.060, 0.010))
        source = window._editor.text()
        entities = overlay_entities(source, place_on_standard('xy'))
        new_line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.write_name == 'line')
        assert new_line.write_name == 'line'
        assert_kernel_display_agrees(
            new_line, status_name=DRIFTED_DRAW_KERNEL_NAME)

    def test_offset_summary_survives_the_auto_run(self, window):
        _sit_xy(window, RECT_SKETCH)
        _select_named_lines(
            window, window._editor.text(), 'L1', 'L2', 'L3', 'L4')
        window._ask_sketch_offset = (
            lambda **_kwargs: OffsetPlan(distance_m=0.002, side='outward'))
        window._start_sketch_offset()
        text = _status(window)
        assert text == 'Offset 4 entities outward by 2.0 * mm.'
        assert text != 'OK'

    def test_fillet_summary_survives_the_auto_run(self, window):
        _sit_xy(window, RECT_SKETCH)
        _select_named_lines(window, window._editor.text(), 'L1', 'L2')
        window._ask_sketch_corner = (
            lambda **_kwargs: CornerPlan(kind='fillet', distance_m=0.005))
        window._start_sketch_corner('fillet')
        text = _status(window)
        assert text == 'Fillet L1 / L2 radius 5.0 * mm.'
        assert text != 'OK'

    def test_chamfer_summary_survives_the_auto_run(self, window):
        _sit_xy(window, RECT_SKETCH)
        _select_named_lines(window, window._editor.text(), 'L1', 'L2')
        window._ask_sketch_corner = (
            lambda **_kwargs: CornerPlan(kind='chamfer', distance_m=0.003))
        window._start_sketch_corner('chamfer')
        text = _status(window)
        assert text == 'Chamfer L1 / L2 3.0 * mm.'
        assert text != 'OK'


class TestHoldDoesNotOutliveASkippedRun:
    """#3175: a skipped or superseded Run, or leaving the sketch,
    must not leave the next clean Run stuck on the tool message."""

    def _hold_tool_message(self, window):
        window._statusbar.show_message('Drew a line on XY.')
        window._statusbar.hold_message()
        assert window._statusbar._held is True
        assert _status(window) == 'Drew a line on XY.'

    def _next_clean_run_shows_ok(self, window):
        window._editor.setText(CLEAN)
        window._run_now()
        assert window._statusbar._held is False
        assert _status(window) == 'OK'

    def test_empty_buffer_then_a_clean_run_shows_ok(self, window):
        self._hold_tool_message(window)
        window._editor.setText('   ')
        window._run()
        assert window._statusbar._held is False
        assert _status(window) == 'Drew a line on XY.'
        self._next_clean_run_shows_ok(window)

    def test_run_in_progress_then_a_clean_run_shows_ok(
            self, window, monkeypatch):
        import kenforma.ui.runner as runner

        window._editor.setText(CLEAN)
        self._hold_tool_message(window)
        real = runner.run_editor_buffer
        held_during = []

        def live(source, **kwargs):
            window._run()
            held_during.append(window._statusbar._held)
            return _result()

        monkeypatch.setattr(runner, 'run_editor_buffer', live)
        window._run_now()
        assert held_during == [True]
        assert window._statusbar._held is False
        assert _status(window) == 'Drew a line on XY.'
        monkeypatch.setattr(runner, 'run_editor_buffer', real)
        self._next_clean_run_shows_ok(window)

    def test_a_mid_run_refused_relation_survives_the_deferred_rerun(
            self, window, monkeypatch):
        import kenforma.ui.runner as runner

        _sit_xy(window, LINE_SKETCH)
        placed = place_on_standard('xy')
        entities = overlay_entities(LINE_SKETCH, placed)
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.name == 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        set_link_check(lambda *_a, **_k: LinkCheck(
            linked=False, error=LINK_ERROR))
        window._viewport._snap_start_target = None
        window._viewport._snap_end_target = target
        hits = {'n': 0}

        def live(source, **kwargs):
            hits['n'] += 1
            if hits['n'] == 1:
                _draw_line(window, (0.010, 0.010), target.uv)
            return _result()

        monkeypatch.setattr(runner, 'run_editor_buffer', live)
        window._run_now()
        window._flush_error_panel_after_source_edit()
        assert _status(window) == (
            '✗ Drew a line on XY. — relation not added: ' + LINK_ERROR)

    def test_stale_buffer_then_a_clean_run_shows_ok(
            self, window, monkeypatch):
        import kenforma.ui.runner as runner

        window._editor.setText(CLEAN)
        self._hold_tool_message(window)
        real = runner.run_editor_buffer

        def change_mid_run(source, **kwargs):
            window._editor.setText(source + '\n# mid\n')
            return _result()

        monkeypatch.setattr(runner, 'run_editor_buffer', change_mid_run)
        window._run_now()
        window._stop_error_panel_sync_timer()
        assert window._statusbar._held is False
        monkeypatch.setattr(runner, 'run_editor_buffer', real)
        self._next_clean_run_shows_ok(window)

    def test_runner_raises_then_a_clean_run_shows_ok(
            self, window, monkeypatch):
        import kenforma.ui.runner as runner

        window._editor.setText(CLEAN)
        self._hold_tool_message(window)
        real = runner.run_editor_buffer

        def boom(source, **kwargs):
            window._editor.setText(source + '\n# mid\n')
            raise RuntimeError('kernel exploded')

        monkeypatch.setattr(runner, 'run_editor_buffer', boom)
        window._run_now()
        window._stop_error_panel_sync_timer()
        assert window._statusbar._held is False
        monkeypatch.setattr(runner, 'run_editor_buffer', real)
        self._next_clean_run_shows_ok(window)

    def test_leaving_the_sketch_then_a_clean_run_shows_ok(self, window):
        _sit_xy(window, CLEAN)
        self._hold_tool_message(window)
        # The window fixture stubs the sketch-action refresh, so
        # Exit Sketch stays disabled after sit. Enable it the same
        # way sitting does, then fire the real menu action.
        KenformaMainWindow._refresh_sketch_on_plane_actions(window)
        assert window._sketch_clear_action.isEnabled()
        window._sketch_clear_action.trigger()
        assert window._statusbar._held is False
        assert _status(window) == 'Left the sketch.'
        self._next_clean_run_shows_ok(window)
