"""
#3360 callout wiring. Qt, no display marker.

Paint after isolation, lock badge, committed ink, double-click edit,
status order, and the keep-after-exit toggle.
"""

from __future__ import annotations

from types import SimpleNamespace

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                     # noqa: E402
from PyQt6.QtGui import QImage, QMouseEvent                      # noqa: E402
from PyQt6.QtTest import QTest                                   # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                # noqa: E402

from kenforma.geometry.sketch_frame import sketch_plane_frame    # noqa: E402
from kenforma.sketch import Sketch                               # noqa: E402
from kenforma.ui.dimension_drag import DimensionBox              # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow            # noqa: E402
from kenforma.ui.sketch_constraint import OverlayLine            # noqa: E402
from kenforma.ui.sketch_dimension import (                       # noqa: E402
    DRIVING_RGBA, HOVER_RGBA, REFERENCE_RGBA,
    SKETCH_DIMENSIONS_MENU_LABEL, SKETCH_DIMENSIONS_MENU_TOOLTIP,
)
from kenforma.ui.sketch_dimension_infer import MSG_OVERDEFINE     # noqa: E402
from kenforma.ui.sketch_dimension_paint import (                 # noqa: E402
    lock_badge_rect, paint_committed_dimension, paint_dimension_preview,
)
from kenforma.ui.sketch_normal_to import (                       # noqa: E402
    _apply_entry_visibility, _set_overlay_isolation,
)
from kenforma.ui.sketch_on_plane import place_on_standard        # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay             # noqa: E402
from kenforma.ui.sketch_smart_dimension import (                 # noqa: E402
    LOCK_LINE, MSG_NUMBER, PLACING, HoverChoice, SmartDimensionSession,
)
from kenforma.ui.viewport import KenformaViewport                 # noqa: E402
from kenforma.units import UnitSystem, mm                        # noqa: E402


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


class _Camera:
    def __init__(self):
        import numpy as np
        self._pos = np.array([0.025, -0.12, 0.18], dtype=np.float64)
        self.target = np.array([0.025, 0.0, 0.0], dtype=np.float64)
        self.fov = 35.0
        self.distance = 0.22

    def position(self):
        return self._pos


class _Paint:
    """Records ink-pen draws. Halo/casing strokes are not count pins."""

    def __init__(self):
        self.texts = []
        self.colors = []
        self.rects = 0
        self.arcs = 0
        self._color = None

    def _pen_is_halo(self):
        from kenforma.ui.sketch_dimension import dimension_halo_rgba
        return self._color == tuple(dimension_halo_rgba())

    def save(self):
        return None

    def restore(self):
        return None

    def setPen(self, pen):
        color = getattr(pen, 'color', lambda: None)()
        if color is None:
            return
        self._color = (
            color.red(), color.green(), color.blue(), color.alpha())
        self.colors.append(self._color)

    def setBrush(self, *args):
        return None

    def setFont(self, *args):
        return None

    def font(self):
        from PyQt6.QtGui import QFont
        return QFont()

    def setRenderHint(self, *args):
        return None

    def drawLine(self, *args):
        return None

    def drawLines(self, *args):
        return None

    def drawStaticText(self, x, y, text):
        if self._pen_is_halo():
            return
        raw = text.text() if hasattr(text, 'text') else text
        self.texts.append(str(raw))
        if self._color is not None:
            self.colors.append(self._color)

    def drawPolygon(self, *args):
        return None

    def drawArc(self, *args):
        if self._pen_is_halo():
            return
        self.arcs += 1

    def drawEllipse(self, *args):
        return None

    def drawRect(self, *args):
        return None

    def drawRoundedRect(self, *args):
        self.rects += 1

    def drawText(self, *args):
        if self._pen_is_halo():
            return
        self.texts.append(str(args[-1]))
        if self._color is not None:
            self.colors.append(self._color)

    def drawPath(self, *args):
        return None

    def pen(self):
        from PyQt6.QtGui import QColor, QPen
        if self._color is None:
            return QPen()
        return QPen(QColor(*self._color))


def _overlay():
    widget = SketchOverlay()
    widget.resize(800, 600)
    widget.set_camera(_Camera())
    widget.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
    return widget


def _session_line():
    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    return sk\n'
    )
    sketch = Sketch('plate', UnitSystem('mm', 'degree'))
    start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
    end = sketch.point(50.0 * mm, 0.0 * mm, name='B')
    drawn = sketch.line(start, end, name='L1')
    sketch.constrain(sketch.length(drawn) == 50.0 * mm)
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))
    session = SmartDimensionSession(source, place_on_standard('xy'), sketch)
    return session, line, sketch


def test_preview_and_lock_badge_paint_after_isolation():
    """#3360 / #3361 (a). Isolation must not swallow the sitting callout."""
    _qapp()
    session, line, _sketch = _session_line()
    overlay = _overlay()
    try:
        viewport = SimpleNamespace(
            _sketch_overlay=lambda: overlay, _previews={},
            _gl_widget=SimpleNamespace(_overlay=overlay),
            set_axis_triad_session_hidden=None,
            set_sketch_session_display=None,
            set_presentation_visible=None,
            _feature_tree_widget=None,
        )
        _apply_entry_visibility(SimpleNamespace(
            _last_part=None,
            _viewport=viewport,
            set_pmi_session_hidden=lambda _hide: None,
        ), None)
        assert overlay._hide_dimensions is True
        assert overlay.committed_dimensions_visible() is True
        session.start([line])
        session.pointer_px = (48, 40)
        session.move(HoverChoice(badge='↔'), (0.025, 0.02))
        session.right_click()
        preview = session.preview_state()
        assert preview.locked is True
        overlay.set_dimension_preview(preview)
        recorded = _Paint()
        paint_dimension_preview(
            recorded, preview, lambda u, v: (u * 4000.0, 80.0 - v * 4000.0),
            pointer_px=(48, 40))
        assert recorded.rects >= 1
        image = QImage(overlay.size(), QImage.Format.Format_ARGB32)
        image.fill(0xFF11111B)
        overlay.render(image)
        peach = 0
        for y in range(0, image.height(), 2):
            for x in range(0, image.width(), 2):
                color = image.pixelColor(x, y)
                if (color.red() > 120 and color.green() > 100
                        and color.red() > color.blue() + 15):
                    peach += 1
        assert peach > 10
    finally:
        overlay.deleteLater()


def test_committed_pass_paints_driving_blue_and_driven_grey():
    driving = DimensionBox(
        index=0, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 8.0), length_mm=50.0, drawn_mm=50.0)
    driven = DimensionBox(
        index=1, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 16.0), length_mm=50.0, drawn_mm=50.0,
        reference=True)
    rec = _Paint()

    def project(u, v):
        return (u * 4000.0, 80.0 - v * 4000.0)

    paint_committed_dimension(rec, driving, project)
    assert DRIVING_RGBA in rec.colors
    rec = _Paint()
    paint_committed_dimension(rec, driven, project)
    assert REFERENCE_RGBA in rec.colors
    assert any('(' in text for text in rec.texts)
    rec = _Paint()
    paint_committed_dimension(rec, driving, project, hover=True)
    assert HOVER_RGBA in rec.colors
    assert DRIVING_RGBA not in rec.colors


def test_fifty_dims_paint_without_the_isolation_gate():
    _qapp()
    overlay = _overlay()
    try:
        overlay._hide_dimensions = True
        boxes = [
            DimensionBox(
                index=i, label=f'L{i}', a=(0.0, float(i)),
                b=(50.0, float(i)), text_pos=(25.0, float(i) + 8.0),
                length_mm=50.0, drawn_mm=50.0)
            for i in range(50)
        ]
        rec = _Paint()

        def project(u, v):
            return (u * 2000.0, 40.0 + v * 10.0)

        for box in boxes:
            paint_committed_dimension(rec, box, project)
        assert overlay.committed_dimensions_visible() is True
        # Ink-pen captions only. Halo redraws each value at 4 offsets.
        assert rec.texts.count('50.00') == 50
        assert rec.colors.count(DRIVING_RGBA) >= 50
    finally:
        overlay.deleteLater()


def test_status_warning_beats_lock_on_the_window():
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        session = SmartDimensionSession(
            'from kenforma.units import mm\n', place_on_standard('xy'))
        session._locked = True
        session.field_warning = MSG_NUMBER
        session.notice = ''
        session.hint = LOCK_LINE
        window._smart_session = session
        window._show_dimension_status()
        assert window._statusbar._msg_label.text() == MSG_NUMBER
    finally:
        closing(window, destroy=True)


def test_double_click_label_opens_value_box():
    _qapp()
    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    return sk\n'
        'part.extrude(sketch, depth=10 * mm)\n'
    )
    with without_gl():
        window = KenformaMainWindow()
    try:
        window._editor.setText(source)
        window._viewport.set_sketch_plane(place_on_standard('xy'))
        window._run_now()
        window.show()
        QApplication.processEvents()
        assert QTest.qWaitForWindowExposed(window, 3000)
        sketch = window._sitting_live_sketch()
        assert sketch is not None
        index = next(
            i for i, expr in enumerate(sketch.constraints)
            if getattr(expr, 'kind', '') == 'length')
        event = QMouseEvent(
            QEvent.Type.MouseButtonDblClick, QPointF(10, 10),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier)
        window._viewport._sitting_dimension_at = lambda uv: SimpleNamespace(
            index=index)
        assert window._viewport._request_dimension_edit_at_event(event) is True
        box = window._dimension_value
        assert box is not None and box.isVisible()
        assert '50' in box.text()
    finally:
        closing(window, destroy=True)


def test_exit_hides_dims_toggle_keeps_them():
    _qapp()
    overlay = _overlay()
    try:
        overlay._hide_dimensions = True
        assert overlay.committed_dimensions_visible() is True
        overlay.clear_sketch_frame()
        assert overlay.committed_dimensions_visible() is False
        overlay.set_sketch_dimensions_visible(True)
        assert overlay.committed_dimensions_visible() is True
        overlay._hide_dimensions = True
        assert overlay.committed_dimensions_visible() is True
    finally:
        overlay.deleteLater()


class _StubGL(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.resize(800, 600)
        self._overlay = SimpleNamespace(
            set_dimension_hover=lambda index: setattr(
                self._overlay, '_dimension_hover_index',
                None if index is None else int(index)),
            _dimension_hover_index=None,
        )


def _mouse(widget, kind, x=40, y=40, button=None):
    if button is None:
        button = Qt.MouseButton.LeftButton
    pos = QPointF(float(x), float(y))
    buttons = (
        Qt.MouseButton.NoButton if kind == QEvent.Type.MouseButtonRelease
        else button)
    if kind == QEvent.Type.MouseMove:
        buttons = Qt.MouseButton.NoButton
        button = Qt.MouseButton.NoButton
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def test_rmb_lock_then_overdefine_then_lock_line():
    """UI T1. Real RMB lock, then MSG_OVERDEFINE, then LOCK_LINE."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        vp = window._viewport
        gl = _StubGL(vp)
        vp._gl_widget = gl
        vp.set_smart_dimension(True)
        vp.set_sketch_plane(place_on_standard('xy'))
        session, line, _sketch = _session_line()
        session.start([line])
        session.state = PLACING
        window._smart_session = session
        vp._smart_session = session

        def handler(phase, event):
            if phase == 'right':
                session.right_click()
            window._show_dimension_status()

        vp._smart_dimension_handler = handler
        assert vp.eventFilter(
            gl, _mouse(gl, QEvent.Type.MouseButtonPress, button=Qt.MouseButton.RightButton))
        assert vp.eventFilter(
            gl, _mouse(gl, QEvent.Type.MouseButtonRelease, button=Qt.MouseButton.RightButton))
        assert session.locked is True
        window._show_dimension_status()
        assert window._statusbar._msg_label.text() == LOCK_LINE
        session.notice = MSG_OVERDEFINE
        window._show_dimension_status()
        assert window._statusbar._msg_label.text() == MSG_OVERDEFINE
        session.notice = ''
        window._show_dimension_status()
        assert window._statusbar._msg_label.text() == LOCK_LINE
    finally:
        closing(window, destroy=True)


def _viewport_with_dim(index=3):
    vp = KenformaViewport()
    gl = _StubGL(vp)
    vp._gl_widget = gl
    vp._sitting_dimension_at = lambda uv: SimpleNamespace(index=index)
    caught = []
    vp.sketch_dimension_edit_requested.connect(
        lambda i, sketch: caught.append(i))
    return vp, gl, caught


def test_event_filter_double_click_smart_dimension_emits_index():
    """UI T2 / QA2. Smart Dimension on: real DblClick fires the label index."""
    _qapp()
    vp, gl, caught = _viewport_with_dim(4)
    try:
        vp.set_smart_dimension(True)
        taken = vp.eventFilter(
            gl, _mouse(gl, QEvent.Type.MouseButtonDblClick))
        assert taken is True
        assert caught == [4]
    finally:
        vp.close()


def test_event_filter_double_click_draw_mode_emits_index():
    """UI T2 / QA2. Draw mode: real DblClick fires the label index."""
    _qapp()
    vp, gl, caught = _viewport_with_dim(5)
    try:
        vp.set_smart_dimension(False)
        vp._sketch_draw_mode = True
        vp._sketch_tool = 'line'
        vp._draw_session = SimpleNamespace(draft=None)
        taken = vp.eventFilter(
            gl, _mouse(gl, QEvent.Type.MouseButtonDblClick))
        assert taken is True
        assert caught == [5]
    finally:
        vp.close()


def test_event_filter_double_click_select_mode_emits_index():
    """UI T2 / QA2. Select mode: real DblClick fires the label index."""
    _qapp()
    vp, gl, caught = _viewport_with_dim(6)
    try:
        vp.set_smart_dimension(False)
        vp._sketch_draw_mode = False
        vp._sketch_tool = 'select'
        vp.set_sketch_plane(place_on_standard('xy'))
        taken = vp.eventFilter(
            gl, _mouse(gl, QEvent.Type.MouseButtonDblClick))
        assert taken is True
        assert caught == [6]
    finally:
        vp.close()


def test_event_filter_select_move_sets_dimension_hover_index():
    """UI T2 / QA2. Select-mode move records ``_dimension_hover_index``."""
    _qapp()
    vp, gl, _caught = _viewport_with_dim(7)
    try:
        vp.set_smart_dimension(False)
        vp._sketch_tool = 'select'
        vp.set_sketch_plane(place_on_standard('xy'))
        overlay = SketchOverlay()
        gl._overlay = overlay
        taken = vp.eventFilter(gl, _mouse(gl, QEvent.Type.MouseMove))
        assert taken is False
        assert overlay._dimension_hover_index == 7
    finally:
        overlay.deleteLater()
        vp.close()


def test_view_menu_sketch_dimensions_label_tooltip_default_off():
    """UI T3. The View-menu action carries the label, tooltip, and off."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        action = window._sketch_dimensions_action
        assert action.text() == SKETCH_DIMENSIONS_MENU_LABEL
        assert action.toolTip() == SKETCH_DIMENSIONS_MENU_TOOLTIP
        assert action.isChecked() is False
        view = next(
            item for item in window.menuBar().actions()
            if item.text().replace('&', '') == 'View')
        assert action in view.menu().actions()
    finally:
        closing(window, destroy=True)


def test_isolation_hides_only_the_other_preview():
    """QA2. Two previews, one sitting: only the other hides."""
    _qapp()
    overlay = _overlay()
    sitting = SimpleNamespace(_hide_dimensions=False)
    other = SimpleNamespace(_hide_dimensions=False)
    try:
        overlay._sitting_sketch_feature = lambda: SimpleNamespace(name='Pad')
        viewport = SimpleNamespace(
            _sketch_overlay=lambda: overlay,
            _previews={'Pad': sitting, 'Boss': other},
            _gl_widget=SimpleNamespace(_overlay=overlay),
        )
        _set_overlay_isolation(viewport, hide=True)
        assert sitting._hide_dimensions is False
        assert other._hide_dimensions is True
        overlay.set_sketch_dimensions_visible(True)
        _set_overlay_isolation(viewport, hide=False)
        assert sitting._hide_dimensions is False
        assert other._hide_dimensions is False
    finally:
        overlay.deleteLater()


def test_toggle_on_then_sit_overlay_reports_visible():
    """QA2. Toggle on, then sit: the overlay reports committed dims visible."""
    _qapp()
    overlay = _overlay()
    try:
        overlay.clear_sketch_frame()
        overlay.set_sketch_dimensions_visible(True)
        assert overlay.committed_dimensions_visible() is True
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay._hide_dimensions = True
        assert overlay.committed_dimensions_visible() is True
    finally:
        overlay.deleteLater()


def test_set_sketch_plane_pushes_the_stored_toggle():
    """QA2 B3(a). Sit through ``set_sketch_plane`` keeps the toggle on."""
    _qapp()
    vp = KenformaViewport()
    overlay = SketchOverlay()
    gl = _StubGL(vp)
    gl._overlay = overlay
    vp._gl_widget = gl
    try:
        vp.set_sketch_dimensions_visible(True)
        overlay._show_sketch_dimensions = False
        assert vp.set_sketch_plane(place_on_standard('xy')) is True
        assert overlay._show_sketch_dimensions is True
        assert overlay.sketch_dimensions_visible() is True
    finally:
        overlay.deleteLater()
        vp.close()


def _identity_mvp(w=800, h=600):
    import math
    import numpy as np

    eye = np.array([0.025, -0.12, 0.18], dtype=np.float64)
    tgt = np.array([0.025, 0.0, 0.0], dtype=np.float64)
    up = np.array([0.0, 0.0, 1.0])
    forward = tgt - eye
    forward /= np.linalg.norm(forward)
    side = np.cross(forward, up)
    side /= np.linalg.norm(side)
    lift = np.cross(side, forward)
    view = np.eye(4)
    view[0, :3], view[1, :3], view[2, :3] = side, lift, -forward
    view[:3, 3] = -view[:3, :3] @ eye
    fy = 1 / math.tan(math.radians(22.5))
    proj = np.zeros((4, 4))
    proj[0, 0] = fy / (w / h)
    proj[1, 1] = fy
    proj[2, 2] = -1
    proj[3, 2] = -1
    return proj @ view


def _orbit_mvp(angle, w=800, h=600):
    import math
    import numpy as np

    eye = np.array([
        0.06 + 0.2 * math.cos(angle),
        0.03 + 0.2 * math.sin(angle),
        0.15,
    ], dtype=np.float64)
    tgt = np.array([0.06, 0.03, 0.0], dtype=np.float64)
    up = np.array([0.0, 0.0, 1.0])
    forward = tgt - eye
    forward /= np.linalg.norm(forward)
    side = np.cross(forward, up)
    side /= np.linalg.norm(side)
    lift = np.cross(side, forward)
    view = np.eye(4)
    view[0, :3], view[1, :3], view[2, :3] = side, lift, -forward
    view[:3, 3] = -view[:3, :3] @ eye
    fy = 1 / math.tan(math.radians(22.5))
    proj = np.zeros((4, 4))
    proj[0, 0] = fy / (w / h)
    proj[1, 1] = fy
    proj[2, 2] = -1
    proj[3, 2] = -1
    return proj @ view


def test_cache_invalidates_when_endpoint_moves():
    """QA2 B2 / UI B2. Same dim values, moved endpoint: projections change."""
    _qapp()
    overlay = _overlay()
    frame = overlay._active_frame
    start = SimpleNamespace(x=0.0, y=0.0)
    end = SimpleNamespace(x=0.050, y=0.0)
    line = SimpleNamespace(name='L1', start=start, end=end)
    sketch = SimpleNamespace(constraints=[SimpleNamespace(
        kind='length', lhs=line, rhs=None,
        value=50.0 * mm,
        is_reference=False, reported_value=None, origin=None, label_at=None,
    )])
    overlay._dimension_findings = lambda sk: None
    overlay._solved_sketch = sketch
    try:
        first = overlay._cached_committed_projections(
            sketch, frame, _identity_mvp(), 800, 600)
        assert first
        before = first[0].lines
        end.x = 0.080
        second = overlay._cached_committed_projections(
            sketch, frame, _identity_mvp(), 800, 600)
        assert second
        assert second[0].lines != before
    finally:
        overlay.deleteLater()


def test_cache_invalidates_when_mvp_changes():
    """QA2 B2. A new camera / MVP must not reuse the old projection."""
    _qapp()
    overlay = _overlay()
    frame = overlay._active_frame
    line = SimpleNamespace(
        name='L1',
        start=SimpleNamespace(x=0.0, y=0.0),
        end=SimpleNamespace(x=0.050, y=0.0),
    )
    sketch = SimpleNamespace(constraints=[SimpleNamespace(
        kind='length', lhs=line, rhs=None,
        value=50.0 * mm,
        is_reference=False, reported_value=None, origin=None, label_at=None,
    )])
    overlay._dimension_findings = lambda sk: None
    overlay._solved_sketch = sketch
    try:
        first = overlay._cached_committed_projections(
            sketch, frame, _identity_mvp(), 800, 600)
        second = overlay._cached_committed_projections(
            sketch, frame, _orbit_mvp(1.2), 800, 600)
        assert first and second
        assert first[0].lines != second[0].lines
    finally:
        overlay.deleteLater()


TWO_XY_DIMS = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n"
    "part = Part(name='plate')\n"
    "@part.sketch(part.XY_plane)\ndef profile(sk):\n"
    "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
    "    B = sk.point(50.0 * mm, 0.0 * mm, name='B')\n"
    "    L1 = sk.line(A, B, name='L1')\n"
    "    sk.constrain(sk.length(L1) == 50.0 * mm)\n"
    "    return sk\n"
    "@part.sketch(part.XY_plane)\ndef other(sk):\n"
    "    C = sk.point(0.0 * mm, 20.0 * mm, name='C')\n"
    "    D = sk.point(40.0 * mm, 20.0 * mm, name='D')\n"
    "    L2 = sk.line(C, D, name='L2')\n"
    "    sk.constrain(sk.length(L2) == 40.0 * mm)\n"
    "    return sk\n"
    "profile()\nother()\n"
)


def test_two_xy_double_click_edits_the_pinned_sketch():
    """#3378 identity. Two sketches on XY: sit by lineno, edit that sketch."""
    from kenforma.ui.sketch_dimension import dimension_boxes
    from kenforma.ui.sketch_dof import sitting_feature, sitting_sketch
    from kenforma.ui.sketch_on_plane import pin_placed
    from kenforma.units import execute_kenforma_source

    _qapp()
    part = execute_kenforma_source(TWO_XY_DIMS)['part']
    feats = [feat for feat in part.features if feat.kind == 'sketch']
    feats.sort(key=lambda feat: int(getattr(feat, 'lineno', 0) or 0))
    profile_feat, other_feat = feats[0], feats[1]
    placed = pin_placed(place_on_standard('xy'), profile_feat)
    assert sitting_feature(part, placed) is profile_feat
    assert sitting_sketch(part, placed, feature=profile_feat) is (
        profile_feat.params['sketch'])
    assert sitting_sketch(part, placed) is not other_feat.params['sketch']
    boxes = dimension_boxes(profile_feat.params['sketch'])
    assert boxes
    uv = (boxes[0].text_pos[0] / 1000.0, boxes[0].text_pos[1] / 1000.0)
    vp, gl, caught = _viewport_with_dim(boxes[0].index)
    try:
        vp._part = part
        assert vp.set_sketch_plane(placed, feature=profile_feat) is True
        assert vp._sitting_feature is profile_feat
        vp._uv_at_event = lambda event: uv
        del vp._sitting_dimension_at
        vp.set_smart_dimension(True)
        caught.clear()
        sketches = []
        vp.sketch_dimension_edit_requested.connect(
            lambda index, sketch: sketches.append(sketch))
        taken = vp.eventFilter(
            gl, _mouse(gl, QEvent.Type.MouseButtonDblClick))
        assert taken is True
        assert caught == [boxes[0].index]
        assert sketches == [profile_feat.params['sketch']]
        assert sketches[0] is not other_feat.params['sketch']
    finally:
        vp.close()


def test_hover_lock_badge_sets_tooltip():
    """#3421 item 4. Hover the painted padlock → lock / right-click unlock."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        vp = window._viewport
        gl = _StubGL(vp)
        vp._gl_widget = gl
        vp.set_smart_dimension(True)
        session, line, _sketch = _session_line()
        session.start([line])
        session.pointer_px = (48, 40)
        session.right_click()
        assert session.locked is True
        window._smart_session = session
        vp._smart_session = session
        x, y, w, h = lock_badge_rect((48, 40))
        hx, hy = x + w // 2, y + h // 2
        assert vp._apply_lock_badge_hover(_mouse(gl, QEvent.Type.MouseMove, hx, hy))
        assert vp.toolTip() == LOCK_LINE
        assert gl.toolTip() == LOCK_LINE
        vp._apply_lock_badge_hover(_mouse(gl, QEvent.Type.MouseMove, 48, 40))
        assert vp.toolTip() == ''
    finally:
        closing(window, destroy=True)


def test_value_box_shows_lock_checkbox():
    """#3421 item 4. The value box has a visible lock control, not status-only."""
    from PyQt6.QtWidgets import QCheckBox

    from kenforma.ui.sketch_dimension_infer import HoverChoice as _Hover

    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        session, line, _sketch = _session_line()
        session.start([line])
        session.right_click()
        session.press(_Hover(), (0.025, 0.02))
        assert session.state == 'value'
        assert session.locked is True
        window._smart_session = session
        window._dimension_anchor = (180, 90)
        window.show()
        QApplication.processEvents()
        window._sync_dimension_box()
        box = window._dimension_value
        lock = window._dimension_lock
        assert box is not None and box.isVisible()
        assert isinstance(lock, QCheckBox)
        assert lock.objectName() == 'smart-dimension-lock'
        assert lock.isVisible()
        assert lock.isChecked() is True
        assert lock.toolTip() == LOCK_LINE
        assert box.toolTip() == LOCK_LINE
    finally:
        closing(window, destroy=True)
