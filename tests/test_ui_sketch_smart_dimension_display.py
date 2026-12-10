"""
Smart Dimension check 8, on a display.

Five S2a kinds, three zoom levels, one text size in pixels. Reference
dimensions at 3:1 contrast are K4 and are not drawn here.
"""

from __future__ import annotations

import pytest

pytest.importorskip('PyQt6')

from ._qt import require_qt
from ._qt import release_current_gl_context_after_test  # noqa: F401

require_qt()

from PyQt6.QtGui import QImage                              # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.sketch import Sketch                          # noqa: E402
from kenforma.ui.sketch_dimension import TEXT_CAP_PX        # noqa: E402
from kenforma.ui.sketch_preview import SketchPreviewWidget  # noqa: E402
from kenforma.units import UnitSystem, degree, inch         # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _five_kinds() -> Sketch:
    sk = Sketch('s', UnitSystem('inch', 'degree'))
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(2.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(3.0 * inch, 1.0 * inch, name='D')
    horizontal = sk.line(a, b, name='H')
    vertical = sk.line(a, c, name='V')
    diagonal = sk.line(b, d, name='D1')
    circle = sk.circle(a, 0.4 * inch, name='C1')
    sk.constrain(
        sk.length(horizontal) == 2.0 * inch,
        sk.distance(c, d) == 3.0 * inch,
        sk.angle(horizontal, vertical) == 90.0 * degree,
        sk.angle(diagonal) == 20.0 * degree,
        sk.radius(circle) == 0.4 * inch,
    )
    return sk


def test_dimension_text_stays_eleven_pixels_at_three_zooms(qapp):
    widget = SketchPreviewWidget()
    widget.resize(800, 600)
    sketch = _five_kinds()
    widget.load_sketch(sketch, 's')
    kinds = sorted(box.kind for box in widget._dimensions)
    assert kinds == ['angle', 'angle', 'distance', 'length', 'radius']
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    for scale in (200.0, 1000.0, 4000.0):
        widget._scale = scale
        image.fill(0)
        widget.render(image)
        assert widget._dimension_text_px == TEXT_CAP_PX
        assert widget._dimension_arrow_px == 9.0
        assert widget._dimension_arrow_aspect == 3.0


class _Camera:
    """OrbitCamera surface the overlay projects with."""

    def __init__(self):
        import numpy as np
        self._pos = np.array([0.025, -0.12, 0.18], dtype=np.float64)
        self.target = np.array([0.025, 0.0, 0.0], dtype=np.float64)
        self.fov = 35.0
        self.distance = 0.22

    def position(self):
        return self._pos


def _mm_session():
    from kenforma.sketch import Sketch
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_smart_dimension import SmartDimensionSession
    from kenforma.units import UnitSystem, mm

    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B)\n'
        '    return sk\n'
    )
    sketch = Sketch('plate', UnitSystem('mm', 'degree'))
    start = sketch.point(0.0 * mm, 20.0 * mm, name='A')
    end = sketch.point(50.0 * mm, 20.0 * mm, name='B')
    drawn = sketch.line(start, end, name='L1')
    sketch.constrain(sketch.fixed_point(start), sketch.horizontal(drawn))
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.02), (0.05, 0.02))
    session = SmartDimensionSession(source, place_on_standard('xy'), sketch)
    return session, line


def _overlay(qapp):
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_overlay import SketchOverlay

    widget = SketchOverlay()
    widget.resize(800, 600)
    widget.set_camera(_Camera())
    widget.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
    return widget


def _rendered(widget):
    image = QImage(widget.size(), QImage.Format.Format_ARGB32)
    image.fill(0xFF11111B)
    widget.render(image)
    return image


def _peach(color) -> bool:
    """Placed peach, including the 60% hover stroke blended on the viewport."""
    return (color.red() > 120 and color.green() > 100
            and color.green() + 40 > color.red()
            and color.red() > color.blue() + 15)


def _peach_count(image, skip=None) -> int:
    total = 0
    for y in range(image.height()):
        for x in range(image.width()):
            if skip is not None and skip[0] <= x < skip[2] and skip[1] <= y < skip[3]:
                continue
            if _peach(image.pixelColor(x, y)):
                total += 1
    return total


def test_placement_preview_is_painted(qapp):
    """Hover, placing with the badge, and a value change, on the overlay."""
    from kenforma.ui.sketch_dimension_infer import HoverChoice, HoverHit

    session, line = _mm_session()
    overlay = _overlay(qapp)
    pointer = (48, 40)
    badge = (40, 30, 90, 80)

    session.start()
    session.pointer_px = pointer
    session.move(
        HoverChoice(hit=HoverHit('L1', 'line', 1.0, line), badge='↔'),
        (0.025, 0.024))
    hover_preview = session.preview_state()
    overlay.set_dimension_preview(hover_preview)
    hover = _rendered(overlay)
    assert session.state == 'hover'
    assert session.picks == []
    assert hover_preview.intent.kind == 'length'
    assert hover_preview.label == '50.00'
    assert hover_preview.anchor_uv == (0.025, 0.024)
    assert _peach_count(hover, skip=badge) > 40
    assert _peach_count(hover) > _peach_count(hover, skip=badge)
    session.move(
        HoverChoice(hit=HoverHit('L1', 'line', 1.0, line), badge='↔'),
        (0.025, 0.040))
    shifted = session.preview_state()
    overlay.set_dimension_preview(shifted)
    moved = _rendered(overlay)
    assert shifted.anchor_uv == (0.025, 0.040)
    assert _peach_count(moved, skip=badge) > 40
    assert _peach_count(moved) != _peach_count(hover)

    session.start([line])
    session.pointer_px = pointer
    session.move(HoverChoice(badge='↔'), (0.025, 0.045))
    assert session.state == 'placing'
    overlay.set_dimension_preview(session.preview_state())
    placing = _rendered(overlay)
    placing_ink = _peach_count(placing, skip=badge)
    assert placing_ink > 40
    assert _peach_count(placing) > placing_ink

    session.press(HoverChoice(), (0.025, 0.045))
    assert session.value_text == '50.00'
    before = session.geometry['points']['B'][0]
    session.set_value('70')
    assert session.value_text == '70'
    assert session.geometry['points']['B'][0] > before + 0.01
    preview = session.preview_state()
    assert preview.sketch is session._sketch
    overlay.set_dimension_preview(preview)
    point_b = session._sketch._points['B']
    solved_xy = overlay._solved_xy(session._sketch, point_b)
    assert abs(solved_xy[0] - session.geometry['points']['B'][0]) < 1e-9
    assert solved_xy[0] > point_b.x + 0.01
    solved = _rendered(overlay)
    solved_ink = _peach_count(solved, skip=badge)
    assert solved_ink > placing_ink * 1.15
    overlay.deleteLater()


@pytest.mark.xdist_group('real_display_focus')
def test_value_box_opens_selected_and_anchored(qapp):
    """Typing replaces 50.00. The box sits on the placement point."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QWidget

    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_dimension_infer import HoverChoice

    session, line = _mm_session()
    session.start([line])
    session.press(HoverChoice(), (0.025, 0.045))
    assert session.value_text == '50.00'

    class Bar:
        def show_message(self, _text):
            return None

    host = QWidget()
    host.resize(400, 240)
    viewport = QWidget(host)
    viewport.setGeometry(0, 0, 400, 240)
    host._viewport = viewport
    host._smart_session = session
    host._dimension_anchor = (180, 90)
    host._statusbar = Bar()
    host._push_dimension_preview = lambda: None
    host._sync_dimension_box = (
        KenformaMainWindow._sync_dimension_box.__get__(host))
    host._ensure_dimension_box = (
        KenformaMainWindow._ensure_dimension_box.__get__(host))
    host._on_dimension_text = (
        KenformaMainWindow._on_dimension_text.__get__(host))
    host._show_dimension_field = (
        KenformaMainWindow._show_dimension_field.__get__(host))
    host._arm_dimension_resolve = (
        KenformaMainWindow._arm_dimension_resolve.__get__(host))
    host._stop_dimension_resolve = (
        KenformaMainWindow._stop_dimension_resolve.__get__(host))
    host._dimension_resolve_timer = (
        KenformaMainWindow._dimension_resolve_timer.__get__(host))
    host._flush_dimension_resolve = (
        KenformaMainWindow._flush_dimension_resolve.__get__(host))
    host._note_dimension_anchor_from_preview = (
        KenformaMainWindow._note_dimension_anchor_from_preview.__get__(host))
    host.show()
    QApplication.processEvents()
    host._sync_dimension_box()
    QApplication.processEvents()
    box = host._dimension_value
    assert box.text() == '50.00'
    assert box.selectedText() == '50.00'
    assert (box.x(), box.y()) == (180, 90)
    assert (box.x(), box.y()) != (12, 8)
    QTest.keyClicks(box, '30')
    QApplication.processEvents()
    assert box.text() == '30'
    host._sync_dimension_box()
    QApplication.processEvents()
    assert box.selectedText() != '30'
    QTest.keyClick(box, Qt.Key.Key_1)
    QApplication.processEvents()
    assert box.text() == '301'

    viewport.setGeometry(0, 0, 200, 100)
    host._dimension_anchor = (190, 90)
    host._sync_dimension_box()
    assert box.x() == 40
    assert box.y() == 76
    assert box.x() + box.width() <= 200
    assert box.y() + box.height() <= 100
    assert (box.x(), box.y()) != (12, 8)

    child = QWidget(viewport)
    child.setGeometry(10, 20, 80, 40)
    child.show()
    child._dimension_click = (15.0, 25.0)
    viewport._previews = {'sketch': child}
    host._note_dimension_anchor_from_preview()
    assert host._dimension_anchor == (25, 45)
    host.close()
    host.deleteLater()


class _DofProbe:
    """Stand-in for #2696's session. Records an end and any cycle."""

    def __init__(self):
        self.ended = 0
        self.cycles = 0

    def end_tab_cycle(self):
        self.ended += 1

    def cycle(self, *, forward=True):
        self.cycles += 1

    def tab_should_cycle(self):
        """The old under-constrained rule. Lead S2 does not honour it."""
        return True


def _plate_source() -> str:
    return (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    return sk\n'
        'part.extrude(sketch, depth=10 * mm)\n'
    )


def _open_dimension(qapp):
    """A shown main window with Smart Dimension running on a plane."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_on_plane import place_on_standard
    from ._ui_window import closing, focus_for_keys

    window = KenformaMainWindow()
    window.resize(1100, 720)
    window._editor.setText(_plate_source())
    probe = _DofProbe()
    window._viewport._dof = probe
    window._viewport._dof_tab_cycling = True
    focus_for_keys(window, window._viewport)
    # The GL overlay is created when the window is shown. Sitting the
    # plane after that is what gives the preview a frame to draw on.
    window._viewport.set_sketch_plane(place_on_standard('xy'))
    assert window._start_smart_dimension() is True
    return window, probe, closing


@pytest.mark.xdist_group('real_display_focus')
def test_tab_stays_with_a_focused_child_line_edit(qapp):
    """Another QLineEdit under the viewport keeps ordinary Tab.

    The dimension value box is the only viewport field that consumes
    Tab. This field is not that box, so Tab moves to the next edit,
    including while Dimension is the tool. DOF cycling does not run.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QLineEdit

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing, focus_for_keys

    window = KenformaMainWindow()
    window.resize(1100, 720)
    try:
        field = QLineEdit(window._viewport)
        field.setText('kept')
        field.show()
        other = QLineEdit(window._viewport)
        other.show()
        window.setTabOrder(field, other)
        probe = _DofProbe()
        window._viewport._dof = probe
        window._viewport._dof_tab_cycling = True
        focus_for_keys(window, field)
        QTest.keyClick(field, Qt.Key.Key_Tab)
        QApplication.processEvents()
        assert QApplication.focusWidget() is other
        assert field.text() == 'kept'
        QTest.keyClick(other, Qt.Key.Key_Backtab)
        QApplication.processEvents()
        assert QApplication.focusWidget() is field
        assert probe.cycles == 0
        window._viewport.set_smart_dimension(True)
        focus_for_keys(window, field)
        QTest.keyClick(field, Qt.Key.Key_Tab)
        QApplication.processEvents()
        assert QApplication.focusWidget() is other
        assert probe.cycles == 0
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_stays_with_the_dimension_value_box(qapp):
    """While the value box has focus, Tab and Shift+Tab stay there."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.sketch_dimension_infer import HoverChoice
    from kenforma.ui.sketch_dimension_paint import dof_chip_hit_rect
    from ._ui_window import closing, focus_for_keys

    session, line = _mm_session()
    session.start([line])
    session.press(HoverChoice(), (0.025, 0.045))
    assert session.state == 'value'
    variant = session.intent.variant
    window, probe, _close = _open_dimension(qapp)
    try:
        window._smart_session = session
        window._dimension_anchor = (220, 160)
        window._sync_dimension_box()
        box = window._dimension_value
        assert box.isVisible()
        chip_x, chip_y, chip_w, chip_h = dof_chip_hit_rect()
        assert box.y() >= chip_y + chip_h or box.x() >= chip_x + chip_w
        focus_for_keys(window, box)
        QTest.keyClick(box, Qt.Key.Key_Tab)
        QApplication.processEvents()
        assert QApplication.focusWidget() is box
        QTest.keyClick(box, Qt.Key.Key_Backtab)
        QApplication.processEvents()
        assert QApplication.focusWidget() is box
        assert probe.cycles == 0
        assert session.intent.variant == variant
        assert box.text() == '50.00'
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_starting_dimension_ends_dof_tab_cycling(qapp):
    """Starting the tool ends a DOF cycle. Later Tab does not resume it."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from ._ui_window import closing, focus_for_keys

    window, probe, _close = _open_dimension(qapp)
    try:
        assert probe.ended == 1
        assert window._viewport._dof_tab_cycling is False
        assert window._viewport.smart_dimension is True
        focus_for_keys(window, window._viewport)
        QTest.keyClick(window._viewport, Qt.Key.Key_Tab)
        QTest.keyClick(window._viewport, Qt.Key.Key_Backtab)
        QApplication.processEvents()
        assert probe.cycles == 0
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_shift_tab_while_placing_keeps_focus(qapp):
    """UX ruling T2 (a). Shift+Tab cycles backward and focus stays put."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_smart_dimension import SmartDimensionSession
    from ._ui_window import focus_for_keys

    diagonal = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.04, 0.03))
    window, _probe, close = _open_dimension(qapp)
    try:
        session = SmartDimensionSession(window._editor.text(), window._viewport.sketch_plane)
        session.start([diagonal])
        window._smart_session = session
        assert session.intent.variant == session.intent.variants[0]
        focus_for_keys(window, window._viewport)
        held = QApplication.focusWidget()
        start = session.intent.variant
        QTest.keyClick(window._viewport, Qt.Key.Key_Tab)
        QApplication.processEvents()
        QTest.keyClick(window._viewport, Qt.Key.Key_Backtab)
        QApplication.processEvents()
        assert session.intent.variant == start
        assert QApplication.focusWidget() is held
        QTest.keyClick(window._viewport, Qt.Key.Key_Backtab)
        QApplication.processEvents()
        assert session.intent.variant == session.intent.variants[-1]
        assert QApplication.focusWidget() is held
        session.tab()
        window._show_dimension_status()
        assert window._statusbar._msg_label.text() == (
            'Tab / Shift+Tab: next / previous variant. Esc: cancel.')
    finally:
        close(window)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_in_the_model_tree_moves_focus(qapp):
    """Lead T3. Variant Tab applies only while the viewport has focus.

    Dimension is active and focus is in the model tree. Tab moves
    focus away. The tool does not consume it, so the variant stays.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton

    from kenforma.part import Part
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_smart_dimension import SmartDimensionSession
    from ._ui_window import focus_for_keys

    diagonal = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.04, 0.03))
    window, _probe, close = _open_dimension(qapp)
    try:
        session = SmartDimensionSession(
            window._editor.text(), window._viewport.sketch_plane)
        session.start([diagonal])
        window._smart_session = session
        start = session.intent.variant
        assert len(session.intent.variants) > 1
        window._viewport._load_feature_tree(Part(name='plate'))
        tree = window._viewport._feature_tree_widget._tree
        nxt = QPushButton('after tree', window)
        nxt.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        nxt.show()
        window.setTabOrder(tree, nxt)
        focus_for_keys(window, tree)
        QTest.keyClick(tree, Qt.Key.Key_Tab)
        QApplication.processEvents()
        assert QApplication.focusWidget() is not tree
        assert session.intent.variant == start
    finally:
        close(window)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_leaves_the_viewport_when_no_tool_is_active(qapp):
    """No tool and no chip click: Tab is ordinary focus traversal."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QPushButton

    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.viewport_keys import _widget_is_under
    from ._ui_window import closing, focus_for_keys

    window = KenformaMainWindow()
    window.resize(1100, 720)
    try:
        probe = _DofProbe()
        window._viewport._dof = probe
        window._viewport._dof_tab_cycling = False
        assert window._viewport.smart_dimension is False
        gl = getattr(window._viewport, '_gl_widget', None)
        if gl is not None:
            gl.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        nxt = QPushButton('after viewport', window)
        nxt.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        window.setTabOrder(window._viewport, nxt)
        focus_for_keys(window, window._viewport)
        QTest.keyClick(window._viewport, Qt.Key.Key_Tab)
        QApplication.processEvents()
        focus = QApplication.focusWidget()
        assert focus is not window._viewport
        assert not _widget_is_under(focus, window._viewport)
        assert probe.cycles == 0
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_main_window_dimension_box_clears_the_chip(qapp):
    """The value box on the real main window sits below the chip plate.

    The grab is the shown window, so the proof is the application
    frame and not a widget rendered onto white.
    """
    import os

    from PyQt6.QtCore import QPoint

    from kenforma.ui.sketch_dimension_infer import HoverChoice
    from kenforma.ui.sketch_dimension_paint import dof_chip_hit_rect
    from ._ui_window import closing

    session, line = _mm_session()
    session.start([line])
    session.pointer_px = (80, 70)
    session.move(HoverChoice(badge='↔'), (0.025, 0.04))
    window, _probe, _close = _open_dimension(qapp)
    try:
        if window._viewport._gl_widget is None:                          # pragma: no cover
            pytest.skip('no GL widget on this build')
        overlay = window._viewport._sketch_overlay()
        assert overlay is not None and overlay._active_frame is not None
        window._smart_session = session
        window._push_dimension_preview()
        QApplication.processEvents()
        shot = os.environ.get('KENFORMA_DIMENSION_SHOTS', '')
        if shot:
            os.makedirs(shot, exist_ok=True)
            window.grab().save(os.path.join(shot, 'dimension_placing.png'))
        session.press(HoverChoice(), (0.025, 0.045))
        assert session.state == 'value'
        # The click is inside the chip plate. The box must leave it.
        window._dimension_anchor = (12, 8)
        window._sync_dimension_box()
        QApplication.processEvents()
        box = window._dimension_value
        _chip_x, _chip_y, chip_w, chip_h = dof_chip_hit_rect()
        assert box.isVisible()
        assert box.y() >= chip_h or box.x() >= chip_w
        assert (box.x(), box.y()) != (12, 8)
        image = window.grab().toImage()
        assert image.width() > 400 and image.height() > 300
        corner = window._viewport.mapTo(window, QPoint(4, 4))
        ink = image.pixelColor(max(corner.x(), 0), max(corner.y(), 0))
        assert ink.red() < 80 and ink.green() < 80 and ink.blue() < 100
        if shot:
            window.grab().save(os.path.join(shot, 'dimension_value_box.png'))
        hover, hover_line = _mm_session()
        hover.start()
        hover.pointer_px = (200, 160)
        from kenforma.ui.sketch_dimension_infer import HoverHit
        hover.move(
            HoverChoice(hit=HoverHit('L1', 'line', 1.0, hover_line), badge='↔'),
            (0.02, 0.02))
        assert hover.state == 'hover'
        window._smart_session = hover
        window._dimension_value.hide()
        window._push_dimension_preview()
        QApplication.processEvents()
        if shot:
            window.grab().save(os.path.join(shot, 'dimension_hover.png'))
    finally:
        closing(window, destroy=True)


def _shown_window(source: str):
    """A main window with ``source`` in the editor and a sketch plane up."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_on_plane import place_on_standard

    window = KenformaMainWindow()
    window.resize(1100, 720)
    window._editor.setText(source)
    window.show()
    QApplication.processEvents()
    window._viewport.set_sketch_plane(place_on_standard('xy'))
    return window


def _plate_line():
    from kenforma.ui.sketch_constraint import OverlayLine
    return OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))


def _open_value(window, text: str):
    from kenforma.ui.sketch_dimension_infer import HoverChoice

    session = window._smart_session
    session.start([_plate_line()])
    session.press(HoverChoice(), (0.025, 0.02))
    window._sync_dimension_box()
    window._dimension_value.setText(text)
    QApplication.processEvents()
    return session


def test_ctrl_z_then_a_second_commit_drops_the_undone_line(qapp):
    """B1. Undo, then a second Enter, must not put the undone line back."""
    from kenforma.ui.sketch_emit import SourceEdit
    from ._ui_window import closing

    source = _plate_source()
    window = _shown_window(source)
    try:
        stale = SourceEdit(
            text='beta\n', call_line=1, summary='nope',
            edits=((0, 5, 'alpha', 'beta'),), base='stale\n')
        window._editor.setText('alpha\n')
        window._apply_dimension_source(stale)
        assert window._editor.text() == 'alpha\n'
        assert window._statusbar._msg_label.text() == (
            'The code at that span changed. Nothing was written.')
        window._editor.setText(source)
        assert window._start_smart_dimension() is True
        _open_value(window, '61')
        window._smart_dimension_commit()
        assert '61 * mm' in window._editor.text()
        window._editor.undo()
        assert window._editor.text() == source
        assert '61 * mm' not in window._editor.text()
        _open_value(window, '42')
        window._smart_dimension_commit()
        text = window._editor.text()
        assert '61 * mm' not in text
        assert '42 * mm' in text
    finally:
        closing(window, destroy=True)


def test_enter_undo_and_redo_are_one_step(qapp):
    """B2. Enter. editor.undo() restores the bytes; redo puts them back."""
    from ._ui_window import closing

    source = _plate_source()
    window = _shown_window(source)
    try:
        assert window._start_smart_dimension() is True
        _open_value(window, '42')
        window._smart_dimension_commit()
        committed = window._editor.text()
        assert '42 * mm' in committed
        window._editor.undo()
        assert window._editor.text() == source
        window._editor.redo()
        assert window._editor.text() == committed
    finally:
        closing(window, destroy=True)


def test_alt_enter_undo_and_redo_are_one_step(qapp):
    """B2. Alt+Enter. One editor undo restores the constant."""
    from ._ui_window import closing

    source = _plate_source().replace(
        'from kenforma.units import mm, degree\n',
        'from kenforma.units import mm, degree\nWIDTH = 50 * mm\n',
    ).replace(
        '    return sk\n',
        '    sk.constrain(sk.length(L1) == WIDTH)\n    return sk\n',
    )
    window = _shown_window(source)
    try:
        assert window._start_smart_dimension() is True
        session = window._smart_session
        assert session.begin_edit(0) == 'WIDTH'
        window._sync_dimension_box()
        window._dimension_value.setText('40')
        QApplication.processEvents()
        window._smart_dimension_alt_enter()
        committed = window._editor.text()
        assert 'WIDTH = 40 * mm' in committed
        assert '== WIDTH' in committed
        window._editor.undo()
        assert window._editor.text() == source
        window._editor.redo()
        assert window._editor.text() == committed
    finally:
        closing(window, destroy=True)


def test_double_click_edit_undo_and_redo_are_one_step(qapp):
    """B2. Double-click edit. One editor undo restores the line."""
    from ._ui_window import closing

    source = _plate_source().replace(
        '    return sk\n',
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n    return sk\n',
    )
    window = _shown_window(source)
    try:
        window._run_now()
        sketch = window._sitting_live_sketch()
        assert sketch is not None
        index = next(
            i for i, expr in enumerate(sketch.constraints)
            if getattr(expr, 'kind', '') == 'length')
        window._on_sketch_dimension_edit(index, sketch)
        box = window._dimension_value
        assert box.isVisible()
        box.setText('40')
        QApplication.processEvents()
        window._smart_dimension_commit()
        committed = window._editor.text()
        assert '40 * mm' in committed
        window._editor.undo()
        assert window._editor.text() == source
        window._editor.redo()
        assert window._editor.text() == committed
    finally:
        closing(window, destroy=True)


def test_escape_status_lines_are_pinned(qapp):
    """B7. The two status lines, and nothing written."""
    from kenforma.ui.sketch_dimension_infer import HoverChoice
    from ._ui_window import closing

    source = _plate_source()
    window = _shown_window(source)
    try:
        assert window._start_smart_dimension() is True
        session = window._smart_session
        session.start([_plate_line()])
        session.press(HoverChoice(), (0.025, 0.02))
        assert session.state == 'value'
        window._smart_dimension_escape()
        assert window._statusbar._msg_label.text() == (
            'Cancelled the dimension. Nothing was written.')
        assert window._editor.text() == source
        window._smart_dimension_escape()
        assert window._statusbar._msg_label.text() == (
            'Select. The sketch stays up.')
        assert window._viewport.sketch_tool == 'select'
        assert window._viewport.sketch_plane is not None
        assert window._editor.text() == source
    finally:
        closing(window, destroy=True)


def test_invalid_value_outlines_the_field(qapp):
    """S1. A bad value is a red outline, and the reason is the tooltip."""
    from ._ui_window import closing

    window = _shown_window(_plate_source())
    try:
        assert window._start_smart_dimension() is True
        _open_value(window, 'foo')
        box = window._dimension_value
        assert '#e04545' in box.styleSheet()
        assert box.toolTip() == 'Not a number or a known name'
        box.setText('40')
        QApplication.processEvents()
        assert box.styleSheet() == ''
        assert box.toolTip() == ''
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_commit_keeps_camera_selection_and_scroll(qapp):
    """B6. Three typed values, one unreachable while driving. Enter does not move the view.

    Two ``fixed_point`` ends already determine the span, so a new length is
    over-defining. S2c opens that as a reference and skips the driving
    re-solve (§7.1). ``MSG_REACH`` is the force-driving live-solve failure
    (§4.2), the same path as the headless pin that sets ``_force_driving``.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_dimension_infer import HoverChoice
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_smart_dimension import MSG_REACH
    from ._ui_window import closing, focus_for_keys

    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    sk.constrain(sk.fixed_point(A), sk.fixed_point(B))\n'
        '    return sk\n'
        'part.extrude(sketch, depth=10 * mm)\n'
    ) + ('\n' * 400)
    window = KenformaMainWindow()
    window.resize(1100, 720)
    try:
        if window._viewport._gl_widget is None:                          # pragma: no cover
            pytest.skip('no GL widget on this build')
        window._editor.setText(source)
        focus_for_keys(window, window._viewport)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._run_now()
        assert window._sitting_live_sketch() is not None
        assert window._start_smart_dimension() is True
        session = window._smart_session
        session.start([_plate_line()])
        session.press(HoverChoice(), (0.025, 0.02))
        window._sync_dimension_box()
        box = window._dimension_value
        assert box.isVisible()
        # KenformaViewport constructs KenformaGLViewport() when the
        # platform can host one; offscreen leaves _gl_widget None.
        gl = window._viewport._gl_widget
        assert isinstance(gl, KenformaGLViewport)
        camera = gl._camera
        camera.azimuth = 17.0
        camera.elevation = -8.0
        camera.distance = 0.55
        camera.target[0] = 0.11
        camera.target[1] = -0.07
        camera.target[2] = 0.19
        pose = window._viewport.current_camera_pose()
        assert pose is not None
        assert pose.azimuth == 17.0
        bar = window._editor.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())
        scroll = bar.value()
        assert scroll > 0
        window._viewport.set_selected_overlay_lines(('held-overlay',))
        selected = window._viewport.selected_overlay_lines
        focus_for_keys(window, box)
        window._smart_dimension_alt_r()
        box.selectAll()
        QTest.keyClicks(box, '40')
        QTest.qWait(400)
        assert session.field_warning == MSG_REACH
        box.selectAll()
        QTest.keyClicks(box, '50')
        box.selectAll()
        QTest.keyClicks(box, '70')
        QTest.keyClick(box, Qt.Key.Key_Return)
        QApplication.processEvents()
        assert '70 * mm' in window._editor.text()
        assert window._viewport.current_camera_pose() == pose
        assert window._viewport.selected_overlay_lines == selected
        assert window._editor.verticalScrollBar().value() == scroll
    finally:
        closing(window, destroy=True)


@pytest.mark.xdist_group('real_display_focus')
def test_a_key_burst_solves_once(qapp, monkeypatch):
    """A slow solver runs once for a burst, after the pause."""
    import time

    from PyQt6.QtTest import QTest

    from ._ui_window import closing, focus_for_keys

    class _Result:
        positions = {}
        status = 'OK'

    class Slow:
        calls = 0

        def solve(self, _sketch):
            Slow.calls += 1
            time.sleep(0.05)
            return _Result()

    window = _shown_window(_plate_source())
    try:
        window._run_now()
        assert window._sitting_live_sketch() is not None
        assert window._start_smart_dimension() is True
        assert window._smart_session._sketch is not None
        _open_value(window, '50')
        window._stop_dimension_resolve()
        window._smart_session.last_solve_ms = 80.0
        monkeypatch.setattr('kenforma.solver.ConstraintSolver', Slow)
        box = window._dimension_value
        focus_for_keys(window, box)
        box.selectAll()
        before = Slow.calls
        QTest.keyClicks(box, '345', delay=0)
        assert Slow.calls == before
        QTest.qWait(250)
        assert Slow.calls == before + 1
    finally:
        closing(window, destroy=True)


def test_dimension_hover_uses_entity_feedback_cursor_and_stroke(
        qapp, tmp_path, monkeypatch):
    """Highlight stays orange; Dimension keeps the crosshair."""
    from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt
    from PyQt6.QtGui import QMouseEvent

    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities
    from kenforma.ui.sketch_entity_feedback import (
        DEFAULT_PX_PER_M, HOVER_STROKE_RGBA, HOVER_STROKE_WIDTH,
    )
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.sketch_overlay import SketchOverlay
    from ._ui_window import closing

    settings_file = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    window = KenformaMainWindow()
    window.resize(800, 600)
    try:
        window._editor.setText(_plate_source())
        window._sketch_on_standard('xy')
        assert window._start_smart_dimension() is True
        viewport = window._viewport
        overlay = viewport._sketch_overlay()
        if overlay is None:
            overlay = SketchOverlay()
            gl = getattr(viewport, '_gl_widget', None)
            if gl is None:
                class _GL:
                    pass
                gl = _GL()
                viewport._gl_widget = gl
            gl._overlay = overlay
        line = next(
            item for item in overlay_entities(
                _plate_source(), place_on_standard('xy'))
            if isinstance(item, OverlayLine) and item.name == 'L1')
        viewport.set_overlay_lines((line,))
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        stroke = (line.start_uv[0] + 0.010, line.start_uv[1])
        viewport._uv_at_event = lambda event: stroke
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        gl = viewport._gl_widget
        # Drop the camera so pointer scale matches the stub. On xvfb a
        # live camera step against a stubbed UV inflates the hit radius
        # and a miss at (10, 10) still ghosts the 50 mm line.
        if gl is not None:
            gl._camera = None
        pos = QPointF(80.0, 80.0)
        event = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, event)
        hover = viewport.entity_hover
        assert hover is not None
        assert hover.entity.name == 'L1'
        assert hover.kind == 'line'
        assert viewport._entity_hover_select_state() is False
        assert viewport._entity_hover_highlight_live() is True
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        hover_stroke = overlay._entity_pen(None, line, suppressed=False)
        assert (hover_stroke.color().red(), hover_stroke.color().green(),
                hover_stroke.color().blue(),
                hover_stroke.color().alpha()) == HOVER_STROKE_RGBA
        assert hover_stroke.widthF() == HOVER_STROKE_WIDTH
        session = window._smart_session
        preview = session.preview_state()
        assert session.intent.kind == 'length'
        assert preview.label
        assert overlay._dimension_preview is not None
        assert overlay._dimension_preview.intent.kind == 'length'
        viewport._uv_at_event = lambda event: (10.0, 10.0)
        miss = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, miss)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        assert session.preview_state().label == ''
    finally:
        closing(window, destroy=True)
