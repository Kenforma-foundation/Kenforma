"""
Convert Entities: a left click must reach model pick.

HIGH-1 on #3581: with convert_entities active, a left click must
reach ``MainWindow._on_face_selected`` and record the named edge so
Enter can convert it. Drawing tools still consume the click.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                  # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent                # noqa: E402
from PyQt6.QtWidgets import QWidget                           # noqa: E402

from kenforma.ui.gl.viewport import KenformaGLViewport        # noqa: E402
from kenforma.ui.named_face_model import FaceRow              # noqa: E402
from kenforma.ui.sketch_draw import TOOL_CONVERT_ENTITIES, TOOL_LINE  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard     # noqa: E402
from kenforma.ui.viewport import KenformaViewport             # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


class RecordingCamera:
    def __init__(self):
        self.orbits = []
        self.pans = []

    def orbit(self, daz, del_):
        self.orbits.append((daz, del_))

    def pan(self, dx, dy):
        self.pans.append((dx, dy))


class PickStub(QWidget):
    """Enough of the GL widget for a click to become a model pick."""

    mousePressEvent = KenformaGLViewport.mousePressEvent
    mouseReleaseEvent = KenformaGLViewport.mouseReleaseEvent
    _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = (
        KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._camera = RecordingCamera()
        self._last_mouse = None
        self._mouse_btn = None
        self._press_pos = None
        self._box_current = None
        self._box_band = None
        self._overlay = None
        self._lasso = False
        self._lasso_points = None
        self.picked_at = []
        self.face_picks = []
        self._face_selected = None

    def update(self):
        return None

    def pick_edge_at(self, mx, my):
        self.picked_at.append((int(mx), int(my)))
        return _Pick(mx, my)

    def emit_face_pick(self, mx, my):
        result = self.pick_edge_at(mx, my)
        self.face_picks.append(result)
        emit = self._face_selected
        if callable(emit):
            emit(result)
        return result

    def set_highlight_face(self, instance_idx, face=None):
        return True

    def clear_highlight_face(self):
        return True

    def set_selected_instance(self, index):
        self.selected_instance = index

    def emit_box_pick(self, *args):
        return None

    def emit_lasso_pick(self, *args):
        return None

    def _hide_box_band(self):
        return None

    def _show_box_band(self, *args):
        return None

    def _show_lasso_band(self, *args):
        return None


class _Pick:
    def __init__(self, mx, my):
        self.mx = mx
        self.my = my
        self.instance_index = 0
        self.instance_name = 'box'
        self.face = 'Box.top'
        self.face_identifier = 'Box.top'
        self.identifier = 'Box.top'
        self.edge = 'Box.top.edge_0'

    def as_signal_payload(self):
        return self


def _mouse(kind, x, y, button, buttons=None):
    pos = QPointF(float(x), float(y))
    if buttons is None:
        buttons = button if kind != QEvent.Type.MouseMove \
            else Qt.MouseButton.NoButton
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _sitting(tool):
    viewport = KenformaViewport()
    stub = PickStub()
    viewport._gl_widget = stub
    placed = place_on_standard('xy')
    viewport.set_sketch_plane(placed)
    viewport.set_sketch_tool(tool)
    viewport.set_sketch_draw_mode(True)
    return viewport, stub


def _drive(viewport, stub, event):
    taken = viewport.eventFilter(stub, event)
    if not taken:
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            stub.mousePressEvent(event)
        elif kind == QEvent.Type.MouseButtonRelease:
            stub.mouseReleaseEvent(event)
    return taken


def test_a_convert_click_reaches_model_pick(qapp):
    """The click is not swallowed; the GL widget picks the model edge."""
    viewport = None
    try:
        viewport, stub = _sitting(TOOL_CONVERT_ENTITIES)
        press = _mouse(QEvent.Type.MouseButtonPress, 120, 80,
                       Qt.MouseButton.LeftButton)
        release = _mouse(QEvent.Type.MouseButtonRelease, 120, 80,
                         Qt.MouseButton.LeftButton)
        assert _drive(viewport, stub, press) is False
        assert _drive(viewport, stub, release) is False
        assert stub.picked_at == [(120, 80)]
        assert stub.face_picks
        assert stub.face_picks[0].edge == 'Box.top.edge_0'
    finally:
        if viewport is not None:
            viewport.close()


def test_a_line_click_is_still_consumed(qapp):
    """Draw tools keep the left button. Convert is the exception."""
    viewport = None
    try:
        viewport, stub = _sitting(TOOL_LINE)
        press = _mouse(QEvent.Type.MouseButtonPress, 120, 80,
                       Qt.MouseButton.LeftButton)
        release = _mouse(QEvent.Type.MouseButtonRelease, 120, 80,
                         Qt.MouseButton.LeftButton)
        assert _drive(viewport, stub, press) is True
        assert _drive(viewport, stub, release) is True
        assert stub.picked_at == []
    finally:
        if viewport is not None:
            viewport.close()


def test_a_convert_click_records_the_edge_and_enter_converts(
        qapp, tmp_path, monkeypatch):
    """Click reaches ``_on_face_selected``; Enter converts that edge once."""
    from ._qt import require_editor_qt
    from ._ui_window import closing, without_gl

    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow

    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)

    window = None
    conversions = []
    plane_picks = []

    def fake_commit(source, placed, selectors, part=None):
        conversions.append(selectors)
        return SimpleNamespace(summary='Converted entities.', text=source)

    monkeypatch.setattr(
        'kenforma.ui.sketch_convert.commit_convert', fake_commit)

    try:
        with without_gl():
            window = KenformaMainWindow()
        placed = place_on_standard('xy')
        window._viewport.set_sketch_plane(placed)
        window._viewport.set_sketch_tool(TOOL_CONVERT_ENTITIES)
        window._viewport.set_sketch_draw_mode(True)
        stub = PickStub(parent=window._viewport)
        window._viewport._gl_widget = stub
        stub._face_selected = window._viewport.sketch_face_picked.emit
        monkeypatch.setattr(
            window, '_named_face_row',
            lambda _instance, ident: FaceRow(identifier=ident or 'Box.top'))
        monkeypatch.setattr(
            window, '_write_sketch_source_edit',
            lambda edit, label='': True)
        monkeypatch.setattr(window, '_run_now_after_sketch_edit', lambda: None)
        monkeypatch.setattr(window, '_refresh_overlay_lines', lambda: None)
        monkeypatch.setattr(
            window, '_click_sketch_plane',
            lambda payload: plane_picks.append(('plane', payload)))
        monkeypatch.setattr(
            window, '_sketch_on_plane_pick',
            lambda payload: plane_picks.append(('on_plane', payload)))

        press = _mouse(QEvent.Type.MouseButtonPress, 120, 80,
                       Qt.MouseButton.LeftButton)
        release = _mouse(QEvent.Type.MouseButtonRelease, 120, 80,
                         Qt.MouseButton.LeftButton)
        assert _drive(window._viewport, stub, press) is False
        assert _drive(window._viewport, stub, release) is False
        assert stub.picked_at == [(120, 80)]
        assert window._selected_edge_identifiers == ('Box.top.edge_0',)
        assert plane_picks == []

        enter = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return,
            Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(enter)
        assert conversions == [('Box.top.edge_0',)]
        assert plane_picks == []
    finally:
        if window is not None:
            closing(window)
