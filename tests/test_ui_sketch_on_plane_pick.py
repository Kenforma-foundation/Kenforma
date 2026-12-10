"""
Right-click Sketch on plane: pick a plane or a flat face and open a sketch.

Qt, so this file is ``display``-marked. The decision of what a hit is
lives in ``kenforma.ui.sketch_plane_command``; what is here is the
menu, the status line, the write, and Esc.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.geometry.face_frame import named_face_frame   # noqa: E402
from kenforma.runner import KenformaRunner                  # noqa: E402
from kenforma.ui.context_menu import KEY_SKETCH_ON_PLANE    # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.named_face_hud import (                    # noqa: E402
    FaceHud, unnamed_face_message,
)
from kenforma.ui.picking import FacePick                    # noqa: E402
from kenforma.ui.sketch_overlay import (                    # noqa: E402
    plane_is_visible, reset_plane_visibility,
)
from kenforma.ui.sketch_plane_command import NOT_FLAT, PROMPT  # noqa: E402

#: Screen points on the drawn quads for the camera in ``_arm_origin_view``.
#: A ray through each pixel meets that plane and no nearer one. (600, 16)
#: meets none of them — ordinary empty space, not a viewport corner.
#: The old literals (263, 227) / (236, 277) / (212, 239) were pinned
#: to a classic ``tan(fov/2)→NDC±1`` matrix; after #3037 they all
#: hit XY.
XY_CLICK = (191, 243)
XZ_CLICK = (193, 305)
YZ_CLICK = (133, 211)
MISS_CLICK = (600, 16)

pytestmark = pytest.mark.display

BLANK = '''\
from kenforma.part import Part

part = Part(name='blank')
'''

BOX = '''\
from kenforma.units import mm
from kenforma.part import Part

NOTE = 1
WIDTH = 20.0 * mm
DEPTH = 10.0 * mm
THICK = 8.0 * mm

part = Part(name='box')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm)
    B = sk.point(WIDTH, 0.0 * mm)
    C = sk.point(WIDTH, DEPTH)
    D = sk.point(0.0 * mm, DEPTH)
    sk.line(A, B)
    sk.line(B, C)
    sk.line(C, D)
    sk.line(D, A)
    return sk

Box = part.extrude(profile, depth=THICK, name='Box')
'''

PIN = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='pin')

@part.sketch(part.XY_plane)
def profile(sk):
    c = sk.point(0.0 * mm, 0.0 * mm)
    sk.circle(c, radius=5.0 * mm)
    return sk

Pin = part.extrude(profile, depth=20.0 * mm, name='Pin')
'''


def _near(got, want, tol=1e-9) -> bool:
    return all(abs(float(a) - float(b)) <= tol for a, b in zip(got, want))


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success, getattr(result, 'error_message', None) or result
    return result


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])


def _window(source: str) -> KenformaMainWindow:
    result = _run(source)
    window = KenformaMainWindow()
    window._editor.setText(source)
    window._last_part = result.part
    window._mate_result = result
    # The constructor may sit a default sketch. #2724's empty-space
    # menu is the sketch tools while a plane is sitting, so a pick
    # test has to start from no overlay.
    clear = getattr(window._viewport, 'clear_sketch_plane', None)
    if callable(clear):
        clear()
    mode = getattr(window, '_sketch_on_plane', None)
    if mode is not None:
        mode.stop()
    window._statusbar.show_message('Ready.')
    return window


def _choose_sketch_on_plane(window, monkeypatch) -> None:
    """The context menu, then the Sketch on plane row.

    #2724 paints some rows as QWidgetActions, so the label is not on
    ``QAction.text``. Dispatch through the same entries the menu uses.
    """
    del monkeypatch
    window._viewport._last_menu_pick = None
    target = window._menu_target()
    chosen = next(
        (entry for entry in window._entries_for_target(target)
         if getattr(entry, 'key', None) == KEY_SKETCH_ON_PLANE
         and getattr(entry, 'enabled', False)),
        None,
    )
    assert chosen is not None, [
        getattr(entry, 'label', '') for entry in window._entries_for_target(
            target)]
    window._act_on_viewport_entry(chosen, target)


class TestSketchOnPlanePick:

    def test_xy_plane_opens_a_sketch_at_the_origin(self, qapp, monkeypatch):
        window = _window(BLANK)
        try:
            _choose_sketch_on_plane(window, monkeypatch)
            assert window._sketch_plane_pick_active()
            assert window._statusbar._msg_label.text() == PROMPT
            part = window._last_part
            assert plane_is_visible(part.XY_plane)
            assert plane_is_visible(part.XZ_plane)
            assert plane_is_visible(part.YZ_plane)

            window._viewport.sketch_datum_picked.emit('xy')

            placed = window._viewport.sketch_plane
            assert placed is not None
            assert placed.frame.origin == (0.0, 0.0, 0.0)
            assert placed.frame.normal == (0.0, 0.0, 1.0)
            text = window._editor.text()
            assert '@part.sketch(part.XY_plane)' in text
            assert 'def sketch(sk):' in text
            assert window._statusbar._msg_label.text() == 'Sketch on XY.'
            assert not window._sketch_plane_pick_active()
        finally:
            closing(window, destroy=True)

    def test_box_top_keeps_a_face_reference_across_a_rebuild(
            self, qapp, monkeypatch):
        window = _window(BOX)
        try:
            face = named_face_frame(window._last_part, 'Box.top')
            assert face is not None and face.normal == (0.0, 0.0, 1.0)
            _choose_sketch_on_plane(window, monkeypatch)
            window._on_face_selected(FacePick('box', 'Box.top'))

            placed = window._viewport.sketch_plane
            assert placed is not None
            assert _near(placed.frame.origin, face.point)
            assert _near(placed.frame.normal, (0.0, 0.0, 1.0))
            text = window._editor.text()
            assert "@part.sketch(part.plane_from_face('Box.top'))" in text
            assert window._statusbar._msg_label.text() == 'Sketch on Box.top.'

            opened = _run(text)
            first = opened.namespace['sketch']._plane
            assert first.source_face == 'Box.top'
            assert _near(first.frame.origin, face.point)
            assert _near(first.frame.normal, (0.0, 0.0, 1.0))

            edited = text.replace('NOTE = 1', 'NOTE = 2', 1)
            assert 'NOTE = 2' in edited
            again = _run(edited)
            second = again.namespace['sketch']._plane
            again_face = named_face_frame(again.part, 'Box.top')
            assert second.source_face == 'Box.top'
            assert _near(second.frame.origin, first.frame.origin)
            assert _near(second.frame.normal, first.frame.normal)
            assert _near(second.frame.origin, again_face.point)
            assert _near(second.frame.normal, (0.0, 0.0, 1.0))
        finally:
            closing(window, destroy=True)

    @pytest.mark.xdist_group('real_display_focus')
    def test_esc_cancels_without_a_code_change(self, qapp, monkeypatch):
        window = _window(BLANK)
        try:
            # Plane visibility is a process-wide name set. A featureless
            # startup part already turns XY/XZ/YZ on under those names.
            # Hide them first so Esc has a previous state to restore.
            reset_plane_visibility()
            part = window._last_part
            assert not plane_is_visible(part.XY_plane)
            before = window._editor.text()
            _choose_sketch_on_plane(window, monkeypatch)
            assert window._sketch_plane_pick_active()
            assert plane_is_visible(part.XY_plane)
            assert plane_is_visible(part.XZ_plane)
            assert plane_is_visible(part.YZ_plane)
            window.setFocus()
            QTest.keyClick(window, Qt.Key.Key_Escape)
            assert window._editor.text() == before
            assert not window._sketch_plane_pick_active()
            assert window._statusbar._msg_label.text() == 'Ready.'
            assert not plane_is_visible(part.XY_plane)
            assert not plane_is_visible(part.XZ_plane)
            assert not plane_is_visible(part.YZ_plane)
        finally:
            closing(window, destroy=True)

    def test_a_preselected_face_skips_the_pick(self, qapp, monkeypatch):
        window = _window(BOX)
        try:
            face = named_face_frame(window._last_part, 'Box.top')
            window._selected_face_identifier = 'Box.top'
            _choose_sketch_on_plane(window, monkeypatch)
            assert not window._sketch_plane_pick_active()
            assert window._statusbar._msg_label.text() != PROMPT
            placed = window._viewport.sketch_plane
            assert placed is not None
            assert placed.identifier == 'Box.top'
            assert _near(placed.frame.origin, face.point)
            assert _near(placed.frame.normal, (0.0, 0.0, 1.0))
            assert "@part.sketch(part.plane_from_face('Box.top'))" in (
                window._editor.text())
        finally:
            closing(window, destroy=True)

    def test_a_cylinder_side_is_refused_and_the_pick_stays(
            self, qapp, monkeypatch):
        window = _window(PIN)
        try:
            before = window._editor.text()
            _choose_sketch_on_plane(window, monkeypatch)
            assert window._sketch_plane_pick_active()
            hud = FaceHud(
                instance_name='pin', identifier='Pin.lateral', named=True)
            window._on_hover_face(hud)
            assert window._statusbar._msg_label.text() == NOT_FLAT
            assert window._sketch_plane_pick_active()
            assert window._editor.text() == before

            window._on_face_selected(FacePick('pin', 'Pin.lateral'))
            assert window._statusbar._msg_label.text() == NOT_FLAT
            assert window._sketch_plane_pick_active()
            assert window._editor.text() == before
        finally:
            closing(window, destroy=True)

    def test_a_face_under_the_pointer_beats_the_origin_quad(
            self, qapp, monkeypatch):
        """The XY quad covers the box. The click still belongs to the face."""
        window = _window(BOX)
        gl = QWidget()
        try:
            _choose_sketch_on_plane(window, monkeypatch)
            viewport = window._viewport
            picked = []
            viewport.sketch_datum_picked.connect(picked.append)
            monkeypatch.setattr(
                viewport, '_datum_key_at', lambda event: 'xy')

            class _Hit:
                face = 'top'

            class _Miss:
                face = None

            faces = []
            viewport.sketch_face_picked.connect(faces.append)
            gl.pick_face_at = lambda x, y: _Hit()
            viewport._gl_widget = gl
            press = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(12, 12),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            # Swallowed so the origin quad behind the face does not win.
            assert viewport.eventFilter(gl, press) is True
            assert viewport._datum_press_key == ''
            release_face = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(12, 12),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            assert viewport.eventFilter(gl, release_face) is True
            assert [hit.face_identifier for hit in faces] == ['top']
            assert picked == []

            gl.pick_face_at = lambda x, y: _Miss()
            assert viewport.eventFilter(gl, press) is True
            release = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(12, 12),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            assert viewport.eventFilter(gl, release) is True
            assert picked == ['xy']
        finally:
            gl.pick_face_at = None
            gl.deleteLater()
            closing(window, destroy=True)

    def test_a_solid_hit_with_no_face_does_not_open_a_plane_sketch(
            self, qapp, monkeypatch):
        """A fillet names no face. The click must not open the XZ quad."""
        window = _window(BOX)
        gl = QWidget()
        try:
            before = window._editor.text()
            _choose_sketch_on_plane(window, monkeypatch)
            viewport = window._viewport
            picked = []
            offered = []
            viewport.sketch_datum_picked.connect(picked.append)
            monkeypatch.setattr(viewport, '_datum_key_at', lambda event: 'xz')
            real_offer = viewport._offer_datum_xy

            def _spy_offer(x, y):
                offered.append((x, y))
                return real_offer(x, y)

            viewport._offer_datum_xy = _spy_offer

            class _Solid:
                def __init__(self, reason):
                    self.face = None
                    self.instance_index = 0
                    self.instance_name = 'box'
                    self.distance_m = 0.12
                    self.reason = reason

                @property
                def hit(self):
                    return self.instance_index >= 0

            current = {}

            def _pick(_x, _y):
                return current['hit']

            # A fillet, a torus, a point past 0.1 mm, an ambiguous
            # revolve, and a section cap all arrive like this.
            current['hit'] = _Solid('no named face could be placed')
            gl.pick_part_face_at = _pick
            viewport._gl_widget = gl

            move = QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(12, 12),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            viewport.eventFilter(gl, move)
            assert window._statusbar._msg_label.text() == NOT_FLAT
            assert offered == []

            press = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(12, 12),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            release = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(12, 12),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            assert viewport.eventFilter(gl, press) is True
            assert viewport.eventFilter(gl, release) is True
            assert picked == []
            assert window._editor.text() == before
            assert window._sketch_plane_pick_active()
            assert window._statusbar._msg_label.text() == NOT_FLAT

            current['hit'] = _Solid(
                'part has no placeable ACTIVE named faces')
            viewport.hover_throttle.reset()
            viewport.eventFilter(gl, move)
            assert window._statusbar._msg_label.text() == (
                unnamed_face_message('box'))
            assert offered == []
            assert viewport.eventFilter(gl, press) is True
            assert viewport.eventFilter(gl, release) is True
            assert picked == []
            assert window._editor.text() == before
            assert window._sketch_plane_pick_active()
        finally:
            gl.pick_part_face_at = None
            gl.deleteLater()
            closing(window, destroy=True)


def _arm_origin_view(window):
    """Overlay and GL stand-in whose quads match the pinned click points."""
    import numpy as np
    from kenforma.ui.gl.camera import OrbitCamera
    from kenforma.ui.sketch_overlay import SketchOverlay

    from tests.main_y_up_pose import aim_main_y_up

    overlay = SketchOverlay()
    overlay.resize(640, 480)
    camera = OrbitCamera()
    camera.target = np.array([0.20, 0.12, 0.08])
    camera.distance = 0.55
    # Main's Z-up orbit (#2681) remaps azimuth/elevation. Keep the
    # world pose these pixels were pinned against.
    aim_main_y_up(camera, 40.0, 28.0)
    overlay.set_camera(camera)
    overlay.load_part(window._last_part)
    gl = QWidget()
    gl.resize(640, 480)
    gl._overlay = overlay

    def _miss(_x, _y):
        return None

    gl.pick_part_face_at = _miss
    window._viewport._gl_widget = gl
    return overlay, gl


def _click_at(viewport, gl, x, y):
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(float(x), float(y)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(float(x), float(y)),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True


def _toolbar_sketch(window):
    window._refresh_sketch_on_plane_actions()
    action = window._sketch_on_plane_action
    assert action.isEnabled()
    if not window._sketch_on_plane.active:
        action.trigger()
    else:
        window._set_toolbar_plane_targets(True)
    assert window._sketch_on_plane.active
    assert window._viewport.sketch_plane_picking


class TestOriginPlanesByRay:

    def test_the_prompt_and_refusal_literals(self):
        assert PROMPT == 'Pick a plane or a flat face; Esc cancels'
        assert NOT_FLAT == "That face isn't flat. Pick a plane or a flat face."

    def test_each_plane_opens_from_a_screen_click(
            self, qapp, monkeypatch):
        planes = (
            ('xy', XY_CLICK, 'XY', 'Sketch on XY.'),
            ('xz', XZ_CLICK, 'XZ', 'Sketch on XZ.'),
            ('yz', YZ_CLICK, 'YZ', 'Sketch on YZ.'),
        )
        for entry in ('menu', 'toolbar'):
            window = _window(BLANK)
            overlay, gl = _arm_origin_view(window)
            try:
                for key, point, plane, status in planes:
                    if entry == 'menu':
                        # #2724: a sitting sketch owns the canvas menu.
                        if window._viewport.sketch_plane is not None:
                            window._exit_sketch()
                        _choose_sketch_on_plane(window, monkeypatch)
                        assert window._sketch_plane_pick_active()
                    else:
                        _toolbar_sketch(window)
                    assert overlay.datum_plane_at(*point) == key
                    _click_at(window._viewport, gl, *point)
                    text = window._editor.text()
                    assert f'@part.sketch(part.{plane}_plane)' in text
                    assert window._statusbar._msg_label.text() == status
                    assert window._viewport.sketch_plane is not None
                    assert window._viewport.sketch_plane.identifier == plane
            finally:
                gl.deleteLater()
                closing(window, destroy=True)

    def test_a_miss_shows_the_status_and_opens_nothing(
            self, qapp, monkeypatch):
        for entry in ('menu', 'toolbar'):
            window = _window(BLANK)
            overlay, gl = _arm_origin_view(window)
            try:
                before = window._editor.text()
                if entry == 'menu':
                    _choose_sketch_on_plane(window, monkeypatch)
                else:
                    _toolbar_sketch(window)
                assert overlay.datum_plane_at(*MISS_CLICK) is None
                _click_at(window._viewport, gl, *MISS_CLICK)
                assert window._editor.text() == before
                assert window._viewport.sketch_plane is None
                assert window._statusbar._msg_label.text() == (
                    'That click missed every plane.')
                if entry == 'menu':
                    assert window._sketch_plane_pick_active()
                else:
                    assert window._sketch_on_plane.active
            finally:
                gl.deleteLater()
                closing(window, destroy=True)

    def test_a_solid_face_in_front_of_the_quad_still_wins(
            self, qapp, monkeypatch):
        window = _window(BOX)
        overlay, gl = _arm_origin_view(window)
        try:
            _choose_sketch_on_plane(window, monkeypatch)
            assert overlay.datum_plane_at(*XY_CLICK) == 'xy'

            class _Face:
                face = 'Box.top'
                instance_index = 0
                instance_name = 'box'
                distance_m = 0.1

                @property
                def hit(self):
                    return True

            gl.pick_part_face_at = lambda x, y: _Face()
            _click_at(window._viewport, gl, *XY_CLICK)
            assert "@part.sketch(part.plane_from_face('Box.top'))" in (
                window._editor.text())
            assert window._statusbar._msg_label.text() == 'Sketch on Box.top.'
            assert window._viewport.sketch_plane.identifier == 'Box.top'
        finally:
            gl.deleteLater()
            closing(window, destroy=True)

    def test_toolbar_click_on_a_face_does_not_open_the_plane(
            self, qapp):
        window = _window(BOX)
        _overlay, gl = _arm_origin_view(window)
        try:
            before = window._editor.text()
            _toolbar_sketch(window)

            class _Face:
                face = 'Box.top'
                instance_index = 0
                instance_name = 'box'
                distance_m = 0.1

                @property
                def hit(self):
                    return True

            gl.pick_part_face_at = lambda x, y: _Face()
            _click_at(window._viewport, gl, *XY_CLICK)
            assert window._editor.text() == before
            placed = window._viewport.sketch_plane
            assert placed is not None and placed.identifier == 'Box.top'
        finally:
            gl.deleteLater()
            closing(window, destroy=True)

    def test_undo_restores_the_sketch_then_the_typed_line(
            self, qapp, monkeypatch):
        window = _window(BLANK)
        try:
            editor = window._editor
            before = editor.text()
            editor.setCursorPosition(0, 0)
            editor.insert('typed = 1\n')
            typed = editor.text()
            assert typed == 'typed = 1\n' + before
            _choose_sketch_on_plane(window, monkeypatch)
            window._viewport.sketch_datum_picked.emit('xy')
            assert '@part.sketch(part.XY_plane)' in editor.text()
            editor.undo()
            assert editor.text() == typed
            editor.undo()
            assert editor.text() == before
        finally:
            closing(window, destroy=True)

    def test_alt_left_drag_orbits_and_writes_nothing(
            self, qapp, monkeypatch):
        from kenforma.ui.gl.camera import OrbitCamera
        from kenforma.ui.gl.viewport import KenformaGLViewport

        class _OrbitGL(QWidget):
            use_loft_orbit_program = KenformaGLViewport.use_loft_orbit_program
            _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
            _show_box_band = KenformaGLViewport._show_box_band
            _ensure_box_band = KenformaGLViewport._ensure_box_band
            _CLICK_VS_DRAG_TOLERANCE_PX_SQ = (
                KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

            def _hide_box_band(self):
                return None

            def emit_box_pick(self, *args, **kwargs):
                return None

            def emit_face_pick(self, *args, **kwargs):
                return None

            def set_selected_instance(self, *args, **kwargs):
                return None

        window = _window(BOX)
        gl = _OrbitGL()
        try:
            _choose_sketch_on_plane(window, monkeypatch)
            gl._camera = OrbitCamera()
            gl._mouse_btn = None
            gl._camera_drag = None
            gl._press_pos = None
            gl._last_mouse = None
            start = float(gl._camera.azimuth)

            class _Face:
                face = 'Box.top'
                instance_index = 0
                instance_name = 'box'
                distance_m = 0.12

                @property
                def hit(self):
                    return True

            gl.pick_part_face_at = lambda _x, _y: _Face()
            window._viewport._gl_widget = gl
            before = window._editor.text()
            alt = Qt.KeyboardModifier.AltModifier
            press = QMouseEvent(
                QEvent.Type.MouseButtonPress, QPointF(30, 40),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, alt)
            move = QMouseEvent(
                QEvent.Type.MouseMove, QPointF(90, 40),
                Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, alt)
            release = QMouseEvent(
                QEvent.Type.MouseButtonRelease, QPointF(90, 40),
                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, alt)
            viewport = window._viewport
            assert viewport.eventFilter(gl, press) is False
            KenformaGLViewport.mousePressEvent(gl, press)
            assert viewport.eventFilter(gl, move) is False
            KenformaGLViewport.mouseMoveEvent(gl, move)
            assert viewport.eventFilter(gl, release) is False
            KenformaGLViewport.mouseReleaseEvent(gl, release)
            assert window._editor.text() == before
            assert window._sketch_plane_pick_active()
            assert float(gl._camera.azimuth) != start
        finally:
            gl.deleteLater()
            closing(window, destroy=True)

    def test_a_drag_past_the_click_tolerance_writes_nothing(
            self, qapp, monkeypatch):
        window = _window(BOX)
        gl = QWidget()
        try:
            _choose_sketch_on_plane(window, monkeypatch)
            before = window._editor.text()

            class _Face:
                face = 'Box.top'
                instance_index = 0
                instance_name = 'box'
                distance_m = 0.12

                @property
                def hit(self):
                    return True

            gl.pick_part_face_at = lambda _x, _y: _Face()
            window._viewport._gl_widget = gl
            press = QMouseEvent(
                QEvent.Type.MouseButtonPress, QPointF(20, 20),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier)
            release = QMouseEvent(
                QEvent.Type.MouseButtonRelease, QPointF(20, 60),
                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier)
            viewport = window._viewport
            assert viewport.eventFilter(gl, press) is True
            assert viewport.eventFilter(gl, release) is True
            assert window._editor.text() == before
            assert window._sketch_plane_pick_active()
            assert window._statusbar._msg_label.text() == PROMPT
        finally:
            gl.deleteLater()
            closing(window, destroy=True)
