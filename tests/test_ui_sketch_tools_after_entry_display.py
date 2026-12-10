"""
#3038 — after Sketch on Face / Sketch on Plane, canvas right-click
offers Line, Rectangle, and Circle.

A sitting sketch used to classify the host body face as FACE_IN_PART,
so `_open_viewport_menu` filled the nested part-face list and hid the
sketch tools. These pins drive the real commands on a real body, pick
the host face the way a right-click does, then fill a real QMenu the
same way `_choose_from_menu` does. They do not call `QMenu.exec`, so
they stay offscreen-safe in CI.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QPoint, Qt                         # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QWidget  # noqa: E402

from kenforma.runner import KenformaRunner                  # noqa: E402
from kenforma.ui.context_menu import toolbar_entries        # noqa: E402
from kenforma.ui.gl.viewport import KenformaGLViewport      # noqa: F401, E402
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402

pytestmark = pytest.mark.display


BOX = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def profile(sk):
    side = 20.0 * mm
    zero = 0.0 * mm
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

Box = part.extrude(profile, depth=8.0 * mm, name='Box')
'''


class Pick:
    def __init__(self, instance_name=None, face=None, instance_index=-1,
                 edge=None):
        self.instance_name = instance_name
        self.face = face
        self.instance_index = instance_index
        self.edge = edge


class StubGL(QWidget):
    """Answers a canvas click with the host body face."""

    def __init__(self, pick=None, parent=None):
        super().__init__(parent)
        self.resize(800, 600)
        self.picked_at = []
        self._pick = pick

    def pick_edge_at(self, mx, my):
        self.picked_at.append((mx, my))
        return self._pick

    def pick_face_at(self, mx, my):
        self.picked_at.append((mx, my))
        return self._pick

    def set_highlight_face(self, instance_idx, face=None):
        return True

    def clear_highlight_face(self):
        return True

    def set_hover_face(self, instance_idx, face=None):
        return face is not None

    def clear_hover_face(self):
        return True


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success, getattr(result, 'error_message', None) or result
    return result


def _window(source: str) -> KenformaMainWindow:
    result = _run(source)
    with without_gl():
        window = KenformaMainWindow()
    window._editor.setText(source)
    window._last_part = result.part
    window._mate_result = result
    window._run_now = lambda: None
    clear = getattr(window._viewport, 'clear_sketch_plane', None)
    if callable(clear):
        clear()
    mode = getattr(window, '_sketch_on_plane', None)
    if mode is not None:
        mode.stop()
    return window


def _aim_at_host_face(window, identifier='Box.top') -> StubGL:
    """A canvas click hits the body — the view after Sketch on Face."""
    gl = StubGL(
        Pick(face=identifier, instance_index=0),
        parent=window._viewport,
    )
    window._viewport._gl_widget = gl
    return gl


def _pick_canvas_as_right_click(window, gl: StubGL) -> None:
    """The press-position pick `_open_viewport_menu` reads."""
    window._viewport._pick_menu_target(QPoint(120, 80))
    assert gl.picked_at == [(120, 80)]


def _build_canvas_menu_as_right_click(window) -> QMenu:
    """Fill a QMenu the way `_open_viewport_menu` / `_choose_from_menu` do.

    Skips `QMenu.exec` so an offscreen CI job cannot hang.
    """
    target = window._menu_target()
    window._adopt_sketch_click(target)
    entries = window._entries_for_target(target)
    menu = QMenu(window)
    window._add_context_toolbar(
        menu, toolbar_entries(target, window._menu_state_for(target)))
    window._fill_context_menu(menu, entries, {}, [])
    return menu


def _row_title(action) -> str:
    """The row's own title label, not the right-aligned shortcut cell."""
    widget = action.defaultWidget() if hasattr(action, 'defaultWidget') else None
    if widget is None:
        return action.text().replace('&', '')
    for child in widget.findChildren(QLabel):
        text = child.text()
        if not text:
            continue
        if child.alignment() & Qt.AlignmentFlag.AlignRight:
            continue
        return text
    return ''


def _row_states(menu: QMenu) -> list[tuple[str, bool]]:
    """(label, enabled) for each real row, including QWidgetAction tools."""
    rows = []
    for action in menu.actions():
        if action.isSeparator():
            continue
        rows.append((_row_title(action), action.isEnabled()))
    return rows


def _assert_line_rectangle_circle_enabled(menu: QMenu) -> None:
    rows = _row_states(menu)
    titles = [label for label, _enabled in rows]
    enabled = [on for _label, on in rows]
    missing = [name for name in ('Line', 'Rectangle', 'Circle', 'Arc')
               if name not in titles]
    assert titles[:4] == ['Line', 'Rectangle', 'Circle', 'Arc'], (
        f'sketch tools missing from canvas menu: {missing}; rows={rows}')
    assert enabled[:4] == [True] * 4, (
        f'sketch tools present but disabled; rows={rows}')


def test_sketch_on_face_canvas_menu_offers_line_rectangle_circle(qapp):
    """(a) Sketch on Face on a real body, then a canvas right-click."""
    window = _window(BOX)
    try:
        gl = _aim_at_host_face(window)
        window._sketch_on_face('Box.top')
        placed = window._viewport.sketch_plane
        assert placed is not None
        assert placed.kind == 'face'
        assert placed.identifier == 'Box.top'
        assert window._menu_state().sketch_active is True

        _pick_canvas_as_right_click(window, gl)
        menu = _build_canvas_menu_as_right_click(window)
        try:
            _assert_line_rectangle_circle_enabled(menu)
        finally:
            menu.close()
    finally:
        closing(window, destroy=True)


def test_sketch_on_plane_canvas_menu_offers_line_rectangle_circle(qapp):
    """(b) Sketch on Plane, then the same canvas right-click build."""
    window = _window(BOX)
    try:
        gl = _aim_at_host_face(window)
        window._selected_datum_key = 'xy'
        window._start_sketch_on_plane()
        placed = window._viewport.sketch_plane
        assert placed is not None
        assert placed.kind == 'plane'
        assert window._menu_state().sketch_active is True

        _pick_canvas_as_right_click(window, gl)
        menu = _build_canvas_menu_as_right_click(window)
        try:
            _assert_line_rectangle_circle_enabled(menu)
        finally:
            menu.close()
    finally:
        closing(window, destroy=True)
