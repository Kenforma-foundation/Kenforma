"""
The section view as the running app performs it. Display tier.

A cutting plane, chosen from a standard plane or a named face, dragged
along its own normal, and cleared. The plane *maths* is tested without
Qt in ``tests/test_ui_section_plane.py``; what is here is everything
that only exists on this side:

* the **hand-off to the GPU seat's ``set_clip_plane``** (#332) — the one
  call this feature makes into ``ui/gl/``, including what happens when
  it refuses, which it does whenever the widget has no context yet;
* the **event filter**, which is how a left-drag reaches this seat's
  code without editing their widget, and the mode's exclusivity with the
  feature gizmo — both are a left-drag up and down, and a viewport where
  the same gesture sometimes moved a plane and sometimes rewrote a file
  would be a viewport nobody could trust;
* the **file, unchanged**. Andrew's decision of 2026-09-09 is that a
  section emits nothing into the ``.kenforma``, so there is a test that
  says the editor's text is the same after a cut and a drag as before.

The GL widget is a stub. A real one offscreen has no context, so
``set_clip_plane`` answers False by its own documented contract and
every assertion here would pass for the wrong reason.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.section_plane import (                      # noqa: E402
    ORTHOGONAL_PLANES, SectionPlane, describe, offset_span,
)
from kenforma.ui.viewport import KenformaViewport            # noqa: E402

pytestmark = pytest.mark.display

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''

#: A 100 × 60 × 20 mm plate on z = 0, in metres.
PLATE = ((0.0, 0.0, 0.0), (0.1, 0.06, 0.02))


class StubGL(QWidget):
    """The clip-plane half of the GPU seat's widget, and a camera.

    ``takes`` mirrors their contract: ``set_clip_plane`` answers False
    without a context, and a viewport that stored a plane the renderer
    rejected would leave the menu ticked and the picture whole.
    """

    def __init__(self, distance=0.35, fov=45.0, height=600, takes=True):
        super().__init__()
        self._camera = SimpleNamespace(distance=distance, fov=fov)
        self.resize(800, height)
        self.takes = takes
        self.clip_plane = None
        self.calls = []
        self.cursors = []

    def set_clip_plane(self, normal, offset_m):
        self.calls.append((tuple(normal), float(offset_m)))
        if not self.takes:
            return False
        self.clip_plane = (tuple(normal), float(offset_m))
        return True

    def clear_clip_plane(self):
        had = self.clip_plane is not None
        self.clip_plane = None
        self.calls.append('clear')
        return had

    def setCursor(self, shape):                    # noqa: N802
        self.cursors.append(shape)
        super().setCursor(shape)


class FakePart:
    """Enough Part for the span the drag clamps to."""

    def __init__(self, bbox=PLATE):
        self.name = 'plate'
        self.features = []
        self.active_features = []
        self._bbox = bbox

    def bbox_si(self):
        if self._bbox is None:
            raise AttributeError('no bbox')
        return self._bbox


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def viewport(qapp):
    v = KenformaViewport()
    gl = StubGL()
    v._gl_widget = gl
    v._watch_for_context_menu(gl)
    v._part = FakePart()
    yield v
    gl.deleteLater()
    v.close()


def xy(offset_m=0.01):
    return SectionPlane((0.0, 0.0, 1.0), offset_m, 'XY')


def mouse(widget, kind, y, button=Qt.MouseButton.LeftButton):
    point = QPointF(10.0, float(y))
    return QMouseEvent(kind, point, QPointF(widget.mapToGlobal(
        point.toPoint())), button, button, Qt.KeyboardModifier.NoModifier)


def drag(viewport, from_y, to_y):
    """Press, move and release on the GL widget, through the filter."""
    gl = viewport._gl_widget
    for kind, y in ((QEvent.Type.MouseButtonPress, from_y),
                    (QEvent.Type.MouseMove, to_y),
                    (QEvent.Type.MouseButtonRelease, to_y)):
        viewport.eventFilter(gl, mouse(gl, kind, y))


# ── Setting the plane ─────────────────────────────────────────────────────────

def test_a_plane_reaches_the_gl_widget(viewport):
    assert viewport.set_section_plane(xy()) is True
    assert viewport._gl_widget.calls == [((0.0, 0.0, 1.0), 0.01)]


def test_the_viewport_remembers_it(viewport):
    viewport.set_section_plane(xy())
    assert viewport.section_plane.offset_m == pytest.approx(0.01)


def test_setting_one_says_so(viewport):
    seen = []
    viewport.section_changed.connect(seen.append)
    viewport.set_section_plane(xy())
    assert len(seen) == 1 and seen[0].label == 'XY'


def test_a_plane_the_renderer_refuses_is_not_remembered(viewport):
    """Their contract: False without a GL context. Storing it anyway
    would leave the menu ticked and the picture whole — the one state a
    section must not reach, because the user would be looking at an
    uncut part believing they were looking through it."""
    viewport._gl_widget.takes = False
    seen = []
    viewport.section_changed.connect(seen.append)
    assert viewport.set_section_plane(xy()) is False
    assert viewport.section_plane is None
    assert seen == []


def test_no_gl_widget_takes_no_plane(viewport):
    viewport._gl_widget = None
    assert viewport.set_section_plane(xy()) is False
    assert viewport.section_plane is None


def test_a_widget_with_no_clip_plane_api_is_survived(viewport):
    """The GPU seat's API landed in #332; a widget from before it, or a
    stub in another test, must refuse rather than raise."""
    viewport._gl_widget = QWidget()
    assert viewport.set_section_plane(xy()) is False


def test_setting_none_clears(viewport):
    viewport.set_section_plane(xy())
    assert viewport.set_section_plane(None) is True
    assert viewport.section_plane is None


# ── Clearing it ───────────────────────────────────────────────────────────────

def test_clearing_reaches_the_gl_widget(viewport):
    viewport.set_section_plane(xy())
    assert viewport.clear_section() is True
    assert viewport._gl_widget.clip_plane is None


def test_clearing_says_so_once(viewport):
    viewport.set_section_plane(xy())
    seen = []
    viewport.section_changed.connect(seen.append)
    viewport.clear_section()
    assert seen == [None]


def test_clearing_nothing_is_not_a_change(viewport):
    seen = []
    viewport.section_changed.connect(seen.append)
    assert viewport.clear_section() is False
    assert seen == []


def test_clearing_turns_the_drag_off(viewport):
    """A mode that outlived the plane it moves would be a left-drag that
    did nothing, with the button still taken."""
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    viewport.clear_section()
    assert viewport.section_drag_mode is False


def test_clearing_the_viewport_clears_the_cut(viewport):
    viewport.set_section_plane(xy())
    viewport.clear()
    assert viewport.section_plane is None


# ── The cut survives a run ────────────────────────────────────────────────────

def test_the_cut_is_put_back_after_a_run(viewport, monkeypatch):
    """A section that vanished on every F5 would be useless in exactly
    the loop this application is built around — you section a part
    *because* you are about to change what is under the cut."""
    viewport.set_section_plane(xy())
    viewport._gl_widget.clip_plane = None          # a reload drops it
    viewport._reapply_section()
    assert viewport._gl_widget.clip_plane == ((0.0, 0.0, 1.0), 0.01)


def test_a_cut_the_new_geometry_refuses_drops_out(viewport):
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    viewport._gl_widget.takes = False
    seen = []
    viewport.section_changed.connect(seen.append)
    viewport._reapply_section()
    assert viewport.section_plane is None
    assert viewport.section_drag_mode is False
    assert seen == [None]


def test_with_no_cut_a_run_sends_nothing(viewport):
    viewport._reapply_section()
    assert viewport._gl_widget.calls == []


# ── The drag mode ─────────────────────────────────────────────────────────────

def test_the_mode_needs_a_plane_to_move(viewport):
    viewport.set_section_drag_mode(True)
    assert viewport.section_drag_mode is False


def test_with_a_plane_the_mode_turns_on(viewport):
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    assert viewport.section_drag_mode is True


def test_the_mode_takes_the_left_button(viewport):
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    gl = viewport._gl_widget
    taken = viewport.eventFilter(
        gl, mouse(gl, QEvent.Type.MouseButtonPress, 300))
    assert taken is True


def test_with_the_mode_off_the_left_button_reaches_the_widget(viewport):
    gl = viewport._gl_widget
    taken = viewport.eventFilter(
        gl, mouse(gl, QEvent.Type.MouseButtonPress, 300))
    assert taken is False


def test_the_mode_turns_the_feature_gizmo_off(viewport):
    """Both are a left-drag up and down; only one of them can own it."""
    viewport.set_gizmo_mode(True)
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    assert viewport.gizmo_mode is False


def test_the_feature_gizmo_turns_the_mode_off(viewport):
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    viewport.set_gizmo_mode(True)
    assert viewport.section_drag_mode is False


def test_the_right_button_is_still_the_menus(viewport):
    """The gesture split of U2 step 1 runs before either left-drag mode,
    and a section that swallowed the right button would take the context
    menu with it."""
    viewport.set_section_plane(xy())
    viewport.set_section_drag_mode(True)
    menus = []
    viewport.viewport_menu_requested.connect(menus.append)
    gl = viewport._gl_widget
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        viewport.eventFilter(gl, mouse(gl, kind, 300,
                                       Qt.MouseButton.RightButton))
    assert len(menus) == 1


# ── The drag itself ───────────────────────────────────────────────────────────

def test_a_drag_up_moves_the_cut_along_its_normal(viewport):
    """Up is more, the same mapping the feature gizmo uses."""
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    drag(viewport, 300, 200)
    assert viewport.section_plane.offset_m > 0.0


def test_a_drag_down_moves_it_back(viewport):
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    drag(viewport, 200, 300)
    assert viewport.section_plane.offset_m < 0.0


def test_the_distance_is_the_cameras_and_not_a_guess(viewport):
    """Ten pixels is 10 × ``mm_per_pixel`` millimetres of model, which
    is the one number this gesture shares with U1 item 5. Ten and not a
    hundred because the plate is 20 mm thick and a hundred pixels of
    this camera is 48 mm — the clamp would answer instead, and the
    clamp is the test below."""
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    expected = 10.0 * viewport.mm_per_pixel() / 1000.0
    drag(viewport, 300, 290)
    assert viewport.section_plane.offset_m == pytest.approx(expected)


def test_the_cut_moves_while_the_mouse_is_down(viewport):
    """Continuous, unlike the feature gizmo: that one waits for the
    release because it rewrites a file. A cut that did not move until
    you let go would be a cut you could not aim."""
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    gl = viewport._gl_widget
    viewport.eventFilter(gl, mouse(gl, QEvent.Type.MouseButtonPress, 300))
    viewport.eventFilter(gl, mouse(gl, QEvent.Type.MouseMove, 250))
    assert viewport.section_plane.offset_m > 0.0


def test_a_drag_stops_at_the_edge_of_the_part(viewport):
    """An unbounded drag walks the plane out of the scene and leaves the
    user with an unchanged picture and no way back except the menu."""
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    drag(viewport, 590, 10)                        # far past the plate
    top = offset_span(PLATE, (0.0, 0.0, 1.0))[1]
    assert viewport.section_plane.offset_m == pytest.approx(top)


def test_without_a_part_the_drag_is_unclamped(viewport):
    viewport._part = None
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    drag(viewport, 590, 10)
    assert viewport.section_plane.offset_m > offset_span(
        PLATE, (0.0, 0.0, 1.0))[1]


def test_a_part_with_no_bounding_box_is_survived(viewport):
    viewport._part = FakePart(bbox=None)
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    drag(viewport, 300, 200)
    assert viewport.section_plane.offset_m > 0.0


def test_a_view_that_cannot_say_how_far_a_pixel_is_refuses(viewport):
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    viewport._gl_widget._camera = None
    said = []
    viewport.status_message.connect(said.append)
    drag(viewport, 300, 200)
    assert viewport.section_plane.offset_m == 0.0
    assert said and 'how far a pixel is' in said[0]


def test_a_drag_of_nothing_moves_nothing(viewport):
    viewport.set_section_plane(xy(0.0))
    viewport.set_section_drag_mode(True)
    seen = []
    viewport.section_changed.connect(seen.append)
    drag(viewport, 300, 300)
    assert seen == []


# ── The window's half ─────────────────────────────────────────────────────────

@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._editor.setText(PART)
    w._last_part = FakePart()
    gl = StubGL()
    w._viewport._gl_widget = gl
    w._viewport._part = w._last_part
    yield w
    closing(w, destroy=True)


def trigger_section(window, key: str) -> None:
    """Fire the View ▸ Section QAction for ``key``, not the handler."""
    for action, standard in zip(window._section_plane_actions, ORTHOGONAL_PLANES):
        if standard.key == key:
            action.trigger()
            return
    raise AssertionError(f'no section QAction for {key!r}')


def said(window) -> str:
    """The line on the status bar, as the user reads it.

    The label rather than a stubbed ``show_message``: the status bar is
    the section's entire output — nothing is written to the file — so a
    test that replaced it would be testing nothing at all.
    """
    return window._statusbar._msg_label.text()


def test_the_menu_offers_the_three_standard_planes(window):
    assert len(window._section_plane_actions) == len(ORTHOGONAL_PLANES)
    assert [a.text() for a in window._section_plane_actions] == \
        [p.label for p in ORTHOGONAL_PLANES]


def test_a_standard_plane_cuts_through_the_part(window):
    trigger_section(window, 'xy')
    assert window._viewport.section_plane.offset_m == pytest.approx(0.01)


def test_the_status_line_names_the_cut(window):
    trigger_section(window, 'yz')
    assert said(window) == describe(window._viewport.section_plane)


def test_a_cut_writes_nothing_to_the_file(window):
    """Andrew's decision of 2026-09-09, as a test: a section is a way of
    looking at a part rather than a fact about it, so it emits nothing
    into the .kenforma — the same argument that keeps the camera out."""
    before, dirty = window._editor.text(), window._dirty
    trigger_section(window, 'xy')
    window._viewport.set_section_drag_mode(True)
    drag(window._viewport, 300, 200)
    window._section_flip_action.trigger()
    window._section_clear_action.trigger()
    assert window._editor.text() == before
    assert window._dirty == dirty


def _arm_face_action(window, identifier: str) -> None:
    """Select a face so View ▸ Section ▸ Through Selected Face can fire."""
    window._selected_face_identifier = identifier
    window._refresh_section_actions()


def test_a_section_through_a_face_needs_a_face(window):
    window._section_face_action.triggered.emit(False)
    assert window._viewport.section_plane is None
    assert said(window) == (
        '✗ Select a face in the Named faces panel first — a section '
        'through one needs the face to say which way it points.'
    )


def test_a_face_the_part_does_not_have_is_refused(window):
    _arm_face_action(window, 'Boss1.top')
    window._section_face_action.trigger()
    assert window._viewport.section_plane is None


def test_a_section_through_a_face_cuts_along_it(window, monkeypatch):
    frame = SimpleNamespace(kind='plane', point=(0.0, 0.0, 0.02),
                            normal=(0.0, 0.0, 1.0))
    monkeypatch.setattr('kenforma.geometry.face_frame.named_face_frame',
                        lambda part, identifier: frame)
    _arm_face_action(window, 'Boss1.top')
    window._section_face_action.trigger()
    assert window._viewport.section_plane.offset_m == pytest.approx(0.02)
    assert window._viewport.section_plane.label == 'Boss1.top'


def test_a_cylinder_is_refused_with_a_reason(window, monkeypatch):
    frame = SimpleNamespace(kind='cylinder', point=(0.0, 0.0, 0.0),
                            normal=None, axis=(0.0, 0.0, 1.0), radius=0.003)
    monkeypatch.setattr('kenforma.geometry.face_frame.named_face_frame',
                        lambda part, identifier: frame)
    _arm_face_action(window, 'Hole1.wall')
    window._section_face_action.trigger()
    assert window._viewport.section_plane is None
    assert said(window) == (
        '✗ Hole1.wall is not a flat face this can cut along. '
        'Pick a planar face, or use one of the three standard '
        'planes.'
    )


def test_a_face_a_later_feature_consumed_is_reported(window, monkeypatch):
    def raises(part, identifier):
        raise ValueError('Boss1.top was removed by Cut1')

    monkeypatch.setattr('kenforma.geometry.face_frame.named_face_frame',
                        raises)
    _arm_face_action(window, 'Boss1.top')
    window._section_face_action.trigger()
    assert window._viewport.section_plane is None
    assert said(window) == '✗ Boss1.top was removed by Cut1'


def test_a_flip_keeps_the_other_half(window):
    trigger_section(window, 'xy')
    window._section_flip_action.trigger()
    assert window._viewport.section_plane.normal == (0.0, 0.0, -1.0)


def test_flipping_with_no_cut_does_nothing(window):
    window._section_flip_action.trigger()
    assert window._viewport.section_plane is None


def test_clearing_puts_the_whole_part_back(window):
    trigger_section(window, 'xy')
    window._section_clear_action.trigger()
    assert window._viewport.section_plane is None
    assert said(window) == 'No section. The whole part is shown.'


def test_the_entries_that_need_a_cut_are_off_until_there_is_one(window):
    window._refresh_section_actions()
    assert window._section_clear_action.isEnabled() is False
    assert window._section_flip_action.isEnabled() is False
    assert window._section_drag_action.isEnabled() is False
    trigger_section(window, 'xy')
    assert window._section_clear_action.isEnabled() is True
    assert window._section_flip_action.isEnabled() is True
    assert window._section_drag_action.isEnabled() is True


def test_the_face_entry_is_off_until_a_face_is_selected(window):
    window._refresh_section_actions()
    assert window._section_face_action.isEnabled() is False
    window._highlight_selected_row('Boss1.top')
    assert window._section_face_action.isEnabled() is True


def test_the_drag_tick_follows_the_mode(window):
    trigger_section(window, 'xy')
    window._section_drag_action.trigger()
    assert window._viewport.section_drag_mode is True
    assert window._section_drag_action.isChecked() is True
    window._section_drag_action.trigger()
    assert window._viewport.section_drag_mode is False
    assert window._section_drag_action.isChecked() is False


def test_turning_the_drag_on_without_a_cut_says_what_to_do(window):
    window._section_drag_action.triggered.emit(False)
    assert said(window) == 'Set a cutting plane first — View ▸ Section.'


def test_a_viewport_that_cannot_section_says_why(window):
    window._viewport._gl_widget.takes = False
    trigger_section(window, 'xy')
    assert window._viewport.section_plane is None
    assert said(window) == (
        '✗ The 3D view cannot section right now — it has no OpenGL '
        'surface yet. Run the part (F5) and try again.'
    )


# ── Camera-facing half (#3025) ────────────────────────────────────────────────

def _camera_at(eye, azimuth=0.0, elevation=0.0, distance=0.35,
               target=(0.05, 0.03, 0.01)):
    """A stub camera with ``position()`` and a pose that can be pinned."""
    return SimpleNamespace(
        azimuth=azimuth,
        elevation=elevation,
        distance=distance,
        target=target,
        position=lambda: eye,
    )


def _pose(camera):
    return (camera.azimuth, camera.elevation, camera.distance, camera.target)


def test_front_xz_keeps_the_half_facing_the_camera(window):
    """ViewCube Front is on −Y. Default XZ would show its outside."""
    camera = _camera_at((0.0, -1.0, 0.0), azimuth=0.0, elevation=0.0)
    window._viewport._gl_widget._camera = camera
    received = []
    original = window._viewport.set_section_plane

    def capture(plane):
        received.append(plane)
        return original(plane)

    window._viewport.set_section_plane = capture
    before = _pose(camera)
    trigger_section(window, 'xz')
    assert [p.normal for p in received] == [(0.0, -1.0, 0.0)]
    assert _pose(camera) == before


def test_back_xz_keeps_the_default_half(window):
    camera = _camera_at((0.0, 1.0, 0.0), azimuth=180.0, elevation=0.0)
    window._viewport._gl_widget._camera = camera
    received = []
    original = window._viewport.set_section_plane

    def capture(plane):
        received.append(plane)
        return original(plane)

    window._viewport.set_section_plane = capture
    before = _pose(camera)
    trigger_section(window, 'xz')
    assert [p.normal for p in received] == [(0.0, 1.0, 0.0)]
    assert _pose(camera) == before


def test_flip_after_front_xz_shows_the_other_half(window):
    camera = _camera_at((0.0, -1.0, 0.0), azimuth=0.0, elevation=0.0)
    window._viewport._gl_widget._camera = camera
    trigger_section(window, 'xz')
    assert window._viewport.section_plane.normal == (0.0, -1.0, 0.0)
    window._section_flip_action.trigger()
    assert window._viewport.section_plane.normal == (0.0, 1.0, 0.0)


def test_home_pose_flips_xz_only(window):
    """Home (Front-Right-Top) sits at (+X, −Y, +Z). Only XZ flips."""
    import math

    from kenforma.ui.viewcube import home_angles

    az, el = home_angles()
    target = (0.05, 0.03, 0.01)
    distance = 0.35
    az_r, el_r = math.radians(az), math.radians(el)
    eye = (
        target[0] - distance * math.cos(el_r) * math.sin(az_r),
        target[1] - distance * math.cos(el_r) * math.cos(az_r),
        target[2] + distance * math.sin(el_r),
    )
    assert eye[0] > 0.0 and eye[1] < 0.0 and eye[2] > 0.0
    window._viewport._gl_widget._camera = _camera_at(
        eye, azimuth=az, elevation=el, distance=distance, target=target,
    )

    trigger_section(window, 'xy')
    assert window._viewport.section_plane.normal == (0.0, 0.0, 1.0)
    window._section_clear_action.trigger()

    trigger_section(window, 'xz')
    assert window._viewport.section_plane.normal == (0.0, -1.0, 0.0)
    window._section_clear_action.trigger()

    trigger_section(window, 'yz')
    assert window._viewport.section_plane.normal == (1.0, 0.0, 0.0)


def test_opening_another_file_clears_the_section(window, tmp_path):
    """#3214 F3: a different-path Open must not keep the previous cut."""
    first = tmp_path / 'plate_a.kenforma'
    second = tmp_path / 'plate_b.kenforma'
    first.write_text(PART, encoding='utf-8')
    second.write_text(PART, encoding='utf-8')
    window._file_path = first

    trigger_section(window, 'xy')
    assert window._viewport.section_plane is not None
    assert said(window) == describe(window._viewport.section_plane)
    assert window._section_clear_action.isEnabled() is True

    ran = []
    cleared = []
    original_reset = window._reset_document_tree_state

    def reset_and_note():
        original_reset()
        cleared.append(said(window))

    def reapply_only():
        ran.append(True)
        window._viewport._reapply_section()

    window._reset_document_tree_state = reset_and_note
    window._run_now = reapply_only
    window._load_file(second)
    assert ran == [True]
    assert window._file_path.resolve() == second.resolve()
    assert window._viewport.section_plane is None
    assert cleared == ['No section. The whole part is shown.']
    assert describe(window._viewport.section_plane) == (
        'No section. The whole part is shown.')
    assert window._section_clear_action.isEnabled() is False


def test_same_path_reload_keeps_the_section(window, tmp_path):
    """#3214 T1b: a same-path Open / F5 must not drop the cut."""
    first = tmp_path / 'plate_a.kenforma'
    first.write_text(PART, encoding='utf-8')
    window._file_path = first

    trigger_section(window, 'xy')
    plane = window._viewport.section_plane
    assert plane is not None
    assert window._section_clear_action.isEnabled() is True

    resets = []
    original_reset = window._reset_document_tree_state

    def note_reset():
        resets.append(True)
        original_reset()

    def reapply_only():
        window._viewport._reapply_section()

    window._reset_document_tree_state = note_reset
    window._run_now = reapply_only
    window._load_file(first)
    assert resets == []
    assert window._file_path.resolve() == first.resolve()
    assert window._viewport.section_plane is not None
    assert window._viewport.section_plane.normal == plane.normal
    assert window._viewport.section_plane.offset_m == pytest.approx(plane.offset_m)
    assert window._section_clear_action.isEnabled() is True


def test_new_document_clears_the_section(window):
    """#3214 T1c: File ▸ New drops the cut the same helper Open uses."""
    trigger_section(window, 'xy')
    assert window._viewport.section_plane is not None
    assert window._section_clear_action.isEnabled() is True

    cleared = []
    original_reset = window._reset_document_tree_state

    def reset_and_note():
        original_reset()
        cleared.append(said(window))

    window._reset_document_tree_state = reset_and_note
    window._dirty = False
    window.new_document()
    assert window._viewport.section_plane is None
    assert cleared == ['No section. The whole part is shown.']
    window._refresh_section_actions()
    assert window._section_flip_action.isEnabled() is False
    assert window._section_drag_action.isEnabled() is False
    assert window._section_clear_action.isEnabled() is False
