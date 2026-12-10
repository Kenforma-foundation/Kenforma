"""
U1 item 4 — pick a plane or a planar face, get a sketch frame.

Cloud tier: ``kenforma.ui.sketch_on_plane`` is the decision half, so
what a pick resolves to, which frame it names, and when it is refused
are checkable here. The window half is ``tests/test_ui_sketch_on_plane_wiring.py``.

The placement half sits the overlay. The drawing half
(``tests/test_ui_sketch_draw.py``, ``tests/test_ui_sketch_emit.py``)
is what writes ``sk.line`` / ``sk.circle`` / ``sk.arc`` / a
closed ``sk.line`` rectangle / a closed ``sk.line`` polygon /
a two-arc two-line slot / ``sk.curve_points`` (interpolation
spline) / ``sk.ellipse``. Selected overlay entities write
constraints
(``tests/test_ui_sketch_constraint.py``). A click on a line can
trim a dangling end or extend to another line or arc
(``tests/test_ui_sketch_trim.py``), or split one line into two
(``tests/test_ui_sketch_split.py``). Trim/extend take lines and
arcs; split stays lines only.
"""

from __future__ import annotations

import math

from kenforma.geometry.face_frame import FaceFrame
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.ui.picking import FacePick, Refusal
from kenforma.ui.sketch_on_plane import (
    ALIGN_DEG, NEED_A_PART, NOT_A_PART, STANDARD_PLANES, STARTED, STOPPED,
    SketchOnPlane, SketchOnPlaneMode,
    axes_for_normal, axis_end, describe, frame_from_face,
    place_on_identifier, place_on_offset, place_on_pick, place_on_standard,
    quad_corners,
)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _length(a):
    return math.sqrt(_dot(a, a))


# ── The mode ──────────────────────────────────────────────────────────────────

class TestTheMode:

    def test_it_starts_off(self):
        assert SketchOnPlaneMode().active is False
        assert SketchOnPlaneMode().current is None

    def test_start_names_the_exit(self):
        mode = SketchOnPlaneMode()
        assert 'Esc' in mode.start()
        assert mode.active

    def test_stop_clears_the_current_frame(self):
        mode = SketchOnPlaneMode()
        mode.start()
        mode.choose_plane('xy')
        assert mode.current is not None
        assert STOPPED == 'Left the sketch.'
        assert mode.stop() == STOPPED
        assert mode.current is None
        assert mode.active is False

    def test_toggle_is_start_then_stop(self):
        mode = SketchOnPlaneMode()
        assert mode.toggle() == STARTED
        assert mode.toggle() == STOPPED

    def test_a_pick_is_silent_when_the_mode_is_off(self):
        mode = SketchOnPlaneMode()
        assert mode.pick(FacePick('plate', 'Boss1.top'), object()) == ''
        assert mode.current is None


# ── Standard planes ───────────────────────────────────────────────────────────

class TestAReferencePlane:

    def test_the_three_keys_match_the_section_view(self):
        assert [p.key for p in STANDARD_PLANES] == ['xy', 'xz', 'yz']

    def test_xy_sits_at_the_origin(self):
        placed = place_on_standard('xy')
        assert isinstance(placed, SketchOnPlane)
        assert placed.kind == 'plane'
        assert placed.identifier == 'XY'
        assert placed.frame == sketch_plane_frame('XY')
        assert placed.frame.origin == (0.0, 0.0, 0.0)

    def test_xz_keeps_the_kernel_s_left_handed_convention(self):
        """XZ is the one that is not right-handed. Matching the kernel
        is the point — a freshly built right-handed basis would disagree
        with every existing XZ sketch."""
        placed = place_on_standard('xz')
        assert placed.frame == sketch_plane_frame('XZ')
        assert placed.frame.normal == (0.0, 1.0, 0.0)
        # ax_x × ax_y is −Y, not +Y. Documented in sketch_frame.py.
        crossed = _cross(placed.frame.ax_x, placed.frame.ax_y)
        assert crossed[1] < 0

    def test_an_unknown_key_is_refused(self):
        got = place_on_standard('uv')
        assert isinstance(got, Refusal)
        assert 'uv' in got.message

    def test_choose_plane_remembers_the_frame(self):
        mode = SketchOnPlaneMode()
        mode.start()
        placed = mode.choose_plane('yz')
        assert mode.current is placed
        assert placed.identifier == 'YZ'

    def test_choose_plane_turns_the_mode_on(self):
        """A menu pick is sketch mode — drawing can start without a
        separate Pick a Face toggle."""
        mode = SketchOnPlaneMode()
        mode.choose_plane('xy')
        assert mode.active is True

    def test_an_offset_sits_along_the_normal(self):
        placed = place_on_offset('xy', 0.00635)
        assert placed.kind == 'plane'
        assert placed.identifier == 'XY'
        assert placed.frame == sketch_plane_frame('XY', 0.00635)


# ── A picked face ─────────────────────────────────────────────────────────────

class FakePart:
    """``named_face_frame`` is monkeypatched; this only has to be not None."""


class TestAPickedFace:

    def test_a_planar_face_sits_on_its_own_origin(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        top = FaceFrame('plane', (0.0, 0.0, 0.00635), normal=(0.0, 0.0, 1.0))
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: top)

        placed = place_on_pick(FacePick('plate', 'Boss1.top'), FakePart())
        assert isinstance(placed, SketchOnPlane)
        assert placed.kind == 'face'
        assert placed.identifier == 'Boss1.top'
        assert placed.instance_name == 'plate'
        assert placed.frame.origin == (0.0, 0.0, 0.00635)
        assert placed.frame.normal == (0.0, 0.0, 1.0)
        assert placed.frame.ax_x == (1.0, 0.0, 0.0)
        assert placed.frame.ax_y == (0.0, 1.0, 0.0)

    def test_a_cylinder_is_refused(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)

        got = place_on_identifier('Cut1.wall', FakePart())
        assert isinstance(got, Refusal)
        assert 'axis' in got.fix or 'cylinder' in got.message.lower() \
            or 'flat' in got.message

    def test_an_unnamed_face_asks_for_rename_face(self):
        got = place_on_pick(FacePick('plate', ''), FakePart())
        assert isinstance(got, Refusal)
        assert 'rename_face' in got.fix
        assert 'named plane' in got.fix

    def test_a_miss_is_a_refusal_that_says_so(self):
        got = place_on_pick(None, FakePart())
        assert isinstance(got, Refusal)
        assert 'missed the model' in got.message

    def test_no_part_is_refused(self):
        got = place_on_identifier('Boss1.top', None)
        assert isinstance(got, Refusal)
        assert got.message == NEED_A_PART

    def test_an_unknown_face_is_refused(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: None)
        got = place_on_identifier('Nope.top', FakePart())
        assert isinstance(got, Refusal)
        assert 'Nope.top' in got.message

    def test_the_mode_keeps_a_successful_pick(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        top = FaceFrame('plane', (0.01, 0.0, 0.0), normal=(1.0, 0.0, 0.0))
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: top)

        mode = SketchOnPlaneMode()
        mode.start()
        placed = mode.pick(FacePick('plate', 'Boss1.side'), FakePart())
        assert isinstance(placed, SketchOnPlane)
        assert mode.current is placed
        assert placed.frame.origin == (0.01, 0.0, 0.0)


# ── Building a frame from a face ──────────────────────────────────────────────

class TestFrameFromFace:

    def test_a_plus_z_face_reuses_xy(self):
        face = FaceFrame('plane', (0.0, 0.0, 0.01), normal=(0.0, 0.0, 1.0))
        frame = frame_from_face(face)
        xy = sketch_plane_frame('XY')
        assert frame.ax_x == xy.ax_x
        assert frame.ax_y == xy.ax_y
        assert frame.normal == xy.normal
        assert frame.origin == (0.0, 0.0, 0.01)

    def test_a_minus_z_face_flips_xy(self):
        face = FaceFrame('plane', (0.0, 0.0, 0.0), normal=(0.0, 0.0, -1.0))
        frame = frame_from_face(face)
        assert frame.normal == (0.0, 0.0, -1.0)
        assert frame.ax_x == (1.0, 0.0, 0.0)
        assert frame.ax_y == (0.0, -1.0, 0.0)

    def test_a_plus_y_face_reuses_xz(self):
        face = FaceFrame('plane', (0.0, 0.02, 0.0), normal=(0.0, 1.0, 0.0))
        frame = frame_from_face(face)
        xz = sketch_plane_frame('XZ')
        assert frame.ax_x == xz.ax_x
        assert frame.ax_y == xz.ax_y
        assert frame.normal == xz.normal

    def test_an_arbitrary_normal_is_right_handed(self):
        n = (1.0, 1.0, 1.0)
        length = _length(n)
        n = (n[0] / length, n[1] / length, n[2] / length)
        face = FaceFrame('plane', (0.1, 0.2, 0.3), normal=n)
        frame = frame_from_face(face)
        crossed = _cross(frame.ax_x, frame.ax_y)
        assert abs(_length(crossed) - 1.0) < 1e-9
        assert abs(_dot(crossed, frame.normal) - 1.0) < 1e-9
        assert abs(_dot(frame.ax_x, frame.ax_y)) < 1e-9
        assert frame.origin == (0.1, 0.2, 0.3)

    def test_a_cylinder_has_no_frame(self):
        face = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.01)
        assert frame_from_face(face) is None

    def test_none_has_no_frame(self):
        assert frame_from_face(None) is None

    def test_a_tilted_normal_within_the_window_still_matches(self):
        """ALIGN_DEG is the pick resolver's window. A face 3° off +Z
        is still XY, not a freshly built basis."""
        rad = math.radians(3.0)
        n = (0.0, math.sin(rad), math.cos(rad))
        assert math.degrees(math.acos(n[2])) < ALIGN_DEG
        frame = axes_for_normal(n)
        xy = sketch_plane_frame('XY')
        assert frame.ax_x == xy.ax_x
        assert frame.ax_y == xy.ax_y


# ── The overlay's corners ─────────────────────────────────────────────────────

class TestTheQuad:

    def test_xy_corners_lie_in_z_equals_zero(self):
        frame = sketch_plane_frame('XY')
        for corner in quad_corners(frame, 0.1):
            assert corner[2] == 0.0

    def test_a_raised_xy_face_lifts_the_quad(self):
        face = FaceFrame('plane', (0.0, 0.0, 0.00635), normal=(0.0, 0.0, 1.0))
        frame = frame_from_face(face)
        for corner in quad_corners(frame, 0.08):
            assert corner[2] == 0.00635

    def test_the_axes_end_on_the_frame(self):
        frame = sketch_plane_frame('YZ', 0.02)
        x_end = axis_end(frame, 'x', 0.1)
        y_end = axis_end(frame, 'y', 0.1)
        # YZ: origin is (offset, 0, 0); +x is +Y; +y is +Z.
        assert x_end[0] == 0.02
        assert abs(x_end[1] - 0.1) < 1e-12
        assert y_end[0] == 0.02
        assert abs(y_end[2] - 0.1) < 1e-12


# ── Status lines ──────────────────────────────────────────────────────────────

class TestDescribe:

    def test_nothing_placed(self):
        assert 'No sketch plane' in describe(None)

    def test_a_face_names_the_identifier(self):
        placed = SketchOnPlane(
            'Boss1.top', sketch_plane_frame('XY'), 'face')
        line = describe(placed)
        assert 'Boss1.top' in line
        assert 'Esc' in line
        assert 'line' in line.lower() or 'circle' in line.lower()
        assert 'nothing is written' not in line

    def test_a_reference_plane_names_the_plane(self):
        placed = place_on_standard('xy')
        assert 'XY' in describe(placed)

    def test_the_assembly_refusal_says_to_open_a_part(self):
        assert 'assembly' in NOT_A_PART
        assert 'part' in NOT_A_PART.lower()
