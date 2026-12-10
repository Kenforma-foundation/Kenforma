"""#3371 — box-select rectangle must leave the overlay on release / Esc.

These pins fail on main @ f05aa50b: ``_hide_box_band`` only called
``hide()``, so ``_rect`` stayed set and the next paint still drew the
band; Esc mid-drag had no cancel handler; release requested 0 overlay
repaints.

Behaviour mutant table (each turns the named pin red; not a source grep):

================  ========================================================  ==============================================
id                mutant                                                    pin
================  ========================================================  ==============================================
M1                hide without ``clear_band``                               ``test_release_clears_overlay_and_next_paint``
M2                Esc cancel is a no-op                                     ``test_escape_mid_drag_clears_overlay``
M3                clear the rect but skip ``band.update()``                 ``test_release_requests_exactly_one_repaint``
M4                request two overlay updates on release                    ``test_release_requests_exactly_one_repaint``
M5                ``set_sketch_tool`` skips ``cancel_box_select``           ``test_tool_switch_mid_drag_clears_band``
M6                ``clear_sketch_plane`` skips ``cancel_box_select``        ``test_sketch_exit_mid_drag_clears_band``
M7                ``clear`` / ``clear_sketch_plane`` skip cancel            ``test_document_replace_mid_drag_clears_band``
================  ========================================================  ==============================================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt          # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent                 # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget              # noqa: E402

from kenforma.ui.gl.viewport import (                          # noqa: E402
    KenformaGLViewport, box_select_overlay_geometry,
)
from kenforma.ui.sketch_on_plane import place_on_standard      # noqa: E402
from kenforma.ui.viewport import KenformaViewport              # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class RecordingCamera:
    def orbit(self, daz, del_):
        return None

    def pan(self, dx, dy):
        return None


class Host(QWidget):
    """Real rubber-band handlers on a QWidget so ``_Band`` can parent."""

    mousePressEvent = KenformaGLViewport.mousePressEvent
    mouseMoveEvent = KenformaGLViewport.mouseMoveEvent
    mouseReleaseEvent = KenformaGLViewport.mouseReleaseEvent
    keyPressEvent = KenformaGLViewport.keyPressEvent
    use_loft_orbit_program = KenformaGLViewport.use_loft_orbit_program
    _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
    _show_box_band = KenformaGLViewport._show_box_band
    _show_lasso_band = KenformaGLViewport._show_lasso_band
    _ensure_box_band = KenformaGLViewport._ensure_box_band
    _hide_box_band = KenformaGLViewport._hide_box_band
    _cancel_box_select = KenformaGLViewport._cancel_box_select
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = (
        KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

    def __init__(self):
        super().__init__()
        self.resize(200, 160)
        self._camera = RecordingCamera()
        self._last_mouse = QPoint()
        self._mouse_btn = None
        self._press_pos = None
        self._box_current = None
        self._box_band = None
        self._overlay = None
        self._lasso = False
        self._lasso_points = None
        self.updates = 0
        self.box_picks = []
        self.face_picks = []
        self.selected = []

    def update(self):
        self.updates += 1

    def emit_face_pick(self, mx, my):
        self.face_picks.append((mx, my))
        return type('Pick', (), {'instance_index': -1})()

    def emit_box_pick(self, x0, y0, x1, y1):
        self.box_picks.append((x0, y0, x1, y1))
        return None

    def set_selected_instance(self, idx):
        self.selected.append(idx)


def _mouse(kind, x, y, button, buttons=None):
    pos = QPointF(float(x), float(y))
    if buttons is None:
        buttons = button if kind != QEvent.Type.MouseMove \
            else Qt.MouseButton.NoButton
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _press_drag(host, x0=10, y0=10, x1=80, y1=60):
    host.mousePressEvent(_mouse(
        QEvent.Type.MouseButtonPress, x0, y0, Qt.MouseButton.LeftButton))
    host.mouseMoveEvent(_mouse(
        QEvent.Type.MouseMove, x1, y1, Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton))
    return host


def _release(host, x1=80, y1=60):
    host.mouseReleaseEvent(_mouse(
        QEvent.Type.MouseButtonRelease, x1, y1, Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton))


def _escape(host):
    host.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier))


def _assert_overlay_empty(host):
    band = getattr(host, '_box_band', None)
    assert box_select_overlay_geometry(band) is None
    assert getattr(host, '_box_current', None) is None
    if band is not None and hasattr(band, 'paintEvent'):
        band.paintEvent(None)


# ── Pins that fail on main ────────────────────────────────────────────────────

def test_release_clears_overlay_and_next_paint(qapp):
    """Press-drag-release leaves no box-select rect; the next paint draws none."""
    host = Host()
    _press_drag(host)
    assert box_select_overlay_geometry(host._box_band) is not None
    _release(host)
    _assert_overlay_empty(host)
    host.deleteLater()


def test_escape_mid_drag_clears_overlay(qapp):
    """Esc mid-drag clears the rubber-band and does not emit a later pick."""
    host = Host()
    _press_drag(host)
    assert box_select_overlay_geometry(host._box_band) is not None
    _escape(host)
    _assert_overlay_empty(host)
    _release(host)
    assert host.box_picks == []
    host.deleteLater()


def test_release_requests_exactly_one_repaint(qapp):
    """Release asks the overlay to paint once. It does not retrace the scene."""
    host = Host()
    _press_drag(host)
    band = host._box_band
    assert band is not None
    updates = {'n': 0}
    real = band.update

    def counting():
        updates['n'] += 1
        return real()

    band.update = counting
    before = host.updates
    _release(host)
    assert updates['n'] == 1
    assert host.updates == before
    host.deleteLater()


def test_viewport_cancel_forwards_to_gl(qapp):
    """The wrapper Esc path is ``cancel_box_select`` → GL cancel."""
    host = Host()
    _press_drag(host)
    wrap = type('Wrap', (), {})()
    wrap._gl_widget = host
    assert KenformaViewport.cancel_box_select(wrap) is True
    _assert_overlay_empty(host)
    host.deleteLater()


def _viewport_host():
    """Real ``KenformaViewport.eventFilter`` with a stubbed GL host."""
    from kenforma.ui import gl_viewport

    was = gl_viewport._GL_AVAILABLE
    gl_viewport._GL_AVAILABLE = False
    try:
        viewport = KenformaViewport()
    finally:
        gl_viewport._GL_AVAILABLE = was
    host = Host()
    viewport._gl_widget = host
    return viewport, host


def _esc_event():
    return QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier)


def test_window_event_filter_escape_clears_mid_drag(qapp):
    """T1: drag + Esc goes through the real viewport eventFilter."""
    viewport, host = _viewport_host()
    try:
        _press_drag(host)
        assert box_select_overlay_geometry(host._box_band) is not None
        assert viewport.eventFilter(host, _esc_event()) is True
        _assert_overlay_empty(host)
    finally:
        viewport.clear_sketch_plane()
        viewport.deleteLater()
        host.deleteLater()


def test_escape_without_band_still_cancels_sketch_draw(qapp):
    """T1: Esc with no rubber-band still cancels an in-progress stroke."""
    viewport, host = _viewport_host()
    try:
        viewport.set_sketch_plane(place_on_standard('xy'))
        viewport.set_sketch_tool('rectangle')
        viewport.set_sketch_draw_mode(True)
        session = viewport._draw_session
        assert session is not None
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.04, 0.03), (40.0, 30.0))
        assert session.pending
        assert box_select_overlay_geometry(host._box_band) is None
        assert viewport.eventFilter(host, _esc_event()) is False
        assert viewport.cancel_sketch_stroke() is True
        assert session.pending is False
    finally:
        viewport.clear_sketch_plane()
        viewport.deleteLater()
        host.deleteLater()


def test_tool_switch_mid_drag_clears_band(qapp):
    """T2: switching the sketch tool mid-drag leaves no rubber-band."""
    viewport, host = _viewport_host()
    try:
        viewport.set_sketch_plane(place_on_standard('xy'))
        viewport.set_sketch_draw_mode(True)
        _press_drag(host)
        assert box_select_overlay_geometry(host._box_band) is not None
        viewport.set_sketch_tool('line')
        _assert_overlay_empty(host)
    finally:
        viewport.clear_sketch_plane()
        viewport.deleteLater()
        host.deleteLater()


def test_sketch_exit_mid_drag_clears_band(qapp):
    """T2: leaving the sketch mid-drag leaves no rubber-band."""
    viewport, host = _viewport_host()
    try:
        viewport.set_sketch_plane(place_on_standard('xy'))
        _press_drag(host)
        assert box_select_overlay_geometry(host._box_band) is not None
        viewport.clear_sketch_plane()
        _assert_overlay_empty(host)
    finally:
        viewport.clear_sketch_plane()
        viewport.deleteLater()
        host.deleteLater()


def test_document_replace_mid_drag_clears_band(qapp):
    """T2: replacing the document mid-drag leaves no rubber-band."""
    viewport, host = _viewport_host()
    try:
        _press_drag(host)
        assert box_select_overlay_geometry(host._box_band) is not None
        viewport.clear()
        _assert_overlay_empty(host)
    finally:
        viewport.clear_sketch_plane()
        viewport.deleteLater()
        host.deleteLater()


# ── Mutants: each turns one pin red ───────────────────────────────────────────

def _hide_keep_rect(self):
    band = getattr(self, '_box_band', None)
    self._box_current = None
    self._lasso_points = None
    if band is None:
        return
    band.update()
    band.hide()


def _hide_no_update(self):
    self._box_current = None
    self._lasso_points = None
    band = getattr(self, '_box_band', None)
    if band is None:
        return
    band.clear_band()
    band.hide()


def _hide_double_update(self):
    self._box_current = None
    self._lasso_points = None
    band = getattr(self, '_box_band', None)
    if band is None:
        return
    band.clear_band()
    band.update()
    band.update()
    band.hide()


def _cancel_noop(self):
    return False


_SET_SKETCH_TOOL = KenformaViewport.set_sketch_tool
_CLEAR_SKETCH_PLANE = KenformaViewport.clear_sketch_plane
_CLEAR_DOCUMENT = KenformaViewport.clear


def _skip_cancel_then(orig):
    def wrapped(self, *args, **kwargs):
        self.cancel_box_select = lambda: False
        return orig(self, *args, **kwargs)
    return wrapped


MUTANTS = (
    ('M1_keep_rect',
     'test_release_clears_overlay_and_next_paint',
     {'_hide_box_band': _hide_keep_rect}),
    ('M2_no_esc',
     'test_escape_mid_drag_clears_overlay',
     {'_cancel_box_select': _cancel_noop}),
    ('M3_no_repaint',
     'test_release_requests_exactly_one_repaint',
     {'_hide_box_band': _hide_no_update}),
    ('M4_double_repaint',
     'test_release_requests_exactly_one_repaint',
     {'_hide_box_band': _hide_double_update}),
)

VP_MUTANTS = (
    ('M5_no_tool_cancel',
     'test_tool_switch_mid_drag_clears_band',
     {'set_sketch_tool': _skip_cancel_then(_SET_SKETCH_TOOL)}),
    ('M6_no_exit_cancel',
     'test_sketch_exit_mid_drag_clears_band',
     {'clear_sketch_plane': _skip_cancel_then(_CLEAR_SKETCH_PLANE)}),
    ('M7_no_doc_cancel',
     'test_document_replace_mid_drag_clears_band',
     {'clear': _skip_cancel_then(_CLEAR_DOCUMENT),
      'clear_sketch_plane': _skip_cancel_then(_CLEAR_SKETCH_PLANE)}),
)


def test_each_mutant_turns_a_pin_red(qapp):
    pins = {
        'test_release_clears_overlay_and_next_paint':
            test_release_clears_overlay_and_next_paint,
        'test_escape_mid_drag_clears_overlay':
            test_escape_mid_drag_clears_overlay,
        'test_release_requests_exactly_one_repaint':
            test_release_requests_exactly_one_repaint,
        'test_tool_switch_mid_drag_clears_band':
            test_tool_switch_mid_drag_clears_band,
        'test_sketch_exit_mid_drag_clears_band':
            test_sketch_exit_mid_drag_clears_band,
        'test_document_replace_mid_drag_clears_band':
            test_document_replace_mid_drag_clears_band,
    }
    saved = {
        '_hide_box_band': Host._hide_box_band,
        '_cancel_box_select': Host._cancel_box_select,
    }
    vp_saved = {
        'set_sketch_tool': KenformaViewport.set_sketch_tool,
        'clear_sketch_plane': KenformaViewport.clear_sketch_plane,
        'clear': KenformaViewport.clear,
    }
    survivors = []
    for name, pin_name, patches in MUTANTS:
        for attr, fn in patches.items():
            setattr(Host, attr, fn)
        try:
            pins[pin_name](qapp)
        except AssertionError:
            pass
        else:
            survivors.append(name)
        finally:
            for attr, fn in saved.items():
                setattr(Host, attr, fn)
    for name, pin_name, patches in VP_MUTANTS:
        for attr, fn in patches.items():
            setattr(KenformaViewport, attr, fn)
        try:
            pins[pin_name](qapp)
        except AssertionError:
            pass
        else:
            survivors.append(name)
        finally:
            for attr, fn in vp_saved.items():
                setattr(KenformaViewport, attr, fn)
    assert survivors == [], f'mutants survived: {survivors}'
