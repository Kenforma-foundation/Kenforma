"""
tests/test_ui_sketch_dof_nav.py
===============================
Backlog 9c. Offscreen Qt: cycle order, Shift+Tab, Esc writes nothing,
Remove is one undo step (draw mode on or off), and a fully defined
chip offers no navigation. Window Undo outside sketch edit still
goes to Part history.

No modal menus and no ``exec()`` loops.
"""

from __future__ import annotations

import os
import textwrap

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt

require_editor_qt()

import pytest  # noqa: E402
from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from kenforma.color import ColorRegistry  # noqa: E402
from kenforma.sketch import Sketch, SketchPlane  # noqa: E402
from kenforma.solver import entity_dof  # noqa: E402
from kenforma.ui.editor import KenformaEditor  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sketch_dof import remove_constraint  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay  # noqa: E402
from kenforma.ui.viewport import KenformaViewport  # noqa: E402
from kenforma.units import UnitSystem, execute_kenforma_source, inch, mm  # noqa: E402
from ._ui_window import closing  # noqa: E402


_LIVE = []


def _freeze_automatic_dof_clock(session):
    """#3073: automatic flush must not see real time.

    ``AUTOMATIC_DIAGNOSIS_BUDGET_S`` is 200 ms on the product clock.
    A loaded runner can spend more than that in ``entity_dof``; the
    chip then stays ``DOF pending`` for good. A frozen clock lets
    diagnosis finish. The product budget is unchanged.
    """
    session._clock = lambda: 0.0
    return session


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _editor(text: str) -> KenformaEditor:
    editor = KenformaEditor()
    editor.setText(text)
    _LIVE.append(editor)
    return editor


def _free_line_session():
    sketch = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )
    start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
    end = sketch.point(2.0 * inch, 1.0 * inch, name='B')
    line = sketch.line(start, end, name='L1')
    report = entity_dof(sketch)
    viewport = KenformaViewport()
    session = viewport._dof
    session.bind_sketch(sketch)
    assert session.accept_report(report, session.generation) is True
    return viewport, session, sketch, (start, end, line)


def _tab_event(forward: bool):
    key = Qt.Key.Key_Tab if forward else Qt.Key.Key_Backtab
    modifiers = (
        Qt.KeyboardModifier.NoModifier if forward
        else Qt.KeyboardModifier.ShiftModifier)
    return QKeyEvent(QEvent.Type.KeyPress, key, modifiers)


def _conflicting_source(filename: str = '<unsaved>') -> tuple[str, object]:
    source = textwrap.dedent('''
        from kenforma.units import UnitSystem, mm
        from kenforma.part import Part
        part = Part(name='c', units=UnitSystem('mm', 'degree'))
        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(11 * mm, 0 * mm, name='B')
            line = sk.line(a, b, name='L')
            sk.constrain(sk.length(line) == 10 * mm)
            sk.constrain(sk.length(line) == 12 * mm)
            return sk
        profile()
    ''').strip() + '\n'
    namespace = execute_kenforma_source(source, filename=filename)
    sketch = namespace['part'].get_feature('profile').params['sketch']
    return source, sketch


def test_cycle_order_follows_entity_dof(qapp):
    viewport, session, _sketch, _ents = _free_line_session()
    try:
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'A'
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'B'
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'L1'
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'A'
    finally:
        viewport.close()


def test_shift_tab_cycles_backward(qapp, monkeypatch):
    viewport, session, _sketch, _ents = _free_line_session()
    gl = QWidget()
    viewport._gl_widget = gl
    monkeypatch.setattr(
        'kenforma.ui.viewport_keys.dof_tab_allowed',
        lambda _viewport, _focus: True)
    try:
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'A'
        viewport._dof_tab_cycling = True
        assert viewport.eventFilter(gl, _tab_event(False)) is True
        assert session.highlight_name() == 'L1'
        assert viewport.eventFilter(gl, _tab_event(True)) is True
        assert session.highlight_name() == 'A'
    finally:
        viewport.close()
        gl.deleteLater()


def test_esc_writes_nothing_and_keeps_undo_depth(qapp):
    source = (
        'from kenforma.part import Part\n'
        'part = Part(name="p")\n'
    )
    window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._enter_sketch_select()
        sketch = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('inch', 'degree'),
            registry=ColorRegistry(),
        )
        start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
        end = sketch.point(2.0 * inch, 1.0 * inch, name='B')
        sketch.line(start, end, name='L1')
        session = window._viewport._dof
        session.bind_sketch(sketch)
        assert session.accept_report(
            entity_dof(sketch), session.generation) is True
        window._viewport._on_dof_chip_click()
        assert session.highlight_id is not None
        before = window._editor.text()
        undo_before = window._editor.isUndoAvailable()
        assert window._cancel_sketch_on_plane() is True
        assert window._editor.text() == before
        assert window._editor.isUndoAvailable() is undo_before
        assert session.highlight_id is None
        assert session.list_open is False
    finally:
        closing(window, destroy=True)


def test_fully_defined_chip_offers_no_navigation(qapp):
    sketch = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )
    start = sketch.point(0.0 * inch, 0.0 * inch, name='A')
    end = sketch.point(1.0 * inch, 0.0 * inch, name='B')
    sketch.line(start, end, name='L1')
    sketch.constrain(sketch.fixed_point(start), sketch.fixed_point(end))
    viewport = KenformaViewport()
    gl = QWidget()
    viewport._gl_widget = gl
    try:
        session = _freeze_automatic_dof_clock(viewport._dof)
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Fully constrained'
        assert session.tab_should_cycle() is False
        viewport._on_dof_chip_click()
        assert session.highlight_id is None
        assert viewport._dof_tab_cycling is False
        from kenforma.ui.viewport_keys import dof_tab_allowed
        gl.setFocus()
        # Armed or not, a fully defined report does not consume Tab.
        viewport._dof_tab_cycling = True
        assert session.tab_should_cycle() is False
        assert viewport.eventFilter(gl, _tab_event(True)) is False
    finally:
        viewport.close()
        gl.deleteLater()


def test_redundant_chip_click_selects_the_overlay_dimension(qapp):
    """F2. Viewport chip click applies ``set_selected_overlay_lines``."""
    from kenforma.ui.sketch_dimension import dimension_boxes

    source = textwrap.dedent('''
        from kenforma.units import UnitSystem, mm
        from kenforma.part import Part
        part = Part(name='c', units=UnitSystem('mm', 'degree'))
        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(50 * mm, 0 * mm, name='B')
            line = sk.line(a, b, name='L')
            sk.constrain(sk.fixed_point(a), sk.horizontal(line))
            sk.constrain(sk.length(line) == 50 * mm)
            sk.constrain(sk.length(line) == 50 * mm)
            return sk
        profile()
    ''').strip() + '\n'
    namespace = execute_kenforma_source(source, filename='redund.kenforma')
    sketch = namespace['part'].get_feature('profile').params['sketch']
    extra = dimension_boxes(sketch)[-1]
    viewport = KenformaViewport()
    seen = []
    real = viewport.set_selected_overlay_lines

    def wrapped(lines):
        seen.append(tuple(lines))
        return real(lines)

    viewport.set_selected_overlay_lines = wrapped
    try:
        session = _freeze_automatic_dof_clock(viewport._dof)
        session.select_sketch(sketch)
        session.flush()
        assert session.chip_text() == 'Over-defined'
        assert session.chip_secondary() == '1 redundant'
        viewport._on_dof_chip_click()
        assert session.selected_dimension is not None
        assert session.selected_dimension.key == f'dim@{extra.index}'
        assert seen
        assert seen[-1][0].key == f'dim@{extra.index}'
    finally:
        viewport.close()


def test_redundant_chip_esc_clears_selected_overlay_lines(qapp):
    """QA B1. Chip click then Esc leaves no selected overlay lines."""
    source = textwrap.dedent('''
        from kenforma.units import UnitSystem, mm
        from kenforma.part import Part
        part = Part(name='c', units=UnitSystem('mm', 'degree'))
        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(50 * mm, 0 * mm, name='B')
            line = sk.line(a, b, name='L')
            sk.constrain(sk.fixed_point(a), sk.horizontal(line))
            sk.constrain(sk.length(line) == 50 * mm)
            sk.constrain(sk.length(line) == 50 * mm)
            return sk
        profile()
    ''').strip() + '\n'
    namespace = execute_kenforma_source(source, filename='redund.kenforma')
    sketch = namespace['part'].get_feature('profile').params['sketch']
    window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._enter_sketch_select()
        session = _freeze_automatic_dof_clock(window._viewport._dof)
        session.select_sketch(sketch)
        session.flush()
        window._viewport._on_dof_chip_click()
        assert window._viewport.selected_overlay_lines
        assert window._cancel_sketch_on_plane() is True
        assert window._viewport.selected_overlay_lines == ()
    finally:
        closing(window, destroy=True)


def test_remove_is_one_undo_step(qapp):
    source, sketch = _conflicting_source('<unsaved>')
    report = entity_dof(sketch)
    finding = next(
        row for row in report.findings if row.code == 'conflicting')
    editor = _editor(source)
    before = editor.text()
    assert editor.isUndoAvailable() is False
    edit = remove_constraint(
        before, finding, filename='<unsaved>',
        placed=place_on_standard('xy'), sketch=sketch)
    assert edit.edits
    refused = editor.replace_spans(
        list(edit.edits), label=edit.summary)
    assert refused is None
    assert editor.text() != before
    assert editor.isUndoAvailable() is True
    editor.undo()
    assert editor.text() == before


def test_window_remove_is_one_undo_step_and_no_menu(qapp):
    source, sketch = _conflicting_source('<unsaved>')
    report = entity_dof(sketch)
    finding = next(
        row for row in report.findings if row.code == 'conflicting')
    window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._run_now = lambda: None
        session = window._viewport._dof
        session.bind_sketch(sketch)
        assert session.accept_report(report, session.generation) is True
        session.click_chip(source)
        assert session.list_open is True
        before = window._editor.text()
        assert window._editor.isUndoAvailable() is False
        window._on_dof_remove(finding)
        assert window._editor.text() != before
        assert window._editor.isUndoAvailable() is True
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_dof_remove_counts_one_sketch_undo_step(qapp):
    source, sketch = _conflicting_source('<unsaved>')
    report = entity_dof(sketch)
    finding = next(
        row for row in report.findings if row.code == 'conflicting')
    window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._viewport.set_sketch_draw_mode(True)
        window._reset_sketch_history_depths()
        window._run_now = lambda: None
        session = window._viewport._dof
        session.bind_sketch(sketch)
        assert session.accept_report(report, session.generation) is True
        session.click_chip(source)
        assert window._viewport.sketch_draw_mode is True
        before = window._editor.text()
        window._on_dof_remove(finding)
        after = window._editor.text()
        assert after != before
        assert after.count('sk.length(line)') == 1
        window._undo()
        assert window._editor.text() == before
        window._redo()
        assert window._editor.text() == after
    finally:
        closing(window, destroy=True)


def test_window_undo_restores_remove_with_draw_mode_off(qapp):
    """#2936: window Undo follows the sketch stack, not draw mode."""
    source, sketch = _conflicting_source('<unsaved>')
    report = entity_dof(sketch)
    finding = next(
        row for row in report.findings if row.code == 'conflicting')
    window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._viewport.set_sketch_draw_mode(False)
        window._reset_sketch_history_depths()
        window._run_now = lambda: None
        part_calls = []

        class _Part:
            can_undo = True
            can_redo = True

            def undo(self):
                part_calls.append('undo')

            def redo(self):
                part_calls.append('redo')

        window._last_part = _Part()
        session = window._viewport._dof
        session.bind_sketch(sketch)
        assert session.accept_report(report, session.generation) is True
        session.click_chip(source)
        assert window._viewport.sketch_draw_mode is False
        assert window._viewport.sketch_plane is not None
        before = window._editor.text()
        window._on_dof_remove(finding)
        after = window._editor.text()
        assert after != before
        assert after.count('sk.length(line)') == 1
        assert 'sk.constrain(sk.length(line) == 12 * mm)' not in after
        window._undo()
        assert window._editor.text() == before
        window._redo()
        assert window._editor.text() == after
        assert part_calls == []
    finally:
        closing(window, destroy=True)


def test_window_undo_outside_sketch_edit_goes_to_part_history(qapp):
    """Window Undo with no sitting sketch still pops Part history."""
    window = KenformaMainWindow()
    try:
        window._editor.setText(
            'from kenforma.part import Part\n'
            'part = Part(name="p")\n'
        )
        assert window._viewport.sketch_plane is None
        assert window._viewport.sketch_draw_mode is False
        part_calls = []

        class _Part:
            can_undo = True
            can_redo = False

            def undo(self):
                part_calls.append('undo')

            def redo(self):
                part_calls.append('redo')

        window._last_part = _Part()
        window._reload_program_part = lambda _part: None
        window._reload_named_faces = lambda _part: None
        window._reload_feature_dag = lambda _part: None
        window._undo()
        assert part_calls == ['undo']
        assert 'sk.constrain' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_esc_closes_conflict_list_without_writing(qapp):
    source, sketch = _conflicting_source('<unsaved>')
    report = entity_dof(sketch)
    window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._enter_sketch_select()
        session = window._viewport._dof
        session.bind_sketch(sketch)
        assert session.accept_report(report, session.generation) is True
        session.click_chip(source)
        assert session.list_open is True
        before = window._editor.text()
        undo_before = window._editor.isUndoAvailable()
        assert window._cancel_sketch_on_plane() is True
        assert session.list_open is False
        assert window._editor.text() == before
        assert window._editor.isUndoAvailable() is undo_before
        assert window._statusbar._msg_label.text() == 'Closed the conflict list.'
    finally:
        closing(window, destroy=True)


class _JumpCam:
    def __init__(self):
        self.azimuth = 0.0
        self.elevation = 90.0
        self.distance = 0.5
        self.target = [0.025, 0.012, 0.0]
        self.fov = 45.0

    def position(self):
        return [self.target[0], self.target[1], self.target[2] + self.distance]


def _pose(cam):
    return (cam.distance, tuple(cam.target), cam.azimuth, cam.elevation)


def _wire_jump_camera(viewport):
    gl = QWidget()
    gl.resize(800, 600)
    gl._camera = _JumpCam()
    gl.fit_scene_calls = 0
    gl.fit_bounds_calls = 0

    def fit_scene():
        gl.fit_scene_calls += 1
        return True

    def fit_bounds(*_args):
        gl.fit_bounds_calls += 1
        return False

    gl.fit_scene = fit_scene
    gl.fit_bounds = fit_bounds
    viewport._gl_widget = gl
    viewport.set_sketch_plane(place_on_standard('xy'))
    return gl


def test_tab_through_a_fitting_sketch_leaves_the_camera(qapp):
    viewport, session, _sketch, _ents = _free_line_session()
    gl = _wire_jump_camera(viewport)
    try:
        before = _pose(gl._camera)
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'A'
        assert _pose(gl._camera) == before
        viewport._cycle_dof(forward=True)
        assert session.highlight_name() == 'B'
        assert _pose(gl._camera) == before
        viewport._cycle_dof(forward=True)
        assert session.highlight_name() == 'L1'
        assert _pose(gl._camera) == before
    finally:
        viewport.close()
        gl.deleteLater()


def test_off_screen_entity_pans_with_zoom_unchanged(qapp, monkeypatch):
    viewport, session, _sketch, _ents = _free_line_session()
    gl = _wire_jump_camera(viewport)
    viewport._on_dof_chip_click()
    assert session.highlight_name() == 'A'
    distance = gl._camera.distance
    target = tuple(gl._camera.target)

    def off_screen(*_args, **_kwargs):
        return (-80.0, 10.0, -20.0, 40.0)

    monkeypatch.setattr(
        'kenforma.ui.box_select.project_aabb', off_screen)
    try:
        viewport._cycle_dof(forward=True)
        assert session.highlight_name() == 'B'
        assert gl._camera.distance == distance
        assert tuple(gl._camera.target) != target
        assert gl.fit_scene_calls == 0
    finally:
        viewport.close()
        gl.deleteLater()


def test_jump_to_a_point_does_not_zoom_in(qapp):
    viewport, session, _sketch, _ents = _free_line_session()
    gl = _wire_jump_camera(viewport)
    distance = gl._camera.distance
    try:
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'A'
        assert gl._camera.distance >= distance
        assert gl.fit_scene_calls == 0
    finally:
        viewport.close()
        gl.deleteLater()


def test_dof_delivery_with_a_highlight_does_not_refit(qapp):
    viewport, session, _sketch, _ents = _free_line_session()
    gl = _wire_jump_camera(viewport)
    frames = []
    real = viewport._frame_dof_entity

    def counting():
        frames.append('frame')
        return real()

    viewport._frame_dof_entity = counting
    try:
        viewport._on_dof_chip_click()
        assert frames == ['frame']
        before = _pose(gl._camera)
        viewport._deliver_dof()
        assert frames == ['frame']
        assert _pose(gl._camera) == before
    finally:
        viewport.close()
        gl.deleteLater()


def test_failed_frame_does_not_fit_scene(qapp, monkeypatch):
    viewport, session, _sketch, _ents = _free_line_session()
    gl = _wire_jump_camera(viewport)

    def boom(*_args, **_kwargs):
        return None

    monkeypatch.setattr(
        'kenforma.ui.sketch_dof.reveal_entity_camera', boom)
    try:
        viewport._on_dof_chip_click()
        assert session.highlight_name() == 'A'
        assert gl.fit_scene_calls == 0
        assert gl.fit_bounds_calls == 0
    finally:
        viewport.close()
        gl.deleteLater()


def test_press_on_a_former_remove_plate_after_esc_writes_nothing(qapp):
    from PyQt6.QtCore import QPointF, QRect
    from PyQt6.QtGui import QMouseEvent

    source, sketch = _conflicting_source('<unsaved>')
    report = entity_dof(sketch)
    viewport = KenformaViewport()
    gl = QWidget()
    overlay = QWidget(gl)
    overlay.setGeometry(0, 0, 240, 120)
    plate = QRect(20, 40, 64, 24)
    overlay._dof_remove_rects = [(QRect(plate), 0)]
    overlay.dof_remove_hit = lambda point: (
        0 if plate.contains(point) else None)
    overlay.clear_dof_remove_rects = (
        lambda: overlay._dof_remove_rects.clear())
    gl._overlay = overlay
    viewport._gl_widget = gl
    calls = []
    viewport._dof_remove_callback = lambda finding: calls.append(finding)
    session = viewport._dof
    session.bind_sketch(sketch)
    assert session.accept_report(report, session.generation) is True
    session.click_chip(source)
    assert session.list_open is True
    try:
        assert viewport.clear_dof_highlight() is True
        assert session.list_open is False
        point = QPointF(30.0, 50.0)
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            point,
            QPointF(gl.mapToGlobal(point.toPoint())),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert viewport.eventFilter(gl, event) is False
        assert calls == []
        assert viewport._request_dof_remove(0) is None
        assert calls == []
    finally:
        viewport.close()
        gl.deleteLater()


def test_remove_plates_are_at_least_24_tall(qapp):
    from kenforma.part import Material, Part
    from kenforma.ui.sketch_dof import DofSession
    from kenforma.units import degree

    source, sketch = _conflicting_source('<unsaved>')
    part = Part(
        units=UnitSystem(length='mm', angle=degree),
        name='busy',
        material=Material.aluminum(),
    )
    part._features = []
    session = DofSession()
    session.bind_sketch(sketch)
    assert session.accept_report(
        entity_dof(sketch), session.generation) is True
    session.click_chip(source)
    assert session.list_open is True
    overlay = SketchOverlay()
    overlay._dof_session = session
    overlay.resize(480, 360)

    class _Cam:
        def __init__(self):
            import numpy as np
            self._pos = np.array([0.0, 0.0, 0.4], dtype=np.float64)
            self.target = np.array([0.02, 0.01, 0.0], dtype=np.float64)
            self.fov = 45.0
            self.distance = 0.4

        def position(self):
            return self._pos

    overlay.set_camera(_Cam())
    overlay.load_part(part)
    from PyQt6.QtGui import QPixmap
    pixmap = QPixmap(overlay.size())
    pixmap.fill()
    overlay.render(pixmap)
    rects = overlay.dof_remove_rects
    assert rects
    for rect, _index in rects:
        assert rect.height() >= 24
    overlay.deleteLater()


def _mixed_horizontal_source():
    source = textwrap.dedent('''
        from kenforma.units import UnitSystem, mm
        from kenforma.part import Part
        part = Part(name='c', units=UnitSystem('mm', 'degree'))
        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            start = sk.point(0 * mm, 0 * mm, name='A')
            end = sk.point(10 * mm, 0 * mm, name='B')
            line = sk.line(start, end, name='L')
            sk.constrain(sk.fixed_point(start), sk.fixed_point(end))
            sk.constrain(sk.horizontal(line))
            sk.constrain(sk.length(line) == 10 * mm)
            return sk
        profile()
    ''').strip() + '\n'
    namespace = execute_kenforma_source(source, filename='<unsaved>')
    sketch = namespace['part'].get_feature('profile').params['sketch']
    return source, sketch


def _mixed_pad(depth: float):
    from kenforma.part import Material, Part
    from kenforma.units import degree

    part = Part(
        name='p',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        start = sk.point(0 * mm, 0 * mm, name='A')
        end = sk.point(10 * mm, 0 * mm, name='B')
        line = sk.line(start, end, name='L')
        sk.constrain(sk.fixed_point(start), sk.fixed_point(end))
        sk.constrain(sk.horizontal(line))
        sk.constrain(sk.length(line) == 10 * mm)
        return sk

    part.extrude(profile, depth=depth * mm, name='Body')
    return part


def _overlay_camera():
    class _Cam:
        def __init__(self):
            import numpy as np
            self._pos = np.array([0.0, 0.0, 0.4], dtype=np.float64)
            self.target = np.array([0.02, 0.01, 0.0], dtype=np.float64)
            self.fov = 45.0
            self.distance = 0.4

        def position(self):
            return self._pos

    return _Cam()


def test_conflict_row_hit_rects_reach_click_conflict_row(qapp):
    """QA A1: overlay records row plates; eventFilter selects the row."""
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QMouseEvent, QPixmap
    from kenforma.part import Material, Part
    from kenforma.units import degree

    source, sketch = _mixed_horizontal_source()
    part = Part(
        units=UnitSystem(length='mm', angle=degree),
        name='busy',
        material=Material.aluminum(),
    )
    part._features = []
    viewport = KenformaViewport()
    gl = QWidget()
    overlay = SketchOverlay(gl)
    overlay.setGeometry(0, 0, 480, 360)
    gl.resize(480, 360)
    gl._overlay = overlay
    viewport._gl_widget = gl
    session = viewport._dof
    session.bind_sketch(sketch)
    assert session.accept_report(
        entity_dof(sketch), session.generation) is True
    session.click_chip(source)
    assert session.list_open is True
    rows = session.conflict_rows()
    assert len(rows) == 2
    overlay._dof_session = session
    overlay.set_camera(_overlay_camera())
    overlay.load_part(part)
    pixmap = QPixmap(overlay.size())
    pixmap.fill()
    overlay.render(pixmap)
    row_rects = overlay.dof_row_rects()
    assert len(row_rects) == 2
    for rect, index in row_rects:
        assert overlay.dof_row_hit(rect.center()) == index
    for rect, _index in overlay.dof_remove_rects:
        assert overlay.dof_row_hit(rect.center()) is None
    clicked = []
    real = session.click_conflict_row

    def wrapped(index):
        clicked.append(index)
        return real(index)

    session.click_conflict_row = wrapped
    try:
        first = row_rects[0][0].center()
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(first),
            QPointF(gl.mapToGlobal(first)),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert viewport.eventFilter(gl, event) is True
        assert clicked == [0]
        assert session.highlight_name() == 'L'
        second = row_rects[1][0].center()
        event = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(second),
            QPointF(gl.mapToGlobal(second)),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert viewport.eventFilter(gl, event) is True
        assert clicked == [0, 1]
        selected = session.selected_dimension
        assert selected is not None
        assert getattr(selected, 'label', '').startswith('length(L)')
    finally:
        viewport.close()
        gl.deleteLater()


def test_mixed_sketch_auto_rerun_keeps_edit_diverged(qapp):
    """QA D1: late _deliver_dof after a re-run must not steal the bar."""
    from types import SimpleNamespace

    from kenforma.ui.edit_debug import notice, report_rebuild, snapshot_tree
    from kenforma.ui.sketch_dof import sitting_sketch

    part10 = _mixed_pad(10.0)
    part20 = _mixed_pad(20.0)
    report, _ = report_rebuild(snapshot_tree(part10), part20)
    expected = notice(report)
    assert expected is not None
    assert expected.startswith('Edit diverged')

    def part_run(part):
        return SimpleNamespace(part=part, assembly=None, success=True)

    window = KenformaMainWindow()
    try:
        # #2868 / #3073: freeze the session clock so the 200 ms auto
        # budget cannot starve under hardware-quick xdist. Product
        # AUTOMATIC_DIAGNOSIS_BUDGET_S stays 0.200.
        _freeze_automatic_dof_clock(window._viewport._dof)
        placed = place_on_standard('xy')
        window._viewport.set_sketch_plane(placed)
        assert sitting_sketch(part10, placed) is not None
        window._viewport._part = part10
        window._viewport._note_dof_load()
        window._report_edit_debug(part_run(part10))
        window._viewport._dof.flush()
        assert window._viewport._dof.status_line == 'horizontal(L): redundant'
        window._viewport._part = part20
        window._viewport._note_dof_load()
        window._report_edit_debug(part_run(part20))
        assert window._statusbar._msg_label.text() == expected
        window._viewport._deliver_dof()
        assert window._statusbar._msg_label.text() == expected
        assert window._viewport._dof.status_line == 'horizontal(L): redundant'
    finally:
        closing(window, destroy=True)


def test_publish_dof_chrome_holds_edit_diverged_and_run_notice(qapp):
    """QA A1: _publish_dof_chrome must not overwrite a run notice.

    Negative control: delete the ``is_mixed_warning_line`` /
    ``mixed_warning_may_replace`` hold-back in
    ``KenformaViewport._publish_dof_chrome`` (the ``pass`` branch).
    Then this test fails: both an ``Edit diverged …`` line and a
    run notice become ``horizontal(L): redundant``. The session
    guard is a different pin
    (``test_mixed_warning_yields_to_edit_diverged``).
    """
    diverged = (
        'Edit diverged at profile (sketch) changed. 1 feature changed.')
    run_notice = '5 features'
    warning = 'horizontal(L): redundant'
    from kenforma.ui.sketch_relations import overconstrained_status
    published = overconstrained_status()
    window = KenformaMainWindow()
    try:
        viewport = window._viewport
        for notice in (diverged, run_notice):
            window._statusbar.show_message(notice)
            viewport._dof._status_line = warning
            viewport._dof._list_open = False
            viewport._dof_status_sent = None
            viewport._publish_dof_chrome()
            assert window._statusbar._msg_label.text() == notice
            assert viewport._dof_status_sent is None
        window._statusbar.show_message(diverged)
        viewport._dof._status_line = warning
        viewport._dof._list_open = True
        viewport._dof_status_sent = None
        viewport._publish_dof_chrome()
        assert window._statusbar._msg_label.text() == published
    finally:
        closing(window, destroy=True)


def test_leftover_dof_and_edit_diverged_hold_not_created_status(qapp):
    """#3581: a failed create-dimension keeps the bar after sit/run.

    Negative control: restore the leftover-DOF publish that ignored
    ``_dof_progress_may_replace``. Then this test fails: ``4 DOF
    left`` clears the ✗, and ``_report_edit_debug`` posts
    ``Edit diverged at profile … hash moved``.
    """
    from types import SimpleNamespace

    from kenforma.ui.sketch_typed_dimension import CREATE_DIMENSION_PARSE_ERROR

    expected = f'✗ {CREATE_DIMENSION_PARSE_ERROR}'
    expected_plain = '✗ Create dimension: not created (invalid number).'
    assert expected == expected_plain

    def part_run(part):
        return SimpleNamespace(part=part, assembly=None, success=True)

    window = KenformaMainWindow()
    try:
        window._statusbar.show_error(CREATE_DIMENSION_PARSE_ERROR)
        assert window._statusbar._msg_label.text() == expected
        viewport = window._viewport
        viewport._dof._status_line = '4 DOF left'
        viewport._dof._list_open = False
        viewport._dof_status_sent = None
        viewport._publish_dof_chrome()
        assert window._statusbar._msg_label.text() == expected
        window._report_edit_debug(part_run(_mixed_pad(10.0)))
        window._report_edit_debug(part_run(_mixed_pad(20.0)))
        assert window._statusbar._msg_label.text() == expected
        assert 'Edit diverged' not in window._statusbar._msg_label.text()
    finally:
        closing(window, destroy=True)


def test_dof_jump_on_a_drifted_file_selects_the_named_wall(qapp):
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from tests.test_ui_sketch_corner import DRIFTED, _xy

    entities = overlay_entities(DRIFTED, _xy())
    assert not hasattr(entities, 'message')
    ab = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name == 'L3')
    da = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name == 'L4')
    assert ab.kernel_name == 'L0'
    assert da.kernel_name == 'L3'
    viewport = KenformaViewport()
    try:
        viewport.set_overlay_lines(entities)
        viewport._select_overlay_named('L3')
        selected = viewport.selected_overlay_lines
        assert selected == (da,)
        assert ab not in selected
    finally:
        viewport.close()


def test_dof_jump_on_unnamed_drifted_line_selects_and_paints_only_that_line(qapp):
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from kenforma.ui.sketch_entity_feedback import entity_match_names
    from tests.test_ui_sketch_corner import DRIFTED, _xy

    entities = overlay_entities(DRIFTED, _xy())
    assert not hasattr(entities, 'message')
    bd = next(
        item for item in entities
        if isinstance(item, OverlayLine) and not item.write_name)
    da = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name == 'L4')
    ab = next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.write_name == 'L3')
    assert bd.kernel_name == 'L4'
    assert da.kernel_name == 'L3'
    assert ab.kernel_name == 'L0'
    sketch = execute_kenforma_source(DRIFTED)['profile']()
    live = sketch._lines['L4']
    viewport = KenformaViewport()
    overlay = SketchOverlay()
    try:
        class _GL:
            pass

        gl = _GL()
        gl._overlay = overlay
        viewport._gl_widget = gl
        viewport.set_overlay_lines(entities)
        overlay.set_committed_entities(entities)
        viewport._dof.bind_sketch(sketch)
        viewport._dof._highlight_id = live.id
        assert viewport._dof.highlight_name() == 'L4'
        viewport._sync_dof_highlight()
        selected = viewport.selected_overlay_lines
        assert selected == (bd,)
        assert da not in selected
        assert ab not in selected
        painted = overlay._selected_names
        lit = [
            item for item in entities
            if isinstance(item, OverlayLine)
            and entity_match_names(item) & painted
        ]
        assert lit == [bd]
        assert da not in lit
        assert 'L4' not in painted
    finally:
        viewport.close()
        overlay.deleteLater()
