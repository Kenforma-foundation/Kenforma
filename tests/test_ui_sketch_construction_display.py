"""
Construction toggle and sketch-entity hover, on a window.

Display-marked so hardware quick's xvfb step runs the cursor change
and the orange hover stroke. Does not import KenformaGLViewport.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, mark_reusable, reset_main_window, unmark_reusable

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt        # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent              # noqa: E402
from PyQt6.QtTest import QTest                              # noqa: E402
from PyQt6.QtWidgets import QApplication                    # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.context_menu import (                      # noqa: E402
    KEY_SKETCH_TOGGLE_CONSTRUCTION, Target, sketch_entity_entries,
)
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import (            # noqa: E402
    CONSTRUCTION_STROKE_RGBA, HOVER_STROKE_RGBA, HOVER_STROKE_WIDTH,
    EntityHover,
)
from kenforma.ui.sketch_on_plane import place_on_standard   # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402

pytestmark = pytest.mark.display


LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

TWO_LINES = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 40.0 * mm, name='C')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _hold_shared_window(qapp):
    global _SHARED_WINDOW
    window = KenformaMainWindow()
    window.resize(800, 600)
    mark_reusable(window)
    _SHARED_WINDOW = window
    yield
    unmark_reusable(window)
    closing(window, destroy=True)
    _SHARED_WINDOW = None


_SHARED_WINDOW = None


def _window():
    window = _SHARED_WINDOW
    reset_main_window(window)
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    return window


def _ensure_overlay(viewport):
    overlay = viewport._sketch_overlay()
    if overlay is not None:
        return overlay
    overlay = SketchOverlay()
    gl = getattr(viewport, '_gl_widget', None)
    if gl is None:
        class _GL:
            pass
        gl = _GL()
        viewport._gl_widget = gl
    gl._overlay = overlay
    return overlay


def _sit(window, source=LINE):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)


def _line(source, name='L1'):
    placed = place_on_standard('xy')
    return next(
        item for item in overlay_entities(source, placed)
        if isinstance(item, OverlayLine) and item.name == name)


def _assert_badge_cursor(viewport, badge):
    import hashlib

    from kenforma.ui.viewport import _entity_hover_cursor

    assert viewport.cursor().shape() == Qt.CursorShape.BitmapCursor
    assert viewport.cursor().hotSpot() == QPoint(1, 1)

    def _digest(pixmap):
        image = pixmap.toImage()
        payload = bytes(image.constBits().asarray(image.sizeInBytes()))
        return hashlib.sha1(payload).hexdigest()

    got = viewport.cursor().pixmap()
    # The badge is 32 logical px at every font DPI; at DPI 120 / 144 the
    # pixmap holds 40 / 48 device px (the viewport's pixel ratio), so the
    # expectation is rendered at that same ratio, not at 1.0.
    dpr = float(viewport.devicePixelRatioF())
    expected = _entity_hover_cursor(badge, dpr=dpr)
    assert round(got.width() / dpr) == 32
    assert round(got.height() / dpr) == 32
    assert got.devicePixelRatio() == dpr
    assert got.size() == expected.size()
    assert _digest(got) == _digest(expected)
    # ``expected`` is the product's cached pixmap, so the compare above
    # pins the ratio wiring only (#4608 QA2 LOW). Pin the image against
    # the test's own render of the badge's SVG asset.
    assert _digest(got) == _digest(_svg_reference(badge, dpr))


def _svg_reference(kind, dpr):
    """The test's own render of kenforma/ui/cursors/hover_<kind>.svg."""
    from importlib.resources import files

    from PyQt6.QtCore import QByteArray, QRectF
    from PyQt6.QtGui import QPainter, QPixmap
    from PyQt6.QtSvg import QSvgRenderer

    svg = files('kenforma.ui').joinpath(
        'cursors', f'hover_{kind}.svg').read_text(encoding='utf-8')
    pixels = int(round(32 * dpr))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    QSvgRenderer(QByteArray(svg.encode('utf-8'))).render(
        painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    return pixmap


def test_hovering_a_sketch_entity_uses_the_kind_badge(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        hover = EntityHover(entity=line, badge='line', kind='line')
        viewport._apply_entity_hover_cursor(hover)
        _assert_badge_cursor(viewport, 'line')
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def _overlay_lines(source):
    return [
        item for item in overlay_entities(source, place_on_standard('xy'))
        if isinstance(item, OverlayLine)]


def _properties_box(window, *entities):
    from PyQt6.QtWidgets import QCheckBox

    window._viewport.set_overlay_lines(entities)
    window._viewport._last_menu_overlay = entities[0]
    window._viewport.set_selected_overlay_lines(entities)
    dialog = window._show_sketch_entity_properties(
        Target('sketch_entity', identifier=entities[0].key),
        exec_dialog=True)
    box = dialog.findChild(QCheckBox, 'forConstruction')
    QApplication.processEvents()
    assert dialog.isVisible()
    return dialog, box


def test_properties_dialog_is_modeless(qapp):
    """#3419: Properties must not steal the Line click-click chain."""
    window = _window()
    try:
        _sit(window)
        line = _line(LINE)
        dialog, box = _properties_box(window, line)
        assert dialog.isModal() is False
        assert dialog.windowModality() == Qt.WindowModality.NonModal
        assert dialog.isVisible() is True
        assert box.objectName() == 'forConstruction'
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_hovering_a_construction_alias_keeps_the_dash(qapp):
    """#3419: sitting-path hover must not drop the construction dash."""
    window = _window()
    try:
        source = LINE.replace(
            "L1 = sk.line(A, B, name='L1')",
            "L1 = sk.line(A, B, name='L1')\n"
            "    CL = sk.construction(L1, name='CL')")
        _sit(window, source)
        alias = _line(source, name='CL')
        overlay = _ensure_overlay(window._viewport)
        overlay.set_committed_entities((alias,))
        overlay.set_entity_hover(EntityHover(
            entity=alias, badge='line', kind='line'))
        hover = overlay._entity_pen(None, alias, suppressed=False)
        assert hover.style() == Qt.PenStyle.DashDotLine
        assert (hover.color().red(), hover.color().green(),
                hover.color().blue(), hover.color().alpha()) == HOVER_STROKE_RGBA
        assert hover.widthF() == HOVER_STROKE_WIDTH
    finally:
        closing(window, destroy=True)


def test_properties_follows_a_changed_selection(qapp):
    """#3424 A1: Properties refresh so For construction writes the new pick."""
    from PyQt6.QtWidgets import QCheckBox, QLabel

    window = _window()
    try:
        _sit(window, TWO_LINES)
        l1, l2 = _overlay_lines(TWO_LINES)
        dialog, box = _properties_box(window, l1)
        labels = [w.text() for w in dialog.findChildren(QLabel)]
        assert 'L1' in labels
        window._viewport.set_selected_overlay_lines((l2,))
        QApplication.processEvents()
        dialog = window._sketch_properties_dialog
        assert dialog is not None and dialog.isVisible()
        labels = [w.text() for w in dialog.findChildren(QLabel)]
        assert 'L2' in labels
        assert 'L1' not in labels
        box = dialog.findChild(QCheckBox, 'forConstruction')
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        text = window._editor.text()
        assert 'sk.construction(L2)' in text
        assert 'sk.construction(L1)' not in text
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_for_construction_checkbox_writes_on_change(qapp):
    """#3358: Properties → For construction, on a UI-drawn line."""
    from kenforma.ui.sketch_emit import apply_line

    window = _window()
    try:
        drawn = apply_line(
            'from kenforma.part import Part\n\npart = Part(name="bare")\n',
            place_on_standard('xy'), (0.0, 0.0), (0.040, 0.0))
        after_draw = drawn.text
        _sit(window, after_draw)
        line = _overlay_lines(after_draw)[0]
        dialog, box = _properties_box(window, line)
        assert box.text() == 'For construction' and not box.isTristate()
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert 'sk.construction(' in window._editor.text()
        assert box.checkState() == Qt.CheckState.Checked
        assert box.isTristate() is False
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert window._editor.text() == after_draw
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_for_construction_uncheck_survives_a_cleared_selection(qapp):
    from kenforma.ui.sketch_emit import apply_line

    window = _window()
    try:
        drawn = apply_line(
            'from kenforma.part import Part\n\npart = Part(name="bare")\n',
            place_on_standard('xy'), (0.0, 0.0), (0.040, 0.0))
        after_draw = drawn.text
        _sit(window, after_draw)
        dialog, box = _properties_box(window, _overlay_lines(after_draw)[0])
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert 'sk.construction(' in window._editor.text()
        window._viewport.set_selected_overlay_lines(())
        window._viewport._last_menu_overlay = None
        window._refresh_overlay_lines()
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert window._editor.text() == after_draw
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_for_construction_mixed_selection_wraps_and_unwraps_all(qapp):
    from kenforma.ui.sketch_construction import toggle_construction

    window = _window()
    try:
        placed = place_on_standard('xy')
        l1, l2 = _overlay_lines(TWO_LINES)
        mixed = toggle_construction(TWO_LINES, placed, (l1,)).text
        _sit(window, mixed)
        live = _overlay_lines(window._editor.text())
        alias = next(item for item in live if item.construction_name)
        other = next(
            item for item in live
            if item.name == 'L2' and not item.construction_name)
        dialog, box = _properties_box(window, alias, other)
        assert box.checkState() == Qt.CheckState.PartiallyChecked
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        text = window._editor.text()
        assert 'sk.construction(L1)' in text and 'sk.construction(L2)' in text
        assert box.checkState() == Qt.CheckState.Checked
        assert box.isTristate() is False
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert 'sk.construction(' not in window._editor.text()
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_for_construction_initial_and_partial_states(qapp):
    from kenforma.ui.sketch_construction import toggle_construction

    window = _window()
    try:
        placed = place_on_standard('xy')
        wrapped = toggle_construction(TWO_LINES, placed, (_overlay_lines(TWO_LINES)[0],)).text
        _sit(window, wrapped)
        live = _overlay_lines(window._editor.text())
        alias = next(item for item in live if item.construction_name)
        other = next(
            item for item in live
            if item.name == 'L2' and not item.construction_name)
        dialog, box = _properties_box(window, alias)
        assert box.checkState() == Qt.CheckState.Checked
        assert box.isTristate() is False
        dialog.close()
        dialog, box = _properties_box(window, alias, other)
        before = window._editor.text()
        assert box.checkState() == Qt.CheckState.PartiallyChecked
        assert box.isTristate() is True
        would = toggle_construction(before, placed, (alias, other), want=False)
        assert would.text != before
        changed = getattr(box, 'checkStateChanged', None)
        if changed is not None:
            changed.emit(Qt.CheckState.PartiallyChecked)
        else:
            box.stateChanged.emit(int(Qt.CheckState.PartiallyChecked))
        QApplication.processEvents()
        assert window._editor.text() == before
        assert 'sk.construction(L1)' in before
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_for_construction_check_then_one_undo(qapp):
    from kenforma.ui.sketch_emit import apply_line

    window = _window()
    try:
        drawn = apply_line(
            'from kenforma.part import Part\n\npart = Part(name="bare")\n',
            place_on_standard('xy'), (0.0, 0.0), (0.040, 0.0))
        after_draw = drawn.text
        _sit(window, after_draw)
        dialog, box = _properties_box(window, _overlay_lines(after_draw)[0])
        QTest.mouseClick(box, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert 'sk.construction(' in window._editor.text()
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == after_draw
        dialog.close()
    finally:
        closing(window, destroy=True)


def test_origin_disables_for_construction_and_the_menu_row(qapp):
    window = _window()
    try:
        _sit(window)
        origin = OverlayPoint(name='origin', uv=(0.0, 0.0), lineno=0)
        dialog, box = _properties_box(window, origin)
        assert box.isEnabled() is False
        dialog.close()
        row = next(
            item for item in sketch_entity_entries(
                entity=origin, selected=(origin,))
            if getattr(item, 'key', '') == KEY_SKETCH_TOGGLE_CONSTRUCTION)
        assert row.enabled is False
        assert row.label == 'Construction Geometry'
    finally:
        closing(window, destroy=True)


def test_construction_geometry_menu_row_is_checked_when_wrapped(qapp):
    from kenforma.ui.sketch_construction import toggle_construction

    window = _window()
    try:
        wrapped = toggle_construction(
            LINE, place_on_standard('xy'), (_line(LINE),)).text
        _sit(window, wrapped)
        alias = next(
            item for item in _overlay_lines(window._editor.text())
            if item.construction_name)
        row = next(
            item for item in sketch_entity_entries(
                entity=alias, selected=(alias,))
            if getattr(item, 'key', '') == KEY_SKETCH_TOGGLE_CONSTRUCTION)
        assert row.checked is True
        assert row.label == 'Construction Geometry'
        assert '  Construction Geometry' not in (
            getattr(item, 'label', '') for item in sketch_entity_entries(
                entity=alias, selected=(alias,)))
    finally:
        closing(window, destroy=True)


def test_construction_during_a_line_chain_draws_the_new_segment(qapp):
    window = _window()
    try:
        _sit(window)
        window._viewport.set_selected_overlay_lines((_line(window._editor.text()),))
        window._set_sketch_tool('line')
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        before = window._editor.text()
        window._sketch_construction_action.trigger()
        assert session.pending and window._editor.text() == before
        session.press((0.04, 0.0), (40.0, 0.0))
        stroke = session.release((0.04, 0.0), (40.0, 0.0))
        assert stroke.kind == 'centerline'
        window._on_sketch_drawn(stroke)
        assert 'sk.construction(' in window._editor.text() and session.pending
    finally:
        closing(window, destroy=True)


def _arm_line_and_toggle_construction(window):
    window._set_sketch_tool('line')
    session = window._viewport._draw_session
    session.press((0.0, 0.0), (0.0, 0.0))
    session.release((0.0, 0.0), (0.0, 0.0))
    window._sketch_construction_action.trigger()
    assert session.construction and session.pending
    return session


def _draw_next_and_assert_plain(window, session, start, end):
    if not session.line_chain_pending():
        session.press(start, (start[0] * 1000.0, start[1] * 1000.0))
        session.release(start, (start[0] * 1000.0, start[1] * 1000.0))
    session.press(end, (end[0] * 1000.0, end[1] * 1000.0))
    stroke = session.release(end, (end[0] * 1000.0, end[1] * 1000.0))
    assert stroke is not None and stroke.kind == 'line'
    window._on_sketch_drawn(stroke)
    text = window._editor.text()
    assert 'sk.line(' in text
    new = [item for item in _overlay_lines(text) if not item.construction_name]
    overlay = window._viewport._sketch_overlay()
    pen = overlay._entity_pen(None, new[-1], suppressed=False)
    assert pen.style() == Qt.PenStyle.SolidLine
    window._refresh_sketch_on_plane_actions()
    assert window._sketch_construction_action.isChecked() is False
    return stroke


def test_construction_clears_when_the_line_chain_ends(qapp):
    window = _window()
    try:
        _sit(window)
        session = _arm_line_and_toggle_construction(window)
        before = window._editor.text()
        gl = window._viewport._gl_widget
        dbl = QMouseEvent(
            QEvent.Type.MouseButtonDblClick, QPointF(80.0, 40.0),
            QPointF(80.0, 40.0), Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        if not window._viewport.eventFilter(gl, dbl):
            window._viewport.end_sketch_chain()
        assert session.construction is False
        assert window._editor.text() == before
        _draw_next_and_assert_plain(
            window, session, (0.0, 0.04), (0.04, 0.04))
        assert 'sk.construction(' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_construction_clears_on_esc(qapp):
    window = _window()
    try:
        _sit(window)
        session = _arm_line_and_toggle_construction(window)
        before = window._editor.text()
        esc = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(esc)
        assert session.construction is False
        assert window._editor.text() == before
        _draw_next_and_assert_plain(
            window, session, (0.0, 0.04), (0.04, 0.04))
        assert 'sk.construction(' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_construction_clears_on_tool_switch(qapp):
    window = _window()
    try:
        _sit(window)
        session = _arm_line_and_toggle_construction(window)
        window._set_sketch_tool('circle')
        window._set_sketch_tool('line')
        assert session.construction is False
        assert window._sketch_construction_action.isChecked() is False
        _draw_next_and_assert_plain(
            window, session, (0.0, 0.04), (0.04, 0.04))
        assert 'sk.construction(' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_construction_clears_at_sketch_session_start(qapp):
    window = _window()
    try:
        _sit(window)
        _arm_line_and_toggle_construction(window)
        source = window._editor.text()
        window._clear_sketch_on_plane()
        _sit(window, source)
        window._set_sketch_tool('line')
        session = window._viewport._draw_session
        assert session.construction is False
        _draw_next_and_assert_plain(
            window, session, (0.0, 0.04), (0.04, 0.04))
        assert 'sk.construction(' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_uncheck_construction_on_centerline_draws_a_plain_line(qapp):
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool('centerline')
        session = window._viewport._draw_session
        assert session.construction is True
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        window._sketch_construction_action.trigger()
        assert session.construction is False and session.pending
        _draw_next_and_assert_plain(
            window, session, (0.0, 0.0), (0.04, 0.0))
        assert 'sk.construction(' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def _draw_centerline_segment(window, session, start, end):
    if not session.line_chain_pending():
        session.press(start, (start[0] * 1000.0, start[1] * 1000.0))
        session.release(start, (start[0] * 1000.0, start[1] * 1000.0))
    session.press(end, (end[0] * 1000.0, end[1] * 1000.0))
    stroke = session.release(end, (end[0] * 1000.0, end[1] * 1000.0))
    assert stroke is not None and stroke.kind == 'centerline'
    window._on_sketch_drawn(stroke)
    return stroke


def _assert_second_centerline_chain(window, session):
    _draw_centerline_segment(
        window, session, (0.0, 0.04), (0.04, 0.04))
    text = window._editor.text()
    assert text.count('sk.construction(') == 2
    window._refresh_sketch_on_plane_actions()
    assert window._sketch_construction_action.isChecked() is True
    assert session.construction is True


def test_centerline_second_chain_after_double_click_is_still_centerline(qapp):
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool('centerline')
        session = window._viewport._draw_session
        _draw_centerline_segment(window, session, (0.0, 0.0), (0.04, 0.0))
        assert window._editor.text().count('sk.construction(') == 1
        gl = window._viewport._gl_widget
        dbl = QMouseEvent(
            QEvent.Type.MouseButtonDblClick, QPointF(80.0, 40.0),
            QPointF(80.0, 40.0), Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        if not window._viewport.eventFilter(gl, dbl):
            window._viewport.end_sketch_chain()
        assert session.construction is True
        _assert_second_centerline_chain(window, session)
    finally:
        closing(window, destroy=True)


def test_centerline_second_chain_after_esc_is_still_centerline(qapp):
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool('centerline')
        session = window._viewport._draw_session
        _draw_centerline_segment(window, session, (0.0, 0.0), (0.04, 0.0))
        esc = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(esc)
        assert session.construction is True
        _assert_second_centerline_chain(window, session)
    finally:
        closing(window, destroy=True)


def test_centerline_second_chain_after_tool_switch_is_still_centerline(qapp):
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool('centerline')
        session = window._viewport._draw_session
        _draw_centerline_segment(window, session, (0.0, 0.0), (0.04, 0.0))
        window._set_sketch_tool('circle')
        window._set_sketch_tool('centerline')
        assert session.construction is True
        _assert_second_centerline_chain(window, session)
    finally:
        closing(window, destroy=True)


def test_toolbar_construction_toggles_the_selected_line(qapp):
    window = _window()
    try:
        _sit(window)
        action = window._sketch_construction_action
        assert action.text() == '&Construction'
        assert action.toolTip() == (
            'Toggle the selected entities between normal and '
            'construction geometry')
        assert action.shortcut().isEmpty()
        line = _line(window._editor.text())
        window._viewport.set_overlay_lines((line,))
        window._viewport._last_menu_overlay = line
        window._viewport.set_selected_overlay_lines((line,))
        window._refresh_overlay_lines()
        action.trigger()
        assert 'cl = sk.construction(L1)' in window._editor.text()
        assert action.isChecked() is True
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == LINE
        window._refresh_undo_redo_actions()
        window._redo_action.trigger()
        assert 'cl = sk.construction(L1)' in window._editor.text()
        window._refresh_undo_redo_actions()
        window._undo_action.trigger()
        assert window._editor.text() == LINE
        window._viewport.set_selected_overlay_lines(())
        window._viewport._last_menu_overlay = None
        # Qt flips a checkable QAction before the slot. Start False so
        # trigger() would leave True unless the refuse finally re-syncs.
        action.setChecked(False)
        assert action.isChecked() is False
        action.trigger()
        assert 'sk.construction' not in window._editor.text()
        assert action.isChecked() is False
    finally:
        closing(window, destroy=True)


def test_entity_hover_clears_on_sketch_exit(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        overlay = _ensure_overlay(viewport)
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        hover = EntityHover(entity=line, badge='line', kind='line')
        viewport._set_entity_hover(hover)
        viewport._apply_entity_hover_cursor(hover)
        _assert_badge_cursor(viewport, 'line')
        window._clear_sketch_on_plane()
        assert overlay.hovered_name == ''
        assert viewport.cursor().shape() == Qt.CursorShape.ArrowCursor
    finally:
        closing(window, destroy=True)


def test_draw_tool_snap_keeps_the_cross(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('line')
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        _uv, target = viewport._snap_uv((10.0, 10.0))
        assert target is None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_draw_tool_snap_keeps_the_cross_mid_stroke(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        overlay = _ensure_overlay(viewport)
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('line')
        session = viewport._draw_session
        assert session is not None
        # Line press alone does not set draft; a pixel drag does.
        session.press((0.020, 0.020), (0.0, 0.0))
        session.move((0.021, 0.021), (80.0, 60.0))
        assert session.draft is not None
        viewport._apply_entity_hover_cursor(None)
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        assert overlay.hovered_name != ''
    finally:
        closing(window, destroy=True)


def test_auto_draw_tool_snap_keeps_the_cross(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('auto')
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_snap_uv_miss_clears_only_a_mark_hover(qapp):
    """#3131 B1. A snap miss drops an endpoint highlight, not a curve."""
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        overlay = _ensure_overlay(viewport)
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('auto')
        viewport._apply_entity_hover_cursor(None)
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        hover = viewport.entity_hover
        assert hover is not None
        assert hover.dot is not None
        assert overlay.hovered_name != ''
        _uv, target = viewport._snap_uv((10.0, 10.0))
        assert target is None
        assert viewport.entity_hover is None
        assert overlay.hovered_name == ''
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        viewport.apply_entity_hover_uv((0.010, 0.0))
        assert overlay.hovered_name == 'L1'
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
        assert overlay.hovered_name == 'L1'
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_auto_mousemove_on_a_line_body_keeps_the_cross(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        overlay = _ensure_overlay(viewport)
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('auto')
        viewport._apply_entity_hover_cursor(None)
        # EventFilter order: hover first, then snap. (0.010, 0) is on
        # L1, 10 mm from A / midpoint / origin — curve hit, snap miss.
        viewport.apply_entity_hover_uv((0.010, 0.0))
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
        assert overlay.hovered_name == 'L1'
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_draft_mousemove_on_a_line_body_keeps_the_cross(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        overlay = _ensure_overlay(viewport)
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('polygon')
        session = viewport._draw_session
        assert session is not None
        session.press((0.020, 0.020), (0.0, 0.0))
        assert session.draft is not None
        viewport._apply_entity_hover_cursor(None)
        viewport.apply_entity_hover_uv((0.010, 0.0))
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
        assert overlay.hovered_name == 'L1'
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_snap_uv_keeps_the_3118_gated_cursor_rules(qapp):
    """QA2 A2 / #3122: draw tools keep Cross; kind badge only in select."""
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        overlay = _ensure_overlay(viewport)
        line = _line(LINE)
        viewport.set_overlay_lines((line,))

        window._set_sketch_tool('line')
        assert viewport._entity_hover_select_state() is False
        viewport._apply_entity_hover_cursor(None)
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        viewport.apply_entity_hover_uv((0.010, 0.0))
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
        assert overlay.hovered_name == 'L1'
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor

        window._set_sketch_tool('auto')
        assert viewport._entity_hover_select_state() is False
        viewport._apply_entity_hover_cursor(None)
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor

        window._set_sketch_tool('select')
        assert viewport._entity_hover_select_state() is True
        viewport._apply_entity_hover_cursor(None)
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        _assert_badge_cursor(viewport, 'point')
    finally:
        closing(window, destroy=True)


def test_no_draw_tool_hover_uses_the_kind_badge(qapp):
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool('select')
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        _assert_badge_cursor(viewport, 'point')
        mid = (
            (line.start_uv[0] + line.end_uv[0]) * 0.5,
            (line.start_uv[1] + line.end_uv[1]) * 0.5,
        )
        _uv, target = viewport._snap_uv(mid)
        assert target is not None
        _assert_badge_cursor(viewport, 'midpoint')
    finally:
        closing(window, destroy=True)


def test_hover_stroke_is_orange_and_thicker_than_selected(qapp):
    overlay = SketchOverlay()
    try:
        line = _line(LINE)
        overlay.set_entity_hover(EntityHover(
            entity=line, badge='line', kind='line'))
        hover = overlay._entity_pen(None, line, suppressed=False)
        assert (hover.color().red(), hover.color().green(),
                hover.color().blue(), hover.color().alpha()) == HOVER_STROKE_RGBA
        assert hover.widthF() == HOVER_STROKE_WIDTH
        overlay.set_entity_hover(None)
        overlay.set_selected_names(['L1'])
        selected = overlay._entity_pen(None, line, suppressed=False)
        assert selected.widthF() == 2.5
        assert hover.widthF() > selected.widthF()
        assert hover.color() != selected.color()
    finally:
        overlay.deleteLater()


def test_construction_stroke_is_dashed_mauve(qapp):
    overlay = SketchOverlay()
    try:
        source = LINE.replace(
            "L1 = sk.line(A, B, name='L1')",
            "L1 = sk.line(A, B, name='L1')\n"
            "    CL = sk.construction(L1, name='CL')")
        alias = _line(source, name='CL')
        pen = overlay._entity_pen(None, alias, suppressed=False)
        assert pen.style() == Qt.PenStyle.DashDotLine
        assert (pen.color().red(), pen.color().green(),
                pen.color().blue(), pen.color().alpha()) == CONSTRUCTION_STROKE_RGBA
        from kenforma.ui.sketch_entity_feedback import CONSTRUCTION_STROKE_WIDTH
        assert pen.widthF() == CONSTRUCTION_STROKE_WIDTH
    finally:
        overlay.deleteLater()
