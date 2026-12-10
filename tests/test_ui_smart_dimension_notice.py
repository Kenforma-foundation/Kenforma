"""
S2c notice, window wiring, and label-drag. Real Qt, no display marker.
"""

from __future__ import annotations

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                       # noqa: E402
from PyQt6.QtGui import QEnterEvent, QKeyEvent, QMouseEvent        # noqa: E402
from PyQt6.QtTest import QTest                                     # noqa: E402
from PyQt6.QtWidgets import QApplication, QPushButton, QWidget  # noqa: E402

from kenforma.sketch import Sketch, SketchPlane                    # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow              # noqa: E402
from kenforma.ui.sketch_dimension_infer import (                   # noqa: E402
    MSG_DELIBERATE_REFERENCE, MSG_MAKE_DRIVING, MSG_OVERDEFINE,
)
from kenforma.ui.sketch_dimension_notice import (                  # noqa: E402
    NOTICE_FADE_MS, attach_overdefine_notice,
)
from kenforma.ui.sketch_constraint import OverlayLine              # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard          # noqa: E402
from kenforma.ui.sketch_smart_dimension import (                   # noqa: E402
    HoverChoice, OverdefineNotice, SmartDimensionSession,
)
from kenforma.units import UnitSystem, mm                          # noqa: E402
from tests.test_ui_smart_dimension_p0 import _bind_sitting          # noqa: E402

RECT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(bottom) == 40.0 * mm,
        sk.length(left) == 20.0 * mm,
    )
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _line(name, start, end, start_name='A', end_name='B'):
    return OverlayLine(name, start_name, end_name, start, end)


def _rect_sketch():
    sk = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(40.0 * mm, 20.0 * mm, name='C')
    d = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    left = sk.line(d, a, name='left')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(bottom) == 40.0 * mm,
        sk.length(left) == 20.0 * mm,
    )
    return sk


def _place_and_open(session, overlay, cursor=(0.02, 0.01)):
    session.start([overlay])
    session.press(HoverChoice(), cursor)
    assert session.state == 'value', session.notice


_APP = None


def _qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def test_overdefine_notice_never_takes_focus_fades_and_holds_on_hover():
    """UX8. Real enter/leave events. No monkeypatched hover."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    bar = None
    try:
        parent = getattr(window, '_viewport', None) or window
        editor = window._editor
        clicked = []

        def on_make():
            clicked.append(1)

        window.show()
        bar = attach_overdefine_notice(parent, on_make_driving=on_make)
        window.activateWindow()
        editor.setFocus()
        QApplication.processEvents()

        notice = OverdefineNotice(text=MSG_OVERDEFINE, action=MSG_MAKE_DRIVING)
        bar.show_notice(notice)
        QApplication.processEvents()
        assert bar.isVisible()
        assert bar.focusPolicy() == Qt.FocusPolicy.NoFocus
        button = bar.findChild(QWidget, 'smart-dimension-make-driving')
        assert button is not None
        assert button.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert not bar.hasFocus()
        assert QApplication.focusWidget() is not bar
        assert QApplication.focusWidget() is not button
        assert bar.y() >= 32
        assert bar.y() != 28

        fade = bar._fade
        assert fade.isActive()
        assert fade.interval() == NOTICE_FADE_MS

        enter = QEnterEvent(QPointF(4, 4), QPointF(4, 4), QPointF(4, 4))
        QApplication.sendEvent(bar, enter)
        QApplication.processEvents()
        assert not fade.isActive()
        # Keep the product interval while parked. Hardware quick 41363404477
        # shrank it to 20 ms before Leave; processEvents then fired hide()
        # and ``isActive()`` was already False.
        QTest.qWait(50)
        assert bar.isVisible()

        leave = QEvent(QEvent.Type.Leave)
        QApplication.sendEvent(bar, leave)
        QApplication.processEvents()
        assert fade.isActive()
        assert fade.interval() == NOTICE_FADE_MS
        fade.setInterval(20)
        QTest.qWait(50)
        assert not bar.isVisible()

        fade.setInterval(NOTICE_FADE_MS)
        bar.show_notice(notice)
        editor.setFocus()
        QApplication.processEvents()
        button.click()
        QApplication.processEvents()
        assert clicked == [1]
        assert not bar.hasFocus()
        assert QApplication.focusWidget() is not bar
        assert QApplication.focusWidget() is not button
    finally:
        fade = getattr(bar, '_fade', None) if bar is not None else None
        if fade is not None:
            fade.stop()
        closing(window, destroy=True)


def test_dimension_commit_restores_viewport_focus():
    """QA: after commit, focus is the viewport or editor, not a tree eye."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        window.show()
        window.activateWindow()
        QApplication.processEvents()
        eye = QPushButton('👁', window)
        eye.setObjectName('feature-tree-eye')
        eye.show()

        sketch = _rect_sketch()
        session = SmartDimensionSession(RECT, _xy(), sketch)
        top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
        _place_and_open(session, top)
        window._smart_session = session
        window._editor.setText(RECT)
        _bind_sitting(window, sketch)

        def steal():
            eye.setFocus()

        window._run_now = steal
        eye.setFocus()
        QApplication.processEvents()
        window._smart_dimension_commit()
        QApplication.processEvents()
        focused = QApplication.focusWidget()
        assert focused is not eye
        assert focused in (
            window._viewport, window._editor, window._viewport._gl_widget)
    finally:
        closing(window, destroy=True)


def test_window_notice_make_driving_and_dof_report():
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        notice = OverdefineNotice(text=MSG_OVERDEFINE, action=MSG_MAKE_DRIVING)
        window.show()
        QApplication.processEvents()
        window._show_overdefine_notice(notice)
        bar = window._overdefine_notice
        assert bar is not None
        assert bar.isVisible()
        assert bar.findChild(QWidget, 'smart-dimension-overdefine-text') is not None
        window._hide_overdefine_notice()
        assert not bar.isVisible()

        sketch = _rect_sketch()
        session = SmartDimensionSession(RECT, _xy(), sketch)
        top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
        _place_and_open(session, top)
        window._smart_session = session
        window._editor.setText(RECT)
        _bind_sitting(window, sketch)

        class _Report:
            findings = ()

        class _Dof:
            def current_report(self):
                return _Report()

        window._viewport._dof = _Dof()
        assert window._existing_dof_report() is not None

        applied = []
        window._apply_dimension_source = lambda edit: applied.append(edit)
        edit = session.commit()
        window._editor.setText(edit.text)
        session.adopt(edit.text, sketch)
        window._make_dimension_driving()
        assert applied
        assert 'reference=True' not in applied[-1].text
    finally:
        closing(window, destroy=True)


def test_window_label_drag_writes_at():
    """UX1. The window drag path writes ``at=(x * mm, y * mm)``."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        source = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.length(L1) == 50.0 * mm)
    return sk
'''
        sketch = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(a, b, name='L1')
        sketch.constrain(sketch.length(line) == 50.0 * mm)
        session = SmartDimensionSession(source, _xy(), sketch)
        session.start()
        session.state = 'idle'
        session.active = True
        session._committed_call_line = None
        for index, text in enumerate(source.splitlines(), start=1):
            if 'sk.length(L1)' in text:
                session._committed_call_line = index
        window._smart_session = session
        window._editor.setText(source)
        _bind_sitting(window, sketch)
        window._apply_dimension_source = lambda edit: window._editor.setText(edit.text)

        from kenforma.ui.sketch_dimension import dimension_boxes

        boxes = dimension_boxes(sketch)
        assert boxes
        box = boxes[0]
        mid_m = (
            ((box.a[0] + box.b[0]) / 2.0) / 1000.0,
            ((box.a[1] + box.b[1]) / 2.0) / 1000.0,
        )
        # The grab is the drawn dim line (through text_pos), not a→b.
        press = (box.text_pos[0] / 1000.0, box.text_pos[1] / 1000.0)
        drop = (mid_m[0] + 0.004, mid_m[1] + 0.006)
        assert window._begin_dimension_label_drag(press) is True
        assert window._finish_dimension_label_drag(drop) is True
        text = window._editor.text()
        assert 'at=(4.0 * mm, 6.0 * mm)' in text
    finally:
        closing(window, destroy=True)


def test_preview_caption_drag_writes_at_not_the_value():
    """QA B1. The preview caption path must not go through apply_resize."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        source = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.length(L1) == 50.0 * mm)
    return sk
'''
        sketch = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(a, b, name='L1')
        sketch.constrain(sketch.length(line) == 50.0 * mm)
        window._smart_session = None
        window._editor.setText(source)
        _bind_sitting(window, sketch)
        window._apply_dimension_source = lambda edit: window._editor.setText(edit.text)

        from kenforma.ui.sketch_dimension import dimension_boxes

        boxes = dimension_boxes(sketch)
        assert boxes
        box = boxes[0]
        mid = ((box.a[0] + box.b[0]) / 2.0, (box.a[1] + box.b[1]) / 2.0)
        window._on_sketch_dimension_label_moved(box, mid[0] + 4.0, mid[1] + 6.0)
        text = window._editor.text()
        assert 'at=(4.0 * mm, 6.0 * mm)' in text
        assert '== 50.0 * mm' in text
    finally:
        closing(window, destroy=True)


LENGTH_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.length(L1) == 50.0 * mm)
    return sk
part.extrude(sketch, depth=10 * mm)
'''


def _mouse(widget, kind, point, button=Qt.MouseButton.LeftButton):
    return QMouseEvent(
        kind, QPointF(point),
        QPointF(widget.mapToGlobal(point.toPoint())),
        button, button, Qt.KeyboardModifier.NoModifier)


def _load_length_part(window):
    from kenforma.runner import KenformaRunner

    result = KenformaRunner().run_source(LENGTH_SRC)
    assert result.success and result.part is not None, result.errors
    window._editor.setText(LENGTH_SRC)
    window._last_part = result.part
    window._viewport._part = result.part
    window._viewport.load_part(result.part)
    feat = next(
        f for f in result.part.features if getattr(f, 'kind', '') == 'sketch')
    assert window._viewport.set_sketch_plane(
        place_on_standard('xy'), feature=feat) is True
    window._run_now = lambda: None
    return result.part


def test_window_pointer_down_drag_up_writes_at():
    """QA B1. Real pointer phases through the window, not `_begin`/`_finish`."""
    from kenforma.ui.sketch_dimension import dimension_boxes

    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        _load_length_part(window)
        assert window._start_smart_dimension() is True
        sketch = window._sitting_live_sketch()
        boxes = dimension_boxes(sketch)
        assert boxes
        box = boxes[0]
        press = (box.text_pos[0] / 1000.0, box.text_pos[1] / 1000.0)
        mid = (
            ((box.a[0] + box.b[0]) / 2.0) / 1000.0,
            ((box.a[1] + box.b[1]) / 2.0) / 1000.0,
        )
        drop = (mid[0] + 0.004, mid[1] + 0.006)

        def uv_at(event):
            kind = event.type()
            if kind == QEvent.Type.MouseButtonPress:
                return press
            return drop

        window._viewport._uv_at_event = uv_at
        point = QPointF(12.0, 12.0)
        assert window._viewport._smart_dimension_event(
            _mouse(window._viewport, QEvent.Type.MouseButtonPress, point))
        assert window._label_drag is not None
        window._viewport._smart_dimension_event(
            _mouse(window._viewport, QEvent.Type.MouseMove, QPointF(40.0, 28.0),
                   Qt.MouseButton.NoButton))
        assert window._viewport._smart_dimension_event(
            _mouse(window._viewport, QEvent.Type.MouseButtonRelease, QPointF(40.0, 28.0)))
        text = window._editor.text()
        assert 'at=(4.0 * mm, 6.0 * mm)' in text
        assert '== 50.0 * mm' in text
    finally:
        closing(window, destroy=True)


def test_preview_caption_signal_writes_at_end_to_end():
    """QA B1. Preview caption press/release emits through the viewport connect."""
    from kenforma.ui.sketch_preview import SketchPreviewWidget

    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    try:
        _load_length_part(window)
        window._smart_session = None
        preview = next(
            widget for widget in window._viewport._previews.values()
            if isinstance(widget, SketchPreviewWidget)
            and getattr(widget, '_dimensions', None)
        )
        preview.resize(600, 400)
        preview.show()
        QApplication.processEvents()
        preview.load_sketch(preview._sketch, preview._sketch_name)
        window._viewport.set_sketch_dimension_mode(True)
        box = preview._dimensions[0]
        assert preview._label_hit(
            preview._w2s(box.text_pos[0] / 1000.0, box.text_pos[1] / 1000.0),
            box)
        frm = preview._w2s(box.text_pos[0] / 1000.0, box.text_pos[1] / 1000.0)
        to = preview._w2s(
            (box.text_pos[0] + 8.0) / 1000.0,
            (box.text_pos[1] + 6.0) / 1000.0)
        preview.mousePressEvent(
            _mouse(preview, QEvent.Type.MouseButtonPress, frm))
        preview.mouseMoveEvent(
            _mouse(preview, QEvent.Type.MouseMove, to, Qt.MouseButton.NoButton))
        preview.mouseReleaseEvent(
            _mouse(preview, QEvent.Type.MouseButtonRelease, to))
        text = window._editor.text()
        assert 'at=' in text
        assert '== 50.0 * mm' in text
    finally:
        closing(window, destroy=True)


REF_LENGTH_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name='plate')
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.length(L1, reference=True) == 50.0 * mm)
    return sk
'''


def _reference_window(window):
    sketch = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
    a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
    b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
    line = sketch.line(a, b, name='L1')
    sketch.constrain(sketch.length(line, reference=True) == 50.0 * mm)
    session = SmartDimensionSession(REF_LENGTH_SRC, _xy(), sketch)
    session.start()
    session.state = 'idle'
    session.active = True
    session._committed_call_line = None
    for index, text in enumerate(REF_LENGTH_SRC.splitlines(), start=1):
        if 'sk.length(L1' in text:
            session._committed_call_line = index
    window._smart_session = session
    window._editor.setText(REF_LENGTH_SRC)
    _bind_sitting(window, sketch)
    window._apply_dimension_source = lambda edit: window._editor.setText(edit.text)
    return sketch, session


def test_reference_caption_drag_still_writes_at():
    """B3. Caption / ``at=`` drag stays live on a reference dimension."""
    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        sketch, _session = _reference_window(window)
        from kenforma.ui.sketch_dimension import dimension_boxes

        boxes = dimension_boxes(sketch)
        assert boxes
        box = boxes[0]
        assert box.reference is True
        mid_m = (
            ((box.a[0] + box.b[0]) / 2.0) / 1000.0,
            ((box.a[1] + box.b[1]) / 2.0) / 1000.0,
        )
        press = (box.text_pos[0] / 1000.0, box.text_pos[1] / 1000.0)
        drop = (mid_m[0] + 0.004, mid_m[1] + 0.006)
        assert window._begin_dimension_label_drag(press) is True
        assert window._finish_dimension_label_drag(drop) is True
        text = window._editor.text()
        assert 'at=(4.0 * mm, 6.0 * mm)' in text
        assert 'reference=True' in text
    finally:
        closing(window, destroy=True)


def test_reference_arrow_drag_writes_nothing():
    """B3. Resize handles are gone; an arrow drag does not write."""
    from kenforma.ui.sketch_preview import SketchPreviewWidget

    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        sketch, _session = _reference_window(window)
        writes = []
        real = window._editor.replace_spans

        def counted(edits, *, label, source_undo=None):
            writes.append(label)
            return real(edits, label=label, source_undo=source_undo)

        window._editor.replace_spans = counted
        preview = SketchPreviewWidget()
        preview.resize(600, 400)
        preview.load_sketch(sketch, 'sketch')
        preview.set_dimension_mode(True)
        preview.dimension_resized.connect(window._on_sketch_dimension_resized)
        box = preview._dimensions[0]
        assert box.reference is True
        (la, lb) = box.dim_line()
        # Near an arrow, not the caption (mid-span is text_pos).
        line_mm = (
            la[0] + 0.12 * (lb[0] - la[0]),
            la[1] + 0.12 * (lb[1] - la[1]),
        )
        frm = preview._w2s(line_mm[0] / 1000.0, line_mm[1] / 1000.0)
        to = preview._w2s(
            (line_mm[0] + 8.0) / 1000.0, line_mm[1] / 1000.0)
        assert preview._label_hit(frm, box) is False
        said = []
        preview.status_message.connect(said.append)
        preview.mousePressEvent(
            _mouse(preview, QEvent.Type.MouseButtonPress, frm))
        preview.mouseMoveEvent(
            _mouse(preview, QEvent.Type.MouseMove, to, Qt.MouseButton.NoButton))
        preview.mouseReleaseEvent(
            _mouse(preview, QEvent.Type.MouseButtonRelease, to))
        assert writes == []
        assert any('no drag handles' in msg for msg in said)
        assert 'at=' not in window._editor.text()
        assert '== 50.0 * mm' in window._editor.text()
        preview.deleteLater()
    finally:
        closing(window, destroy=True)


class _PaintRecorder:
    """Captures ``drawText`` and pen colour from ``paint_dimension_preview``."""

    def __init__(self):
        self.texts = []
        self.colors = []
        self.caption_pens = []
        self._color = None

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

    def drawPolygon(self, *args):
        return None

    def drawArc(self, *args):
        return None

    def drawEllipse(self, *args):
        return None

    def drawRect(self, *args):
        return None

    def drawText(self, *args):
        self.texts.append(str(args[-1]))
        if self._color is not None:
            self.colors.append(self._color)
            self.caption_pens.append(self._color)

    def drawPath(self, *args):
        return None

    def pen(self):
        from PyQt6.QtGui import QColor, QPen
        if self._color is None:
            return QPen()
        return QPen(QColor(*self._color))


def _record_preview_paint(preview):
    from kenforma.ui.sketch_dimension_paint import paint_dimension_preview

    recorder = _PaintRecorder()
    paint_dimension_preview(
        recorder, preview, lambda u, v: (u * 4000.0, -v * 4000.0),
        pointer_px=(12, 12))
    return recorder


def test_overdefine_preview_paint_draws_grey_paren_warning():
    """U4. The pending stroke is grey, alpha 153, and the caption has ⚠."""
    from kenforma.ui.sketch_dimension import REFERENCE_RGBA

    _qapp()
    sketch = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    preview = session.preview_state()
    assert preview.warning is True
    assert preview.reference is True
    recorded = _record_preview_paint(preview)
    assert any('(' in text and '⚠' in text for text in recorded.texts)
    assert REFERENCE_RGBA in recorded.colors


def test_alt_r_preview_paint_draws_grey_paren_without_warning():
    """U4. Alt+R reference paint is grey parentheses, no ⚠."""
    from kenforma.ui.sketch_dimension import REFERENCE_RGBA

    _qapp()
    sketch = Sketch('plate', UnitSystem('mm', 'degree'))
    a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
    b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
    sketch.line(a, b, name='L1')
    session = SmartDimensionSession(
        'from kenforma.units import mm\n', _xy(), sketch)
    overlay = _line('L1', (0.0, 0.0), (0.05, 0.0))
    session.start([overlay])
    session.press(HoverChoice())
    assert session.alt_r() is True
    preview = session.preview_state()
    assert preview.warning is False
    recorded = _record_preview_paint(preview)
    assert any('(' in text for text in recorded.texts)
    assert not any('⚠' in text for text in recorded.texts)
    assert REFERENCE_RGBA in recorded.colors


def test_draw_dimensions_paints_reference_grey_and_redundant_warning():
    """UX (3). ``_draw_dimensions`` strokes grey reference ink and ⚠."""
    from kenforma.ui.sketch_dimension import REFERENCE_RGBA
    from kenforma.ui.sketch_dof import DofSession
    from kenforma.ui.sketch_preview import SketchPreviewWidget
    from kenforma.units import execute_kenforma_source

    _qapp()
    widget = SketchPreviewWidget()
    widget.resize(600, 400)
    try:
        ref = Sketch('plate', UnitSystem('mm', 'degree'))
        a = ref.point(0.0 * mm, 0.0 * mm, name='A')
        b = ref.point(50.0 * mm, 0.0 * mm, name='B')
        line = ref.line(a, b, name='L1')
        ref.constrain(ref.length(line, reference=True) == 50.0 * mm)
        widget.load_sketch(ref, 'ref')
        recorded = _PaintRecorder()
        widget._draw_dimensions(recorded)
        assert any(
            '(' in text and not text.endswith('⚠')
            and pen == REFERENCE_RGBA
            for text, pen in zip(recorded.texts, recorded.caption_pens))

        source = (
            'from kenforma.units import mm, degree\n'
            'from kenforma.part import Part\n'
            'part = Part(name="plate")\n'
            '@part.sketch(part.XY_plane, name="profile")\n'
            'def profile(sk):\n'
            '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
            '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
            '    L1 = sk.line(A, B, name="L1")\n'
            '    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))\n'
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
            '    return sk\n'
            'profile()\n'
        )
        sketch = execute_kenforma_source(
            source, filename='two_len.kenforma')['part'].get_feature(
                'profile').params['sketch']
        # #3073 / #2868: freeze the session clock so automatic flush
        # cannot hit AUTOMATIC_DIAGNOSIS_BUDGET_S (0.200 s product).
        session = DofSession(clock=lambda: 0.0)
        session.select_sketch(sketch)
        session.flush()
        widget._dof_session = session
        widget.load_sketch(sketch, 'profile', findings=session.current_report().findings)
        recorded = _PaintRecorder()
        widget._draw_dimensions(recorded)
        assert any(text.endswith('⚠') for text in recorded.texts)
    finally:
        widget.deleteLater()


def test_preview_tab_load_passes_findings():
    """#2993 item 2. Preview-tab load_sketch keeps the DOF findings."""
    from kenforma.solver import entity_dof
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.viewport import KenformaViewport

    _qapp()
    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane, name="profile")\n'
        'def profile(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    return sk\n'
        'profile()\n'
    )
    part = execute_kenforma_source(source, filename='two_len.kenforma')['part']
    sketch = part.get_feature('profile').params['sketch']
    report = entity_dof(sketch)
    assert any(getattr(item, 'code', '') == 'redundant' for item in report.findings)

    viewport = KenformaViewport()
    viewport._get_or_create_gl = lambda: None
    viewport._gl_widget = None
    real = viewport._dof

    class _Wrap:
        def __getattr__(self, name):
            return getattr(real, name)

        @property
        def queued(self):
            return None

        def load_part(self, _sketch):
            return None

        def current_report(self):
            return report

    viewport._dof = _Wrap()
    try:
        viewport.load_part(part)
        preview = viewport._previews.get('profile')
        assert preview is not None
        assert any(getattr(box, 'warning', False) for box in preview._dimensions)
    finally:
        viewport.deleteLater()


def test_label_drag_boxes_carry_findings():
    """#2993 item 2. Label-drag hit-test uses the DOF findings."""
    from kenforma.solver import entity_dof
    from kenforma.units import execute_kenforma_source
    from kenforma.ui.sketch_dimension import dimension_boxes

    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    window._run_now = lambda: None
    try:
        source = (
            'from kenforma.units import mm, degree\n'
            'from kenforma.part import Part\n'
            'part = Part(name="plate")\n'
            '@part.sketch(part.XY_plane, name="profile")\n'
            'def profile(sk):\n'
            '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
            '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
            '    L1 = sk.line(A, B, name="L1")\n'
            '    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))\n'
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
            '    return sk\n'
            'profile()\n'
        )
        part = execute_kenforma_source(source, filename='two_len.kenforma')['part']
        sketch = part.get_feature('profile').params['sketch']
        report = entity_dof(sketch)
        session = SmartDimensionSession(source, _xy(), sketch)
        session.start()
        session.state = 'idle'
        session.active = True
        window._smart_session = session
        window._editor.setText(source)
        window._last_part = part
        window._viewport._part = part
        feat = part.get_feature('profile')
        assert window._viewport.set_sketch_plane(
            place_on_standard('xy'), feature=feat) is True

        class _Dof:
            def current_report(self):
                return report

        window._viewport._dof = _Dof()
        boxes = dimension_boxes(sketch, findings=report.findings)
        warned = [box for box in boxes if box.warning]
        assert warned
        box = warned[0]
        press = (box.text_pos[0] / 1000.0, box.text_pos[1] / 1000.0)
        assert window._begin_dimension_label_drag(press) is True
        grabbed = window._label_drag['box']
        assert grabbed.warning is True
        assert grabbed.index == box.index
    finally:
        closing(window, destroy=True)


def test_paint_sync_rebuilds_boxes_from_new_findings():
    """#2993 item 2. Paint sync applies findings when generation moves."""
    from kenforma.solver import entity_dof
    from kenforma.ui.sketch_preview import SketchPreviewWidget
    from kenforma.units import execute_kenforma_source

    _qapp()
    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane, name="profile")\n'
        'def profile(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    return sk\n'
        'profile()\n'
    )
    sketch = execute_kenforma_source(
        source, filename='two_len.kenforma')['part'].get_feature(
            'profile').params['sketch']
    report = entity_dof(sketch)
    widget = SketchPreviewWidget()
    widget.resize(600, 400)
    try:
        widget.load_sketch(sketch, 'profile')
        assert widget._dimensions
        assert all(not box.warning for box in widget._dimensions)

        class _Dof:
            generation = 2

            def current_report(self):
                return report

        widget._dof_session = _Dof()
        recorded = _PaintRecorder()
        widget._draw_dimensions(recorded)
        assert any(box.warning for box in widget._dimensions)
        assert any(text.endswith('⚠') for text in recorded.texts)
    finally:
        widget.deleteLater()


def test_findings_sync_remaps_the_grabbed_box():
    """#2993 item 2. Grab remap keeps the held index after a findings rebuild."""
    from kenforma.solver import entity_dof
    from kenforma.ui.sketch_preview import SketchPreviewWidget
    from kenforma.units import execute_kenforma_source

    _qapp()
    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane, name="profile")\n'
        'def profile(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    sk.constrain(sk.fixed_point(A), sk.horizontal(L1))\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n'
        '    return sk\n'
        'profile()\n'
    )
    sketch = execute_kenforma_source(
        source, filename='two_len.kenforma')['part'].get_feature(
            'profile').params['sketch']
    report = entity_dof(sketch)
    widget = SketchPreviewWidget()
    try:
        widget.load_sketch(sketch, 'profile')
        assert widget._dimensions
        old = widget._dimensions[0]
        widget._grabbed = old

        class _Dof:
            generation = 2

            def current_report(self):
                return report

        widget._dof_session = _Dof()
        widget._sync_dimension_findings()
        assert widget._grabbed is not old
        assert widget._grabbed.index == old.index
        assert widget._grabbed in widget._dimensions
    finally:
        widget.deleteLater()


def test_draw_dimensions_paints_peach_on_the_grabbed_box():
    """F2. A held box still paints peach after findings sync."""
    from kenforma.ui.sketch_dimension import SELECTED_RGBA
    from kenforma.ui.sketch_preview import SketchPreviewWidget

    _qapp()
    widget = SketchPreviewWidget()
    widget.resize(600, 400)
    try:
        sketch = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
        line = sketch.line(a, b, name='L1')
        sketch.constrain(sketch.length(line) == 50.0 * mm)
        widget.load_sketch(sketch, 'held')
        assert widget._dimensions
        widget._grabbed = widget._dimensions[0]
        recorded = _PaintRecorder()
        widget._draw_dimensions(recorded)
        peach = (*SELECTED_RGBA[:3], 230)
        assert peach in recorded.colors
    finally:
        widget.deleteLater()


def test_viewport_alt_r_toggles_reference_without_opening_run():
    """#2993 item 4. Viewport-focused Alt+R is the reference toggle.

    Run's menu title and shared action have no ``&R`` mnemonic. With
    Smart Dimension active and the viewport focused (value box not
    focused), Alt+R uses the existing session path and does not
    activate Run. Deliberate copy stays MSG_DELIBERATE_REFERENCE.
    """
    from kenforma.ui.menu_walk import strip_mnemonics
    from kenforma.ui.primary_chrome import CHORD_RUN

    _qapp()
    with without_gl():
        window = KenformaMainWindow()
    ran = []
    window._run_now = lambda: ran.append('run')
    try:
        assert window._run_action.text() == 'Run'
        assert '&' not in window._run_action.text()
        assert window._run_action.shortcut().toString() == CHORD_RUN
        run_menu = None
        for action in window.menuBar().actions():
            menu = action.menu()
            if menu is None:
                continue
            if strip_mnemonics(action.text()) == 'Run':
                assert action.text() == 'Run'
                assert menu.title() == 'Run'
                run_menu = menu
                break
        assert run_menu is not None
        shown = []
        run_menu.aboutToShow.connect(lambda: shown.append('menu'))

        sketch = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
        a = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        b = sketch.point(50.0 * mm, 0.0 * mm, name='B')
        sketch.line(a, b, name='L1')
        session = SmartDimensionSession(
            'from kenforma.units import mm\n', _xy(), sketch)
        session.start([_line('L1', (0.0, 0.0), (0.05, 0.0))])
        session.press(HoverChoice())
        window._smart_session = session
        window._viewport.set_smart_dimension(True)
        watched = window._viewport._gl_widget or window._viewport
        watched.setFocus()
        box = getattr(window, '_dimension_value', None)
        if box is not None:
            assert box.hasFocus() is False

        filt = window._viewport_key_filter
        override = QKeyEvent(
            QEvent.Type.ShortcutOverride, Qt.Key.Key_R,
            Qt.KeyboardModifier.AltModifier)
        assert filt.eventFilter(watched, override) is True
        assert override.isAccepted()
        press = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_R,
            Qt.KeyboardModifier.AltModifier)
        assert filt.eventFilter(watched, press) is True
        assert session.notice == MSG_DELIBERATE_REFERENCE
        assert session.hint == MSG_DELIBERATE_REFERENCE
        assert ran == []
        assert shown == []
        assert run_menu.isVisible() is False
        clicked = []
        window._run_action.triggered.connect(lambda: clicked.append('click'))
        window._run_action.trigger()
        assert clicked == ['click']
    finally:
        closing(window, destroy=True)
